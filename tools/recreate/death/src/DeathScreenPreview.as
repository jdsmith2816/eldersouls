flash.external.ExternalInterface.addCallback("setLayer", this, setLayer);
flash.external.ExternalInterface.addCallback("clear", this, clear);
flash.external.ExternalInterface.addCallback("resize", this, resize);
var previewScene:MovieClip = this.createEmptyMovieClip("previewScene", 0);
function resizePreview(width:Number, height:Number):Void {
    previewScene.clear();
    previewScene.beginFill(0x345678, 100);
    previewScene.moveTo(0, 0);
    previewScene.lineTo(width, 0);
    previewScene.lineTo(width, height);
    previewScene.lineTo(0, height);
    previewScene.lineTo(0, 0);
    previewScene.endFill();
}
var previewStageListener:Object = {};
previewStageListener.onResize = function():Void {
    resizePreview(Stage.width, Stage.height);
};
Stage.addListener(previewStageListener);
resizePreview(Stage.width, Stage.height);
