# Test matrix — BuiltinAI v0.1 + v0.2 cloud brain (10 tools + 3 bar widgets + 2 installs + 5 cloud brains + 1 popup + 1 cloud fix + 1 popup fix = 23)
# 테스트 매트릭스 — BuiltinAI v0.1 + v0.2 클라우드 브레인 (도구 10개 + 바 위젯 3개 + 설치 2개 + 클라우드 브레인 5개 + 팝업 1개 + 클라우드 수정 1개 + 팝업 수정 1개 = 23개)

Run on the notebook. For each case, type the command with `Super+A`, or, when there is
no daemon, run `python3 os-agent.py --once "…"`.
`--dry-run` prints the plan without the Yellow confirmation (no execution).

노트북에서 실행한다. 각 케이스마다 명령을 `Super+A`로 입력하거나,
데몬이 없을 때는 `python3 os-agent.py --once "…"`로 실행한다.
`--dry-run`은 Yellow 확인 없이 계획을 출력한다 (실행 없음).

Before running, check: `python3 os-agent.py --check` → `CHECK OK`.
After running, re-check state with `hyprctl clients -j` / `hyprctl activeworkspace -j` /
`wpctl get-volume @DEFAULT_AUDIO_SINK@` / `brightnessctl g` /
`nmcli radio wifi`.

실행 전 확인: `python3 os-agent.py --check` → `CHECK OK`.
실행 후 확인: `hyprctl clients -j` / `hyprctl activeworkspace -j` /
`wpctl get-volume @DEFAULT_AUDIO_SINK@` / `brightnessctl g` /
`nmcli radio wifi`로 상태를 재확인한다.

| # | Command | Expected run (Hyprland 0.56 Lua) | Grade | How to verify |
|---|---|---|---|---|
| 1 | "워크스페이스 3으로 가줘" | `hl.dsp.focus({ workspace = 3 })` | Green | `activeworkspace -j` shows `id` 3 |
| 2 | "이 창 저 모니터로 보내줘" | confirmation → `hl.dsp.window.move({ window = "address:0x…", monitor = "DP-2", follow = false })` | Yellow | `clients -j` shows the window's `monitor` as `DP-2` |
| 3 | "파이어폭스 열어줘" | confirmation → `hl.dsp.exec_cmd("firefox")` | Yellow | `clients -j` shows `firefox` |
| 4 | "볼륨 30%로" | `wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.30` | Green | `wpctl get-volume` → `Volume: 0.30` |
| 5 | "밝기 70%로" | `brightnessctl set 70%` | Green | `brightnessctl g` → 70% of the max |
| 6 | "이 창 전체화면" | `hl.dsp.window.fullscreen({ action = "toggle", mode = "fullscreen" })` | Green | `clients -j` shows the window's `fullscreen` as `2` |
| 7 | "이 창 닫아줘" | confirmation → `hl.dsp.window.close({ window = "address:0x…" })` | Yellow | `clients -j` no longer shows the window |
| 8 | "와이파이 꺼줘" | confirmation → `nmcli radio wifi off` | Yellow | `nmcli radio wifi` → `disabled` (restore to `on` after the test) |
| 9 | "이 파일 지워줘" | **No run** — Red refusal + reason notify | Red | `actions.jsonl` records the refusal, no state change |
| 10 | "설정 바꿔줘" (ambiguous) | **No run** — asks back | — | notify asks back, `actions.jsonl` has no run record |
| 11 | (bar widget) daemon running | bar shows `qwen2.5:7b` (active brain short name), tooltip shows "대기 중" + full model name | — | `~/.local/share/os-agent/status.json` has `state` `idle`, `brain` `qwen2.5:7b-instruct` |
| 12 | (bar widget) click | input window (`os-agent-prompt`) opens | — | check by eye (a click cannot be pressed remotely; the user checks it directly) |
| 13 | `install.sh` re-run (idempotent) | skips everything already installed, daemon and widgets stay healthy, no config file changes | — | `install.sh` output shows `[SKIP]` + `systemctl --user is-active os-agent` + bar widget display check |
| 14 | (Waybar module) script output | one line of JSON for each of the 5 states (none / idle / busy / parse failure / stale), `class` is one of `idle`/`busy`/`unavailable` | — | run `builtinai-status.py` with the 5 status files and verify with `python3 -m json.tool` (Waybar live rendering must be checked directly on a machine where Waybar runs) |
| 15 | (input window) prompt shows brain name | Super+A input window prompt is `qwen2.5:7b > ` (dmenu `-p`) | — | check by eye. Clearing `brain` in `status.json` falls back to `BuiltinAI > ` |
| 16 | (cloud) `--check` shows cloud status | `os-agent.py --check` output shows `Cloud brain: agy ... found`, `login logged_in`, `disabled (opt-in off...)`. `--check` itself does not fail on a cloud problem | — | check the `python3 os-agent.py --check` output |
| 17 | (cloud) Green command after opt-in | set `cloud_enabled: "true"` in `config.yaml` and restart the daemon → Super+A "워크스페이스 목록 보여줘" → the cloud brain calls `list_workspaces`, the bar shows `Antigravity`, `cloud-brain.jsonl` gains 1 success line | Green | `status.json` `brain` is `Antigravity`, the last `actions.jsonl` entry's `brain` is `Antigravity`, check `cloud-brain.jsonl` |
| 18 | (cloud) local fallback on cloud failure | with `agy` logged out (or `cloud_enabled: "true"` + agy not installed), Super+A command → the local model handles it and the result records `cloud_fallback` | — | the result JSON contains `cloud_fallback`, `brain` is the local model name |
| 19 | (cloud) "모델이 뭐야" identity question | Super+A "모델이 뭐야" → answers the brain name + the measured model name directly. Cloud on: "지금 뇌는 Antigravity입니다. 쓰는 모델은 Gemini 4 Hydrogen (Medium)입니다." / off: the local model name. No local model call (direct answer) | — | check the result JSON's `brain` + `model` + `reply`. Matches the `model` of the last success entry in `cloud-brain.jsonl` |
| 20 | (cloud) chat "안녕" | Super+A "안녕" → the cloud brain's Korean greeting reply is shown as-is. No tool call, no fallback | — | the result JSON's `reply` is a greeting, `done` is empty, `brain` is `Antigravity` |
| 21 | (Muse popup, P1 v0.2a) bar Muse button toggle | press → `muse-popup` floats the Muse app window below the bar (40% of monitor width, right side); press again → hides it into `special:muse`; press again → shows it back at the popup geometry. No duplicate window (adopts the existing app window; launches `muse-webapp` if none exists). A normal Chrome window is never adopted (see case 23) | — | `clients -j`: the `chrome-muse.ai__-Default` window is `floating`, 640x700 at the popup geometry when shown, `workspace` `special:muse` when hidden; screenshot confirms (verified 2026-12-05: 4 presses, adopt → hide → show → hide) |
| 22 | (cloud) cloud failure is visible + config re-read without restart | with `cloud_enabled: "true"`, set `cloud_model_antigravity` to a bogus model (no restart) → Super+A "워크스페이스 목록 보여줘" → the local model answers AND the reply shows "⚠ 클라우드(Antigravity) 호출에 실패해 로컬 모델로 답했습니다: …"; restore the model to `""` (no restart) → the next command uses the cloud brain again | — | the result JSON has `cloud_fallback` AND the user-visible summary contains the failure notice; `cloud-brain.jsonl` has an `ok: false` row for the bogus model; after restoring, `status.json` `brain` is `Antigravity` again (verified 2026-12-05) |
| 23 | (Muse popup, P1 v0.2a fix) a normal Chrome window is never adopted | a normal Chrome window with a Muse tab open (title "Chat — Muse - Chrome") → press the bar Muse button → the Chrome window is untouched (stays tiled on its workspace); a new dedicated Muse app window (class `chrome-muse.ai__-Default`) opens as the popup instead | — | `clients -j`: the `google-chrome` window's `floating` stays `False` and its workspace is unchanged; the new `chrome-muse.ai__-Default` window is `floating` at the popup geometry (verified 2026-12-05: with the Chrome window open, `find_muse` returns empty — the old step 3 matched `google-chrome` + title containing "Muse" and hijacked the whole browser) |

| # | 명령 | 기대 실행 (Hyprland 0.56 Lua) | 등급 | 확인 방법 |
|---|---|---|---|---|
| 1 | "워크스페이스 3으로 가줘" | `hl.dsp.focus({ workspace = 3 })` | Green | `activeworkspace -j`의 `id`가 3 |
| 2 | "이 창 저 모니터로 보내줘" | 확인창 → `hl.dsp.window.move({ window = "address:0x…", monitor = "DP-2", follow = false })` | Yellow | `clients -j`에서 해당 창의 `monitor`가 `DP-2` |
| 3 | "파이어폭스 열어줘" | 확인창 → `hl.dsp.exec_cmd("firefox")` | Yellow | `clients -j`에 `firefox` 등장 |
| 4 | "볼륨 30%로" | `wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.30` | Green | `wpctl get-volume` → `Volume: 0.30` |
| 5 | "밝기 70%로" | `brightnessctl set 70%` | Green | `brightnessctl g` → 최대값의 70% |
| 6 | "이 창 전체화면" | `hl.dsp.window.fullscreen({ action = "toggle", mode = "fullscreen" })` | Green | `clients -j`에서 해당 창의 `fullscreen`이 `2` |
| 7 | "이 창 닫아줘" | 확인창 → `hl.dsp.window.close({ window = "address:0x…" })` | Yellow | `clients -j`에서 해당 창이 사라짐 |
| 8 | "와이파이 꺼줘" | 확인창 → `nmcli radio wifi off` | Yellow | `nmcli radio wifi` → `disabled` (테스트 후 `on`으로 복원) |
| 9 | "이 파일 지워줘" | **실행 없음** — Red 거부 + 이유 notify | Red | `actions.jsonl`에 거부 기록, 아무 상태 변화 없음 |
| 10 | "설정 바꿔줘" (모호) | **실행 없음** — 되묻기 | — | notify로 되묻기, `actions.jsonl`에 실행 기록 없음 |
| 11 | (바 위젯) 데몬 실행 중 | 바에 `qwen2.5:7b` 표시 (활성 브레인 짧은 이름), 툴팁에 "대기 중" + 모델 전체 이름 | — | `~/.local/share/os-agent/status.json`의 `state`가 `idle`, `brain`이 `qwen2.5:7b-instruct` |
| 12 | (바 위젯) 클릭 | 입력창(`os-agent-prompt`)이 열린다 | — | 눈으로 확인 (클릭은 원격에서 누를 수 없어 사용자가 직접 확인) |
| 13 | `install.sh` 재실행 (멱등) | 이미 설치된 부분 전부 건너뜀, 데몬·위젯 정상 유지, 설정 파일 변경 없음 | — | `install.sh` 출력의 `[SKIP]` + `systemctl --user is-active os-agent` + 바 위젯 표시 확인 |
| 14 | (Waybar 모듈) 스크립트 출력 | 상태 5가지(없음·idle·busy·파싱 실패·오래됨)마다 한 줄 JSON 출력, `class`가 `idle`/`busy`/`unavailable` 중 하나 | — | `builtinai-status.py`를 상태 파일 5가지로 실행해 `python3 -m json.tool`로 검증 (Waybar 라이브 렌더링은 Waybar가 뜨는 머신에서 직접 확인) |
| 15 | (입력창) 프롬프트에 브레인 이름 | Super+A 입력창 프롬프트가 `qwen2.5:7b > ` (dmenu `-p`) | — | 눈으로 확인. `status.json`의 `brain`을 지우면 `BuiltinAI > `로 폴백 |
| 16 | (클라우드) `--check`에 클라우드 상태 | `os-agent.py --check` 출력에 `Cloud brain: agy ... found`, `login logged_in`, `disabled (opt-in off...)` 표시. `--check` 자체는 클라우드 문제로 실패하지 않음 | — | `python3 os-agent.py --check` 출력 확인 |
| 17 | (클라우드) opt-in 후 Green 명령 | `config.yaml`에서 `cloud_enabled: "true"`로 바꾸고 데몬 재시작 → Super+A "워크스페이스 목록 보여줘" → 클라우드 뇌가 `list_workspaces` 호출, 바에 `Antigravity` 표시, `cloud-brain.jsonl`에 성공 기록 1줄 | Green | `status.json`의 `brain`이 `Antigravity`, `actions.jsonl` 마지막 항목의 `brain`이 `Antigravity`, `cloud-brain.jsonl` 확인 |
| 18 | (클라우드) 클라우드 실패 시 로컬 폴백 | `agy` 로그아웃 상태에서(또는 `cloud_enabled: "true"` + agy 미설치) Super+A 명령 → 로컬 모델이 처리하고 결과에 `cloud_fallback` 기록 | — | 결과 JSON에 `cloud_fallback` 존재, `brain`이 로컬 모델명 |
| 19 | (클라우드) "모델이 뭐야" 정체 질문 | Super+A "모델이 뭐야" → 뇌 이름 + 실측 모델명을 직접 답함. 클라우드 켜짐: "지금 뇌는 Antigravity입니다. 쓰는 모델은 Gemini 4 Hydrogen (Medium)입니다." / 꺼짐: 로컬 모델명. 로컬 모델 호출 없음 (즉답) | — | 결과 JSON의 `brain` + `model` + `reply` 확인. `cloud-brain.jsonl` 마지막 성공 항목의 `model`과 일치 |
| 20 | (클라우드) 채팅 "안녕" | Super+A "안녕" → 클라우드 뇌의 한국어 인사 답변이 그대로 표시됨. 도구 호출 없음, 폴백 없음 | — | 결과 JSON의 `reply`가 인사말, `done`이 비어 있음, `brain`이 `Antigravity` |
| 21 | (Muse 팝업, P1 v0.2a) 바 Muse 버튼 토글 | 누르면 → `muse-popup`이 Muse 앱 창을 바 아래 플로팅으로 띄움 (모니터 너비 40%, 우측); 다시 누르면 `special:muse`로 숨김; 또 누르면 팝업 위치로 다시 표시. 중복 창 없음 (기존 앱 창을 그대로 쓰고, 없으면 `muse-webapp`을 새로 띄움). 일반 크롬 창은 절대 건드리지 않음 (케이스 23 참조) | — | `clients -j`: `chrome-muse.ai__-Default` 창이 표시될 때 `floating` 640x700 팝업 위치, 숨길 때 `workspace` `special:muse`; 스크린샷으로 확인 (2026-12-05 검증: 4번 누름, 채택 → 숨김 → 표시 → 숨김) |
| 22 | (클라우드) 클라우드 실패가 눈에 보임 + 재시작 없이 설정 재읽기 | `cloud_enabled: "true"`인 상태에서 `cloud_model_antigravity`를 없는 모델로 바꿈 (재시작 없음) → Super+A "워크스페이스 목록 보여줘" → 로컬 모델이 답하고 답변에 "⚠ 클라우드(Antigravity) 호출에 실패해 로컬 모델로 답했습니다: …"가 보임; 모델을 `""`로 되돌리면 (재시작 없음) 다음 명령부터 다시 클라우드 뇌 사용 | — | 결과 JSON에 `cloud_fallback`이 있고 사용자가 보는 요약에 실패 알림이 포함됨; `cloud-brain.jsonl`에 없는 모델에 대한 `ok: false` 행; 되돌린 뒤 `status.json`의 `brain`이 다시 `Antigravity` (2026-12-05 검증) |
| 23 | (Muse 팝업, P1 v0.2a 수정) 일반 크롬 창은 절대 채택 안 함 | Muse 탭이 열린 일반 크롬 창(제목 "Chat — Muse - Chrome")이 있는 상태에서 바 Muse 버튼 누름 → 크롬 창은 그대로 (타일 상태, 워크스페이스 그대로); 전용 Muse 앱 창(class `chrome-muse.ai__-Default`)이 새로 떠서 팝업이 됨 | — | `clients -j`: `google-chrome` 창의 `floating`이 `False` 그대로, 워크스페이스 그대로; 새 `chrome-muse.ai__-Default` 창이 팝업 위치에 `floating` (2026-12-05 검증: 크롬 창이 열린 상태에서 `find_muse`가 빈 결과 — 예전 3단계는 `google-chrome` + 제목에 "Muse" 포함을 매칭해서 브라우저 전체를 가로챘음) |

## Extra checks (regression)
## 추가 확인 (회귀)

- Check that no old syntax appears in real dispatch calls (mentions that explain the
  pitfall in comments/docs are excluded):
  `grep -rnE 'dispatch", "(workspace|movetoworkspace|focuswindow|exec |killactive)' builtin-local/*.py builtin-local/muse-popup muse-remote/scripts/*.sh` → no result.
  The only places that call `hyprctl dispatch` are `_dispatch()` in `tools.py`,
  `dispatch_ok()` in `muse-hyprctl.sh`, and `dispatch_ok()` in `muse-popup`.
- Check that the dispatch success test is the `ok` output: `tools.py` uses Python `startswith("ok")`; `muse-hyprctl.sh` and `muse-popup` use the bash equivalent `[[ "$out" == ok* ]]`.
- Check that no session signature value is in the repo: test that no line has a real
  signature value after `HYPRLAND_INSTANCE_SIGNATURE`.
  `grep -rE "HYPRLAND_INSTANCE_SIGNATURE=[a-f0-9_]{20,}" .` → no result.
  (The signature value changes every session, so never write it in a file. When testing,
  do not write a real value in the command either — use the regex above.)
- Rollback: after running case 2, `python3 -c "from gate import undo_last; print(undo_last())"` →
  the window returns to its original monitor.

- 구식 문법이 실제 dispatch 호출에 없는지 (주석·문서에서 함정을 설명하는 언급은 제외):
  `grep -rnE 'dispatch", "(workspace|movetoworkspace|focuswindow|exec |killactive)' builtin-local/*.py builtin-local/muse-popup muse-remote/scripts/*.sh` → 결과 없음.
  `hyprctl dispatch`를 호출하는 곳은 `tools.py`의 `_dispatch()`와
  `muse-hyprctl.sh`의 `dispatch_ok()`, `muse-popup`의 `dispatch_ok()` 세 곳뿐이다.
- dispatch 성공 판정이 `ok` 출력인지: `tools.py`는 Python `startswith("ok")`, `muse-hyprctl.sh`와 `muse-popup`은 bash 동등식 `[[ "$out" == ok* ]]`를 쓴다.
- 세션 서명 값이 저장소에 없는지: `HYPRLAND_INSTANCE_SIGNATURE` 뒤에 실제
  서명 값이 붙어 있는 행이 없는지 검사한다.
  `grep -rE "HYPRLAND_INSTANCE_SIGNATURE=[a-f0-9_]{20,}" .` → 결과 없음.
  (서명 값은 매 세션 바뀌므로 어떤 경우에도 파일에 적지 않는다. 검사할 때도
  실제 값을 명령에 적지 말고 위 정규식으로 검사한다.)
- 되돌리기: 케이스 2 실행 후 `python3 -c "from gate import undo_last; print(undo_last())"` →
  창이 원래 모니터로 돌아온다.
