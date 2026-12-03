// Elder Souls Classic dialogue menu.
_global.gfxExtensions = true;
Stage.scaleMode = "noScale";
Stage.align = "TL";
stop();
var DialogueMenu_mc = createEmptyMovieClip("DialogueMenu_mc", 1);
var menu = DialogueMenu_mc;
menu.entries = [];
menu.selectedIndex = -1;
menu.firstVisible = 0;
menu.lastVisible = -1;
menu.menuState = "greeting";
menu.readyAt = 2147483647;
menu.platform = 0;
menu.buttonMapping = [];
menu.requestID = 0;
menu.cfgStatus = "loading";
menu.cfg = {
    font:"Default", subtitle_font_size:20, subtitle_font_color:0xFFFFFF,
    subtitle_font_alpha:100, subtitle_dropshadow:false,
    speaker_font_size:24, speaker_font_color:0xFFFFFF, speaker_font_alpha:100,
    speaker_text_pos_x:0, speaker_text_pos_y:-25, speaker_text_width:200,
    speaker_text_vertical:false, speaker_name_enable:false, speaker_name_dropshadow:false,
    exitbutton_font_size:20, exitbutton_font_color:0xFFFFFF, exitbutton_font_alpha:100,
    exitbutton_enable:false, bulleted_topics:false, topiclist_dropshadow:false,
    newtopic_selected_font_size:24, newtopic_selected_font_color:0x00AA7F,
    newtopic_selected_font_alpha:100, newtopic_unselected_font_size:24,
    newtopic_unselected_font_color:0xFFFFFF, newtopic_unselected_font_alpha:100,
    oldtopic_selected_font_size:24, oldtopic_selected_font_color:0x00AA7F,
    oldtopic_selected_font_alpha:100, oldtopic_unselected_font_size:24,
    oldtopic_unselected_font_color:0xA0A0A0, oldtopic_unselected_font_alpha:100,
    topiclist_font_size:24, topiclist_font_color:0xFFFFFF, topiclist_font_alpha:100,
    topiclist_pos_x:20, topiclist_pos_y:-27, topiclist_width:600,
    clock_enable:false, clock_font_size:20, clock_font_color:0xFFFFFF, clock_font_alpha:100
};
menu.trim = function(s) {
    while (s.length && (s.charCodeAt(0) <= 32 || s.charCodeAt(0) == 65279)) s = s.substr(1);
    while (s.length && s.charCodeAt(s.length-1) <= 32) s = s.substr(0, s.length-1);
    return s;
};
menu.parseConfig = function(text) {
    if (text == undefined) { this.cfgStatus = "missing"; return; }
    // GFx normally decodes the BOM. Also accept byte-preserving UTF-16LE loaders.
    if (text.charCodeAt(0) == 255 && text.charCodeAt(1) == 254) text = text.substr(2);
    if (text.indexOf(String.fromCharCode(0)) >= 0) {
        var decoded = "";
        for (var b=0; b+1<text.length; b+=2) decoded += String.fromCharCode(text.charCodeAt(b) + 256*text.charCodeAt(b+1));
        text = decoded;
    }
    var lines = text.split("\n");
    for (var i=0; i<lines.length; i++) {
        var line = this.trim(lines[i].split("#")[0]);
        var separator = line.indexOf("=");
        if (separator < 0) continue;
        var key = this.trim(line.substr(0,separator));
        var value = this.trim(line.substr(separator+1));
        var base = this.cfg[key];
        if (base == undefined) continue;
        if (typeof(base) == "boolean") {
            if (value == "true" || value == "false") this.cfg[key] = value == "true";
        } else if (typeof(base) == "number") {
            var number = Number(value);
            if (value == "" || isNaN(number) || !isFinite(number)) continue;
            if (key.indexOf("_size") >= 0 && (number < 8 || number > 96)) continue;
            if (key.indexOf("_width") >= 0 && (number < 40 || number > 1280)) continue;
            if (key.indexOf("_alpha") >= 0 && (number < 0 || number > 200)) continue;
            if (key.indexOf("_color") >= 0 && (number < 0 || number > 0xFFFFFF)) continue;
            this.cfg[key] = number;
        } else if (key == "font" && value == "Default") this.cfg[key] = value;
    }
    this.cfgStatus = "loaded";
    this.layout();
    this.render();
};
menu.send = function(name, args) {
    var payload = [name, this.requestID++].concat(args);
    flash.external.ExternalInterface.call.apply(null, payload);
};
menu.makeText = function(parent, name, depth) {
    parent.createTextField(name,depth,0,0,100,30);
    var t = parent[name];
    t.selectable = false;
    t.multiline = true;
    t.wordWrap = true;
    t.autoSize = "left";
    t.embedFonts = false;
    return t;
};
menu.style = function(t, prefix, shadow) {
    var fmt = new TextFormat();
    fmt.font = "$EverywhereFont";
    fmt.size = this.cfg[prefix+"_font_size"];
    fmt.color = this.cfg[prefix+"_font_color"];
    fmt.bold = this.cfg[prefix+"_font_alpha"] > 100;
    t.setNewTextFormat(fmt);
    t.setTextFormat(fmt);
    t._alpha = Math.min(100,this.cfg[prefix+"_font_alpha"]);
    t.filters = shadow ? [new flash.filters.DropShadowFilter(2,45,0,1,4,4,2,1)] : [];
};
menu.TopicListHolder = menu.createEmptyMovieClip("TopicListHolder",10);
menu.TopicList = menu.TopicListHolder.createEmptyMovieClip("List_mc",1);
menu.SubtitleText = menu.makeText(menu,"SubtitleText",20);
menu.SpeakerName = menu.makeText(menu,"SpeakerName",21);
menu.ExitButton = menu.createEmptyMovieClip("ExitButton",22);
menu.makeText(menu.ExitButton,"label",1);
menu.Clock = menu.makeText(menu,"Clock",23);
menu.ScrollUp = menu.makeText(menu,"ScrollUp",24);
menu.ScrollDown = menu.makeText(menu,"ScrollDown",25);
menu.ExitButton.onRelease = function() { _root.DialogueMenu_mc.onCancelPress(); };
menu.layout = function() {
    var c = this.cfg;
    this.TopicListHolder._x = Math.max(20,Math.min(640 + 6.4*c.topiclist_pos_x,1260-c.topiclist_width));
    this.TopicListHolder._y = 360 - 3.6*c.topiclist_pos_y;
    this.listHeight = Math.max(40,690-this.TopicListHolder._y);
    this.SubtitleText._x = 140;
    this.SubtitleText._y = Math.max(40,this.TopicListHolder._y-120);
    this.SubtitleText._width = 1000;
    this.style(this.SubtitleText,"subtitle",c.subtitle_dropshadow);
    this.SpeakerName._x = 640+6.4*c.speaker_text_pos_x-c.speaker_text_width/2;
    this.SpeakerName._y = 360-3.6*c.speaker_text_pos_y;
    this.SpeakerName._width = c.speaker_text_width;
    this.SpeakerName._rotation = c.speaker_text_vertical ? -90 : 0;
    this.SpeakerName._visible = c.speaker_name_enable && this.menuState != "closed";
    this.style(this.SpeakerName,"speaker",c.speaker_name_dropshadow);
    this.ExitButton._x = 1080;
    this.ExitButton._y = 680;
    this.ExitButton.label._width = 190;
    this.ExitButton.label.text = this.platform == 0 ? "Tab - Exit" : "B - Exit";
    this.style(this.ExitButton.label,"exitbutton",false);
    this.ExitButton._visible = c.exitbutton_enable && !this.hideExit && this.menuState != "closed";
    this.Clock._x = 1110;
    this.Clock._y = 25;
    this.Clock._width = 160;
    this.style(this.Clock,"clock",false);
    this.ScrollUp._x = this.TopicListHolder._x-25;
    this.ScrollUp._y = this.TopicListHolder._y;
    this.ScrollUp.text = "^";
    this.ScrollDown._x = this.TopicListHolder._x-25;
    this.ScrollDown._y = this.TopicListHolder._y+this.listHeight-25;
    this.ScrollDown.text = "v";
    this.style(this.ScrollUp,"topiclist",false);
    this.style(this.ScrollDown,"topiclist",false);
};
menu.rowHeight = function(index) {
    var entry = this.entries[index];
    var prefix = this.menuState == "clicked" ? "topiclist" : (entry.topicIsNew ? "newtopic" : "oldtopic") + (index == this.selectedIndex ? "_selected" : "_unselected");
    var t = this.measure;
    if (t == undefined) { t = this.makeText(this,"measure",99); this.measure = t; t._visible = false; }
    t._width = this.cfg.topiclist_width;
    this.style(t,prefix,this.cfg.topiclist_dropshadow);
    t.text = (this.cfg.bulleted_topics ? "\u2022 " : "") + entry.text;
    return Math.max(this.cfg[prefix+"_font_size"]+8,t.textHeight+8);
};
menu.render = function() {
    for (var old in this.TopicList) {
        if (typeof(this.TopicList[old]) == "movieclip") this.TopicList[old].removeMovieClip();
    }
    var show = this.menuState == "list" || this.menuState == "clicked";
    this.TopicListHolder._visible = show;
    this.lastVisible = this.firstVisible-1;
    var y = 0;
    for (var i=this.firstVisible; show && i<this.entries.length; i++) {
        if (this.menuState == "clicked" && i != this.selectedIndex) continue;
        var h = this.rowHeight(i);
        if (y+h > this.listHeight && y > 0) break;
        var row = this.TopicList.createEmptyMovieClip("row"+i,i+1);
        row.itemIndex = i;
        row._y = y;
        var t = this.makeText(row,"textField",1);
        t._width = this.cfg.topiclist_width;
        var e = this.entries[i];
        var p = this.menuState == "clicked" ? "topiclist" : (e.topicIsNew ? "newtopic" : "oldtopic")+(i == this.selectedIndex ? "_selected" : "_unselected");
        this.style(t,p,this.cfg.topiclist_dropshadow);
        t.text = (this.cfg.bulleted_topics ? "\u2022 " : "")+e.text;
        // Very tall topics scroll within their own field rather than drawing outside the viewport.
        if (h > this.listHeight) { t.autoSize = "none"; t._height = this.listHeight; }
        row.beginFill(0,0);
        row.moveTo(0,0); row.lineTo(this.cfg.topiclist_width,0);
        row.lineTo(this.cfg.topiclist_width,Math.min(h,this.listHeight));
        row.lineTo(0,Math.min(h,this.listHeight)); row.endFill();
        row.onRelease = function() { var m=_root.DialogueMenu_mc; m.select(this.itemIndex); m.activate(); };
        y += h;
        this.lastVisible = i;
    }
    this.ScrollUp._visible = this.menuState == "list" && this.firstVisible > 0;
    this.ScrollDown._visible = this.menuState == "list" && this.lastVisible < this.entries.length-1;
};
menu.select = function(index) {
    if (this.menuState != "list" || !this.entries.length) return;
    index = Math.max(0,Math.min(this.entries.length-1,index));
    if (this.selectedIndex == index) return;
    this.selectedIndex = index;
    if (index < this.firstVisible) this.firstVisible = index;
    // Fit the selected row; do not move the viewport while it is already visible.
    var height = 0;
    for (var j=this.firstVisible; j<=index; j++) height += this.rowHeight(j);
    while (height > this.listHeight && this.firstVisible < index) {
        height -= this.rowHeight(this.firstVisible);
        this.firstVisible++;
    }
    this.render();
};
menu.PopulateDialogueList = function() {
    this.entries = [];
    var lastTopic = arguments[arguments.length-1];
    for (var i=0; i+2<arguments.length-1; i+=3) {
        this.entries.push({text:String(arguments[i]),topicIsNew:Boolean(arguments[i+1]),topicIndex:arguments[i+2]});
    }
    this.selectedIndex = this.entries.length ? 0 : -1;
    for (var j=0; j<this.entries.length; j++) if (this.entries[j].topicIndex == lastTopic) this.selectedIndex = j;
    this.firstVisible = Math.max(0,this.selectedIndex);
    this.render();
};
menu.ShowDialogueList = function(newList, hideExit) {
    if (this.menuState == "closed") return;
    this.menuState = this.entries.length ? "list" : "greeting";
    this.hideExit = hideExit;
    this.layout();
    this.render();
};
menu.ShowDialogueText = function(text) { this.SubtitleText.text = text; };
menu.HideDialogueText = function() { this.SubtitleText.text = ""; };
menu.SetSpeakerName = function(name) { this.SpeakerName.text = name; };
menu.NotifyVoiceReady = function() { this.readyAt = getTimer()+750; };
menu.activate = function() {
    if (this.menuState == "closed" || getTimer() < this.readyAt) return;
    if (this.menuState == "list" && this.selectedIndex >= 0) {
        this.menuState = "clicked";
        this.firstVisible = this.selectedIndex;
        this.send("TopicClicked",[this.entries[this.selectedIndex].topicIndex]);
        this.render();
    } else this.send("SkipText",[]);
    this.readyAt = 2147483647;
};
menu.StartHideMenu = function() {
    if (this.menuState == "closed") return;
    this.menuState = "closed";
    this._visible = false;
    this.send("CloseMenu",[]);
    this.send("FadeDone",[]);
};
menu.onCancelPress = function() {
    if (this.menuState == "greeting") this.activate();
    else this.StartHideMenu();
};
menu.SetButtonMapping = function(mapping) { this.buttonMapping = mapping; };
menu.SetPlatform = function(platform, ps3Switch) { this.platform=platform; this.ps3Switch=ps3Switch; this.layout(); };
menu.AdjustForPALSD = function() { this._x = -35; };
menu.handleInput = function(details, path) {
    if (details.value != "keyDown" && details.value != "keyHold") return true;
    var n = details.navEquivalent;
    if (n == "tab" || n == "escape" || n == "gamepad_B") this.onCancelPress();
    else if (n == "gamepad_L3" || details.code == 45) this.cfg.clock_enable = !this.cfg.clock_enable;
    else if (n == "enter" || n == "gamepad_A") this.activate();
    else if (this.menuState == "list") {
        if (n == "up") this.select(this.selectedIndex-1);
        if (n == "down") this.select(this.selectedIndex+1);
        if (n == "home") this.select(0);
        if (n == "end") this.select(this.entries.length-1);
        var page = Math.max(1,this.lastVisible-this.firstVisible);
        if (n == "pageUp") this.select(this.selectedIndex-page);
        if (n == "pageDown") this.select(this.selectedIndex+page);
    }
    return true;
};
menu.onKeyDown = function() {
    var code = Key.getCode();
    var navigation = {k38:"up",k40:"down",k36:"home",k35:"end",k33:"pageUp",k34:"pageDown",k9:"tab",k27:"escape",k13:"enter",k96:"gamepad_A",k97:"gamepad_B",k102:"gamepad_L3"};
    var activateKey = 69;
    for (var i=0; i<this.buttonMapping.length; i++) {
        var map = this.buttonMapping[i];
        if (map.mapName == "Activate" && map.buttonName.length == 1) activateKey = map.buttonName.toUpperCase().charCodeAt(0);
    }
    this.handleInput({code:code,navEquivalent:code == activateKey ? "enter" : navigation["k"+code],value:"keyDown"},[]);
};
menu.onMouseWheel = function(delta) {
    if (this.menuState != "list") return;
    var row = this.TopicList["row"+this.selectedIndex].textField;
    if (row.maxscroll > 1 && ((delta < 0 && row.scroll < row.maxscroll) || (delta > 0 && row.scroll > 1))) row.scroll -= delta;
    else this.select(this.selectedIndex + (delta < 0 ? 1 : -1));
};
menu.onMouseMove = function() {
    if (this.pointerX == _root._xmouse && this.pointerY == _root._ymouse) return;
    this.pointerX = _root._xmouse;
    this.pointerY = _root._ymouse;
    if (this.menuState != "list") return;
    // Rebuilding rows under a stationary pointer must not override keyboard input.
    for (var i=this.firstVisible; i<=this.lastVisible; i++) {
        if (this.TopicList["row"+i].hitTest(this.pointerX,this.pointerY,true)) {
            this.select(i);
            return;
        }
    }
};
menu.onMouseDown = function() { if (this.menuState == "greeting" || this.menuState == "clicked") this.activate(); };
menu.onEnterFrame = function() {
    this.Clock._visible = this.cfg.clock_enable && this.menuState != "closed";
    if (this.Clock._visible) {
        var now = new Date();
        var minute = now.getMinutes();
        this.Clock.text = now.getHours()+":"+(minute < 10 ? "0" : "")+minute;
    }
};
menu.callbacks = {Cancel:"onCancelPress",ShowDialogueText:"ShowDialogueText",HideDialogueText:"HideDialogueText",PopulateDialogueList:"PopulateDialogueList",ShowDialogueList:"ShowDialogueList",StartHideMenu:"StartHideMenu",SetSpeakerName:"SetSpeakerName",NotifyVoiceReady:"NotifyVoiceReady",AdjustForPALSD:"AdjustForPALSD",SetButtonMapping:"SetButtonMapping"};
function call(name) {
    var m = _root.DialogueMenu_mc;
    var method = m.callbacks[name];
    if (method != undefined) return m[method].apply(m,arguments.slice(1));
}
function respond(uid) { return undefined; }
function InitExtensions() {
    flash.external.ExternalInterface.addCallback("call",_root,call);
    flash.external.ExternalInterface.addCallback("respond",_root,respond);
    if (!menu.listenersInstalled) {
        Key.addListener(menu);
        Mouse.addListener(menu);
        menu.listenersInstalled = true;
    }
}
function SetPlatform(platform, ps3Switch) { menu.SetPlatform(platform,ps3Switch); }
menu.layout();
menu.render();
InitExtensions();
var configLoader = new LoadVars();
configLoader.onData = function(text) { _root.DialogueMenu_mc.parseConfig(text); };
configLoader.load("dialoguemenu.cfg");
