"""Tests for the BuiltinAI v0.2 cloud brain (Antigravity).

Run from builtin-local/:
    python3 tests/test_cloud_brain.py

Stdlib unittest only. The live `agy` CLI is never called: tests use a
fake agy script (written to a temp dir, pointed at via AGY_BIN) that
emits the REAL agy 1.5.22 stream shape — NDJSON events with "event"
as the discriminator, the answer nested under result.structured_output
(or result.response as a fallback). The shape was proven by Test B and
the live reject logs (DryLab v1.1), not assumed.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_brain import antigravity as agy  # noqa: E402
from cloud_brain import schema as _schema  # noqa: E402
from cloud_brain.errors import BrainRejected  # noqa: E402
from prompt import OLLAMA_TOOLS  # noqa: E402
from tools import TOOLS  # noqa: E402

# The fake agy reads its behaviour from env vars:
#   FAKE_AGY_PAYLOAD — JSON object to return as the answer (default:
#     {"tool": "list_workspaces", "arguments": {}, "reply": null})
#   FAKE_AGY_MODE — "structured" (payload in structured_output),
#     "response" (payload as a JSON string in response),
#     "response_two" (response = payload JSON twice, concatenated —
#     the live-stream quirk), "no_structured" (response only, no
#     structured_output key at all).
_FAKE_AGY = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

payload = json.loads(os.environ.get("FAKE_AGY_PAYLOAD") or
    '{"tool": "list_workspaces", "arguments": {}, "reply": null}')
mode = os.environ.get("FAKE_AGY_MODE", "structured")

if len(sys.argv) > 1 and sys.argv[1] == "models":
    print("gemini-4-neon-high\\tGemini 4 Neon (High)")
    print("gemini-4-hydrogen-medium\\tGemini 4 Hydrogen (Medium)")
    print("gemini-4-carbon-high\\tGemini 4 Carbon (High)")
    print("claude-sonnet-5-5-high\\tClaude Sonnet 5.5 (High)")
    sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "--version":
    print("Antigravity CLI 1.5.22")
    sys.exit(0)
# The real CLI writes its model-override line to --log-file; the fake
# does the same so call_brain can measure the model it "used".
if "--log-file" in sys.argv:
    _idx = sys.argv.index("--log-file")
    Path(sys.argv[_idx + 1]).write_text(
        "I1203 14:00:00.000000 1 model_config_manager.go:375] "
        "Propagating selected model override to backend: "
        "label=\\"Gemini 4 Hydrogen (Medium)\\"\\n", encoding="utf-8")

result = {"conversation_id": "test-conv", "status": "SUCCESS",
          "usage": {"input_tokens": 100, "output_tokens": 20,
                    "total_tokens": 120}}
if mode == "structured":
    result["structured_output"] = payload
    result["response"] = json.dumps(payload)
elif mode == "response":
    result["response"] = json.dumps(payload)
elif mode == "response_two":
    result["response"] = json.dumps(payload) + "\\n" + json.dumps(payload)
elif mode == "no_structured":
    result["response"] = json.dumps(payload)
print(json.dumps({"event": "init", "conversation_id": "test-conv",
                  "init": {"cwd": "/tmp", "tools": []}}))
print(json.dumps({"event": "step_update", "step_update":
                  {"conversation_id": "test-conv", "step_index": 0,
                   "state": "DONE", "step_type": "user_input"}}))
print(json.dumps({"event": "result", "result": result}))
'''


def _real_stream(payload: dict, mode: str = "structured") -> str:
    """Build a real-shape agy NDJSON stream around one answer payload."""
    result: dict = {"conversation_id": "test-conv", "status": "SUCCESS",
                    "usage": {"input_tokens": 100, "output_tokens": 20,
                              "total_tokens": 120}}
    if mode == "structured":
        result["structured_output"] = payload
        result["response"] = json.dumps(payload)
    elif mode == "response":
        result["response"] = json.dumps(payload)
    elif mode == "response_two":
        result["response"] = json.dumps(payload) + "\n" + json.dumps(payload)
    lines = [
        json.dumps({"event": "init", "conversation_id": "test-conv",
                    "init": {"cwd": "/tmp", "tools": []}}),
        json.dumps({"event": "step_update", "step_update":
                    {"conversation_id": "test-conv", "step_index": 0,
                     "state": "DONE", "step_type": "user_input"}}),
        json.dumps({"event": "result", "result": result}),
    ]
    return "\n".join(lines)


class _FakeAgyCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.fake = Path(self._tmp.name) / "agy"
        self.fake.write_text(_FAKE_AGY, encoding="utf-8")
        self.fake.chmod(0o755)
        self._old_env = dict(os.environ)
        os.environ["AGY_BIN"] = str(self.fake)
        self.log_dir = Path(self._tmp.name) / "logs"

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)
        self._tmp.cleanup()

    def _call(self, payload=None, mode="structured"):
        if payload is not None:
            os.environ["FAKE_AGY_PAYLOAD"] = json.dumps(payload)
        os.environ["FAKE_AGY_MODE"] = mode
        return agy.call_brain("워크스페이스 목록 보여줘", transcript="",
                              tools=OLLAMA_TOOLS, log_dir=self.log_dir)


class SchemaCase(unittest.TestCase):
    def test_tool_names_match_tools_py(self):
        self.assertEqual(set(_schema.TOOL_NAMES), set(TOOLS))
        self.assertEqual(len(_schema.TOOL_NAMES), 12)

    def test_schema_enum_has_12_tools(self):
        enum = _schema.TOOL_CALL_SCHEMA["properties"]["tool"]["enum"]
        self.assertEqual(set(e for e in enum if e is not None),
                         set(_schema.TOOL_NAMES))

    def test_shape_text_states_required_fields(self):
        text = _schema.TOOL_CALL_SHAPE_TEXT
        for word in ("tool", "arguments", "reply", "switch_workspace"):
            self.assertIn(word, text)

    def test_validate_valid_tool_call(self):
        call = {"tool": "switch_workspace", "arguments": {"workspace": 3},
                "reply": None}
        self.assertEqual(_schema.validate_tool_call(call, OLLAMA_TOOLS), [])

    def test_validate_reply_only(self):
        call = {"tool": None, "arguments": {}, "reply": "어느 창인가요?"}
        self.assertEqual(_schema.validate_tool_call(call, OLLAMA_TOOLS), [])

    def test_validate_unknown_tool(self):
        call = {"tool": "delete_file", "arguments": {}, "reply": None}
        errors = _schema.validate_tool_call(call, OLLAMA_TOOLS)
        self.assertTrue(any("allowlist" in e for e in errors))

    def test_validate_both_tool_and_reply(self):
        call = {"tool": "list_windows", "arguments": {},
                "reply": "했습니다."}
        errors = _schema.validate_tool_call(call, OLLAMA_TOOLS)
        self.assertTrue(any("not both" in e for e in errors))

    def test_validate_neither(self):
        call = {"tool": None, "arguments": {}, "reply": None}
        self.assertTrue(_schema.validate_tool_call(call, OLLAMA_TOOLS))

    def test_validate_missing_required_arg(self):
        call = {"tool": "switch_workspace", "arguments": {}, "reply": None}
        errors = _schema.validate_tool_call(call, OLLAMA_TOOLS)
        self.assertTrue(any("workspace" in e for e in errors))

    def test_validate_unknown_arg(self):
        call = {"tool": "switch_workspace",
                "arguments": {"workspace": 3, "bogus": 1}, "reply": None}
        errors = _schema.validate_tool_call(call, OLLAMA_TOOLS)
        self.assertTrue(any("bogus" in e for e in errors))

    def test_validate_wrong_arg_type(self):
        call = {"tool": "switch_workspace",
                "arguments": {"workspace": "3"}, "reply": None}
        errors = _schema.validate_tool_call(call, OLLAMA_TOOLS)
        self.assertTrue(any("integer" in e for e in errors))

    def test_unwrap_envelope(self):
        inner = {"tool": "set_volume", "arguments": {"percent": 30},
                 "reply": None}
        self.assertEqual(_schema.unwrap_envelope({"tool_call": inner}), inner)
        self.assertEqual(_schema.unwrap_envelope(inner), inner)

    def test_extract_json_object_two_concatenated(self):
        obj = {"tool": "list_windows", "arguments": {}, "reply": None}
        # Real live format (DryLab fixture): two single-line JSON
        # objects separated by a newline.
        text = json.dumps(obj) + "\n" + json.dumps(obj)
        parsed, err = _schema.extract_json_object(text)
        self.assertIsNone(err)
        self.assertEqual(parsed, obj)


class ParserCase(unittest.TestCase):
    def test_parser_takes_structured_output(self):
        call = {"tool": "switch_workspace", "arguments": {"workspace": 3},
                "reply": None}
        parsed, usage, err = agy._extract_result(_real_stream(call))
        self.assertIsNone(err)
        self.assertEqual(parsed, call)
        self.assertEqual(usage.get("total_tokens"), 120)

    def test_parser_response_fallback_two_objects(self):
        call = {"tool": "set_volume", "arguments": {"percent": 30},
                "reply": None}
        parsed, _usage, err = agy._extract_result(
            _real_stream(call, mode="response_two"))
        self.assertIsNone(err)
        self.assertEqual(parsed, call)

    def test_parser_ignores_step_update(self):
        call = {"tool": "list_windows", "arguments": {}, "reply": None}
        stream = _real_stream(call)
        # A trailing step_update carrying a bogus "response" must not
        # displace the real result.
        stream += "\n" + json.dumps(
            {"event": "step_update", "step_update":
             {"conversation_id": "test-conv", "step_index": 9,
              "state": "DONE", "step_type": "agent_response",
              "text_delta": '{"tool": "delete_file"}'}})
        parsed, _usage, err = agy._extract_result(stream)
        self.assertIsNone(err)
        self.assertEqual(parsed, call)

    def test_parser_legacy_type_shape(self):
        text = json.dumps({"type": "result", "response": json.dumps(
            {"tool": "list_workspaces", "arguments": {}, "reply": None})})
        parsed, _usage, err = agy._extract_result(text)
        self.assertIsNone(err)
        self.assertEqual(parsed["tool"], "list_workspaces")

    def test_parser_no_result_event(self):
        stream = "\n".join([
            json.dumps({"event": "init", "init": {}}),
            json.dumps({"event": "step_update", "step_update": {}}),
        ])
        _parsed, _usage, err = agy._extract_result(stream)
        self.assertEqual(err, "no result event in agy output")

    def test_prompt_contains_tool_list_and_shape(self):
        prompt = agy.build_prompt("볼륨 30%로", "", OLLAMA_TOOLS)
        for name in ("list_windows", "switch_workspace", "set_volume",
                     "close_window"):
            self.assertIn(name, prompt)
        self.assertIn("tool", prompt)
        self.assertIn("reply", prompt)


class CallBrainCase(_FakeAgyCase):
    def test_call_brain_structured(self):
        call, usage = self._call()
        self.assertEqual(call["tool"], "list_workspaces")
        self.assertEqual(usage.get("total_tokens"), 120)

    def test_call_brain_response_fallback(self):
        call, _usage = self._call(mode="response_two")
        self.assertEqual(call["tool"], "list_workspaces")

    def test_call_brain_reply(self):
        call, _usage = self._call(
            {"tool": None, "arguments": {},
             "reply": "어느 창을 말하는 거야?"})
        self.assertIsNone(call.get("tool"))
        self.assertIn("어느 창", call["reply"])

    def test_call_brain_rejects_unknown_tool(self):
        with self.assertRaises(BrainRejected):
            self._call({"tool": "delete_file", "arguments": {},
                        "reply": None})
        logs = list((self.log_dir / "cloud-brain").glob("cb-*.json"))
        self.assertEqual(len(logs), 1)
        record = json.loads(logs[0].read_text(encoding="utf-8"))
        self.assertTrue(any("allowlist" in e
                            for e in record["validation_errors"]))

    def test_check_login(self):
        status, _detail = agy.check_login()
        self.assertEqual(status, "logged_in")

    def test_call_log_written(self):
        self._call()
        lines = (self.log_dir / "cloud-brain.jsonl").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["provider"], "antigravity")
        self.assertTrue(record["ok"])
        self.assertEqual(record["tool"], "list_workspaces")


class ModelCase(_FakeAgyCase):
    """The model actually used is measured from the CLI log, never guessed."""

    def test_parse_model_label_from_log(self):
        log = (
            "I1203 14:10:27.164745 1 model_config_manager.go:375] "
            "Propagating selected model override to backend: "
            'label="Gemini 4 Hydrogen (Medium)"\n'
            "I1203 14:10:28.000000 1 other.go:1] unrelated line\n")
        self.assertEqual(agy.parse_model_label_from_log(log),
                         "Gemini 4 Hydrogen (Medium)")
        self.assertIsNone(agy.parse_model_label_from_log(""))
        self.assertIsNone(agy.parse_model_label_from_log(None))
        self.assertIsNone(agy.parse_model_label_from_log("no override here"))

    def test_call_brain_records_measured_model(self):
        call, usage = self._call()
        self.assertEqual(call["tool"], "list_workspaces")
        self.assertEqual(usage.get("model"), "Gemini 4 Hydrogen (Medium)")
        self.assertEqual(usage.get("model_slug"), "gemini-4-hydrogen-medium")
        lines = (self.log_dir / "cloud-brain.jsonl").read_text(
            encoding="utf-8").splitlines()
        record = json.loads(lines[-1])
        self.assertEqual(record["model"], "Gemini 4 Hydrogen (Medium)")
        self.assertEqual(record["model_slug"], "gemini-4-hydrogen-medium")

    def test_model_slug_for_label(self):
        self.assertEqual(
            agy.model_slug_for_label("Gemini 4 Hydrogen (Medium)"),
            "gemini-4-hydrogen-medium")
        self.assertEqual(
            agy.model_slug_for_label("Claude Sonnet 5.5 (High)"),
            "claude-sonnet-5-5-high")
        self.assertIsNone(agy.model_slug_for_label("No Such Model (High)"))
        self.assertIsNone(agy.model_slug_for_label(None))

    def test_last_known_model(self):
        self.assertIsNone(agy.last_known_model(self.log_dir))
        self._call()
        self.assertEqual(agy.last_known_model(self.log_dir),
                         "Gemini 4 Hydrogen (Medium)")

    def test_resolve_effective_model_probes_once(self):
        label, slug = agy.resolve_effective_model(self.log_dir)
        self.assertEqual(label, "Gemini 4 Hydrogen (Medium)")
        self.assertEqual(slug, "gemini-4-hydrogen-medium")
        # The probe is a real call: it is logged, and it seeds last-known.
        self.assertEqual(agy.last_known_model(self.log_dir),
                         "Gemini 4 Hydrogen (Medium)")

    def test_build_prompt_chat_and_identity(self):
        prompt = agy.build_prompt("안녕", "", OLLAMA_TOOLS,
                                  model_label="Gemini 4 Hydrogen (Medium)")
        self.assertIn("CHAT", prompt)
        self.assertIn("WORK", prompt)
        self.assertIn("Gemini 4 Hydrogen (Medium)", prompt)
        no_label = agy.build_prompt("안녕", "", OLLAMA_TOOLS)
        self.assertIn("do not guess", no_label)


if __name__ == "__main__":
    unittest.main(verbosity=2)
