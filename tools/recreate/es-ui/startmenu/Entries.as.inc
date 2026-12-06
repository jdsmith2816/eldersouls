function ESUIFilterEntries()
{
   var list = MenuHolder.Menu_mc.MainList;
   if(list == undefined)
   {
      return;
   }
   var index = 0;
   while(index < list.entryList.length)
   {
      var item = list.entryList[index];
      if(item.index == StartMenu.CREATION_CLUB_INDEX && item.disabled)
      {
         var selected = list.selectedIndex;
         list.entryList.splice(index,1);
         list.InvalidateData();
         if(selected > index)
         {
            list.selectedIndex = selected - 1;
         }
      }
      else
      {
         index = index + 1;
      }
   }
}
