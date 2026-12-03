-- Muse bar button (Noctalia v5).
-- Static launcher: click opens the Muse web app in its own Chrome window.
-- (Action declared in plugin.toml [widget.actions].)

noctalia.setUpdateInterval(60000)

local function render()
  barWidget.setGlyph("message-circle")
  barWidget.setText("Muse")
  barWidget.setTooltip("Muse — 클릭하면 Muse 웹앱 창이 열립니다.")
end

function update()
  render()
end

-- Show immediately on load, before the first tick.
render()
