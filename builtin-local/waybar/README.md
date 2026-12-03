# 상태 표시줄 — Waybar 모듈 (BuiltinAI v0.1)

Noctalia를 쓰지 않고 **Waybar**를 쓰는 머신용 상태 모듈이다.
데몬 상태(`~/.local/share/os-agent/status.json`)를 2초마다 읽어
바에 `✦ AI`를 표시한다. Noctalia 위젯과 표시 규칙이 같다.

- `✦ AI` — 대기 중 (idle). 툴팁에 마지막 실행 결과 표시.
- `✦ AI…` — 명령 실행 중 (busy).
- `✦ AI !` — 데몬이 안 떠 있거나 상태 파일이 120초보다 오래됨 (unavailable).
- **클릭하면 입력창(`os-agent-prompt`)이 열린다.**
  `Super+A` 핫키는 그대로 두 번째 진입점이다.

## 자동 설치 (권장)

저장소 루트의 `install.sh`가 Waybar 설정이 있는 머신에서
이 모듈을 자동으로 설치한다 (스크립트 복사 + `config.jsonc` 편집 +
`style.css`에 스타일 추가, 편집 전 백업 포함).

```bash
git clone https://github.com/jjoljjol/BuiltinAI-public.git ~/BuiltinAI
cd ~/BuiltinAI && bash install.sh
```

## 수동 설치

```bash
# 1. 상태 스크립트 복사
cp ~/BuiltinAI/builtin-local/waybar/builtinai-status.py ~/.config/waybar/builtinai-status.py
chmod +x ~/.config/waybar/builtinai-status.py

# 2. config.jsonc 백업 후 편집 (먼저 백업!)
cp ~/.config/waybar/config.jsonc ~/.config/waybar/config.jsonc.bak-YYYYMMDD
# "modules-right" 맨 앞에 "custom/builtinai" 추가
# 최상위에 아래 모듈 객체 추가 (config-snippet.jsonc 참조)
# 3. style.css에 style-snippet.css 내용 추가
# 4. Waybar 다시 읽기 (실행 중일 때)
pkill -SIGUSR2 -x waybar
```

## 확인

- 바에 `✦ AI`가 보이면 성공.
- 안 보이면 스크립트를 직접 실행해 본다. 한 줄 JSON이 나와야 한다.

```bash
~/.config/waybar/builtinai-status.py
# {"text": "✦ AI", "tooltip": "BuiltinAI — 대기 중. ...", "class": "idle"}
```

- `{"class": "unavailable"}`이면 데몬 문제다.
  `systemctl --user status os-agent`와
  `~/.local/share/os-agent/status.json` 존재 여부를 확인한다.

## 파일

```
builtin-local/waybar/
├── README.md                  # 이 파일
├── builtinai-status.py        # 상태 파일을 읽어 Waybar JSON 한 줄 출력 (stdlib만)
├── config-snippet.jsonc       # config.jsonc에 넣을 모듈 정의
└── style-snippet.css          # style.css에 추가할 스타일
```

## 제한

- Waybar 자체는 이 저장소가 설치하지 않는다. Waybar가 없는 머신에서는
  `install.sh`가 모듈 설치를 건너뛰고 안내만 한다.
- 라이브 렌더링(바에 실제로 뜨는 모습)은 노트북에서 확인하지 못했다
  (노트북의 실제 바는 Noctalia라 Waybar가 실행 중이 아니다).
  스크립트 JSON 출력과 스니펫 파싱만 검증했다.
