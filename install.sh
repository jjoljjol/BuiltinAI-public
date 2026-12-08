#!/usr/bin/env bash
# BuiltinAI one-command installer — method 2 (local AI).
#
# Usage:
#   git clone https://github.com/jjoljjol/BuiltinAI-public.git ~/BuiltinAI
#   cd ~/BuiltinAI && ./install.sh
#
# What it does:
#   1. Checks dependencies (python3, ollama, hyprctl, wpctl, brightnessctl,
#      nmcli, notify-send, and a dmenu program: wofi, fuzzel, or rofi).
#   2. Starts Ollama if needed and pulls qwen2.5:7b-instruct if missing.
#   3. Installs os-agent-prompt to ~/.local/bin/ and os-agent.service to
#      ~/.config/systemd/user/, enables and starts the daemon, runs --check.
#   4. Installs the bar widgets: Noctalia plugins (BuiltinAI status + Muse
#      launcher) if Noctalia is present, Waybar module if a Waybar config
#      exists (or both).
#   5. Adds the Super+A Hyprland binding if it is not there yet.
#   6. Cloud brain (v0.2, Antigravity): detects agy, shows its login
#      status, and makes sure the config has the cloud-brain settings.
#      Never auto-enables the cloud brain and never touches tokens.
#
# What it does NOT do:
#   - Never runs sudo. Anything needing root (e.g. `sudo pacman -S wofi`)
#     is printed as an exact command for you to run yourself.
#   - Never deletes anything. Every config file it edits is backed up first
#     (suffix .bak-YYYYMMDD-HHMMSS).
#   - Idempotent: safe to re-run. Installed parts are detected and skipped.
#
# If a step cannot run here (e.g. no systemd user session inside a
# container), it is reported in the summary instead of aborting the install.

set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NEEDS_USER=()
N_OK=0
N_SKIP=0

say()  { printf '%s\n' "$*"; }
ok()   { N_OK=$((N_OK + 1)); say "  [OK] $*"; }
skip() { N_SKIP=$((N_SKIP + 1)); say "  [SKIP] $*"; }
warn() { say "  [WARN] $*"; }
need() { NEEDS_USER+=("$*"); say "  [NEED] $*"; }

LAST_BACKUP=""
backup_file() {
    local file="$1" stamp
    stamp="$(date +%Y%m%d-%H%M%S)"
    LAST_BACKUP="${file}.bak-${stamp}"
    cp "$file" "$LAST_BACKUP"
    say "  backup: $file -> $LAST_BACKUP"
}

have() { command -v "$1" >/dev/null 2>&1; }

# systemctl --user fails where there is no systemd user session
# (e.g. inside a container). Quietly report unavailability.
user_systemctl() { systemctl --user "$@" 2>/dev/null; }

# noctalia msg needs the Wayland session env; default to the usual values
# when the installer runs outside the graphical session (e.g. over SSH).
noctalia_msg() {
    WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-1}" \
    XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" \
    noctalia msg "$@"
}

if [ "$(id -u)" = 0 ]; then
    say "Do not run install.sh as root / with sudo."
    say "Run it as your normal user: ./install.sh"
    exit 1
fi

# The GitHub push does not preserve the executable bit, so make sure this
# script (and the prompt entry point) are executable for the next re-run.
chmod +x "$REPO_DIR/install.sh" "$REPO_DIR/builtin-local/os-agent-prompt" 2>/dev/null || true

say "BuiltinAI installer — repo: $REPO_DIR"
say ""

# ---------------------------------------------------------------- 0. files
say "[0/8] Repository files"
for f in builtin-local/os-agent.py builtin-local/tools.py builtin-local/gate.py \
         builtin-local/prompt.py builtin-local/cloud_brain/__init__.py \
         builtin-local/cloud_brain/antigravity.py builtin-local/cloud_brain/reject_log.py \
         builtin-local/config.yaml builtin-local/os-agent-prompt \
         builtin-local/os-agent.service; do
    [ -f "$REPO_DIR/$f" ] || { say "  [FAIL] missing $f — run from the repo root"; exit 1; }
done
ok "repo files present"
# The cloud brain is optional: the daemon runs the local brain when the package
# cannot be imported. A copy without the private-only modules (schema.py,
# errors.py) therefore installs as local-only instead of failing here.
MISSING_CLOUD=""
for f in builtin-local/cloud_brain/schema.py builtin-local/cloud_brain/errors.py; do
    [ -f "$REPO_DIR/$f" ] || MISSING_CLOUD="$MISSING_CLOUD $f"
done
if [ -n "$MISSING_CLOUD" ]; then
    skip "cloud brain modules not in this copy (local brain only):$MISSING_CLOUD"
else
    ok "cloud brain modules present"
fi
if python3 -m py_compile "$REPO_DIR"/builtin-local/*.py 2>/dev/null; then
    ok "python files compile"
else
    need "python3 -m py_compile failed — check builtin-local/*.py"
fi
say ""

# ------------------------------------------------------------ 1. dependencies
say "[1/8] Dependencies"
for dep in python3 ollama hyprctl wpctl brightnessctl nmcli notify-send; do
    if have "$dep"; then
        ok "$dep found"
    else
        case "$dep" in
            python3)  need "install python3 (>= 3.10): sudo pacman -S python" ;;
            ollama)   need "install ollama: sudo pacman -S ollama" ;;
            hyprctl)  need "hyprctl missing — BuiltinAI needs Hyprland" ;;
            wpctl)    need "install wireplumber (wpctl): sudo pacman -S wireplumber" ;;
            brightnessctl) need "install brightnessctl: sudo pacman -S brightnessctl" ;;
            nmcli)    need "install networkmanager (nmcli): sudo pacman -S networkmanager" ;;
            notify-send) need "install libnotify (notify-send): sudo pacman -S libnotify" ;;
        esac
    fi
done
if have python3; then
    if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
        ok "python3 >= 3.10"
    else
        need "python3 is too old — BuiltinAI needs >= 3.10"
    fi
fi
DMENU=""
for cand in wofi fuzzel rofi; do
    if have "$cand"; then DMENU="$cand"; break; fi
done
if [ -n "$DMENU" ]; then
    ok "dmenu program: $DMENU (wofi preferred; fuzzel/rofi are fallbacks)"
    [ "$DMENU" != "wofi" ] && say "       (wofi not installed — optional: sudo pacman -S wofi)"
else
    need "no dmenu program found — install one: sudo pacman -S wofi   (fuzzel or rofi also work)"
fi
say ""

# ------------------------------------------------------- 2. ollama + model
say "[2/8] Ollama + model"
if ! have ollama; then
    need "ollama is not installed — the daemon cannot run without it"
else
    if user_systemctl is-active --quiet ollama; then
        ok "ollama user service is active"
    elif user_systemctl list-unit-files ollama.service 2>/dev/null | grep ollama >/dev/null; then
        if user_systemctl start ollama 2>/dev/null; then
            ok "ollama user service started"
        else
            need "could not start ollama — run: systemctl --user start ollama"
        fi
    else
        need "ollama user service not available here — run: systemctl --user enable --now ollama"
    fi
    # NOTE: `ollama show` (no pipe) on purpose. A `ollama list | grep -q`
    # pipeline breaks under `set -o pipefail`: grep -q closes the pipe
    # after the first match, ollama dies with SIGPIPE, and the pipeline
    # reports failure even though the model is there.
    if ollama show qwen2.5:7b-instruct >/dev/null 2>&1; then
        ok "model qwen2.5:7b-instruct is present"
    elif ollama list >/dev/null 2>&1; then
        say "  pulling qwen2.5:7b-instruct (~4.7 GB, one time)..."
        if ollama pull qwen2.5:7b-instruct; then
            ok "model qwen2.5:7b-instruct pulled"
        else
            need "ollama pull qwen2.5:7b-instruct failed — retry it manually"
        fi
    else
        need "Ollama is not reachable — start it, then run: ollama pull qwen2.5:7b-instruct"
    fi
fi
say ""

# ------------------------------------------------------- 3. daemon files
say "[3/8] Daemon files"
mkdir -p "$HOME/.local/bin" "$HOME/.config/systemd/user"
cp "$REPO_DIR/builtin-local/os-agent-prompt" "$HOME/.local/bin/os-agent-prompt"
chmod +x "$HOME/.local/bin/os-agent-prompt"
ok "installed ~/.local/bin/os-agent-prompt"
# The service file in the repo points at ~/BuiltinAI; rewrite ExecStart to
# the actual clone location in the installed copy only.
python3 - "$REPO_DIR/builtin-local/os-agent.service" \
           "$HOME/.config/systemd/user/os-agent.service" "$REPO_DIR" <<'PYEOF'
import sys
src, dst, repo = sys.argv[1], sys.argv[2], sys.argv[3]
text = open(src, encoding="utf-8").read()
text = text.replace("%h/BuiltinAI", repo)
open(dst, "w", encoding="utf-8").write(text)
PYEOF
ok "installed ~/.config/systemd/user/os-agent.service (ExecStart -> $REPO_DIR)"
say ""

# ------------------------------------------------------- 4. start + check
say "[4/8] Start daemon + self-check"
if user_systemctl daemon-reload 2>/dev/null; then
    if user_systemctl enable --now os-agent.service 2>/dev/null; then
        ok "os-agent service enabled and started"
    else
        need "could not start os-agent — run: systemctl --user enable --now os-agent.service"
    fi
else
    need "no systemd user session here — run on your desktop: systemctl --user daemon-reload && systemctl --user enable --now os-agent.service"
fi
if python3 "$REPO_DIR/builtin-local/os-agent.py" --check; then
    ok "os-agent --check passed"
else
    need "os-agent --check failed (see above) — fix Ollama/Hyprland, then re-run ./install.sh"
fi
say ""

# ------------------------------------------------------- 5. noctalia widget
say "[5/8] Status bar — Noctalia"
NOCTALIA_CFG="$HOME/.config/noctalia/config.toml"
if have noctalia && [ -f "$NOCTALIA_CFG" ]; then
    mkdir -p "$HOME/.config/noctalia/plugins/builtinai"
    cp -r "$REPO_DIR/builtin-local/noctalia/builtinai/." "$HOME/.config/noctalia/plugins/builtinai/"
    ok "Noctalia plugin files copied"
    # grep without -q: -q would close the pipe early and, under pipefail,
    # make the pipeline fail even on a match (same trap as the model check).
    if noctalia_msg plugins source list 2>/dev/null | grep "^builtinai-local " >/dev/null; then
        skip "Noctalia plugin source 'builtinai-local' already registered"
    elif noctalia_msg plugins source add builtinai-local path "$HOME/.config/noctalia/plugins" 2>/dev/null; then
        ok "Noctalia plugin source 'builtinai-local' registered"
    else
        need "could not register the Noctalia plugin source — run: noctalia msg plugins source add builtinai-local path ~/.config/noctalia/plugins"
    fi
    if noctalia_msg plugins list 2>/dev/null | grep "jjoljjol/builtinai.*enabled" >/dev/null; then
        skip "Noctalia plugin jjoljjol/builtinai already enabled"
    elif noctalia_msg plugins enable jjoljjol/builtinai >/dev/null 2>&1; then
        ok "Noctalia plugin jjoljjol/builtinai enabled"
    else
        need "could not enable the Noctalia plugin — run: noctalia msg plugins enable jjoljjol/builtinai"
    fi
    if grep -q '"builtinai"' "$NOCTALIA_CFG" && grep -q '^\[widget\.builtinai\]' "$NOCTALIA_CFG"; then
        skip "Noctalia config already has the builtinai widget"
    else
        backup_file "$NOCTALIA_CFG"
        if python3 - "$NOCTALIA_CFG" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
lines = text.splitlines(keepends=True)
# Insert "builtinai" as the first entry of the [bar.default] end array.
# Fall back to the first end = [ line if there is no [bar.default] section.
in_default = False
saw_section = False
target = None
for i, line in enumerate(lines):
    s = line.strip()
    if s.startswith("[") and s.endswith("]"):
        in_default = (s == "[bar.default]")
        if in_default:
            saw_section = True
        continue
    if (in_default or not saw_section) and s.startswith("end") and "=" in s and "[" in s:
        target = i
        break
if target is None:
    print("no end = [ array found in noctalia config", file=sys.stderr)
    sys.exit(1)
line = lines[target]
if '"builtinai"' not in line:
    j = line.index("[")
    k = line.index("]", j)
    inner = line[j + 1:k].strip()
    insert = '"builtinai"' if not inner else '"builtinai", '
    lines[target] = line[:j + 1] + insert + line[j + 1:]
if "[widget.builtinai]" not in text:
    lines.append('\n[widget.builtinai]\ntype = "jjoljjol/builtinai:agent"\n')
open(path, "w", encoding="utf-8").write("".join(lines))
PYEOF
        then
            if grep -q '"builtinai"' "$NOCTALIA_CFG" && grep -q '^\[widget\.builtinai\]' "$NOCTALIA_CFG"; then
                ok "Noctalia config updated (widget added to the bar)"
            else
                cp "$LAST_BACKUP" "$NOCTALIA_CFG"
                need "Noctalia config edit did not take — backup restored; add the widget manually (see builtin-local/noctalia/README.md)"
            fi
        else
            cp "$LAST_BACKUP" "$NOCTALIA_CFG"
            need "Noctalia config edit failed — backup restored; add the widget manually (see builtin-local/noctalia/README.md)"
        fi
    fi
    # --- Muse bar button (jjoljjol/muse) — same pattern as builtinai above.
    if [ ! -f "$REPO_DIR/builtin-local/noctalia/muse/plugin.toml" ] || \
       [ ! -f "$REPO_DIR/builtin-local/noctalia/muse/widget.luau" ] || \
       [ ! -f "$REPO_DIR/builtin-local/muse-webapp" ] || \
       [ ! -f "$REPO_DIR/builtin-local/muse-popup" ]; then
        need "Muse plugin files missing in the repo clone (builtin-local/noctalia/muse/, builtin-local/muse-webapp, builtin-local/muse-popup)"
    else
        cp "$REPO_DIR/builtin-local/muse-webapp" "$HOME/.local/bin/muse-webapp"
        chmod +x "$HOME/.local/bin/muse-webapp"
        ok "installed ~/.local/bin/muse-webapp"
        cp "$REPO_DIR/builtin-local/muse-popup" "$HOME/.local/bin/muse-popup"
        chmod +x "$HOME/.local/bin/muse-popup"
        ok "installed ~/.local/bin/muse-popup (P1 toggle, v0.2a)"
        if ! have google-chrome-stable; then
            need "google-chrome-stable not found — the Muse button needs Chrome: sudo pacman -S google-chrome"
        fi
        mkdir -p "$HOME/.config/noctalia/plugins/muse"
        cp -r "$REPO_DIR/builtin-local/noctalia/muse/." "$HOME/.config/noctalia/plugins/muse/"
        ok "Noctalia plugin files copied (muse)"
        if noctalia_msg plugins list 2>/dev/null | grep "jjoljjol/muse.*enabled" >/dev/null; then
            skip "Noctalia plugin jjoljjol/muse already enabled"
        elif noctalia_msg plugins enable jjoljjol/muse >/dev/null 2>&1; then
            ok "Noctalia plugin jjoljjol/muse enabled"
        else
            need "could not enable the Noctalia plugin — run: noctalia msg plugins enable jjoljjol/muse"
        fi
        if grep -q '"muse"' "$NOCTALIA_CFG" && grep -q '^\[widget\.muse\]' "$NOCTALIA_CFG"; then
            skip "Noctalia config already has the muse widget"
        else
            backup_file "$NOCTALIA_CFG"
            if python3 - "$NOCTALIA_CFG" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
lines = text.splitlines(keepends=True)
# Insert "muse" right after "builtinai" in the [bar.default] end array.
# If there is no "builtinai" entry, insert it first (same fallback as the
# builtinai edit). Fall back to the first end = [ line if there is no
# [bar.default] section.
in_default = False
saw_section = False
target = None
for i, line in enumerate(lines):
    s = line.strip()
    if s.startswith("[") and s.endswith("]"):
        in_default = (s == "[bar.default]")
        if in_default:
            saw_section = True
        continue
    if (in_default or not saw_section) and s.startswith("end") and "=" in s and "[" in s:
        target = i
        break
if target is None:
    print("no end = [ array found in noctalia config", file=sys.stderr)
    sys.exit(1)
line = lines[target]
if '"muse"' not in line:
    j = line.index("[")
    k = line.index("]", j)
    inner = line[j + 1:k]
    stripped = inner.strip()
    if not stripped:
        new_inner = ' "muse" '
    else:
        items = [p.strip() for p in stripped.split(",")]
        if '"builtinai"' in items:
            items.insert(items.index('"builtinai"') + 1, '"muse"')
        else:
            items.insert(0, '"muse"')
        new_inner = " " + ", ".join(items) + " "
    lines[target] = line[:j + 1] + new_inner + line[k:]
if "[widget.muse]" not in text:
    lines.append('\n[widget.muse]\ntype = "jjoljjol/muse:button"\n')
open(path, "w", encoding="utf-8").write("".join(lines))
PYEOF
            then
                if grep -q '"muse"' "$NOCTALIA_CFG" && grep -q '^\[widget\.muse\]' "$NOCTALIA_CFG"; then
                    ok "Noctalia config updated (muse widget added to the bar)"
                else
                    cp "$LAST_BACKUP" "$NOCTALIA_CFG"
                    need "Noctalia config edit did not take — backup restored; add the widget manually (see builtin-local/noctalia/README.md)"
                fi
            else
                cp "$LAST_BACKUP" "$NOCTALIA_CFG"
                need "Noctalia config edit failed — backup restored; add the widget manually (see builtin-local/noctalia/README.md)"
            fi
        fi
    fi
    if noctalia_msg config-reload >/dev/null 2>&1; then
        ok "Noctalia config reloaded"
    else
        need "could not reload Noctalia config — run: noctalia msg config-reload"
    fi
else
    skip "Noctalia not found (no noctalia binary or no ~/.config/noctalia/config.toml)"
fi
say ""

# --------------------------------------------------------- 6. waybar module
say "[6/8] Status bar — Waybar"
WAYBAR_CFG="$HOME/.config/waybar/config.jsonc"
WAYBAR_CSS="$HOME/.config/waybar/style.css"
if [ -f "$WAYBAR_CFG" ] || have waybar; then
    mkdir -p "$HOME/.config/waybar"
    cp "$REPO_DIR/builtin-local/waybar/builtinai-status.py" "$HOME/.config/waybar/builtinai-status.py"
    chmod +x "$HOME/.config/waybar/builtinai-status.py"
    ok "Waybar status script installed (~/.config/waybar/builtinai-status.py)"
    if [ ! -f "$WAYBAR_CFG" ]; then
        need "waybar is installed but ~/.config/waybar/config.jsonc is missing — see builtin-local/waybar/README.md"
    elif grep -q "custom/builtinai" "$WAYBAR_CFG"; then
        skip "Waybar config already has custom/builtinai"
    else
        backup_file "$WAYBAR_CFG"
        WAYBAR_CFG_BAK="$LAST_BACKUP"
        if python3 - "$WAYBAR_CFG" <<'PYEOF'
import json, re, sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
# Insert "custom/builtinai" as the first entry of modules-right.
m = re.search(r'"modules-right"\s*:\s*\[', text)
if not m:
    print("no modules-right array found", file=sys.stderr)
    sys.exit(1)
after = text[m.end():]
inner = after.lstrip()
if inner.startswith("]"):
    text = text[:m.end()] + '"custom/builtinai"' + text[m.end():]
else:
    text = text[:m.end()] + '"custom/builtinai", ' + text[m.end():]
# Append the module object before the final closing brace.
# The previous entry needs a comma separator (the file has none after the
# last entry); the new entry is last, so it gets no trailing comma.
idx = text.rfind("}")
if idx < 0:
    print("no closing brace found", file=sys.stderr)
    sys.exit(1)
head = text[:idx].rstrip()
if head and head[-1] not in "{,":
    head += ","
module = '''
  "custom/builtinai": {
    "format": "{}",
    "return-type": "json",
    "exec": "$HOME/.config/waybar/builtinai-status.py",
    "interval": 2,
    "on-click": "$HOME/.local/bin/os-agent-prompt",
    "tooltip": true
  }
'''
text = head + module + text[idx:]
# Validate: strip // comments outside strings, then parse as JSON.
out, in_str, esc, i = [], False, False, 0
while i < len(text):
    ch = text[i]
    if in_str:
        out.append(ch)
        if esc:
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == '"':
            in_str = False
        i += 1
        continue
    if ch == '"':
        in_str = True
        out.append(ch)
        i += 1
        continue
    if ch == "/" and i + 1 < len(text) and text[i + 1] == "/":
        while i < len(text) and text[i] != "\n":
            i += 1
        continue
    out.append(ch)
    i += 1
json.loads("".join(out))
open(path, "w", encoding="utf-8").write(text)
PYEOF
        then
            ok "Waybar config updated (custom/builtinai added, JSON validated)"
        else
            cp "$WAYBAR_CFG_BAK" "$WAYBAR_CFG"
            need "Waybar config edit failed — backup restored; add custom/builtinai manually (see builtin-local/waybar/README.md)"
        fi
    fi
    if [ -f "$WAYBAR_CSS" ]; then
        if grep -q "#custom-builtinai" "$WAYBAR_CSS"; then
            skip "Waybar style.css already has #custom-builtinai"
        else
            backup_file "$WAYBAR_CSS"
            cat "$REPO_DIR/builtin-local/waybar/style-snippet.css" >> "$WAYBAR_CSS"
            ok "Waybar style.css updated"
        fi
    fi
    if have pgrep && pgrep -x waybar >/dev/null 2>&1; then
        if pkill -SIGUSR2 -x waybar 2>/dev/null; then
            ok "Waybar reloaded (SIGUSR2)"
        else
            need "could not reload Waybar — restart it or run: pkill -SIGUSR2 -x waybar"
        fi
    else
        say "  (Waybar is not running right now — the module loads next time Waybar starts)"
    fi
else
    skip "Waybar not found (no waybar binary and no ~/.config/waybar/config.jsonc)"
fi
say ""

# ------------------------------------------------------ 7. hyprland binding
say "[7/8] Hyprland Super+A binding"
BINDS_LUA="$HOME/.config/hypr/config/binds.lua"
HYPR_CONF="$HOME/.config/hypr/hyprland.conf"
HYPR_LUA="$HOME/.config/hypr/hyprland.lua"
BIND_TARGET=""
BIND_LINE_LUA='hl.bind("SUPER + A", hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/os-agent-prompt"))'
if [ -f "$BINDS_LUA" ] && grep -q "os-agent-prompt" "$BINDS_LUA"; then
    skip "Super+A binding already present in binds.lua"
    BIND_TARGET="present"
elif [ -f "$HYPR_CONF" ] && grep -q "os-agent-prompt" "$HYPR_CONF"; then
    skip "Super+A binding already present in hyprland.conf"
    BIND_TARGET="present"
elif [ -f "$HYPR_LUA" ] && grep -q "os-agent-prompt" "$HYPR_LUA"; then
    skip "Super+A binding already present in hyprland.lua"
    BIND_TARGET="present"
elif [ -f "$BINDS_LUA" ]; then
    if grep -qF '" + A"' "$BINDS_LUA" || grep -qF "' + A'" "$BINDS_LUA"; then
        need "Super+A is already bound to something else in binds.lua — free it first, then add: $BIND_LINE_LUA"
    else
        backup_file "$BINDS_LUA"
        {
            printf '\n-- BuiltinAI (install.sh): local OS agent prompt.\n'
            printf '%s\n' "$BIND_LINE_LUA"
        } >> "$BINDS_LUA"
        ok "Super+A binding added to binds.lua"
        BIND_TARGET="$BINDS_LUA"
    fi
elif [ -f "$HYPR_CONF" ]; then
    if grep -qE 'SUPER, A(,|$)' "$HYPR_CONF"; then
        need "Super+A is already bound to something else in hyprland.conf — free it first, then add: bind = SUPER, A, exec, ~/.local/bin/os-agent-prompt"
    else
        backup_file "$HYPR_CONF"
        printf '\n# BuiltinAI (install.sh): local OS agent prompt.\nbind = SUPER, A, exec, ~/.local/bin/os-agent-prompt\n' >> "$HYPR_CONF"
        ok "Super+A binding added to hyprland.conf"
        BIND_TARGET="$HYPR_CONF"
    fi
elif [ -f "$HYPR_LUA" ]; then
    backup_file "$HYPR_LUA"
    {
        printf '\n-- BuiltinAI (install.sh): local OS agent prompt.\n'
        printf '%s\n' "$BIND_LINE_LUA"
    } >> "$HYPR_LUA"
    ok "Super+A binding added to hyprland.lua"
    BIND_TARGET="$HYPR_LUA"
else
    need "no Hyprland binds file found — add this line yourself: $BIND_LINE_LUA"
fi
if [ -n "$BIND_TARGET" ] && [ "$BIND_TARGET" != "present" ]; then
    if have hyprctl && hyprctl reload >/dev/null 2>&1; then
        ok "Hyprland config reloaded"
    else
        need "could not reload Hyprland — run: hyprctl reload"
    fi
fi
say ""

# --------------------------------------------------- 8. cloud brain (v0.2)
say "[8/8] Cloud brain — Antigravity (optional, off by default)"
CLOUD_CFG="$REPO_DIR/builtin-local/config.yaml"
if [ ! -f "$CLOUD_CFG" ]; then
    need "config.yaml missing — cloud-brain settings cannot be checked"
elif grep -q '^cloud_enabled:' "$CLOUD_CFG"; then
    skip "cloud-brain settings already in config.yaml"
else
    backup_file "$CLOUD_CFG"
    cat >> "$CLOUD_CFG" <<'EOF'

# Cloud brain (v0.2, Antigravity first). OFF by default: the local
# Ollama model stays the default brain. To opt in, set cloud_enabled
# to "true" and sign in once (run `agy` in a terminal, no arguments).
# The daemon never reads or stores the provider login — `agy` owns it.
cloud_enabled: "false"
cloud_provider: "antigravity"
# Per-provider model (empty = the provider CLI default). The CLI
# validates the name; credit use differs per model on paid accounts.
cloud_model_antigravity: ""
# Cloud-brain call records (one JSON line per call: provider, model,
# duration, success/failure). Rejected answers go to the
# cloud-brain/ subdirectory next to this file. Both are local-only.
cloud_log_path: "~/.local/share/os-agent/cloud-brain.jsonl"
EOF
    ok "cloud-brain settings added to config.yaml (cloud_enabled: \"false\" — opt-in off)"
fi
if have agy; then
    ok "agy found: $(agy --version 2>/dev/null | head -1)"
    # Login check: `agy models` is a metadata call (no quota). Over SSH
    # the login is NOT visible (the token lives in the desktop keyring),
    # so "not signed in" here does not mean the daemon cannot see it —
    # the daemon runs in the graphical session, where the login lives
    # (verified 2026-12-03: systemd-run --user agy models lists models).
    if agy models >/dev/null 2>&1; then
        ok "agy is signed in (login visible from this session)"
    else
        say "  (agy login not visible from this session — the daemon runs in the"
        say "   graphical session, where the login may still be visible."
        say "   Check with: python3 $REPO_DIR/builtin-local/os-agent.py --check)"
    fi
else
    say "  (agy not installed — cloud brain stays off; install from https://antigravity.google/cli/ to use it)"
fi
if grep -q '^cloud_enabled: *"true"' "$CLOUD_CFG" 2>/dev/null; then
    ok "cloud brain is ENABLED in config.yaml"
else
    skip "cloud brain is OFF by default (local Ollama stays the brain)"
fi
say ""

# ------------------------------------------------------------ summary
say "================================ summary ================================"
say "installed: $N_OK step(s), already present: $N_SKIP step(s)"
if [ "${#NEEDS_USER[@]}" -eq 0 ]; then
    say "Nothing needs you. Test it:"
else
    say "Still needs you (${#NEEDS_USER[@]}):"
    for item in "${NEEDS_USER[@]}"; do say "  - $item"; done
fi
say ""
say "How to test:"
say "  1. Press Super+A (or click the AI widget in the bar) and type a command,"
say "     e.g. \"워크스페이스 목록 보여줘\""
say "  2. systemctl --user status os-agent"
say "  3. python3 $REPO_DIR/builtin-local/os-agent.py --check"
say "  4. Click the Muse button in the bar (right of the AI button) — a dedicated Muse window opens"
say "  5. Cloud brain (optional): set cloud_enabled: \"true\" in builtin-local/config.yaml,"
say "     restart the daemon (systemctl --user restart os-agent), then Super+A a command —"
say "     the bar shows Antigravity while the cloud brain works"
say "Re-run ./install.sh any time — it skips what is already installed."
