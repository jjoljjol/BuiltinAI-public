-- BuiltinAI bar widget (Noctalia v5).
-- Reads ~/.local/share/os-agent/status.json every 2s and shows the daemon state.
-- Left click opens os-agent-prompt (declared in plugin.toml [widget.actions]).
--
-- States:
--   idle        glyph "sparkles",     text "AI"    (daemon waiting)
--   busy        glyph "loader-2",     text "AI…"   (a command is running)
--   unavailable glyph "alert-circle", text "AI !"  (no status file, stale file,
--                                                    or daemon reported a failure)
-- A status file older than 120 s counts as unavailable: the daemon writes
-- the file on every state change, so a stale file means it has died.

local STATUS_PATH = "~/.local/share/os-agent/status.json"
local STALE_SECONDS = 120

noctalia.setUpdateInterval(2000)

local function render(state, detail, last_result)
  if state == "busy" then
    barWidget.setGlyph("loader-2")
    barWidget.setText("AI…")
    barWidget.setTooltip("BuiltinAI — 실행 중…")
  elseif state == "idle" then
    barWidget.setGlyph("sparkles")
    barWidget.setText("AI")
    local tip = "BuiltinAI — 대기 중. 클릭하면 입력창이 열립니다."
    if last_result ~= nil and last_result ~= "" then
      tip = tip .. "\n마지막: " .. last_result
    end
    barWidget.setTooltip(tip)
  else
    barWidget.setGlyph("alert-circle")
    barWidget.setText("AI !")
    local tip = "BuiltinAI 데몬이 실행 중이 아닙니다. systemctl --user start os-agent"
    if detail ~= nil and detail ~= "" then
      tip = tip .. "\n" .. detail
    end
    barWidget.setTooltip(tip)
  end
end

function update()
  noctalia.setUpdateInterval(2000)
  local path = noctalia.expandPath(STATUS_PATH)
  local info = noctalia.fileInfo(path)
  if info == nil then
    render("unavailable", "status.json 없음", nil)
    return
  end
  local age = os.time() - (info.mtime or 0)
  local raw = noctalia.readFile(path)
  if raw == nil then
    render("unavailable", "status.json 읽기 실패", nil)
    return
  end
  local ok, status = pcall(noctalia.json.decode, raw)
  if not ok or type(status) ~= "table" then
    render("unavailable", "status.json 파싱 실패", nil)
    return
  end
  if age > STALE_SECONDS then
    render("unavailable", "status.json이 오래됨 (데몬 중단 가능)", status.last_result)
    return
  end
  render(status.state or "unavailable", status.detail or "", status.last_result or "")
end

-- Show something immediately on load, before the first tick.
render("unavailable", "불러오는 중…", nil)
