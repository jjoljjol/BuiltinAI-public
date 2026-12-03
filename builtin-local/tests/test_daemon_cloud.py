"""Daemon-level tests for the BuiltinAI v0.2 cloud brain: chat + work.

Run from builtin-local/:
    python3 tests/test_daemon_cloud.py

Loads os-agent.py as a module and drives handle_input() directly.
The live `agy` CLI and Ollama are never called: a fake agy script
(pointed at via AGY_BIN) answers per FAKE_AGY_MODE, and the Ollama
call + the tool executor are monkeypatched. What these tests prove is
ROUTING: a chat reply is surfaced (not silently fallen back), an
identity question is answered from the brain + measured model, a
tool call goes through execute_tool_call (the gate itself is covered
by the v0.1 gate tests), and a cloud error falls back to local with
the failure recorded.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILTIN_LOCAL = HERE.parent
sys.path.insert(0, str(BUILTIN_LOCAL))

# Fake agy for the daemon tests. Modes via FAKE_AGY_MODE:
#   tool  — first -p call returns a list_workspaces tool call, later
#           calls return a reply (state in FAKE_AGY_STATE file, so the
#           daemon's tool loop terminates instead of re-calling).
#   reply — every -p call returns a text reply (chat).
#   error — no result event at all (cloud error -> local fallback).
# "models" prints the slug/label table; --log-file gets the real
# override line so the model is measured, as with the live CLI.
_FAKE_AGY = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

mode = os.environ.get("FAKE_AGY_MODE", "tool")

if len(sys.argv) > 1 and sys.argv[1] == "models":
    print("gemini-4-neon-high\\tGemini 4 Neon (High)")
    print("gemini-4-hydrogen-medium\\tGemini 4 Hydrogen (Medium)")
    sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "--version":
    print("Antigravity CLI 1.5.22")
    sys.exit(0)
if "--log-file" in sys.argv:
    _idx = sys.argv.index("--log-file")
    Path(sys.argv[_idx + 1]).write_text(
        "I1203 14:00:00.000000 1 model_config_manager.go:375] "
        "Propagating selected model override to backend: "
        "label=\\"Gemini 4 Hydrogen (Medium)\\"\\n", encoding="utf-8")

print(json.dumps({"event": "init", "conversation_id": "test-conv",
                  "init": {"cwd": "/tmp", "tools": []}}))
print(json.dumps({"event": "step_update", "step_update":
                  {"conversation_id": "test-conv", "step_index": 0,
                   "state": "DONE", "step_type": "user_input"}}))
if mode == "error":
    sys.exit(0)
if mode == "reply":
    payload = {"tool": None, "arguments": {},
               "reply": "안녕하세요! 무엇을 도와드릴까요?"}
else:
    _state = os.environ.get("FAKE_AGY_STATE")
    _count = 0
    if _state and Path(_state).exists():
        _count = int(Path(_state).read_text().strip() or 0)
    if _state:
        Path(_state).write_text(str(_count + 1))
    if _count >= 1:
        payload = {"tool": None, "arguments": {},
                   "reply": "워크스페이스 목록을 확인했어요."}
    else:
        payload = {"tool": "list_workspaces", "arguments": {},
                   "reply": None}
result = {"conversation_id": "test-conv", "status": "SUCCESS",
          "structured_output": payload, "response": json.dumps(payload),
          "usage": {"input_tokens": 100, "output_tokens": 20,
                    "total_tokens": 120}}
print(json.dumps({"event": "result", "result": result}))
'''


def _load_daemon():
    spec = importlib.util.spec_from_file_location(
        "os_agent_under_test", BUILTIN_LOCAL / "os-agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DaemonCloudCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cwd = os.getcwd()
        os.chdir(BUILTIN_LOCAL)
        self.daemon = _load_daemon()
        self.fake = Path(self._tmp.name) / "agy"
        self.fake.write_text(_FAKE_AGY, encoding="utf-8")
        self.fake.chmod(0o755)
        self._old_env = dict(os.environ)
        os.environ["AGY_BIN"] = str(self.fake)
        os.environ.pop("FAKE_AGY_MODE", None)
        os.environ.pop("FAKE_AGY_STATE", None)
        self.log_dir = Path(self._tmp.name) / "logs"
        self.daemon.CLOUD_ENABLED = True
        self.daemon.CLOUD_PROVIDER = "antigravity"
        self.daemon.CLOUD_LOG_DIR = self.log_dir
        self.status_calls: list[dict] = []
        self.daemon.write_status = self._record_status
        self.tool_calls: list[tuple] = []
        self.daemon.execute_tool_call = self._stub_tool_call
        self.ollama_calls = 0
        self.daemon.ollama_chat = self._ollama_must_not_run

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)
        os.chdir(self._old_cwd)
        self._tmp.cleanup()

    def _record_status(self, state, detail="", last_input="",
                       last_result="", brain=None, model=None):
        self.status_calls.append({"state": state, "brain": brain,
                                  "model": model,
                                  "last_result": last_result})

    def _stub_tool_call(self, name, args, user_input, dry_run=False,
                        brain=None):
        self.tool_calls.append((name, args, brain))
        return {"ok": True, "workspaces": []}

    def _ollama_must_not_run(self, messages):
        self.ollama_calls += 1
        raise AssertionError("Ollama must not be called on this path")

    def test_identity_cloud_names_brain_and_model(self):
        result = self.daemon.handle_input("모델이 뭐야")
        self.assertEqual(result["brain"], "Antigravity")
        self.assertIn("Antigravity", result["reply"])
        self.assertIn("Gemini 4 Hydrogen (Medium)", result["reply"])
        self.assertEqual(result["model"], "Gemini 4 Hydrogen (Medium)")
        self.assertNotIn("cloud_fallback", result)
        self.assertEqual(self.ollama_calls, 0)

    def test_identity_local_names_local_model(self):
        self.daemon.CLOUD_ENABLED = False
        result = self.daemon.handle_input("모델이 뭐야?")
        self.assertEqual(result["brain"], self.daemon.BRAIN)
        self.assertIn(self.daemon.MODEL, result["reply"])
        self.assertEqual(result["model"], self.daemon.MODEL)
        self.assertEqual(self.ollama_calls, 0)

    def test_identity_english_variant(self):
        self.daemon.CLOUD_ENABLED = False
        result = self.daemon.handle_input("What model are you?")
        self.assertIn(self.daemon.MODEL, result["reply"])

    def test_chat_reply_surfaced_not_fallback(self):
        os.environ["FAKE_AGY_MODE"] = "reply"
        result = self.daemon.handle_input("안녕")
        self.assertEqual(result["reply"], "안녕하세요! 무엇을 도와드릴까요?")
        self.assertEqual(result["brain"], "Antigravity")
        self.assertEqual(result["done"], [])
        self.assertNotIn("cloud_fallback", result)
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.ollama_calls, 0)

    def test_work_tool_call_routed_and_gated(self):
        os.environ["FAKE_AGY_MODE"] = "tool"
        os.environ["FAKE_AGY_STATE"] = str(Path(self._tmp.name) / "state")
        result = self.daemon.handle_input("워크스페이스 목록 보여줘")
        self.assertEqual(len(self.tool_calls), 1)
        self.assertEqual(self.tool_calls[0][0], "list_workspaces")
        self.assertEqual(self.tool_calls[0][1], {})
        self.assertEqual(self.tool_calls[0][2], "Antigravity")
        self.assertEqual(result["done"], ["list_workspaces({})"])
        self.assertEqual(result["brain"], "Antigravity")
        self.assertEqual(result["model"], "Gemini 4 Hydrogen (Medium)")
        self.assertNotIn("cloud_fallback", result)
        self.assertTrue(any(c.get("model") == "Gemini 4 Hydrogen (Medium)"
                            for c in self.status_calls))

    def test_cloud_error_falls_back_to_local(self):
        os.environ["FAKE_AGY_MODE"] = "error"
        self.daemon.ollama_chat = lambda messages: {
            "role": "assistant", "content": "로컬이 처리했어요"}
        result = self.daemon.handle_input("워크스페이스 목록 보여줘")
        self.assertEqual(result["reply"], "로컬이 처리했어요")
        self.assertEqual(result["brain"], self.daemon.BRAIN)
        self.assertIn("cloud_fallback", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
