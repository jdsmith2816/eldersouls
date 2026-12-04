function ESUILayoutSplash()
{
   var rect = Stage.visibleRect;
   if(rect == undefined || rect.width <= 0 || rect.height <= 0)
   {
      rect = {x:0,y:0,width:1280,height:720};
   }
   var scale = Math.min(rect.width / 1280,rect.height / 720);
   ESUISplash._xscale = ESUISplash._yscale = scale * 100;
   ESUISplash._x = rect.x + (rect.width - 1280 * scale) / 2;
   ESUISplash._y = rect.y + (rect.height - 720 * scale) / 2;
   ESUIBlack.clear();
   ESUIBlack.beginFill(0,100);
   ESUIBlack.moveTo(rect.x,rect.y);
   ESUIBlack.lineTo(rect.x + rect.width,rect.y);
   ESUIBlack.lineTo(rect.x + rect.width,rect.y + rect.height);
   ESUIBlack.lineTo(rect.x,rect.y + rect.height);
   ESUIBlack.lineTo(rect.x,rect.y);
   ESUIBlack.endFill();
}
ESUIBlack.enabled = false;
ESUISplash.enabled = false;
onResize = function()
{
   ESUILayoutSplash();
};
Stage.addListener(this);
ESUILayoutSplash();
