# ARCHITECTURE — BuiltinAI 설계

- 대상: CachyOS + Hyprland 0.56.2, HP ZBook (AMD Strix Halo, 128 GB)
- 작성일: 2026-12-03

## 두 방법 비교

| 기준 | 방법 1: Muse 원격 제어 | 방법 2: 노트북 내장 AI |
|---|---|---|
| 뇌가 사는 곳 | Muse VM (클라우드) | 노트북 로컬 (Ollama) |
| 뇌 모델 | Muse (기억·맥락 포함) | `qwen2.5:7b-instruct` (도구 호출용) |
| 출발점 | 사용자가 Muse 앱 채팅에서 말함 | 노트북에서 `Super+A` + 텍스트 입력 |
| 입력 → 뇌 경로 | 채팅 → Muse VM | wofi → Unix 소켓 → 로컬 데몬 |
| 뇌 → 손 경로 | Tailscale → SSH → `muse-hyprctl.sh` → `hyprctl` | 데몬 → `tools.py` → `hyprctl` |
| 오프라인 동작 | 불가 | 가능 |
| 지연 | 네트워크 왕복 (초 단위) | 로컬 (100 ms 단위) |
| 프라이버시 | 창 제목·화면 정보가 노트북을 떠남 | 노트북 안에 머무름 |
| 과금 | Muse 사용량 | 없음 |
| 적합한 명령 | 복잡한 판단, 맥락이 필요한 요청 | 반복적인 창·볼륨·밝기 조작 |
| 상태 (2026-12-03) | 조회 + 워크스페이스 전환 실측 완료 | 코드 v0.1 (노트북 실측 예정) |

**공유하는 것:** 손(`hyprctl` Lua dispatch + `wpctl`/`brightnessctl`/`nmcli`),
12개 도구 allowlist, Green/Yellow/Red 게이트, `actions.jsonl` 로그.
뇌가 두 개여도 안전 규칙은 하나다. 그래서 방법 1로 검증한 손은 방법 2에서도
그대로 쓸 수 있고, 그 반대도 성립한다.

**권장 운용:** 평상시는 방법 2(빠름·오프라인·무과금). 모호하거나 복잡한 명령은
방법 2가 스스로 "이건 Muse에게 물어봐야겠다"고 판단해 방법 1로 넘기는 것이
최종 형태다. 단, v0.1에서는 그 에스컬레이션을 구현하지 않는다 — 먼저 각 방법이
혼자 10/10으로 동작하는 것을 증명한다.

## 왜 핫키 + 텍스트부터인가

음성을 먼저 붙이면 검증해야 할 층이 3층에서 6층으로 늘어난다
(웨이크워드, STT, 마이크 권한, 오인식 복구 추가). 텍스트는 동일 입력에 대해
동일한 테스트 케이스를 반복할 수 있어 재현이 가능하다. 음성은 입력층만
교체하면 되므로, 핵심 루프(뇌 → 게이트 → 손 → 검증)가 10/10으로 돈 뒤에
v0.3에서 붙여도 늦지 않다.

## 왜 핫키가 Muse를 깨울 수 없는가

1. **Muse는 전용 VM에서 도는 개인 에이전트다.** 로컬 데몬이 호출할 수 있는
   공식 로컬 API·SDK는 없다.
2. **Tailscale은 Muse VM → 노트북 방향(아웃바운드 TCP)만 된다.**
   Muse VM은 Tailscale 클라이언트 전용이라 인바운드 연결을 받지 않는다.
   노트북의 핫키가 Muse VM을 향해 연결을 여는 푸시 경로는 없다.
3. 우회로(Gmail·Drive를 큐로 쓰는 폴링)는 지연이 분 단위라 OS 제어용으로는 부적합하다.
4. Muse Home Link는 문서화된 HTTP API 기기 제어용 브릿지다.
   `hyprctl`은 Unix 소켓 IPC라 Home Link 제어 경로에 맞지 않는다.

그래서 "핫키를 누르면 Muse가 답한다"는 구조는 만들 수 없고,
"채팅에서 부르면 Muse가 SSH로 들어온다"(방법 1)와
"핫키를 누르면 로컬 AI가 답한다"(방법 2)로 갈라진다.
이 갈림이 이 저장소가 두 방법을 모두 갖는 이유다.

## Hyprland 0.56 dispatch 정정

### 확인된 사실 (2026-12-03, 노트북 실측)

- 구식 `hyprctl dispatch workspace 1`은 Lua 문법 오류로 실패한다.
  `error: [string "return hl.dispatch(workspace 1)"]:1: ')' expected near '1'`
- **그런데도 `hyprctl`은 exit 0을 반환한다.** 종료코드로 성공을 판단하면
  실패한 명령을 성공으로 오인한다.
- 신식: `hyprctl dispatch 'hl.dsp.focus({ workspace = 1 })'` — 실측 성공.
  `hyprctl activeworkspace -j`로 4(DP-2) → 1(eDP-1) → 4(DP-2) 왕복을 확인했다.
- `hyprctl dispatch <식>`은 `return hl.dispatch(<식>)`의 단축 표현이다.
  `<식>`은 dispatcher 객체를 **구성**하는 Lua 식이어야 한다
  (`hl.dsp.*`를 호출한 결과). `hl.dsp.*`만 단독으로 쓰면 아무 일도 일어나지 않는다.

### 12개 도구 매핑 (Hyprland 0.56.2, 위키 + 실측)

출처: [Hyprland Wiki — Dispatchers](https://wiki.hypr.land/configuring/core/dispatchers/)
(2026-12-03 확인) 및 노트북 실측. `window` 파라미터는 기본값 `"activewindow"`이며
window selector(`address:0x…`, `class:…`, `title:…`)를 받는다.

| # | 도구 | Lua dispatch (0.56) | 검증 |
|---|---|---|---|
| 1 | `list_windows` | `hyprctl clients -j` (조회, dispatch 아님) | ✅ SSH 경유 실측 |
| 2 | `list_workspaces` | `hyprctl workspaces -j` (조회) | ✅ SSH 경유 실측 |
| 3 | `focus_window` | `hl.dsp.focus({ window = "address:0x…" })` | 문서 확인 |
| 4 | `switch_workspace` | `hl.dsp.focus({ workspace = N })` | ✅ 실측 (4→1→4) |
| 5 | `move_window_to_workspace` | `hl.dsp.window.move({ window = "address:0x…", workspace = N, follow = false })` | 문서 확인 |
| 6 | `move_window_to_monitor` | `hl.dsp.window.move({ window = "address:0x…", monitor = "DP-2", follow = false })` | 문서 확인 |
| 7 | `toggle_fullscreen` | `hl.dsp.window.fullscreen({ action = "toggle", mode = "fullscreen" })` | 문서 확인 |
| 8 | `launch_app` | `hl.dsp.exec_cmd("firefox")` | 문서 확인 |
| 9 | `set_volume` | `wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.30` | — (Hyprland 밖, 기존 명령) |
| 10 | `set_brightness` | `brightnessctl set 70%` | — (Hyprland 밖, 기존 명령) |
| 11 | `toggle_wifi` | `nmcli radio wifi off` | — (Hyprland 밖, 기존 명령) |
| 12 | `close_window` | `hl.dsp.window.close({ window = "address:0x…" })` | 문서 확인 |

참고: `fullscreen_state({ internal, client })`는 내부 상태와 클라이언트에
보이는 상태를 분리하는 정밀 변형이다. v0.1의 토글에는 `fullscreen()`이면 충분하다.
`hl.dsp.reload_config()`는 존재하지만 Red(허용 안 함)이다 — 0.56에서
`hyprctl reload` 동작이 달라졌을 수 있어 검증 없이 쓰지 않는다.
`hl.dsp.window.kill()`도 존재하지만 Red이다. `close()`만 쓴다.

### 코드 규칙 (이 저장소 전체)

1. dispatch는 Lua `hl.dsp.*` 식만 구성한다. 구식 키워드 문법 금지.
2. dispatch 성공 판정은 **출력 문자열이 `ok`로 시작하는지**로 한다.
   종료코드 0은 성공의 증거가 아니다. `error`가 포함되면 실패로 처리한다.
3. 조회(`clients`/`workspaces`/`monitors`/`activewindow`/`activeworkspace -j`)는
   종료코드 0 + JSON 파싱 성공으로 판정한다.
4. 모든 인자는 allowlist/정규식으로 검증한 뒤 Lua 식에 넣는다.
   검증되지 않은 문자열은 Lua 식에 들어가지 않는다.

## 안전 게이트

| 등급 | 도구 | 동작 |
|---|---|---|
| Green | 조회, 포커스, 워크스페이스 이동, 볼륨, 밝기 | 즉시 실행 → 상태 재확인 |
| Yellow | 창 닫기, 모니터 이동, 앱 실행, Wi-Fi 토글 | wofi 확인창 1회 → Yes일 때만 실행 |
| Red | allowlist 밖 전부 (삭제, kill, sudo, 설정 변경, reload, 잠금 해제, 자유 쉘) | 거부 + 로그 기록, 실행 없음 |

되돌리기: `actions.jsonl`의 `before` 스냅샷으로 같은 도구를 역으로 실행한다
(예: 모니터 이동은 이동 전 모니터로 다시 이동, 볼륨은 이동 전 값으로 복원).
닫은 창과 실행한 앱은 되돌릴 수 없어 `undoable: false`로 기록한다.

## 환경 탐색 (두 방법 공통)

`HYPRLAND_INSTANCE_SIGNATURE`는 재부팅·재로그인마다 바뀌는 세션 값이다.
코드 어디에도 값을 하드코딩하지 않는다. 찾는 순서:

1. 현재 프로세스 환경에 이미 있으면 사용.
2. `$XDG_RUNTIME_DIR/hyprland/<signature>/.hyprland.sock` 또는
   `$XDG_RUNTIME_DIR/hypr/<signature>/.hyprland.sock` — 디렉터리 이름 자체가
   서명이다. 가장 최근에 수정된 소켓 디렉터리를 쓴다.
   (이 노트북은 Hyprland 0.56 + UWSM이라 `hypr/`를 쓴다 — 2026-12-03 실측.
   두 디렉터리 모두 확인한다.)
3. `/proc/<pid>/environ`에서 `Hyprland` 프로세스를 찾아 환경변수를 읽는다.
4. `systemctl --user show-environment`에서 찾는다.

SSH로 들어간 세션에는 Hyprland 환경이 없으므로, 방법 1의 래퍼
(`muse-remote/scripts/muse-hyprctl.sh`)가 매 실행마다 이 탐색을 수행한다.
방법 2의 데몬도 같은 탐색을 `tools.py`에서 수행한다 (systemd user 서비스에는
Hyprland 환경이 보장되지 않기 때문이다).

## 결정 로그

- 2026-12-03: 입력은 핫키 + 텍스트부터. 음성은 v0.3으로 연기.
- 2026-12-03: 뇌는 Ollama `qwen2.5:7b-instruct`로 시작. 70B급은 인터랙티브용으로 느리다.
- 2026-12-03: 손은 `hyprctl` 직접 호출을 1차로, `hypruse`는 스크린샷·클릭이 필요해지는
  v0.2에서 추가. `hyprmcp`는 임의 `hyprctl` 실행을 허용해 게이트를 우회하므로 채택 안 함.
- 2026-12-03: dispatch는 Lua `hl.dsp.*`만 사용하고 `ok` 출력으로 성공을 판정한다
  (구식 문법 실패 + exit 0 함정 실측 확인).
- 2026-12-03: 방법 1의 조회·워크스페이스 전환을 SSH 경유로 실측 완료.
  나머지 10개 도구는 `builtin-local/tests/cases.md`로 노트북에서 검증한다.
- 2026-12-03: 상태 표시줄은 Waybar가 아니라 **Noctalia v5.2.1**이다
  (waybar는 실행 중이 아니고 오래된 설정만 남아 있음. autostart가 띄우는 것은
  `noctalia`). 상태 모듈은 Noctalia 플러그인으로 만든다
  (`builtin-local/noctalia/`).
- 2026-12-03: 위 결정은 노트북에만 해당한다. 다른 사람이 쓰려면 Waybar도
  필요하다 — 그래서 Waybar용 `custom/builtinai` 모듈도 추가한다
  (`builtin-local/waybar/`). 노트북의 실제 바는 그대로 Noctalia이고,
  Waybar 모듈은 노트북에서 라이브 렌더링을 확인하지 못했다
  (JSON 출력과 `config.jsonc` 편집만 검증). `install.sh`는 두 바 중
  있는 쪽을 자동으로 골라 설치한다.
- 2026-12-03: dmenu는 wofi → fuzzel → rofi 순으로 폴백한다.
  wofi가 노트북에 없어서(설치는 비밀번호 sudo가 필요해 사용자 몫)
  이미 설치된 fuzzel이 1차 폴백이다.
- 2026-12-03: v0.2 클라우드 브레인은 Antigravity 먼저 (DryLab v1.1
  어댑터 포팅 — 실스트림 파서와 로그인 검사 그대로 재사용). 뇌만
  클라우드다: 도구 호출 하나 또는 짧은 답변을 돌려주고, 실행은
  데몬이 게이트를 거쳐 한다. opt-in OFF가 기본값이고 로컬 Ollama가
  최종 폴백이다. 앱은 `agy` 로그인 토큰을 절대 읽지 않는다. 데몬이
  그래픽 세션에서 돌아서 로그인을 볼 수 있다 (`systemd-run --user
  agy models`로 확인). Codex/Claude는 DryLab D27 순서대로 뒤에 온다.
- 2026-12-03: 클라우드 브레인은 채팅+작업 둘 다 한다 (도구 호출만
  하는 번역기가 아니다). 질문·인사는 텍스트 답변으로 돌려주고
  (답변은 실행되지 않음), 데스크톱 명령은 도구 호출로 처리한다.
  "모델이 뭐야" 같은 정체 질문은 뇌 이름 + 실측 모델명으로 직접
  답한다. 모델은 매 호출마다 `--log-file` + CLI 로그의 override
  줄에서 실측한다 (스트림에 모델 필드가 없고 `agy models`도
  기본값을 표시하지 않는다 — 2026-12-03 실측: 헤드리스 호출은
  Gemini 4 Hydrogen (Medium)을 썼다). 기록은 cloud-brain.jsonl의
  `model`/`model_slug` + 결과/상태의 `model` 필드.
- 2026-12-03: 데몬 상태를 `~/.local/share/os-agent/status.json`에 쓴다
  (idle / busy / unavailable). Noctalia 위젯이 2초마다 읽는다.
  상태 파일에는 활성 브레인 이름도 들어간다 (`brain`: config `brain_name`
  지정, 없으면 모델명; 바 버튼과 입력창 프롬프트가 이 이름을 표시한다).
