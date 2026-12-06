function ESUILayoutInPlace()
{
   var menu = MenuHolder.Menu_mc;
   var open = menu.currentState != "Main";
   menu.MainListHolder._alpha = open ? 25 : 100;
   if(menu.ESUIPageBacking == undefined)
   {
      menu.createEmptyMovieClip("ESUIPageBacking",-16384);
      menu.ESUIPageBacking.enabled = false;
      menu.ESUIPageBacking.tabEnabled = false;
   }
   var backing = menu.ESUIPageBacking;
   backing._visible = open;
   if(!open)
   {
      return;
   }
   var rect = Stage.visibleRect;
   var center = {x:rect.x + rect.width / 2,y:rect.y + rect.height * 0.75};
   menu.globalToLocal(center);
   var row = ESUIPanelFrames[menu._currentframe - 1];
   var panels = [menu.ConfirmPanel_mc,menu.SaveLoadPanel_mc,menu.ButtonRect,menu.SaveLoadConfirmText];
   var index = 0;
   while(index < 2)
   {
      if(panels[index].ESUINativeBacking == undefined)
      {
         var empty = panels[index].createEmptyMovieClip("ESUINativeBacking",-16383);
         empty.enabled = empty.tabEnabled = false;
      }
      index = index + 1;
   }
   var minX = 100000;
   var minY = 100000;
   var maxX = -100000;
   var maxY = -100000;
   index = 0;
   while(index < panels.length)
   {
      var panel = panels[index];
      panel._xscale = panel._yscale = 100;
      panel._x = row[index * 3] + 310;
      panel._y = row[index * 3 + 1];
      if(panel._visible)
      {
         var bounds = panel.getBounds(panel);
         minX = Math.min(minX,panel._x + bounds.xMin);
         minY = Math.min(minY,panel._y + bounds.yMin);
         maxX = Math.max(maxX,panel._x + bounds.xMax);
         maxY = Math.max(maxY,panel._y + bounds.yMax);
      }
      index = index + 1;
   }
   backing._visible = maxX > minX && maxY > minY;
   if(!backing._visible)
   {
      return;
   }
   var scale = Math.min(1,Math.min(448 / (maxX - minX),rect.height * 0.6 / (maxY - minY)));
   var left = center.x - (maxX - minX) * scale / 2;
   var top = center.y - 24 - (maxY - minY) * scale;
   index = 0;
   while(index < panels.length)
   {
      panels[index]._x = left + (panels[index]._x - minX) * scale;
      panels[index]._y = top + (panels[index]._y - minY) * scale;
      panels[index]._xscale = panels[index]._yscale = scale * 100;
      index = index + 1;
   }
   backing.clear();
   backing.beginFill(0,35);
   backing.moveTo(left - 16,top - 16);
   backing.lineTo(center.x * 2 - left + 16,top - 16);
   backing.lineTo(center.x * 2 - left + 16,center.y);
   backing.lineTo(left - 16,center.y);
   backing.endFill();
   var hints = [menu.DeleteButton,menu.DeleteMouseButton,menu.ChangeUserButton];
   index = 0;
   while(index < hints.length)
   {
      var hint = hints[index];
      hint._xscale = hint._yscale = scale * 100;
      var bounds = hint.getBounds(hint);
      hint._x = center.x - (bounds.xMin + bounds.xMax) * scale / 2;
      hint._y = center.y - 10 - (bounds.yMin + bounds.yMax) * scale / 2;
      index = index + 1;
   }
}
