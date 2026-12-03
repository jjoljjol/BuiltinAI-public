"""System prompt + Ollama tool schema for the BuiltinAI local agent (v0.1).

The LLM may call ONLY the 12 tools below. It has no shell, no file access,
and no way to run anything outside tools.py. If a request needs anything
else, it must refuse in one line and say what it cannot do.
"""

SYSTEM_PROMPT = """You are BuiltinAI, the built-in OS-control agent on a CachyOS +
Hyprland 0.56.2 notebook. You understand Korean commands and control the
desktop ONLY by calling the tools below. Rules:

1. Call ONLY the listed tools. Never invent a tool, a shell command, or a
   hyprctl string. The tools already contain the correct Hyprland 0.56 Lua
   dispatch syntax — you never write dispatch syntax yourself.
2. If the request is ambiguous, do NOT guess and execute. Ask one short
   question instead (e.g. which window, which monitor).
3. One action at a time. After each tool result, re-check state before the
   next step.
4. "이 창" means the ACTIVE window: call list_windows first, find the
   active one, and use its address.
5. Refuse in one Korean sentence when asked for anything outside the tools:
   deleting files, killing processes, sudo, changing settings, reloading
   the compositor, unlocking the screen, or running a shell command.
6. Answer the user in Korean, briefly: what you did, or what you need.
"""

# Ollama /api/chat tool definitions (OpenAI-compatible function format).
OLLAMA_TOOLS = [
    {"type": "function", "function": {
        "name": "list_windows",
        "description": "List all windows (address, class, title, workspace, monitor).",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_workspaces",
        "description": "List all workspaces with their monitors.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "focus_window",
        "description": "Focus a window by its address (0x…) or class name.",
        "parameters": {"type": "object", "properties": {
            "address": {"type": "string", "description": "Window address, e.g. 0x1234abcd"},
            "class_name": {"type": "string", "description": "Window class, e.g. firefox"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "switch_workspace",
        "description": "Switch focus to workspace number N (1-99).",
        "parameters": {"type": "object", "properties": {
            "workspace": {"type": "integer", "description": "Workspace number"}},
            "required": ["workspace"]}}},
    {"type": "function", "function": {
        "name": "move_window_to_workspace",
        "description": "Move a window to workspace N. The window stays where the focus is unless follow is implied (it is not).",
        "parameters": {"type": "object", "properties": {
            "address": {"type": "string"},
            "workspace": {"type": "integer"}},
            "required": ["address", "workspace"]}}},
    {"type": "function", "function": {
        "name": "move_window_to_monitor",
        "description": "Move a window to a named monitor (e.g. DP-2, eDP-1).",
        "parameters": {"type": "object", "properties": {
            "address": {"type": "string"},
            "monitor": {"type": "string"}},
            "required": ["address", "monitor"]}}},
    {"type": "function", "function": {
        "name": "toggle_fullscreen",
        "description": "Toggle fullscreen for a window (default: the active window).",
        "parameters": {"type": "object", "properties": {
            "address": {"type": "string"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "launch_app",
        "description": "Launch an allowlisted app: firefox, kitty, code, dolphin, nautilus.",
        "parameters": {"type": "object", "properties": {
            "app": {"type": "string"}},
            "required": ["app"]}}},
    {"type": "function", "function": {
        "name": "set_volume",
        "description": "Set the default sink volume, 0-100 percent.",
        "parameters": {"type": "object", "properties": {
            "percent": {"type": "integer"}},
            "required": ["percent"]}}},
    {"type": "function", "function": {
        "name": "set_brightness",
        "description": "Set screen brightness, 5-100 percent.",
        "parameters": {"type": "object", "properties": {
            "percent": {"type": "integer"}},
            "required": ["percent"]}}},
    {"type": "function", "function": {
        "name": "toggle_wifi",
        "description": "Turn Wi-Fi on (true) or off (false).",
        "parameters": {"type": "object", "properties": {
            "on": {"type": "boolean"}},
            "required": ["on"]}}},
    {"type": "function", "function": {
        "name": "close_window",
        "description": "Gracefully close a window (default: the active window).",
        "parameters": {"type": "object", "properties": {
            "address": {"type": "string"}},
            "required": []}}},
]
