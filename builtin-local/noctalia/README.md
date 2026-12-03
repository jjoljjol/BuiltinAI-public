# Status bar — Noctalia bar widget (BuiltinAI v0.1)
# 상태 표시줄 — Noctalia 바 위젯 (BuiltinAI v0.1)

The notebook's real status bar is not Waybar but **Noctalia v5.2.1**
(verified 2026-12-03: `waybar` is not running; only old settings remain in
`~/.config/waybar/`. autostart launches `noctalia`).
So the BuiltinAI status module is built as a Noctalia plugin.
No Waybar module is built.

노트북의 실제 상태 표시줄은 Waybar가 아니라 **Noctalia v5.2.1**이다
(2026-12-03 확인: `waybar`는 실행 중이 아니고, 오래된 설정만
`~/.config/waybar/`에 남아 있다. autostart는 `noctalia`를 띄운다).
그래서 BuiltinAI 상태 모듈은 Noctalia 플러그인으로 만든다.
Waybar용 모듈은 만들지 않는다.

## Behavior
## 동작

- An `AI` widget appears on the right side of the bar. The daemon state is read
  from `~/.local/share/os-agent/status.json`
  (the daemon `os-agent.py` writes it whenever the state changes).
  The button shows the **active brain name** (short form: `qwen2.5:7b-instruct` →
  `qwen2.5:7b`; service names as-is, e.g. `Antigravity`). It is the name the daemon
  writes in the status file's `brain` field (config `brain_name` if set, otherwise
  the model name).
- `<brain>` + sparkles: idle. `<brain>…` + loader: running a command.
  `<brain> !` + alert-circle: the daemon is not running or the status file is stale.
  If the brain is unknown, it shows `AI`.
- **Clicking opens the input window (`os-agent-prompt`).** The input window prompt
  also shows the brain name (e.g. `qwen2.5:7b > `).
  The hotkey `Super+A` remains as the second entry point.
- Hovering shows the last run's result in a tooltip.

- 바 오른쪽에 `AI` 위젯이 뜬다. 데몬 상태는
  `~/.local/share/os-agent/status.json`에서 읽는다
  (데몬 `os-agent.py`가 상태가 바뀔 때마다 쓴다).
  버튼에는 **활성 브레인 이름**이 뜬다 (짧은 형태: `qwen2.5:7b-instruct` →
  `qwen2.5:7b`, 서비스명은 그대로, 예: `Antigravity`). 데몬이 상태 파일의
  `brain` 필드에 쓴 이름이다 (config `brain_name` 지정, 없으면 모델명).
- `<브레인>` + sparkles: 대기 중. `<브레인>…` + loader: 명령 실행 중.
  `<브레인> !` + alert-circle: 데몬이 안 떠 있거나 상태 파일이 오래됨.
  브레인을 모르면 `AI`로 표시한다.
- **클릭하면 입력창(`os-agent-prompt`)이 열린다.** 입력창 프롬프트에도
  브레인 이름이 뜬다 (예: `qwen2.5:7b > `).
  핫키 `Super+A`는 그대로 두 번째 진입점으로 남는다.
- 마우스를 올리면 마지막 실행 결과가 툴팁에 보인다.

## Install (on the notebook)
## 설치 (노트북에서)

```bash
# 1. Copy the plugin (after cloning this repo to ~/BuiltinAI)
# 1. 플러그인 복사 (이 저장소를 ~/BuiltinAI에 클론한 뒤)
mkdir -p ~/.config/noctalia/plugins
cp -r ~/BuiltinAI/builtin-local/noctalia/builtinai ~/.config/noctalia/plugins/builtinai

# 2. Register the plugin source (drop-in alone is not auto-discovered in v5)
# 2. 플러그인 소스 등록 (드롭인만으로는 v5에서 자동 발견되지 않는다)
noctalia msg plugins source add builtinai-local path ~/.config/noctalia/plugins
# check that "builtinai-local path ..." appears
noctalia msg plugins source list   # builtinai-local path ... 가 보이는지 확인

# 3. Enable the plugin
# 3. 플러그인 활성화
noctalia msg plugins enable jjoljjol/builtinai
# check that jjoljjol/builtinai is enabled
noctalia msg plugins list   # jjoljjol/builtinai 가 enabled 인지 확인

# 4. Add the widget to the bar — in ~/.config/noctalia/config.toml, not ~/.config/waybar
# 4. 바에 위젯 추가 — ~/.config/waybar 가 아니라 ~/.config/noctalia/config.toml
#    (back up first: cp ~/.config/noctalia/config.toml ~/.config/noctalia/config.toml.bak-YYYYMMDD)
#    (먼저 백업: cp ~/.config/noctalia/config.toml ~/.config/noctalia/config.toml.bak-YYYYMMDD)
#    add "builtinai" at the front of [bar.default] end:
#    [bar.default] end 맨 앞에 "builtinai" 추가:
#      end = [ "builtinai", "media", "spacer_1", "tray", "notifications", "network", "volume", "session" ]
#    add the instance definition below:
#    아래 인스턴스 정의 추가:
#      [widget.builtinai]
#      type = "jjoljjol/builtinai:agent"

# 5. Reload the config (no need to restart Noctalia)
# 5. 설정 다시 읽기 (Noctalia를 재시작할 필요는 없다)
noctalia msg config-reload

# Note: install.sh at the repo root does steps 1–5 automatically.
# 참고: 저장소 루트의 install.sh가 1–5단계를 전부 자동으로 한다.
```

## Verify
## 확인

- If `AI` appears on the bar, it works. If not, check the enabled state with
  `noctalia msg plugins list` and whether `~/.local/share/os-agent/status.json` exists.
- If the daemon is off, the widget shows `AI !`, and clicking it makes the input
  window say "데몬이 실행 중이 아닙니다".
  Start the daemon with `systemctl --user start os-agent`.

- 바에 `AI`가 보이면 성공. 안 보이면 `noctalia msg plugins list`로
  enabled 상태, `~/.local/share/os-agent/status.json` 존재 여부를 확인한다.
- 데몬이 꺼져 있으면 위젯은 `AI !`를 보여주고, 클릭해도 입력창이
  "데몬이 실행 중이 아닙니다"라고 알린다.
  `systemctl --user start os-agent`로 데몬을 켠다.

## Muse button
## Muse 버튼

Right next to the `AI` widget there is a `Muse` button
(`builtin-local/noctalia/muse/`). It is a static launcher: clicking it runs
`~/.local/bin/muse-webapp`, opening the Muse web app in a dedicated Chrome window
(`--app=https://muse.ai`). It is the entry point for Method 1 (chat remote control).

`AI` 위젯 바로 오른쪽에 `Muse` 버튼이 있다
(`builtin-local/noctalia/muse/`). 정적 런처다: 클릭하면
`~/.local/bin/muse-webapp`을 실행해 Muse 웹앱을 전용 Chrome 창
(`--app=https://muse.ai`)으로 연다. 방법 1(채팅 원격 제어)의 진입점이다.

`install.sh` installs it automatically together with the builtinai plugin
(copying the wrapper + enabling the plugin + adding `"muse"` to the bar).
Manual install follows the same order as builtinai: copy the plugin
(`cp -r .../muse ~/.config/noctalia/plugins/muse`), use the already-registered
`builtinai-local` source, `noctalia msg plugins enable jjoljjol/muse`,
add `"muse"` right after `"builtinai"` in the `[bar.default]` end array +
add `[widget.muse]` (`type = "jjoljjol/muse:button"`),
`noctalia msg config-reload`.

설치는 `install.sh`가 builtinai 플러그인과 함께 자동으로 한다
(래퍼 복사 + 플러그인 활성화 + 바에 `"muse"` 추가).
수동 설치는 builtinai와 같은 순서다: 플러그인 복사
(`cp -r .../muse ~/.config/noctalia/plugins/muse`), 소스는 이미 등록된
`builtinai-local`을 쓴다, `noctalia msg plugins enable jjoljjol/muse`,
`[bar.default]` end 배열에서 `"builtinai"` 바로 뒤에 `"muse"` 추가 +
`[widget.muse]` (`type = "jjoljjol/muse:button"`) 추가,
`noctalia msg config-reload`.

## Files
## 파일

```
builtin-local/noctalia/
├── README.md                  # 이 파일
├── builtinai/
│   ├── plugin.toml            # 매니페스트 (id jjoljjol/builtinai, API 24)
│   └── widget.luau            # 2초마다 status.json을 읽어 표시
└── muse/
    ├── plugin.toml            # 매니페스트 (id jjoljjol/muse, API 24)
    └── widget.luau            # 정적 런처: 클릭 → Muse 웹앱 전용 창
```
