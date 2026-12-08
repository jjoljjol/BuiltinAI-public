# Status bar — Waybar module (BuiltinAI v0.1)
# 상태 표시줄 — Waybar 모듈 (BuiltinAI v0.1)

A status module for machines that use **Waybar** instead of Noctalia.
It reads the daemon state (`~/.local/share/os-agent/status.json`) every 2 seconds
and shows `✦ <brain>` on the bar. The display rules are the same as the Noctalia widget.
The button shows the **active brain name** (short form: `qwen2.5:7b-instruct` →
`qwen2.5:7b`; service names as-is, e.g. `Antigravity`). It is the name the daemon
writes in the status file's `brain` field (config `brain_name` if set, otherwise
the model name).

Noctalia를 쓰지 않고 **Waybar**를 쓰는 머신용 상태 모듈이다.
데몬 상태(`~/.local/share/os-agent/status.json`)를 2초마다 읽어
바에 `✦ <브레인>`을 표시한다. Noctalia 위젯과 표시 규칙이 같다.
버튼에는 **활성 브레인 이름**이 뜬다 (짧은 형태: `qwen2.5:7b-instruct` →
`qwen2.5:7b`, 서비스명은 그대로, 예: `Antigravity`). 데몬이 상태 파일의
`brain` 필드에 쓴 이름이다 (config `brain_name` 지정, 없으면 모델명).

- `✦ qwen2.5:7b` — idle. The tooltip shows the last run's result.
- `✦ qwen2.5:7b…` — running a command (busy).
- `✦ qwen2.5:7b !` — the daemon is not running or the status file is older than 120 seconds (unavailable).
  If the brain is unknown, it shows `AI`.
- **Clicking opens the input window (`os-agent-prompt`).**
  The `Super+A` hotkey remains as the second entry point.

- `✦ qwen2.5:7b` — 대기 중 (idle). 툴팁에 마지막 실행 결과 표시.
- `✦ qwen2.5:7b…` — 명령 실행 중 (busy).
- `✦ qwen2.5:7b !` — 데몬이 안 떠 있거나 상태 파일이 120초보다 오래됨 (unavailable).
  브레인을 모르면 `AI`로 표시한다.
- **클릭하면 입력창(`os-agent-prompt`)이 열린다.**
  `Super+A` 핫키는 그대로 두 번째 진입점이다.

## Automatic install (recommended)
## 자동 설치 (권장)

The repo root's `install.sh` installs this module automatically on machines with a
Waybar setup (copying the script + editing `config.jsonc` + adding the style to
`style.css`, with a backup before editing).

저장소 루트의 `install.sh`가 Waybar 설정이 있는 머신에서
이 모듈을 자동으로 설치한다 (스크립트 복사 + `config.jsonc` 편집 +
`style.css`에 스타일 추가, 편집 전 백업 포함).

```bash
git clone https://github.com/jjoljjol/BuiltinAI-public.git ~/BuiltinAI
cd ~/BuiltinAI && bash install.sh
```

## Manual install
## 수동 설치

```bash
# 1. Copy the status script
# 1. 상태 스크립트 복사
cp ~/BuiltinAI/builtin-local/waybar/builtinai-status.py ~/.config/waybar/builtinai-status.py
chmod +x ~/.config/waybar/builtinai-status.py

# 2. Back up config.jsonc, then edit it (back up first!)
# 2. config.jsonc 백업 후 편집 (먼저 백업!)
cp ~/.config/waybar/config.jsonc ~/.config/waybar/config.jsonc.bak-YYYYMMDD
# add "custom/builtinai" at the front of "modules-right"
# "modules-right" 맨 앞에 "custom/builtinai" 추가
# add the module object below at the top level (see config-snippet.jsonc)
# 최상위에 아래 모듈 객체 추가 (config-snippet.jsonc 참조)
# 3. Add the contents of style-snippet.css to style.css
# 3. style.css에 style-snippet.css 내용 추가
# 4. Reload Waybar (while it is running)
# 4. Waybar 다시 읽기 (실행 중일 때)
pkill -SIGUSR2 -x waybar
```

## Verify
## 확인

- If `✦ qwen2.5:7b` appears on the bar, it works (the active brain name).
- If it does not appear, run the script directly. It should print one line of JSON.

- 바에 `✦ qwen2.5:7b`가 보이면 성공 (활성 브레인 이름).
- 안 보이면 스크립트를 직접 실행해 본다. 한 줄 JSON이 나와야 한다.

```bash
~/.config/waybar/builtinai-status.py
# {"text": "✦ qwen2.5:7b", "tooltip": "qwen2.5:7b-instruct — 대기 중. ...", "class": "idle"}
```

- If the output has `{"class": "unavailable"}`, it is a daemon problem.
  Check `systemctl --user status os-agent` and whether
  `~/.local/share/os-agent/status.json` exists.

- `{"class": "unavailable"}`이면 데몬 문제다.
  `systemctl --user status os-agent`와
  `~/.local/share/os-agent/status.json` 존재 여부를 확인한다.

## Files
## 파일

```
builtin-local/waybar/
├── README.md                  # 이 파일
├── builtinai-status.py        # 상태 파일을 읽어 Waybar JSON 한 줄 출력 (stdlib만)
├── config-snippet.jsonc       # config.jsonc에 넣을 모듈 정의
└── style-snippet.css          # style.css에 추가할 스타일
```

## Limitations
## 제한

- This repository does not install Waybar itself. On a machine without Waybar,
  `install.sh` skips the module install and only shows guidance.
- Live rendering (how it actually looks on the bar) could not be verified on the
  notebook (the notebook's real bar is Noctalia, so Waybar is not running).
  Only the script's JSON output and snippet parsing were verified.

- Waybar 자체는 이 저장소가 설치하지 않는다. Waybar가 없는 머신에서는
  `install.sh`가 모듈 설치를 건너뛰고 안내만 한다.
- 라이브 렌더링(바에 실제로 뜨는 모습)은 노트북에서 확인하지 못했다
  (노트북의 실제 바는 Noctalia라 Waybar가 실행 중이 아니다).
  스크립트 JSON 출력과 스니펫 파싱만 검증했다.
