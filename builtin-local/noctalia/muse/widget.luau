-- Muse bar button (Noctalia v5).
-- Popup toggle (P1, v0.2a): click shows a floating Muse window below the
-- bar; click again hides it back into the Hyprland scratchpad.
-- (Action declared in plugin.toml [widget.actions]: muse-popup.)

noctalia.setUpdateInterval(60000)

local function render()
  barWidget.setGlyph("message-circle")
  barWidget.setText("Muse")
  barWidget.setTooltip("Muse — 클릭하면 바 아래에 팝업 창이 뜨고, 다시 클릭하면 사라집니다.")
end

function update()
  render()
end

-- Show immediately on load, before the first tick.
render()
