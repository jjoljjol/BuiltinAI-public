# 상태 표시줄 — Noctalia 바 위젯 (BuiltinAI v0.1)

노트북의 실제 상태 표시줄은 Waybar가 아니라 **Noctalia v5.2.1**이다
(2026-12-03 확인: `waybar`는 실행 중이 아니고, 오래된 설정만
`~/.config/waybar/`에 남아 있다. autostart는 `noctalia`를 띄운다).
그래서 BuiltinAI 상태 모듈은 Noctalia 플러그인으로 만든다.
Waybar용 모듈은 만들지 않는다.

## 동작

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

## 설치 (노트북에서)

```bash
# 1. 플러그인 복사 (이 저장소를 ~/BuiltinAI에 클론한 뒤)
mkdir -p ~/.config/noctalia/plugins
cp -r ~/BuiltinAI/builtin-local/noctalia/builtinai ~/.config/noctalia/plugins/builtinai

# 2. 플러그인 소스 등록 (드롭인만으로는 v5에서 자동 발견되지 않는다)
noctalia msg plugins source add builtinai-local path ~/.config/noctalia/plugins
noctalia msg plugins source list   # builtinai-local path ... 가 보이는지 확인

# 3. 플러그인 활성화
noctalia msg plugins enable jjoljjol/builtinai
noctalia msg plugins list   # jjoljjol/builtinai 가 enabled 인지 확인

# 4. 바에 위젯 추가 — ~/.config/waybar 가 아니라 ~/.config/noctalia/config.toml
#    (먼저 백업: cp ~/.config/noctalia/config.toml ~/.config/noctalia/config.toml.bak-YYYYMMDD)
#    [bar.default] end 맨 앞에 "builtinai" 추가:
#      end = [ "builtinai", "media", "spacer_1", "tray", "notifications", "network", "volume", "session" ]
#    아래 인스턴스 정의 추가:
#      [widget.builtinai]
#      type = "jjoljjol/builtinai:agent"

# 5. 설정 다시 읽기 (Noctalia를 재시작할 필요는 없다)
noctalia msg config-reload

# 참고: 저장소 루트의 install.sh가 1–5단계를 전부 자동으로 한다.
```

## 확인

- 바에 `AI`가 보이면 성공. 안 보이면 `noctalia msg plugins list`로
  enabled 상태, `~/.local/share/os-agent/status.json` 존재 여부를 확인한다.
- 데몬이 꺼져 있으면 위젯은 `AI !`를 보여주고, 클릭해도 입력창이
  "데몬이 실행 중이 아닙니다"라고 알린다.
  `systemctl --user start os-agent`로 데몬을 켠다.

## Muse 버튼

`AI` 위젯 바로 오른쪽에 `Muse` 버튼이 있다
(`builtin-local/noctalia/muse/`). 정적 런처다: 클릭하면
`~/.local/bin/muse-webapp`을 실행해 Muse 웹앱을 전용 Chrome 창
(`--app=https://muse.ai`)으로 연다. 방법 1(채팅 원격 제어)의 진입점이다.

설치는 `install.sh`가 builtinai 플러그인과 함께 자동으로 한다
(래퍼 복사 + 플러그인 활성화 + 바에 `"muse"` 추가).
수동 설치는 builtinai와 같은 순서다: 플러그인 복사
(`cp -r .../muse ~/.config/noctalia/plugins/muse`), 소스는 이미 등록된
`builtinai-local`을 쓴다, `noctalia msg plugins enable jjoljjol/muse`,
`[bar.default]` end 배열에서 `"builtinai"` 바로 뒤에 `"muse"` 추가 +
`[widget.muse]` (`type = "jjoljjol/muse:button"`) 추가,
`noctalia msg config-reload`.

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
