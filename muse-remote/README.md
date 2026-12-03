# 방법 1 — Muse 원격 제어 (기본값)

Muse 앱 채팅에서 말하면, Muse가 Tailscale + SSH로 노트북에 들어와 창을 움직인다.
뇌는 Muse(기억·맥락 포함), 손은 노트북의 `hyprctl`이다.

```
Muse 앱 채팅 ("이 창 저 모니터로 보내줘")
  → Muse VM (Tailscale <MUSE_TAILSCALE_IP>)
  → Tailscale 터널 → SSH <USER>@<NOTEBOOK_TAILSCALE_IP> (키 인증)
  → muse-hyprctl.sh (Hyprland 환경 동적 탐색 + allowlist 실행)
  → hyprctl dispatch 'hl.dsp.…'
  → 검증: hyprctl clients/workspaces -j 재조회
  → 채팅으로 결과 보고
```

## 상태 (2026-12-03 확인)

| 항목 | 값 / 상태 |
|---|---|
| Muse VM Tailscale IP | `<MUSE_TAILSCALE_IP>` (연결됨) |
| 노트북 Tailscale | `<NOTEBOOK_HOSTNAME>`, `<NOTEBOOK_TAILSCALE_IP>` |
| SSH | `<USER>@<NOTEBOOK_TAILSCALE_IP>`, OpenSSH 10.6p2-1.1, `sshd` enabled + active, `0.0.0.0:22` |
| 인증 | Muse ed25519 공개키 → 노트북 `~/.ssh/authorized_keys` (키 인증 동작) |
| Hyprland | 0.56.2, 모니터 3개: `eDP-1` 2880x1800@120, `DP-2` 3440x1440@100(포커스), `HEADLESS-1` 2960x1848 |
| 조회 실측 | `hyprctl clients/workspaces` SSH 경유 동작 |
| 쓰기 실측 | `hl.dsp.focus({ workspace = 1 })` 4→1→4 왕복 성공 (`activeworkspace -j` 확인) |

## 쓸 수 있는 명령 (예시)

- "워크스페이스 3으로 가줘" → `focus({ workspace = 3 })`
- "이 창 저 모니터로 보내줘" → `window.move({ monitor = "DP-2" })` (확인 후 실행)
- "파이어폭스 열어줘" → `exec_cmd("firefox")` (확인 후 실행)
- "이 창 닫아줘" → `window.close()` (확인 후 실행)
- "볼륨 30%로" → `wpctl set-volume … 0.30`
- "밝기 70%로" → `brightnessctl set 70%`

거부되는 명령: 파일 삭제, kill, sudo, 설정 변경, `reload`, 화면 잠금 해제, 자유 쉘.
Muse가 그런 명령을 받으면 실행하지 않고 이유를 말한다.

## 한계 (정직하게)

- **출발점은 채팅이어야 한다.** 노트북 핫키가 Muse를 깨울 수 없다.
  Muse VM은 Tailscale 인바운드를 받지 않고, 로컬 데몬이 부를 공식 Muse API가 없다.
  핫키 입력은 방법 2(내장 AI)가 처리한다.
- **네트워크가 필요하다.** 노트북이 꺼져 있거나 테일넷에서 나가면 제어 불가.
- **창 제목이 노트북을 떠난다.** 프라이버시가 중요하면 방법 2를 쓴다.
- **화면을 보지 않는다 (v0.1).** 창 트리(JSON)와 워크스페이스 상태로 판단한다.
  스크린샷·클릭은 v0.2(hypruse)에서 추가한다.

## 파일

- `scripts/muse-hyprctl.sh` — SSH 래퍼. Hyprland 환경을 매번 동적으로 찾고,
  allowlist에 있는 명령만 `hyprctl`로 실행한다. dispatch 결과는 출력의 `ok`로 판정한다.
- `scripts/test-remote.sh` — 노트북 로컬 읽기 전용 점검. `--live`를 붙이면
  현재 워크스페이스로 포커스하는 안전한 쓰기 테스트까지 수행한다.
- `docs/setup-tailscale-ssh.md` — 노트북 설치·확인 절차 (검증 완료 항목 포함).

## Muse가 SSH로 실행하는 방법 (Muse VM 내부 절차)

Muse VM은 일반 네트워크로 테일넷에 닿지 않는다. SSH를 포함한 TCP는
런타임 HTTP 프록시의 3130번 포트(Tailscale 터널)를 통한 `CONNECT`로 나간다.
노트북에 닿는 첫 연결은 사용자 승인이 한 번 더 필요하다 (주소별 1회).
이 절차는 Muse VM 내부에서 처리되며, 노트북 쪽에 추가 설정은 필요 없다.
