function ESUILayoutMenu()
{
   var menu = MenuHolder.Menu_mc;
   var holder = menu.MainListHolder;
   var list = holder.List_mc;
   if(list == undefined || list.entryList.length == 0)
   {
      return;
   }
   var rect = Stage.visibleRect;
   var safe = Stage.safeRect;
   var marginX = safe == undefined ? 0 : safe.x;
   var marginY = safe == undefined ? 0 : safe.y;
   var left = {x:rect.x + Math.max(marginX,rect.width * @LEFT@),y:rect.y + Math.max(marginY,rect.height * @TOP@)};
   var right = {x:Math.min(rect.x + rect.width - marginX,rect.x + rect.width * (@LEFT@ + @WIDTH@)),y:Math.min(rect.y + rect.height - marginY,rect.y + rect.height * (@TOP@ + @HEIGHT@))};
   if(menu.currentState != "Main")
   {
      left = {x:rect.x + Math.max(marginX,rect.width * 0.35),y:rect.y + Math.max(marginY,rect.height * 0.77)};
      right = {x:Math.min(rect.x + rect.width - marginX,rect.x + rect.width * 0.65),y:Math.min(rect.y + rect.height - marginY,rect.y + rect.height * 0.97)};
   }
   holder._parent.globalToLocal(left);
   holder._parent.globalToLocal(right);
   var minX = 100000;
   var minY = 100000;
   var maxX = -100000;
   var maxY = -100000;
   var index = 0;
   while(index < list.maxEntries)
   {
      var entry = list.GetClipByIndex(index);
      if(entry._visible && entry.itemIndex != undefined)
      {
         var field = entry.textField;
         var format = field.getTextFormat();
         if(format.align != "center")
         {
            format.align = "center";
            field.setTextFormat(format);
         }
         var entryScale = entry._xscale / 100;
         entry._x = 100 - (field._x + field._width / 2) * entryScale;
         var bounds = entry.getBounds(holder);
         minX = Math.min(minX,entry._x + field._x * entryScale);
         minY = Math.min(minY,bounds.yMin);
         maxX = Math.max(maxX,entry._x + (field._x + field._width) * entryScale);
         maxY = Math.max(maxY,bounds.yMax);
      }
      index = index + 1;
   }
   if(maxX <= minX || maxY <= minY)
   {
      return;
   }
   var scale = Math.min(1,Math.min((right.x - left.x) / (maxX - minX),(right.y - left.y) / (maxY - minY)));
   holder._xscale = holder._yscale = scale * 100;
   holder._x = (left.x + right.x - (minX + maxX) * scale) / 2;
   holder._y = (left.y + right.y - (minY + maxY) * scale) / 2;
}
