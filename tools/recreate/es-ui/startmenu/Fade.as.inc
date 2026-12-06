function ESMenuReady()
{
   if(ESUIFadeStarted == undefined)
   {
      ESUIFadeStarted = getTimer();
   }
}
function ESMenuPending()
{
   if(ESUIFadeStarted == undefined)
   {
      ESUIReadyTimeout = Math.max(ESUIReadyTimeout,120000);
   }
}
function ESUIFade()
{
   if(ESUIFadeOverlay == undefined)
   {
      return;
   }
   if(ESUIFadeStarted == undefined && getTimer() - ESUIFadeMovieStarted >= ESUIReadyTimeout)
   {
      ESMenuReady();
   }
   var elapsed = getTimer() - ESUIFadeStarted;
   var alpha = ESUIFadeStarted == undefined ? 100 : 100 * Math.min(1,Math.max(0,1 - (elapsed - @HOLD_MS@) / @FADE_MS@));
   if(alpha <= 0)
   {
      ESUIFadeOverlay.removeMovieClip();
      return;
   }
   var rect = Stage.visibleRect;
   ESUIFadeOverlay.clear();
   ESUIFadeOverlay.beginFill(0,100);
   ESUIFadeOverlay.moveTo(rect.x,rect.y);
   ESUIFadeOverlay.lineTo(rect.x + rect.width,rect.y);
   ESUIFadeOverlay.lineTo(rect.x + rect.width,rect.y + rect.height);
   ESUIFadeOverlay.lineTo(rect.x,rect.y + rect.height);
   ESUIFadeOverlay.lineTo(rect.x,rect.y);
   ESUIFadeOverlay.endFill();
   ESUIFadeOverlay._alpha = alpha;
}
var ESUIFadeMovieStarted = getTimer();
var ESUIFadeStarted = @START@;
var ESUIReadyTimeout = @READY_TIMEOUT_MS@;
createEmptyMovieClip("ESUIFadeOverlay",1048000);
ESUIFadeOverlay.enabled = false;
ESUIFadeOverlay.tabEnabled = false;
ESUIFade();
