# BuiltinAI — 노트북에 내장된 OS 통제 AI

> **Built-in AI for the notebook: two ways to drive the same desktop.**
> CachyOS + Hyprland 0.56.2, HP ZBook (AMD Strix Halo, 128 GB).

코딩 에이전트는 터미널 안에서 파일과 코드만 만진다. BuiltinAI는 OS 전체를 만진다.
앱 실행, 창 이동, 워크스페이스 전환, 볼륨·밝기·Wi-Fi — "이 창 저 모니터로 보내줘" 같은
말을 그대로 실행하는 것이 목표다.

## 두 가지 방법 (같은 손, 다른 뇌)

| | 방법 1: Muse 원격 제어 | 방법 2: 노트북 내장 AI |
|---|---|---|
| 위치 | `muse-remote/` | `builtin-local/` |
| 뇌 | Muse (원격 개인 에이전트, 채팅에서 출발) | Ollama 로컬 LLM (`qwen2.5:7b-instruct`) |
| 입력 | Muse 앱 채팅 | `Super+A` 핫키 + wofi 텍스트 입력 |
| 경로 | Tailscale → SSH → `hyprctl` | Unix 소켓 → 로컬 데몬 → `hyprctl` |
| 오프라인 | 불가 (네트워크 필요) | 가능 |
| 과금 | Muse 사용량에 포함 | 없음 (로컬) |
| 기본 방법 | ✅ 기본값 — 오늘 동작 | v0.1 구현체 (이 저장소) |

두 방법은 **손(`hyprctl` + allowlist)과 안전 게이트를 공유**한다. 뇌만 다르다.
평상시는 내장 AI(방법 2)로 빠르고 오프라인으로 처리하고, 복잡한 판단이 필요할 때
Muse(방법 1)에게 맡기는 하이브리드가 권장 구성이다.

```
                ┌──────────────┐
                │  Super+A     │  방법 2: 내장 AI
                │  wofi 입력   │
                └──────┬───────┘
                       │ Unix 소켓
                ┌──────▼───────┐
                │  os-agent    │  Ollama 도구 호출
                │  (로컬 데몬) │
                └──────┬───────┘
                       │ Green / Yellow / Red 게이트
        ┌──────────────┼──────────────┐
        │              │              │
  hyprctl (Lua)    wpctl /      brightnessctl
  hl.dsp.*         brightnessctl  nmcli
        │              │              │
        └──────────────┴──────────────┘
                       │
                ┌──────▼───────┐
                │   Hyprland   │  0.56.2
                │   CachyOS    │
                └──────────────┘
                       ▲
                       │ SSH over Tailscale
                ┌──────┴───────┐
                │  Muse 앱 채팅 │  방법 1: 원격 제어
                └──────────────┘
```

## ⚠️ Hyprland 0.56 필수 정정 (2026-12-03 노트북에서 직접 확인)

Hyprland 0.56부터 `hyprctl dispatch`는 **Lua 문법**이다. 구식 키워드 문법은 실패한다.

```bash
# 실패한다 — Lua 오류, 그런데도 exit 0을 반환한다
hyprctl dispatch workspace 1
# error: [string "return hl.dispatch(workspace 1)"]:1: ')' expected near '1'

# 올바른 형태 — 2026-12-03 실측 성공 (워크스페이스 4 → 1 → 4 왕복)
hyprctl dispatch 'hl.dsp.focus({ workspace = 1 })'
```

그래서 이 저장소의 모든 코드는 두 가지 규칙을 지킨다.

1. **모든 dispatch는 Lua `hl.dsp.*` 형태만 쓴다.** 구식 `workspace N`,
   `movetoworkspace N`, `focuswindow ...`, `exec ...` 문법은 일절 쓰지 않는다.
2. **종료코드를 믿지 않는다. 출력에 `ok`가 있는지 검사한다.**
   `hyprctl`은 Lua 오류에도 exit 0을 반환한다. `ok`가 없으면 실패로 처리한다.

상세 매핑은 [`ARCHITECTURE.md`](ARCHITECTURE.md#hyprland-056-dispatch-정정)와
[`builtin-local/tools.py`](builtin-local/tools.py)를 볼 것.
`hyprctl keyword` 변경, `reload` 등도 0.56에서 동작이 달라졌을 수 있으니
검증 없이 구식 문법을 쓰지 않는다 — 그래서 이 저장소에는 설정 변경 도구가 없다.

## 빠른 시작

### 방법 1 — Muse 원격 제어 (기본값, 오늘 동작)

전제 조건 (2026-12-03 확인 완료):

> **플레이스홀더 안내:** 아래 `<...>` 값은 자신의 값으로 바꿔 넣어야 하는 자리다.
> 실제 값은 이 저장소에 적지 않는다.

- Muse VM Tailscale 연결됨 (`<MUSE_TAILSCALE_IP>`)
- 노트북 Tailscale: `<NOTEBOOK_HOSTNAME>` (`<NOTEBOOK_TAILSCALE_IP>`, MagicDNS 경고가 있어 IP 접속 권장)
- 노트북 `sshd` enabled + active, OpenSSH 10.6p2-1.1, `0.0.0.0:22` 리슨
- Muse ed25519 공개키가 노트북 `~/.ssh/authorized_keys`에 등록됨 (키 인증)
- Hyprland 0.56.2, 모니터 3개 (`eDP-1`, `DP-2`, `HEADLESS-1`), `hyprctl clients -j` 로컬 동작 확인

자세한 설치·확인 절차는 [`muse-remote/docs/setup-tailscale-ssh.md`](muse-remote/docs/setup-tailscale-ssh.md).
Muse 앱 채팅에서 "이 창 저 모니터로 보내줘"라고 하면 Muse가 SSH로 들어와
`muse-remote/scripts/muse-hyprctl.sh`로 실행한다. 핫키가 Muse를 깨울 수는 없다
(자세한 이유: [`ARCHITECTURE.md`](ARCHITECTURE.md#왜-핫키가-muse를-깨울-수-없는가)).

### 방법 2 — 내장 AI (한 번에 설치)

입력은 두 가지다: **바 위젯 클릭** (Noctalia 상태 표시줄의 활성 브레인 위젯
(예: `qwen2.5:7b`, `builtin-local/noctalia/`), 또는 Waybar의 `✦ <브레인>` 모듈,
`builtin-local/waybar/`) 또는 **`Super+A` 핫키** + dmenu 입력.
둘 다 `~/.local/bin/os-agent-prompt`로 들어간다.
입력창 프롬프트에도 활성 브레인 이름이 뜬다 (예: `qwen2.5:7b > `).
dmenu는 wofi → fuzzel → rofi 순으로 폴백한다
(2026-12-03 기준 노트북에 wofi가 없어 fuzzel이 동작한다).

#### Muse 바 버튼 (Noctalia)

`AI` 위젯 바로 오른쪽에 `Muse` 버튼도 있다
(`builtin-local/noctalia/muse/`, `install.sh`가 함께 설치한다).
클릭하면 Muse 웹앱이 전용 Chrome 창(`--app=https://muse.ai`)으로 열린다.
방법 1(채팅 원격 제어)의 진입점이다 — Muse와 대화하는 창을 바에서 바로 연다.
`builtin-local/muse-webapp` 래퍼를 호출하며, 설치 시 `~/.local/bin/muse-webapp`에
복사된다.

#### Muse bar button (Noctalia)

A `Muse` button sits right of the `AI` widget
(`builtin-local/noctalia/muse/`, installed together by `install.sh`).
Clicking it opens the Muse web app in its own Chrome window
(`--app=https://muse.ai`). It is the entry point for method 1
(chat remote control) — open the window you talk to Muse in, right from the bar.
It calls the `builtin-local/muse-webapp` wrapper, installed to
`~/.local/bin/muse-webapp`.

#### 클라우드 브레인 (v0.2, Antigravity) — 선택 사항, 기본값 OFF

내장 AI의 뇌를 로컬 Ollama에서 구독 중인 클라우드 AI로 바꿀 수 있다
(`builtin-local/cloud_brain/`, Antigravity 먼저 — Codex/Claude는 같은
순서로 뒤에 온다). **기본값은 로컬 그대로다.** 클라우드를 켜려면
`builtin-local/config.yaml`에서 `cloud_enabled: "true"`로 바꾸고
데몬을 재시작한다 (`systemctl --user restart os-agent`).

- **뇌만 클라우드다.** 클라우드 브레인은 도구 호출 하나(12개 중 하나 +
  인자) 또는 짧은 답변만 돌려준다. 실행은 항상 데몬이 하고,
  Green/Yellow/Red 게이트를 로컬 뇌와 똑같이 거친다. 클라우드가
  게이트를 우회할 수는 없다.
- **클라우드가 보는 것:** 사용자 명령 + 12개 도구 목록 + 도구 실행 결과
  (창 제목 포함 가능). 화면 내용·스크린샷은 절대 나가지 않는다.
- **로그인:** 앱은 로그인 토큰을 읽지도, 복사하지도, 저장하지도 않는다.
  `agy`에 한 번 로그인해 두면(`agy`를 터미널에서 실행) 데몬이 그것을
  쓴다. 데몬은 그래픽 세션에서 돌아서 로그인을 볼 수 있다
  (2026-12-03 확인: `systemd-run --user agy models`는 모델 목록을
  보여준다. 일반 SSH 세션에서는 안 보인다).
- **과금:** 사용자의 Google AI Pro 구독 범위에서 동작한다. 모델은
  설정(`cloud_model_antigravity`)으로 바꿀 수 있고, 비워 두면 `agy`
  기본 모델을 쓴다.
- **채팅도 된다.** 질문·인사·잡담은 도구 호출이 아니라 텍스트 답변으로
  돌아온다 (답변은 실행되지 않는다). "모델이 뭐야" 같은 질문에는
  지금 뇌 + 쓰는 모델을 직접 답한다 — 로컬은 `qwen2.5:7b-instruct`,
  클라우드는 Antigravity + 실제 모델명 (예: Gemini 4 Hydrogen
  (Medium)). 모델명은 매 호출마다 CLI 로그에서 실측해 기록한다
  (`~/.local/share/os-agent/cloud-brain.jsonl`의 `model` 필드).
  스트림에는 모델 정보가 없고 `agy models`도 기본값을 표시하지
  않기 때문에, 로그 없이는 모델을 알 수 없다 — 그래서 추측하지
  않고 로그에서 읽는다.
- **실패하면 로컬로 돌아간다.** 클라우드 호출이 실패하면(미로그인,
  타임아웃, 검증 실패 등) 그 명령의 나머지는 로컬 모델이 처리하고,
  결과에 실패 사유가 기록된다. 로컬이 최종 폴백이다.
- 호출 기록은 `~/.local/share/os-agent/cloud-brain.jsonl`에 남는다
  (제공자·모델·소요 시간·성공/실패). 검증에 실패한 답변 원본은
  `cloud-brain/` 하위 디렉터리에만 저장된다. 둘 다 로컬 전용이며
  저장소에 커밋되지 않는다.

#### Cloud brain (v0.2, Antigravity) — optional, off by default

The built-in brain can be switched from local Ollama to a cloud AI
you already subscribe to (`builtin-local/cloud_brain/`, Antigravity
first — Codex/Claude follow in the same order). **Local stays the
default.** To opt in, set `cloud_enabled: "true"` in
`builtin-local/config.yaml` and restart the daemon
(`systemctl --user restart os-agent`).

- **Only the brain is cloud.** The cloud brain returns one tool call
  (one of the 12 + arguments) or a short reply. The daemon always
  executes, through the same Green/Yellow/Red gate as the local
  brain. The cloud can never bypass the gate.
- **What the cloud sees:** the user command + the 12-tool list +
  tool results (window titles possible). No screen content or
  screenshots ever leave the machine.
- **Login:** the app never reads, copies, or stores the login token.
  Sign in once (`agy` in a terminal) and the daemon uses it. The
  daemon runs in the graphical session, so it can see the login
  (verified 2026-12-03: `systemd-run --user agy models` lists
  models; a plain SSH session cannot).
- **Cost:** runs inside the user's Google AI Pro subscription. The
  model is changeable in config (`cloud_model_antigravity`); empty
  means the `agy` default.
- **Chat works too.** Questions, greetings, and small talk come back
  as text answers (an answer never executes anything). "Which model
  are you?" is answered directly from the active brain + measured
  model — local: `qwen2.5:7b-instruct`; cloud: Antigravity + the real
  model name (e.g. Gemini 4 Hydrogen (Medium)). The model is measured
  from the CLI log on every call and recorded in
  `~/.local/share/os-agent/cloud-brain.jsonl` (`model` field). The
  stream carries no model field and `agy models` marks no default,
  so without the log the model is unknowable — that is why it is read
  from the log instead of guessed.
- **Failure falls back to local.** If a cloud call fails (not signed
  in, timeout, validation failure), the rest of the command is
  handled by the local model and the failure is recorded in the
  result. Local is the final fallback.
- Call records go to `~/.local/share/os-agent/cloud-brain.jsonl`
  (provider, model, duration, success/failure). Rejected answers
  are kept under `cloud-brain/` next to it. Both are local-only and
  never committed.

```bash
git clone https://github.com/jjoljjol/BuiltinAI.git ~/BuiltinAI
cd ~/BuiltinAI && bash install.sh
# (bash로 실행하는 이유: GitHub 푸시는 실행 권한을 보존하지 않는다.
#  install.sh가 첫 실행 때 자기 자신에게 실행 권한을 준다.)
```

`install.sh`가 한 번에 한다: 의존성 확인, Ollama 모델
`qwen2.5:7b-instruct` pull, 데몬을 systemd user 서비스로 설치·기동,
`--check` 자가진단, 바 위젯 설치(Noctalia 플러그인 / Waybar 모듈 —
있는 쪽을 자동으로 골라 설치), `Super+A` 바인딩 추가.
**sudo를 쓰지 않는다.** 루트 권한이 필요한 것(예: `sudo pacman -S wofi`)은
정확한 명령어를 출력하고 넘어간다. 편집하는 설정 파일은 전부 백업하고,
다시 실행해도 이미 설치된 부분은 건너뛴다 (멱등).

수동 설치는 `builtin-local/noctalia/README.md`와
`builtin-local/waybar/README.md`에 단계별로 적혀 있다.
의존성: python3.10+, ollama, dmenu(wofi/fuzzel/rofi 중 하나), hyprctl, wpctl,
brightnessctl, nmcli, notify-send. dmenu가 하나도 없으면
Yellow 확인창을 띄울 수 없어 게이트가 fail-closed로 동작한다.

읽기 전용 동작 확인:

```bash
./muse-remote/scripts/test-remote.sh        # 노트북 로컬에서
./muse-remote/scripts/test-remote.sh --live  # 안전한 쓰기 테스트 포함 (현재 워크스페이스로 포커스)
python3 -m py_compile builtin-local/*.py
```

## 안전 모델

- **자유 쉘 실행 금지.** LLM은 정의된 12개 도구만 부를 수 있다 (`builtin-local/tools.py`).
- **Green** (조회·포커스·워크스페이스 이동·볼륨·밝기): 즉시 실행, 실행 후 상태 재확인.
- **Yellow** (창 닫기·모니터 이동·앱 실행·Wi-Fi 토글): 실행 전 dmenu 확인창 1회 (wofi → fuzzel → rofi).
- **Red** (삭제, kill, sudo, 설정 변경, `reload`, 화면 잠금 해제, 자유 쉘): 거부하고 로그에 기록.
- 모든 액션은 `~/.local/share/os-agent/actions.jsonl`에 before/after와 함께 기록된다 (되돌리기용).
- `HYPRLAND_INSTANCE_SIGNATURE`는 세션마다 바뀌는 값이다. **절대 하드코딩하지 않는다.**
  모든 코드는 실행 중인 Hyprland 세션에서 동적으로 찾는다
  (소켓 디렉터리 → `/proc` 환경 → `systemctl --user show-environment` 순).

## 저장소 구조

```
BuiltinAI/
├── README.md                    # 이 파일
├── ARCHITECTURE.md              # 두 방법 비교, 0.56 정정, 설계 근거
├── install.sh                   # 방법 2 한 번에 설치 (sudo 없음, 멱등, 백업 포함)
├── .gitignore
├── muse-remote/                 # 방법 1: Muse 원격 제어
│   ├── README.md
│   ├── docs/setup-tailscale-ssh.md
│   └── scripts/
│       ├── muse-hyprctl.sh      # SSH 래퍼: Hyprland 환경 동적 탐색 + allowlist 실행
│       └── test-remote.sh       # 읽기 전용 점검 (+ --live 안전 쓰기 테스트)
└── builtin-local/               # 방법 2: 노트북 내장 AI (v0.1)
    ├── os-agent.py              # 데몬: 소켓 → 뇌(로컬 Ollama / v0.2 클라우드) → 게이트 → 실행 → 검증
    ├── tools.py                 # 12개 allowlist 도구 (유일한 실행 지점)
    ├── gate.py                  # Green/Yellow/Red + 확인창 + actions.jsonl + 되돌리기
    ├── prompt.py                # 시스템 프롬프트 + Ollama 도구 스키마
    ├── cloud_brain/             # v0.2 클라우드 브레인 (Antigravity 먼저; Codex/Claude는 뒤에)
    │   ├── antigravity.py       # `agy -p --output-format stream-json --json-schema` 호출 + 실스트림 파서
    │   ├── schema.py            # 도구 호출 JSON 스키마 + 엄격 검증 (12개 allowlist)
    │   ├── errors.py            # Brain* 예외 (공통)
    │   └── reject_log.py        # 클라우드 호출 기록 + 검증 실패 답변 원본 (로컬 전용)
    ├── os-agent-prompt          # Super+A 진입점 (dmenu → 소켓)
    ├── os-agent.service         # systemd --user 유닛
    ├── config.yaml              # 모델, allowlist 앱, 경로 설정 + 클라우드 브레인 설정 (기본값 OFF)
    ├── noctalia/                # 상태 표시줄 (Noctalia v5 플러그인 — 바 위젯)
    │   ├── README.md            # 설치: 플러그인 복사 → 소스 등록 → 활성화 → 바에 추가
    │   ├── builtinai/
    │   │   ├── plugin.toml      # 매니페스트 (id jjoljjol/builtinai)
    │   │   └── widget.luau      # 2초마다 status.json을 읽어 활성 브레인 이름 + 상태 표시
    │   └── muse/
    │       ├── plugin.toml      # 매니페스트 (id jjoljjol/muse)
    │       └── widget.luau      # 정적 런처: 클릭 → Muse 웹앱 전용 창
    ├── muse-webapp              # Muse 웹앱 실행 래퍼 (바 버튼이 호출; ~/.local/bin에 설치)
    ├── waybar/                  # 상태 표시줄 (Waybar custom/builtinai 모듈)
    │   ├── README.md            # 설치: 스크립트 복사 → config.jsonc 편집
    │   ├── builtinai-status.py  # status.json을 읽어 Waybar JSON 한 줄 출력
    │   ├── config-snippet.jsonc # config.jsonc에 넣을 모듈 정의
    │   └── style-snippet.css    # style.css에 추가할 스타일
    └── tests/                   # 테스트
        ├── cases.md             # 20개 테스트 케이스 (10개 도구 + 바 위젯 3개 + 설치 2개 + 클라우드 브레인 5개)
        ├── test_cloud_brain.py  # 클라우드 브레인 단위 테스트 (가짜 agy, 실스트림 형태)
        └── test_daemon_cloud.py # 데몬 라우팅 테스트 (채팅/정체/작업/폴백)
```

## 로드맵

- **v0.1 (이 저장소):** 핫키 + 텍스트, 12개 도구, 게이트, 로그. 목표는 "말한 대로 창이 움직인다" 10/10.
- **v0.2 (이 저장소, 클라우드 브레인):** Antigravity 클라우드 브레인 (선택 사항, 기본값 OFF) — 로컬은 기본 뇌로 남고, 클라우드는 도구 호출 하나를 돌려주는 뇌로만 동작하며 게이트를 그대로 거친다. Codex/Claude는 같은 순서로 뒤에 온다. hypruse 0.15.0 추가(스크린샷 + 클릭 + OCR)는 v0.2 손 확장으로 계속 열려 있다.
- **v0.3 (음성):** 웨이크워드 + 로컬 Whisper STT + Piper TTS. 입력층만 교체, 뇌·손·게이트 그대로.
- **v0.4 (앱 인텐트):** 앱별 D-Bus 인텐트 사전. 이 단계부터 빅스비형에 가까워진다.

## 검증 현황 (2026-12-03)

| 항목 | 상태 |
|---|---|
| Tailscale Muse VM ↔ 노트북 | ✅ 연결 (`<MUSE_TAILSCALE_IP>` ↔ `<NOTEBOOK_TAILSCALE_IP>`) |
| SSH 키 인증 (`<USER>@<NOTEBOOK_TAILSCALE_IP>`) | ✅ 동작 |
| `hyprctl clients/workspaces` SSH 경유 조회 | ✅ 동작 |
| Lua dispatch 쓰기 (`focus workspace` 4→1→4) | ✅ 실측 성공 (`activeworkspace -j`로 확인) |
| 구식 dispatch 실패 + exit 0 함정 | ✅ 실측 확인 (출력 `error: ...`, 종료코드 0) |
| NOPASSWD sudo 제거 (2026-12-03) | ✅ 적용 (`/etc/sudoers.d/nopasswd` 제거, 백업 `/root/nopasswd.bak-20261203`, `sudo -n true` 실패 확인, 비밀번호 sudo는 `10-installer` %wheel로 유지) |
| TimescaleDB 127.0.0.1 제한 (2026-12-03) | ✅ 적용 (컴포즈 포트 `127.0.0.1:5433:5432`로 변경, 컨테이너 재생성, `pg_isready` 정상, `ss`에서 127.0.0.1:5433만 확인; redis 포트도 같은 파일에서 127.0.0.1로 변경) |
| `hyprctl dispatch` 외 11개 도구의 Lua 형태 | ⚠️ 위키 문서로 확인, 노트북 실측은 `tests/cases.md`로 진행 예정 |
| 내장 AI 데몬 end-to-end | ✅ `--check` OK + 소켓 경유 `list_workspaces` + `--once` switch 4→1→4 성공 (2026-12-03) |
| Noctalia 바 위젯 (활성 브레인, 클릭 → 입력창) | ✅ 설치·활성화 완료, 바에 `✦ AI` 표시 스크린샷 확인 (2026-12-03). 2026-12-03부터 버튼·프롬프트에 브레인 이름 표시 (`qwen2.5:7b`, v0.2 클라우드 브레인은 서비스명). 클릭 동작은 사용자 직접 확인 필요 (`tests/cases.md` #12) |
| Noctalia 바 버튼 (`Muse`, 클릭 → Muse 전용 창) | ✅ 설치·활성화 완료, 바에 `Muse` 표시 스크린샷 확인 및 사용자 직접 확인 (2026-12-03) |
| `qwen2.5:7b-instruct` 모델 | ✅ `ollama pull` 완료 (2026-12-03, ~4.7GB). `qwen2.5-coder:7b`도 이미 있음 |
| 클라우드 브레인 (v0.2, Antigravity) | ✅ 어댑터 + 데몬 라우팅 + 게이트 통과 + opt-in OFF 기본값 구현 (2026-12-03). `agy -p --output-format stream-json --json-schema`로 도구 호출 하나를 받아 12개 allowlist로 검증. `systemd-run --user agy models`로 로그인 가시성 확인 (데몬이 보는 환경에서는 로그인됨). 라이브 end-to-end는 노트북에서 `cloud_enabled: "true"` 후 Super+A 명령으로 확인 필요 |
| wofi | ⚠️ 노트북 미설치. dmenu 폴백 코드 적용됨 (wofi → fuzzel → rofi). 대화형 입력창은 Super+A/클릭으로 사용자가 직접 확인 필요. `sudo pacman -S wofi`는 사용자 직접 실행 필요 |
| 한 번에 설치 (`install.sh`) | ✅ 노트북에서 3회 재실행해 멱등 확인 (2026-12-03, 아래 "테스트한 환경" 참조). Arch 컨테이너에서 의존성 검사·파일 설치 경로 검증. 2회차에서 `pipefail` + `grep -q` 함정 발견 (모델이 있는데도 매번 재-pull) → `ollama show`로 수정 후 3회차에 재-pull 없음 확인 |
| Waybar 모듈 (`custom/builtinai`) | ⚠️ JSON 출력 5가지 상태 + 실제 노트북 `config.jsonc` 편집·검증 완료. Waybar가 노트북에서 실행 중이 아니라 라이브 렌더링은 미확인 |

## 테스트한 환경 (2026-12-03)

| 환경 | 한 일 | 결과 |
|---|---|---|
| 노트북 (CachyOS, Hyprland 0.56.2, Noctalia v5.2.1) | `install.sh` 재실행 | 이미 설치된 부분 전부 건너뜀, 데몬·위젯 정상 유지, Noctalia 설정 변경 없음 |
| 노트북 위 Arch 컨테이너 (`archlinux:latest`) | `install.sh` 실행 | 의존성 없음 판정, 파일 설치 경로·`--check` 실패를 요약으로 보고, systemd 없음에도 중단 없이 종료. 서비스 기동·바·핫키는 컨테이너에서 테스트 불가 |
| 로컬 (이 저장소) | Waybar 스크립트 5가지 상태 + 실제 `config.jsonc` 편집 | JSON 출력 전부 유효, 편집 후 strict JSON 파싱 통과 |
| 로컬 (이 저장소) | Noctalia `config.toml` 편집 로직 (builtinai를 뺀 복사본) | `end` 배열 + `[widget.builtinai]` 정확히 복원됨 |
