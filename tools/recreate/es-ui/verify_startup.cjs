const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const names = ["ShowMessage", "SetModes", "ShowElements", "CheckAgainstHudMode",
    ...new Set([...input.hud.matchAll(/^   function (\w*ESUI\w*)\(/gm)].map(match => match[1]))];
const FRAME_MS = 16;
let now = 0;
let events = [];
const sandbox = {getTimer: () => now, TextFormat: function() {}, Stage: {visibleRect: {x: 0, y: 0, width: 1280, height: 720}},
    skse: {SendModEvent: (...args) => events.push(args), plugins: {}}};
vm.createContext(sandbox);
function method(source, name, alias = name) {
    const start = source.indexOf(`   function ${name}(`);
    assert.notEqual(start, -1, `The compiled movie must contain ${name}`);
    const body = source.indexOf("{", start);
    let depth = 1;
    let end = body + 1;
    for (; depth; end++) {
        if (source[end] === "{") depth++;
        if (source[end] === "}") depth--;
        assert.ok(end < source.length, `${name} has a closing brace`);
    }
    vm.runInContext(source.slice(start, end).replace(`function ${name}(`, `function ${alias}(`), sandbox);
}
for (const name of names) method(input.hud, name);
method(input.messages, "Update", "MessagesUpdate");
sandbox.Messages = {InstanceCounter: 0};
for (const name of ["MAX_SHOWN", "Y_SPACING", "END_ANIM_FRAME"]) {
    const match = input.messages.match(new RegExp(`static var ${name} = (\\d+);`));
    assert.ok(match, `Messages declares ${name}`);
    sandbox.Messages[name] = Number(match[1]);
}

// GFx timeline semantics the fixture models: a timeline-placed child follows its parent's PlaceObject moves
// (here the TextFieldClip fade-in and fade-out colour transforms) until a script writes one of its transform
// properties; from then on the timeline no longer moves it.
const timeline = input.timeline;
const TRANSFORM = ["_x", "_y", "_xscale", "_yscale", "_alpha", "_rotation"];
function placedAlpha(frame) {
    let alpha;
    for (const [at, value] of Object.entries(timeline.alpha)) if (Number(at) <= frame) alpha = value;
    return alpha;
}
function timelineChild() {
    const values = {_x: 0, _y: 0, _xscale: 100, _yscale: 100, _alpha: 0, _rotation: 0};
    const child = {scripted: false, tf1: {setNewTextFormat() {}, setTextFormat() {}}};
    for (const field of TRANSFORM) {
        Object.defineProperty(child, field, {
            get: () => values[field],
            set: value => { values[field] = value; child.scripted = true; },
        });
    }
    child.place = frame => { if (!child.scripted) values._alpha = placedAlpha(frame); };
    return child;
}
function messageText(init) {
    const clip = {_x: 0, _y: 0, _alpha: 100, frame: 1, playing: true, removed: false, TextFieldClip: timelineChild(), ...init};
    Object.defineProperty(clip, "_currentFrame", {get: () => clip.frame});
    Object.defineProperty(clip, "_currentframe", {get: () => clip.frame});
    clip.TextFieldClip.place(1);
    clip.gotoAndPlay = label => { clip.frame = timeline.labels[label]; clip.playing = true; clip.TextFieldClip.place(clip.frame); };
    clip.removeMovieClip = () => { clip.removed = true; };
    clip.advance = () => {
        if (!clip.playing || clip.frame >= timeline.frames) return;
        clip.frame += 1;
        clip.TextFieldClip.place(clip.frame);
        if (timeline.stops.includes(clip.frame)) clip.playing = false;
    };
    clip.visibleAlpha = () => clip._alpha * clip.TextFieldClip._alpha / 100;
    return clip;
}
function messagesFixture() {
    now = 0;
    events = [];
    sandbox.Messages.InstanceCounter = 0;
    const messages = {
        MessageArray: [], ShownMessageArray: [], ShownCount: 0, bAnimating: false,
        ESUILayout: {width: 360, lineHeight: 20, fontSize: 16, maxLines: sandbox.Messages.MAX_SHOWN},
        attached: [], pushed: [],
        getNextHighestDepth: () => 1,
        createTextField(name, depth, x, y, width, height) {
            this[name] = {_x: x, _y: y, _width: width, _height: height, setNewTextFormat() {}, setTextFormat() {}};
        },
        attachMovie(symbol, name, depth, init) {
            assert.equal(symbol, "MessageText");
            const clip = messageText(init);
            this.attached.push(clip);
            return clip;
        },
        Update() { sandbox.MessagesUpdate.call(this); },
        advance() {
            for (const clip of this.attached) if (!clip.removed) clip.advance();
            this.Update();
            if (this.onEnterFrame) this.onEnterFrame();
        },
    };
    Object.defineProperty(messages.MessageArray, "push", {value: (...texts) => {
        messages.pushed.push(...texts);
        return Array.prototype.push.apply(messages.MessageArray, texts);
    }});
    return messages;
}
function owner() {
    const messages = messagesFixture();
    const hud = {ESUI: {}, MessagesInstance: messages};
    for (const name of names) hud[name] = sandbox[name];
    hud.frame = () => {
        now += FRAME_MS;
        messages.advance();
        hud.UpdateESUIStartup();
    };
    hud.run = frames => { for (let i = 0; i < frames; i++) hud.frame(); };
    hud.line = text => messages.attached.find(clip => clip.TextFieldClip.tf1.htmlText === text);
    // Peak visible alpha of a message over the next frames, and whether it overlapped the status row while it showed.
    hud.watch = (text, frames) => {
        let peak = 0;
        let overlap = false;
        for (let i = 0; i < frames; i++) {
            hud.frame();
            const clip = hud.line(text);
            if (!clip || clip.removed) continue;
            const alpha = clip.visibleAlpha();
            peak = Math.max(peak, alpha);
            const status = messages.ESUIStartupText;
            const top = clip._y + clip.TextFieldClip._y;
            if (alpha > 0 && status._visible && top + messages.ESUILayout.lineHeight > status._y + 2 && top < status._y + 2 + messages.ESUILayout.lineHeight) overlap = true;
        }
        return {peak, overlap};
    };
    hud.settle = () => {
        for (let i = 0; i < 600 && (messages.MessageArray.length || messages.ShownMessageArray.length); i++) hud.frame();
        assert.equal(messages.MessageArray.length + messages.ShownMessageArray.length, 0, "the notification queue drains");
    };
    hud.BeginESUIStartup(false);
    return hud;
}
const passed = [];
const failed = [];
function check(name, test) {
    try {
        test();
        passed.push(name);
    } catch (error) {
        failed.push({name, error: error.message});
    }
}
check("Persistent progress row; quiet period ends at 3000 ms, exactly once", () => {
    const hud = owner();
    assert.equal(hud.MessagesInstance.ESUIStartupText.text, "Elder Souls initialization in progress... please wait");
    assert.equal(hud.MessagesInstance.ESUIStartupText.textAutoSize, "shrink");
    now = 2999; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, true);
    now = 3000; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, false);
    assert.equal(hud.MessagesInstance.ESUIStartupText._visible, false);
    hud.UpdateESUIStartup();
    assert.deepEqual(hud.MessagesInstance.MessageArray, ["Elder Souls initialization complete"]);
});
check("Held notifications reset quiet time; early messages reach logger in order", () => {
    const hud = owner();
    now = 2900; hud.ShowMessage("First mod initialized");
    now = 5800; hud.ShowMessage("Second mod initialized");
    assert.equal(hud.MessagesInstance.MessageArray.length, 0);
    assert.equal(hud.ESUI.startup.pending.length, 2);
    hud.SetESUILoggerReady(); hud.SetESUILoggerReady();
    assert.deepEqual(events.map(e => e[1]), ["First mod initialized", "Second mod initialized"]);
    now = 7000; hud.ShowMessage("Third mod initialized");
    assert.equal(events[2][1], "Third mod initialized");
    assert.deepEqual(events.map(e => e[2]), [2900, 5800, 7000], "milliseconds after startup began, as held");
    now = 9999; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, true);
    now = 10000; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, false);
});
check("Exact Elder Souls prefix passes without extending the quiet period", () => {
    const hud = owner();
    now = 2900; hud.ShowMessage("Elder Souls - Initialization failed");
    assert.equal(hud.ESUI.startup.held, 0);
    assert.equal(hud.MessagesInstance.MessageArray[0], "Elder Souls - Initialization failed");
    now = 3000; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, false);
});
check("Continuous notifications cannot extend the window past 60 seconds", () => {
    const hud = owner();
    hud.SetESUILoggerReady();
    for (now = 1000; now < 60000; now += 1000) hud.ShowMessage("Repeated startup message");
    assert.equal(hud.ESUI.startup.active, true);
    now = 60000; hud.ShowMessage("Gameplay message at the cap");
    assert.equal(hud.ESUI.startup.active, false);
    assert.equal(events.length, 59);
    assert.equal(hud.MessagesInstance.MessageArray[1], "Gameplay message at the cap");
});
check("Loading time is excluded; reload rearms the state and logger handshake", () => {
    const hud = owner();
    hud.BeginESUIStartup(true);
    now = 90000; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, true);
    hud.SetESUIStartupLoaded();
    now = 92999; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, true);
    now = 93000; hud.UpdateESUIStartup(); assert.equal(hud.ESUI.startup.active, false);
    hud.BeginESUIStartup(false);
    assert.equal(hud.ESUI.startup.active, true);
    assert.equal(hud.ESUI.startup.loggerReady, false);
});
check("An allowed message during startup fades in fully, outside the status row", () => {
    const hud = owner();
    hud.ShowMessage("Elder Souls - Allowed during startup");
    const shown = hud.watch("Elder Souls - Allowed during startup", 40);
    assert.equal(hud.ESUI.startup.active, true);
    assert.equal(shown.peak, 100, "visible alpha of the allowed message");
    assert.equal(shown.overlap, false, "the allowed message stays off the status row");
});
check("Initialization complete and later notifications fade in fully; the queue drains", () => {
    const hud = owner();
    hud.run(Math.ceil(3000 / FRAME_MS));
    assert.equal(hud.ESUI.startup.active, false);
    assert.equal(hud.watch("Elder Souls initialization complete", 40).peak, 100, "visible alpha of the completion message");
    hud.settle();
    hud.ShowMessage("Ordinary gameplay notification");
    assert.equal(hud.watch("Ordinary gameplay notification", 40).peak, 100, "visible alpha of an ordinary notification");
    hud.settle();
    for (const text of ["First", "Second", "Third", "Fourth"]) hud.ShowMessage(text);
    let peaks = {};
    for (let i = 0; i < 600 && (hud.MessagesInstance.MessageArray.length || hud.MessagesInstance.ShownMessageArray.length); i++) {
        hud.frame();
        for (const clip of hud.MessagesInstance.ShownMessageArray) {
            const text = clip.TextFieldClip.tf1.htmlText;
            peaks[text] = Math.max(peaks[text] || 0, clip.visibleAlpha());
        }
    }
    assert.deepEqual(peaks, {First: 100, Second: 100, Third: 100, Fourth: 100});
    hud.settle();
});
// GFx resolves a member variable before a display-list child of the same name. In game, the variable Skyrim Souls RE
// writes over the stealth meter's name is not a usable clip: every property of it reads undefined.
function displayObject(parent) {
    const children = new Map();
    const object = {_x: 0, _y: 0, _xscale: 100, _yscale: 100, _alpha: 100, _rotation: 0, _parent: parent, children, globalToLocal() {}};
    const clip = new Proxy(object, {
        get(target, name) {
            if (Reflect.has(target, name) || typeof name !== "string") return target[name];
            if (!children.has(name)) children.set(name, displayObject(clip));
            return children.get(name);
        },
    });
    return clip;
}
check("A stale stealth-meter variable cannot hide the live meter from the native layout", () => {
    const root = displayObject(undefined);
    const hud = root.HUDMovieBaseInstance;
    for (const name of names) hud[name] = sandbox[name];
    hud.ESUI = {content: {x: 0, y: 0, width: 1280, height: 720, scale: 1}};
    hud.InitESUINative();
    const row = hud.ESUI.nativeRows.find(item => item.path === "_root.HUDMovieBaseInstance.StealthMeterInstance");
    const meter = hud.StealthMeterInstance;
    hud.LayoutESUINative();
    assert.deepEqual([meter._x, meter._y], [row.x, row.y]);
    hud.StealthMeterInstance = {_parent: {globalToLocal() {}}};
    meter._x = meter._y = 0;
    hud.LayoutESUINative();
    assert.ok(hud.ResolveESUIClip(row.tokens) === meter, "the stealth meter path resolves to the timeline clip");
    assert.deepEqual([meter._x, meter._y, meter._xscale, meter._yscale], [row.x, row.y, row.scaleX, row.scaleY]);
});

// The whole HUD: the built InitESUI, controller frame, vanilla SetModes and the patched ShowElements run against GFx
// clips. A clip's capitalised member is a timeline child created on first read, except a HUD mode name, which is the
// membership flag SetModes writes; other members are undefined until set, as in AS2.
const setModes = input.hud.slice(input.hud.indexOf("   function SetModes("), input.hud.indexOf("   function ", input.hud.indexOf("   function SetModes(") + 1));
const MODES = new Set([...setModes.matchAll(/this\.\w+\.(\w+) = true;/g)].map(match => match[1]));
const BOUNDS = {ESUI_BarFrame: {xMin: 0, yMin: 0, xMax: 425, yMax: 28}, ESUI_BreathFill: {xMin: -183.2, yMin: -8.65, xMax: 183.2, yMax: 8.65}};
function gfxClip(parent, symbol, depth = 0, children = true) {
    let next = 0;
    const target = {
        _x: 0, _y: 0, _xscale: 100, _yscale: 100, _alpha: 100, _rotation: 0, _visible: true, _height: 0, _parent: parent,
        attachMovie(name, instance, at) {
            const child = (this[instance] = gfxClip(this, name, at));
            if (name === "ESUI_Gold") child.countText = {};
            return child;
        },
        createEmptyMovieClip(instance, at) { return (this[instance] = gfxClip(this, undefined, at)); },
        getNextHighestDepth: () => ++next,
        getDepth: () => depth,
        getBounds: () => ({...(BOUNDS[symbol] || {xMin: 0, yMin: 0, xMax: 100, yMax: 10})}),
        gotoAndStop() {}, globalToLocal() {}, localToGlobal() {}, beginFill() {}, moveTo() {}, lineTo() {}, endFill() {},
        setMask(mask) { this.mask = mask; },
    };
    const clip = new Proxy(target, {
        get(object, name) {
            if (Reflect.has(object, name) || typeof name !== "string" || !children || !/^[A-Z]/.test(name) || MODES.has(name)) return object[name];
            return (object[name] = gfxClip(clip));
        },
    });
    return clip;
}
function wholeHud(feed = {}) {
    sandbox.skse.plugins = {ElderSoulsUI: feed};
    const messages = messagesFixture();
    const root = gfxClip(undefined);
    const hud = gfxClip(root, undefined, 0, false);
    root.HUDMovieBaseInstance = hud;
    for (const name of names) hud[name] = sandbox[name];
    for (const [, name] of setModes.matchAll(/this\.(\w+)\./g)) hud[name] = gfxClip(hud);
    Object.assign(hud, {HUDModes: [], HudElements: [], MessagesInstance: messages, ESUISQMHolder: gfxClip(hud)});
    hud.SetModes();
    hud.InitESUI();
    hud.frame = () => {
        now += FRAME_MS;
        messages.advance();
        hud.ESUIController.onEnterFrame();
    };
    hud.runMs = ms => { for (const end = now + ms; now < end;) hud.frame(); };
    hud.row = index => hud.GetESUIMetrics(index);
    return hud;
}
const barWidth = maximum => 24 + 640 * Math.min(1, Math.max(0, maximum / 950));
const near = (actual, expected, label) => assert.ok(Math.abs(actual - expected) < 1e-6, `${label}: ${actual}, expected ${expected}`);
const between = (value, low, high, label) => assert.ok(value > low && value < high, `${label}: ${value} is not between ${low} and ${high}`);
check("First load after launch: one initialization-complete notice (D7)", () => {
    const hud = wholeHud();
    hud.runMs(10000);
    hud.BeginESUIStartup(false);
    hud.SetESUIStartupLoaded();
    hud.SetESUILoggerReady();
    hud.runMs(5000);
    assert.equal(hud.MessagesInstance.pushed.filter(text => text === "Elder Souls initialization complete").length, 1);
});
check("Riding keeps stamina visible, sized from the mount, and returns to the player's maximum over 0.4 s", () => {
    let mount;
    const hud = wholeHud({MountStamina: () => mount});
    hud.SetESUIMaxima(300, 300, 100);
    hud.runMs(500);
    near(hud.row(3).canonicalWidth, barWidth(100), "player stamina width");
    mount = {current: 125, maximum: 250};
    hud.ShowElements("HorseMode", true);
    let lowest = 100;
    hud.runMs(200);
    between(hud.row(3).canonicalWidth, barWidth(100), barWidth(250), "stamina width 0.2 s after mounting");
    for (let i = 0; i < 20; i++, hud.frame()) lowest = Math.min(lowest, hud.row(3).alpha);
    near(hud.row(3).canonicalWidth, barWidth(250), "mount stamina width");
    assert.deepEqual([hud.row().mounted, hud.row().staminaMaximum, hud.row(1).alpha], [true, 250, 100]);
    mount = undefined;
    hud.ShowElements("HorseMode", false);
    hud.runMs(200);
    between(hud.row(3).canonicalWidth, barWidth(100), barWidth(250), "stamina width 0.2 s after dismounting");
    for (let i = 0; i < 20; i++, hud.frame()) lowest = Math.min(lowest, hud.row(3).alpha);
    near(hud.row(3).canonicalWidth, barWidth(100), "player stamina width after dismounting");
    assert.deepEqual([lowest, hud.row(3).visible, hud.row().mounted], [100, true, false]);
});
check("Without the native feed, HorseMode keeps the original stamina exception", () => {
    const hud = wholeHud();
    hud.runMs(500);
    hud.ShowElements("HorseMode", true);
    hud.runMs(200);
    between(hud.row(3).alpha, 0, 100, "stamina alpha 0.2 s after mounting");
    hud.runMs(240);
    assert.deepEqual([hud.row(3).alpha, hud.row(3).visible, hud.row(1).alpha], [0, false, 100]);
    hud.ShowElements("HorseMode", false);
    hud.runMs(440);
    assert.deepEqual([hud.row(3).alpha, hud.row(3).visible], [100, true]);
});
check("The breath bar shows only underwater below full air, fades over 0.4 s, and follows the group", () => {
    let breath;
    const hud = wholeHud({Breath: () => breath});
    hud.runMs(500);
    const row = hud.row(5);
    assert.deepEqual([row.name, row.canonicalX, row.canonicalY, row.canonicalWidth, row.alpha, row.visible], ["Breath", 137.2, 94.3, 226.105, 0, false]);
    breath = {current: 35, maximum: 35};
    hud.runMs(500);
    assert.deepEqual([hud.row(5).alpha, hud.row(5).visible], [0, false], "full air underwater, as under Waterbreathing");
    breath = {current: 30, maximum: 35};
    hud.runMs(200);
    between(hud.row(5).alpha, 0, 100, "breath alpha 0.2 s after air starts to drop");
    hud.runMs(240);
    assert.deepEqual([hud.row(5).alpha, hud.row(5).visible, hud.row().breathShown], [100, true, true]);
    near(hud.row().breathFraction, 30 / 35, "breath fill fraction");
    assert.equal(hud.Health.hasOwnProperty("DialogueMode"), false, "health is absent in DialogueMode");
    hud.ShowElements("DialogueMode", true);
    hud.runMs(440);
    assert.deepEqual([hud.row(1).alpha, hud.row(5).alpha, hud.row(5).visible], [0, 0, false], "a dialogue hides the group and breath");
    hud.ShowElements("DialogueMode", false);
    hud.runMs(440);
    assert.equal(hud.row(5).alpha, 100);
    breath = {current: 0, maximum: 35};
    hud.frame();
    near(hud.row().breathFraction, 0, "empty air");
    breath = undefined;
    hud.runMs(200);
    between(hud.row(5).alpha, 0, 100, "breath alpha 0.2 s after surfacing");
    hud.runMs(240);
    assert.deepEqual([hud.row(5).alpha, hud.row(5).visible, hud.row().breathShown], [0, false, false]);
});
process.stdout.write(JSON.stringify({passed, failed}));
process.exitCode = failed.length ? 1 : 0;
