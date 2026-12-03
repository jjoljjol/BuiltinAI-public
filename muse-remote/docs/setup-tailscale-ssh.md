# Setup and verification — Method 1 (Muse remote control)
# 설치·확인 절차 — 방법 1 (Muse 원격 제어)

> **Placeholder note:** the `<...>` values in this document (`<NOTEBOOK_HOSTNAME>`,
> `<NOTEBOOK_TAILSCALE_IP>`, `<MUSE_TAILSCALE_IP>`, `<USER>`,
> `<MUSE_SSH_PUBLIC_KEY>` and so on) are not examples — they are **slots you must
> replace with your own values**.
> Do not write real values in this repository.

> **플레이스홀더 안내:** 이 문서의 `<...>` 값(`<NOTEBOOK_HOSTNAME>`,
> `<NOTEBOOK_TAILSCALE_IP>`, `<MUSE_TAILSCALE_IP>`, `<USER>`,
> `<MUSE_SSH_PUBLIC_KEY>` 등)은 예시가 아니라 **자신의 값으로 바꿔 넣어야 하는 자리**다.
> 실제 값은 이 저장소에 적지 않는다.

The notebook needs three things: Tailscale, an SSH server, and the Muse public key registered.
The values below were verified in practice on 2026-12-03.

노트북 쪽에 필요한 것은 3가지다: Tailscale, SSH 서버, Muse 공개키 등록.
아래 값은 2026-12-03에 실제 확인된 값이다.

## Verified environment
## 확인 완료된 환경

| Item | Value |
|---|---|
| Notebook | `<NOTEBOOK_HOSTNAME>`, CachyOS, Hyprland 0.56.2 |
| Notebook Tailscale name / IP | `<NOTEBOOK_HOSTNAME>` / `<NOTEBOOK_TAILSCALE_IP>` |
| Muse VM Tailscale IP | `<MUSE_TAILSCALE_IP>` (connected) |
| SSH user | `<USER>` |
| OpenSSH | 10.6p2-1.1 |
| sshd | enabled + active (running), starts automatically at boot, listens on `0.0.0.0:22` |
| Authentication | Muse ed25519 public key → `~/.ssh/authorized_keys` (key authentication works) |
| Monitors | 3: `eDP-1` 2880x1800@120, `DP-2` 3440x1440@100 (focus), `HEADLESS-1` 2960x1848 |

| 항목 | 값 |
|---|---|
| 노트북 | `<NOTEBOOK_HOSTNAME>`, CachyOS, Hyprland 0.56.2 |
| 노트북 Tailscale 이름 / IP | `<NOTEBOOK_HOSTNAME>` / `<NOTEBOOK_TAILSCALE_IP>` |
| Muse VM Tailscale IP | `<MUSE_TAILSCALE_IP>` (연결됨) |
| SSH 사용자 | `<USER>` |
| OpenSSH | 10.6p2-1.1 |
| sshd | enabled + active (running), 부팅 시 자동 시작, `0.0.0.0:22` 리슨 |
| 인증 | Muse ed25519 공개키 → `~/.ssh/authorized_keys` (키 인증 동작) |
| 모니터 | 3개: `eDP-1` 2880x1800@120, `DP-2` 3440x1440@100(포커스), `HEADLESS-1` 2960x1848 |

⚠️ There is a MagicDNS warning on the tailnet, so connecting by IP (`<NOTEBOOK_TAILSCALE_IP>`) instead of by name is safer.

⚠️ 테일넷에서 MagicDNS 경고가 있어 **이름 대신 IP(`<NOTEBOOK_TAILSCALE_IP>`)로 접속**하는 것이 안전하다.

## 1. Tailscale — join the same tailnet
## 1. Tailscale — 같은 테일넷에 연결

On the notebook:

노트북에서:

```bash
tailscale status
tailscale ip
```

`<NOTEBOOK_HOSTNAME>` and `<NOTEBOOK_TAILSCALE_IP>` should appear.
On the Muse side, `muse` (`<MUSE_TAILSCALE_IP>`) appears on the same tailnet.
If it does not connect, open the approval link produced by `/opt/hatch/bin/tailscale up`
on the Muse VM side and approve it yourself.

`<NOTEBOOK_HOSTNAME>`와 `<NOTEBOOK_TAILSCALE_IP>`이 보여야 한다.
Muse 쪽에서는 같은 테일넷에 `muse`(`<MUSE_TAILSCALE_IP>`)가 보인다.
연결이 안 되면 Muse VM 쪽에서 `/opt/hatch/bin/tailscale up`으로 나온 승인 링크를
사용자가 열어 승인해야 한다.

## 2. SSH server
## 2. SSH 서버

CachyOS (Arch-based):

CachyOS(Arch 계열):

```bash
sudo pacman -S openssh
sudo systemctl enable --now sshd
systemctl status sshd
ss -tlnp | grep ':22'
```

`sshd.service` must be `enabled` + `active (running)`.

`sshd.service`가 `enabled` + `active (running)`이어야 한다.

## 3. Register the Muse public key
## 3. Muse 공개키 등록

In a notebook terminal (insert your own Muse public key — a public key is a value
that can be shared, but do not write a specific VM's key in this repository):

노트북 터미널에서 (자신의 Muse 공개키를 넣는다 — 공개키는 공유해도 되는 값이지만,
이 저장소에는 특정 VM의 키를 적지 않는다):

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo 'ssh-ed25519 <MUSE_SSH_PUBLIC_KEY>' >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

## 4. Hyprland local test
## 4. Hyprland 로컬 테스트

Open a terminal inside Hyprland on the notebook:

노트북 Hyprland 안에서 터미널을 열고:

```bash
hyprctl clients -j | head -20
hyprctl workspaces -j
hyprctl monitors -j
```

If a window list appears, the local hand works.

창 목록이 나오면 로컬 손은 되는 것이다.

## 5. Test over SSH (run from the Muse VM)
## 5. SSH 경유 테스트 (Muse VM에서 수행)

```bash
ssh <USER>@<NOTEBOOK_TAILSCALE_IP>
```

Once inside, `muse-remote/scripts/muse-hyprctl.sh` finds the Hyprland environment itself.
There is no need to export environment variables by hand — the wrapper searches in order:
socket directory, `/proc`, `systemctl --user show-environment`.

들어가면 `muse-remote/scripts/muse-hyprctl.sh`가 Hyprland 환경을 스스로 찾는다.
수동으로 환경변수를 export할 필요가 없다 — 래퍼가 소켓 디렉터리, `/proc`,
`systemctl --user show-environment` 순으로 탐색한다.

```bash
# --live includes a safe write test
~/BuiltinAI/muse-remote/scripts/test-remote.sh
~/BuiltinAI/muse-remote/scripts/test-remote.sh --live   # 안전한 쓰기 테스트 포함
```

## 6. Optional: turn off password authentication (recommended)
## 6. 선택: 비밀번호 인증 끄기 (권장)

Apply this only after confirming that key authentication works.

키 인증이 동작하는 것을 확인한 뒤에만 적용한다.

```bash
sudo sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo systemctl restart sshd
```

After applying, verify again that you can still connect with the key.

적용 후에도 키로 접속이 되는지 반드시 다시 확인한다.

## Security measures history (2026-12-03)
## 보안 조치 이력 (2026-12-03)

Following the security review of the notebook AI, 2 user-approved measures were applied.
The order was TimescaleDB (#5) first, sudo (#1) later — doing #1 first would have
removed passwordless sudo and made the #5 work impossible.

노트북 AI의 보안 진단에 따라, 사용자가 승인한 2가지를 적용했다.
적용 순서는 TimescaleDB(#5) 먼저, sudo(#1) 나중이다 — #1을 먼저 하면
비밀번호 없는 sudo가 사라져 #5 작업을 못 하기 때문이다.

### #1 Removing NOPASSWD sudo — done
### #1 NOPASSWD sudo 제거 — 적용 완료

- `/etc/sudoers.d/nopasswd` contained `<USER> ALL=(ALL) NOPASSWD: ALL`.
- After validating the syntax with `visudo -c`, it was backed up to `/root/nopasswd.bak-20261203` and the file was removed.
- Since then, `sudo -n true` fails with `sudo: 암호가 필요합니다` (no passwordless sudo).
- Password sudo still works: `/etc/sudoers.d/10-installer` has
  `%wheel ALL=(ALL) ALL`, and `<USER>` is in the wheel group.
  Confirm locally by entering your password with `sudo -v`.
- The code in this repository has never used sudo, and will not use it.

- `/etc/sudoers.d/nopasswd`에 `<USER> ALL=(ALL) NOPASSWD: ALL`이 있었다.
- `visudo -c`로 문법 검증 후 `/root/nopasswd.bak-20261203`에 백업하고 파일을 제거했다.
- 이후 `sudo -n true`는 `sudo: 암호가 필요합니다`로 실패한다 (비밀번호 없는 sudo 없음).
- 비밀번호 sudo는 그대로 된다: `/etc/sudoers.d/10-installer`에
  `%wheel ALL=(ALL) ALL`이 있고 `<USER>`은 wheel 그룹이다.
  로컬에서 `sudo -v`로 비밀번호를 입력해 확인한다.
- 이 저장소의 코드는 sudo를 쓴 적이 없고, 앞으로도 쓰지 않는다.

### #5 TimescaleDB local-only — done
### #5 TimescaleDB 로컬 전용 — 적용 완료

- In the `docker-compose.yml` of the personal TimescaleDB container
  (`timescale/timescaledb` image), the port was changed from `"5433:5432"` to
  `"127.0.0.1:5433:5432"`. The redis port in the same file was also changed from
  `"6380:6379"` to `"127.0.0.1:6380:6379"` (the redis container is not running,
  but this prevents external exposure when it is started later).
- Compose file backup: `docker-compose.yml.bak-20261203` in the same folder.
- The container was recreated with `docker compose up -d timescaledb`.
  The data lives in a named Docker volume, so it was preserved as-is.
- Verification: `pg_isready` returns accepting connections, and
  `ss -tln` shows only `127.0.0.1:5433` — `0.0.0.0:5433` is gone.

- 개인용 TimescaleDB 컨테이너(`timescale/timescaledb` 이미지)의
  `docker-compose.yml`에서 포트를 `"5433:5432"`에서 `"127.0.0.1:5433:5432"`로 바꿨다.
  같은 파일의 redis 포트도 `"6380:6379"`에서 `"127.0.0.1:6380:6379"`로 바꿨다
  (redis 컨테이너는 실행 중이 아니지만, 나중에 띄울 때 외부 노출을 막기 위함).
- 컴포즈 파일 백업: 같은 폴더의 `docker-compose.yml.bak-20261203`.
- `docker compose up -d timescaledb`로 컨테이너를 재생성했다.
  데이터는 이름 있는 Docker 볼륨에 있어 그대로 보존됐다.
- 검증: `pg_isready`가 accepting connections을 반환하고,
  `ss -tln`에서 `127.0.0.1:5433`만 보이고 `0.0.0.0:5433`은 사라졌다.

### Not applied (as of 2026-12-03)
### 적용하지 않은 것 (2026-12-03 기준)

- **#2 Removing the docker group** — check first whether docker is used. Removing the
  group would make the `docker` command fail and could break local Docker work.
- **#3 `from=` restriction in `authorized_keys`** — if the Muse VM's Tailscale IP
  changes, the key would be blocked and access cut off. If done, restrict by the
  tailnet range, not a single IP.
- **#4 Sunshine port restriction** — check whether it is used. The system service is
  off, but a port is open, so the process that owns it must be identified first.
- **#6 Tailscale ACL** — set in the Tailscale admin console. It cannot be done
  directly from the Muse VM.

- **#2 docker 그룹 제거** — docker 사용 여부를 먼저 확인할 것. 그룹을 빼면
  `docker` 명령이 안 돼 로컬 Docker 작업이 깨질 수 있다.
- **#3 `authorized_keys`에 `from=` 제한** — Muse VM의 Tailscale IP가 바뀌면
  키가 막혀 접속이 끊긴다. 한다면 IP 하나가 아니라 테일넷 대역으로 제한한다.
- **#4 Sunshine 포트 제한** — 사용 여부를 확인할 것. 시스템 서비스는 꺼져 있는데
  포트가 열려 있어, 실행 주체를 먼저 확인해야 한다.
- **#6 Tailscale ACL** — Tailscale 관리자 콘솔에서 설정한다. Muse VM에서 직접 못 한다.

## Known pitfalls
## 알려진 함정

- **The notebook's default shell is fish.** The scripts in this repository carry a
  `#!/usr/bin/env bash` shebang, so they run under bash when executed directly. But when
  sending a one-line command over SSH, if it uses bash syntax, send it as
  `bash -c '…'`.
- **sudo is excluded from the BuiltinAI design.** Passwordless sudo was removed on
  2026-12-03 (`/etc/sudoers.d/nopasswd` deleted, backup at `/root/nopasswd.bak-20261203`).
  `sudo -n true` now fails. Password sudo is kept via `10-installer` (%wheel).
  The code in this repository does not use sudo, and any work needing sudo is not done
  without explicit approval.
- **Do not use the old dispatch syntax.** Since Hyprland 0.56,
  `hyprctl dispatch workspace 1` fails with a Lua error.
  The correct form: `hyprctl dispatch 'hl.dsp.focus({ workspace = 1 })'`.
- **Do not trust the exit code.** `hyprctl` returns exit 0 even on a Lua error.
  Success is judged by whether `ok` appears in the output. All code in this
  repository does it that way.
- **`HYPRLAND_INSTANCE_SIGNATURE` changes every session.** Do not write its value
  in a file. The wrapper and the daemon find it dynamically each time.

- **노트북 기본 셸은 fish다.** 이 저장소의 스크립트는 `#!/usr/bin/env bash`
  셔뱅을 갖고 있어 직접 실행하면 bash로 동작한다. 다만 SSH에서 한 줄 명령을
  보낼 때는 bash 문법을 쓴다면 `bash -c '…'` 형태로 보낸다.
- **sudo는 BuiltinAI 설계에서 제외된다.** 비밀번호 없는 sudo는 2026-12-03에
  제거됐다 (`/etc/sudoers.d/nopasswd` 삭제, 백업 `/root/nopasswd.bak-20261203`).
  `sudo -n true`는 이제 실패한다. 비밀번호 sudo는 `10-installer`(%wheel)로 유지된다.
  이 저장소의 코드는 sudo를 쓰지 않으며, sudo가 필요한 작업은 명시적 승인 없이는 하지 않는다.
- **구식 dispatch 문법은 쓰지 않는다.** Hyprland 0.56부터
  `hyprctl dispatch workspace 1`은 Lua 오류로 실패한다.
  올바른 형태: `hyprctl dispatch 'hl.dsp.focus({ workspace = 1 })'`.
- **종료코드를 믿지 않는다.** `hyprctl`은 Lua 오류에도 exit 0을 반환한다.
  성공 판정은 출력에 `ok`가 있는지로 한다. 이 저장소의 모든 코드는 그렇게 한다.
- **`HYPRLAND_INSTANCE_SIGNATURE`는 세션마다 바뀐다.** 값을 파일에 적어두지 않는다.
  래퍼와 데몬이 매번 동적으로 찾는다.
