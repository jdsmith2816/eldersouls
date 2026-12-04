_global.gfxExtensions = true;
Shared.GlobalFunc.MaintainTextFormat();
var panel;
var ranks = [];
var pending = [];
var skillNames = ["One-handed", "Two-handed", "Archery", "Block", "Smithing", "Heavy armor", "Light armor", "Pickpocket", "Lockpicking", "Sneak", "Alchemy", "Speech", "Alteration", "Conjuration", "Destruction", "Illusion", "Restoration", "Enchanting"];
var focused = 0;
var session = -1;
var baseSum = 0;
var gold = 0;
var spent = 0;
var count = 0;
var ready = false;
var submitted = false;
var platform = 0;

function f32(value)
{
    if(value == 0) return 0;
    var sign = value < 0 ? -1 : 1;
    value = Math.abs(value);
    var step = Math.pow(2, Math.floor(Math.log(value) / Math.LN2) - 23);
    var scaled = value / step;
    var rounded = Math.floor(scaled);
    var fraction = scaled - rounded;
    if(fraction > 0.5 || (fraction == 0.5 && rounded % 2 != 0)) rounded++;
    return sign * rounded * step;
}
function price(sum)
{
    var amount = f32(f32(f32(sum * sum) * f32(0.018)) - sum);
    amount = f32(amount - 300);
    return amount < 0 ? Math.ceil(amount) : Math.floor(amount);
}
function recalculate()
{
    count = 0;
    for(var i = 0; i < 18; i++) count += pending[i];
    spent = 0;
    for(var n = 0; n < count; n++) spent += price(baseSum + n);
}
function makeText(parent, name, x, y, width, height, text, size, align)
{
    parent.createTextField(name, parent.getNextHighestDepth(), x, y, width, height);
    var field = parent[name];
    field.selectable = false;
    field.embedFonts = false;
    var format = new TextFormat("$EverywhereFont", size, 0x35291B);
    format.align = align == undefined ? "left" : align;
    field.setNewTextFormat(format);
    field.text = text;
    field.setTextFormat(format);
    return field;
}
function drawBox(clip, width, height, color, alpha)
{
    clip.clear();
    clip.beginFill(color, alpha);
    clip.moveTo(0, 0);
    clip.lineTo(width, 0);
    clip.lineTo(width, height);
    clip.lineTo(0, height);
    clip.lineTo(0, 0);
    clip.endFill();
}
function makeButton(parent, name, x, y, width, text, action)
{
    var button = parent.createEmptyMovieClip(name, parent.getNextHighestDepth());
    button._x = x;
    button._y = y;
    drawBox(button, width, 26, 0x6D5637, 12);
    makeText(button, "label", 0, 0, width, 27, text, 20, "center");
    button.onRelease = action;
    return button;
}
function render()
{
    if(panel == undefined) return;
    recalculate();
    panel.gold.text = "Gold remaining  " + (gold - spent);
    panel.cost.text = focused < 18 && ranks[focused] + pending[focused] >= 100 ? "Maximum rank" : "Next rank  " + price(baseSum + count) + " gold";
    panel.total.text = "Pending  " + count + " ranks     Total  " + spent + " gold";
    panel.help.text = platform == 0 ? "Up/Down: select    Left/Right: -/+    Enter: confirm    Tab: cancel" : "D-pad: select and -/+    A: confirm    B: cancel";
    for(var i = 0; i < 18; i++)
    {
        var row = panel["row" + i];
        row.current.text = ranks[i];
        row.target.text = ranks[i] + pending[i];
        row.target.textColor = pending[i] > 0 ? 0x7D381C : 0x35291B;
        row.minus._alpha = pending[i] > 0 ? 100 : 25;
        row.plus._alpha = ready && ranks[i] + pending[i] < 100 && price(baseSum + count) > 0 && spent + price(baseSum + count) <= gold ? 100 : 25;
        row.highlight._alpha = focused == i ? 13 : 0;
    }
    panel.confirm._alpha = ready && count > 0 && !submitted ? 100 : 30;
}
function change(index, amount)
{
    if(!ready || submitted || index < 0 || index >= 18) return;
    focused = index;
    recalculate();
    if(amount > 0)
    {
        var cost = price(baseSum + count);
        if(ranks[index] + pending[index] >= 100 || cost <= 0 || spent + cost > gold) return;
        pending[index]++;
    }
    else if(pending[index] > 0) pending[index]--;
    render();
}
function confirm()
{
    if(!ready || submitted || count == 0) return;
    submitted = true;
    var targets = [];
    for(var i = 0; i < 18; i++) targets.push(ranks[i] + pending[i]);
    targets.push(spent);
    skse.SendModEvent("ElderSouls_TrainingConfirm", targets.join(","), session);
    render();
    panel.total.text = "Applying training...";
}
function cancel()
{
    if(submitted) return;
    submitted = true;
    skse.SendModEvent("ElderSouls_TrainingCancel", "", session);
    skse.CloseMenu("CustomMenu");
}
function ES_InitSession(value)
{
    session = value;
    submitted = false;
}
function ES_SetRanks()
{
    ranks = arguments.slice(0, 18);
    for(var i = 0; i < 18; i++) pending[i] = 0;
    render();
}
function ES_SetSum(value)
{
    baseSum = value;
    render();
}
function ES_SetGold(value)
{
    gold = value;
    ready = true;
    render();
}
function SetPlatform(value, swap)
{
    platform = value;
    render();
}
function navigate(nav)
{
    if(submitted) return true;
    if(nav == "up") focused = (focused + 17) % 18;
    else if(nav == "down") focused = (focused + 1) % 18;
    else if(nav == "left") change(focused, -1);
    else if(nav == "right") change(focused, 1);
    else if(nav == "enter" || nav == "gamepad_A") confirm();
    else if(nav == "escape" || nav == "tab" || nav == "gamepad_B") cancel();
    else return false;
    render();
    return true;
}
function handleInput(details, pathToFocus)
{
    if(details.value != "keyDown" && details.value != "keyHold") return false;
    return navigate(details.navEquivalent);
}
function InitExtensions()
{
    TrainingMenuObj._visible = false;
    delete TrainingMenuObj.onEnterFrame;
    panel = _root.createEmptyMovieClip("ESPanel", 5000);
    panel._x = 880;
    panel._y = 25;
    var background = panel.createEmptyMovieClip("paper", 1);
    background.loadMovie("deardiary/trainingmenu/trainingmenu_BG.swf");
    background.onEnterFrame = function()
    {
        if(this.getBytesLoaded() > 0 && this.getBytesLoaded() == this.getBytesTotal())
        {
            this._width = 800;
            this._height = 660;
            var bounds = this.getBounds(this._parent);
            this._x -= bounds.xMin;
            this._y -= bounds.yMin;
            delete this.onEnterFrame;
        }
    };
    makeText(panel, "title", 40, 20, 720, 40, "Train skills", 30);
    makeText(panel, "gold", 40, 62, 360, 30, "", 21);
    makeText(panel, "cost", 400, 62, 360, 30, "", 21, "right");
    makeText(panel, "skillHeader", 50, 103, 390, 27, "Skill", 18);
    makeText(panel, "rankHeader", 465, 103, 100, 27, "Current", 18, "center");
    makeText(panel, "pendingHeader", 610, 103, 100, 27, "Pending", 18, "center");
    for(var i = 0; i < 18; i++)
    {
        var row = panel.createEmptyMovieClip("row" + i, panel.getNextHighestDepth());
        row.index = i;
        row._x = 40;
        row._y = 132 + i * 24;
        var highlight = row.createEmptyMovieClip("highlight", 1);
        drawBox(highlight, 720, 24, 0x392811, 100);
        makeText(row, "name", 10, 0, 400, 26, skillNames[i], 20);
        makeText(row, "current", 425, 0, 100, 26, "", 20, "center");
        makeText(row, "target", 570, 0, 100, 26, "", 20, "center");
        makeButton(row, "minus", 530, 0, 30, "-", function() { change(this._parent.index, -1); });
        makeButton(row, "plus", 680, 0, 30, "+", function() { change(this._parent.index, 1); });
        highlight.onRollOver = function() { focused = this._parent.index; render(); };
        highlight.onRelease = function() { focused = this._parent.index; render(); };
    }
    makeText(panel, "total", 45, 575, 710, 30, "", 20, "center");
    makeButton(panel, "confirm", 220, 608, 170, "Confirm", function() { confirm(); });
    makeButton(panel, "cancel", 410, 608, 170, "Cancel", function() { cancel(); });
    makeText(panel, "help", 10, 670, 780, 30, "", 17, "center");
    gfx.managers.FocusHandler.instance.setFocus(_root, 0);
    render();
    skse.SendModEvent("ElderSouls_TrainingReady");
}
stop();
