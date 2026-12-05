stop();
Stage.scaleMode = "noScale";
Stage.align = "TL";
var viewportWidth:Number = Stage.width;
var viewportHeight:Number = Stage.height;
var title:MovieClip = this.createEmptyMovieClip("youDied", 1);
var art:MovieClip = title.attachMovie("ESDeathLettering", "art", 1);
title.blendMode = "add";
var black:MovieClip = this.createEmptyMovieClip("black", 2);
var layerNames:Array = ["youDied", "black"];
var layers:Object = {
    youDied: {clip:title, pending:false},
    black: {clip:black, pending:false}
};
var readyPending:Boolean = true;

function notify(name:String, args:Array):Void {
    var params:Array = [name, 0].concat(args);
    flash.external.ExternalInterface.call.apply(null, params);
}

function resize(width:Number, height:Number):Void {
    if (width > 0 && height > 0) {
        viewportWidth = width;
        viewportHeight = height;
    }
    var scale:Number = viewportHeight / 720;
    if (art != undefined) {
        art._width = ES_DEATH_ART_WIDTH * scale;
        art._height = ES_DEATH_ART_HEIGHT * scale;
        title._x = viewportWidth / 2 - art._width / 2;
        title._y = viewportHeight / 2 - art._height * (511.5 / 1024);
    }
    black.clear();
    black.beginFill(0, 100);
    black.moveTo(-1, -1);
    black.lineTo(viewportWidth + 1, -1);
    black.lineTo(viewportWidth + 1, viewportHeight + 1);
    black.lineTo(-1, viewportHeight + 1);
    black.lineTo(-1, -1);
    black.endFill();
}

function setLayer(name:String, alpha:Number, durationMs:Number, requestId:Number):Void {
    var layer:Object = layers[name];
    if (layer == undefined || isNaN(alpha) || isNaN(durationMs)) {
        notify("DeathScreenError", ["Invalid layer request"]);
        return;
    }
    layer.from = layer.clip._alpha;
    layer.to = Math.max(0, Math.min(1, alpha)) * 100;
    layer.started = getTimer();
    layer.duration = Math.max(0, durationMs);
    layer.requestId = requestId;
    layer.pending = true;
}

function clear():Void {
    for (var i:Number = 0; i < layerNames.length; i++) {
        var layer:Object = layers[layerNames[i]];
        layer.pending = false;
        layer.clip._alpha = 0;
    }
}

this.onEnterFrame = function():Void {
    var now:Number = getTimer();
    if (readyPending) {
        readyPending = false;
        if (art == undefined || art._width <= 0 || art._height <= 0) {
            notify("DeathScreenError", ["Embedded lettering initialization failed"]);
        } else {
            notify("DeathScreenReady", []);
        }
    }
    for (var i:Number = 0; i < layerNames.length; i++) {
        var name:String = layerNames[i];
        var layer:Object = layers[name];
        if (layer.pending) {
            var elapsed:Number = now - layer.started;
            if (layer.duration == 0 || elapsed >= layer.duration) {
                layer.clip._alpha = layer.to;
                layer.pending = false;
                notify("DeathScreenLayerDone", [name, layer.to / 100, layer.requestId]);
            } else {
                layer.clip._alpha = layer.from + (layer.to - layer.from) * elapsed / layer.duration;
            }
        }
    }
};
var stageListener:Object = {};
stageListener.onResize = function():Void {
    resize(Stage.width, Stage.height);
};
Stage.addListener(stageListener);
clear();
resize(viewportWidth, viewportHeight);
