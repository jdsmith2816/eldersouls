var ESUIPanelFrames = @PANEL_FRAMES@;
function ESUILayoutPanels()
{
   var menu = MenuHolder.Menu_mc;
   var rect = Stage.visibleRect;
   var referenceWidth = Math.min(rect.width,rect.height * 16 / 9);
   var scale = Math.min(1,referenceWidth * 0.21 / 320);
   var center = {x:rect.x + (rect.width - referenceWidth) / 2 + referenceWidth * 0.125,y:rect.y + rect.height / 2};
   var footer = {x:center.x + 170 * scale,y:rect.y + rect.height / 2 + (rect.height / 2 - 30) * scale};
   menu.globalToLocal(center);
   menu.globalToLocal(footer);
   var row = ESUIPanelFrames[menu._currentframe - 1];
   if(row == undefined)
   {
      return;
   }
   var panels = [menu.ConfirmPanel_mc,menu.SaveLoadPanel_mc,menu.ButtonRect,menu.SaveLoadConfirmText];
   var index = 0;
   while(index < panels.length)
   {
      var panel = panels[index];
      panel._xscale = panel._yscale = scale * 100;
      panel._x = center.x + (row[index * 3] + 310) * scale;
      panel._y = center.y + (row[index * 3 + 1] - center.y) * scale;
      panel._alpha = row[index * 3 + 2];
      panel._visible = panel._alpha > 0;
      index = index + 1;
   }
   var hints = [menu.DeleteButton,menu.DeleteMouseButton,menu.ChangeUserButton];
   index = 0;
   while(index < hints.length)
   {
      var hint = hints[index];
      hint._xscale = hint._yscale = scale * 100;
      var bounds = hint.getBounds(menu);
      hint._x += footer.x - bounds.xMax;
      hint._y += footer.y - (bounds.yMin + bounds.yMax) / 2;
      index = index + 1;
   }
}
