"use strict";
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const script = fs.readFileSync(process.argv[2], "utf8");
function movie() {
  let now = 0;
  const context = {
    _global: {},
    Shared: { GlobalFunc: { MaintainTextFormat() {} } },
    Stage: { visibleRect: { x: -640, y: 0, width: 2560, height: 720 } },
    MenuHolder: { Menu_mc: {} },
    stop() {},
    Math: {
      min(a, b) { return Math.min(a, b); },
      max(a, b) { return Math.max(a, b); }
    },
    getTimer() { return now; },
    createEmptyMovieClip(name, depth) {
      assert.ok(["ESUIFadeOverlay", "ESUIFrameDriver", "ESUIPageBacking", "ESUINativeBacking"].includes(name));
      assert.ok(depth > 1 || depth === -16384 || depth === -16383);
      context[name] = {
        clear() {}, beginFill(color, alpha) { this.fill = {color, alpha}; },
        moveTo() {}, lineTo() {}, endFill() {},
        removeMovieClip() { context[name] = undefined; }
      };
      return context[name];
    }
  };
  context._root = context;
  vm.createContext(context);
  vm.runInContext(script, context);
  assert.equal(context.ESUIFadeOverlay.enabled, false);
  assert.equal(context.ESUIFadeOverlay.tabEnabled, false);
  return {
    context,
    frame(ms) { now = ms; context.ESUIFade(); },
    alpha() { return context.ESUIFadeOverlay?._alpha ?? 0; }
  };
}
if (process.argv[3] !== "timed") {
  const entries = movie();
  const list = {
    entryList: [{index: 0}, {index: 5, disabled: true}, {index: 8}],
    selectedIndex: 2,
    InvalidateData() {}
  };
  entries.context.StartMenu = {CREATION_CLUB_INDEX: 5};
  entries.context.MenuHolder.Menu_mc.MainList = list;
  entries.context.ESUIFilterEntries();
  assert.deepEqual(list.entryList.map(item => item.index), [0, 8]);
  assert.equal(list.selectedIndex, 1);
  entries.context.ESUIFilterEntries();
  assert.deepEqual(list.entryList.map(item => item.index), [0, 8]);
  list.entryList = [{index: 5, disabled: false}];
  entries.context.ESUIFilterEntries();
  assert.equal(list.entryList.length, 1);

  const menu = entries.context.MenuHolder.Menu_mc;
  menu._currentframe = 23;
  menu.globalToLocal = point => { point.x -= 1265; point.y -= 705; };
  const clips = Array.from({length: 5}, (_, index) => {
    let format = {align: "right", font: "fritzq", size: 24};
    return {
      _visible: true, itemIndex: index, _x: 0, _y: index * 32, _xscale: 100,
      textField: {_x: 0, _width: 200, getTextFormat() { return {...format}; },
        setTextFormat(next) { format = {...next}; }},
      getBounds() { return {xMin: this._x, xMax: this._x + 250, yMin: this._y, yMax: this._y + 32}; }
    };
  });
  menu.MainListHolder = {_parent: menu, List_mc: {entryList: clips, maxEntries: clips.length,
    GetClipByIndex(index) { return clips[index]; }}};
  menu.currentState = "Main";
  entries.context.Stage.visibleRect = {x: 0, y: 0, width: 1280, height: 720};
  entries.context.Stage.safeRect = {x: 15, y: 15};
  entries.context.ESUILayoutMenu();
  const holder = menu.MainListHolder;
  assert.ok(Math.abs(1265 + holder._x + 100 * holder._xscale / 100 - 640) < 1e-6);
  assert.ok(Math.abs(holder._yscale - 90) < 1e-6);
  assert.equal(clips[0].textField.getTextFormat().font, "fritzq");
  assert.equal(clips[0].textField.getTextFormat().size, 24);
  assert.equal(clips[0].textField.getTextFormat().align, "center");
  menu.currentState = "MainConfirm";
  entries.context.Stage.visibleRect = {x: -640, y: 0, width: 2560, height: 720};
  entries.context.ESUILayoutMenu();
  assert.ok(Math.abs(1265 + holder._x + 100 * holder._xscale / 100 - 640) < 1e-6);
  for (const name of ["ConfirmPanel_mc", "SaveLoadPanel_mc", "ButtonRect", "SaveLoadConfirmText"]) menu[name] = {};
  for (const name of ["DeleteButton", "DeleteMouseButton", "ChangeUserButton"]) {
    menu[name] = {_x: -150, _y: -30, getBounds(space) {
      if (space === this) return {xMin: 0, xMax: 100, yMin: 0, yMax: 20};
      return {xMin: this._x, xMax: this._x + this._xscale,
        yMin: this._y, yMax: this._y + this._yscale / 5};
    }};
  }
  entries.context.Stage.visibleRect = {x: 0, y: 0, width: 1280, height: 720};
  entries.context.ESUILayoutPanels();
  assert.ok(Math.abs(menu.ConfirmPanel_mc._x + 1205.8) < 1e-6);
  assert.equal(menu.ButtonRect._x, -1168);
  assert.equal(menu.ConfirmPanel_mc._alpha, 100);
  assert.equal(menu.ConfirmPanel_mc._visible, true);
  assert.equal(menu.ButtonRect._alpha, 100);
  assert.ok(Math.abs(menu.DeleteButton._x + 1046.2) < 1e-6);
  entries.context.Stage.visibleRect = {x: -640, y: 0, width: 2560, height: 720};
  entries.context.ESUILayoutPanels();
  assert.ok(Math.abs(menu.ConfirmPanel_mc._x + 1205.8) < 1e-6);
  assert.ok(Math.abs(menu.ConfirmPanel_mc._xscale - 84) < 1e-6);
  assert.ok(Math.abs(menu.DeleteButton._x + 1046.2) < 1e-6);
  entries.context.Stage.visibleRect = {x: 0, y: 0, width: 1280, height: 720};
  entries.context.ESUILayoutPanels();
  assert.ok(Math.abs(menu.DeleteButton._x + 1046.2) < 1e-6);
  menu._currentframe = 41;
  entries.context.ESUILayoutPanels();
  assert.equal(menu.SaveLoadPanel_mc._alpha, 100);
  menu._currentframe = 1;
  entries.context.ESUILayoutPanels();
  assert.equal(menu.SaveLoadPanel_mc._alpha, 0);
  assert.equal(menu.SaveLoadPanel_mc._visible, false);
  menu.Logo_mc = {_visible: true};
  menu.VersionText = {text: "v 1.6.1170", _visible: true};
  entries.context.ESUIHideBethesdaLogo();
  assert.equal(menu.Logo_mc._visible, false);
  assert.equal(menu.VersionText.text, "v 1.6.1170");
  assert.equal(menu.VersionText._visible, true);
  assert.equal(entries.context.onEnterFrame, undefined);
  menu.createEmptyMovieClip = (name, depth) => menu[name] = entries.context.createEmptyMovieClip(name, depth);
  for (const name of ["ConfirmPanel_mc", "SaveLoadPanel_mc", "ButtonRect", "SaveLoadConfirmText"]) {
    menu[name].getBounds = function (space) {
      const height = name === "SaveLoadPanel_mc" ? 560 : 120;
      if (space === this) return {xMin: 0, xMax: 240, yMin: 0, yMax: height};
      const scale = this._yscale / 100;
      return {xMin: this._x, xMax: this._x + 240 * scale, yMin: this._y,
        yMax: this._y + height * scale};
    };
    menu[name].createEmptyMovieClip = function (name, depth) {
      return this[name] = entries.context.createEmptyMovieClip(name, depth);
    };
  }
  holder._x = -900;
  entries.context.ESUIFrameDriver.onEnterFrame();
  assert.ok(Math.abs(1265 + holder._x + 100 * holder._xscale / 100 - 640) < 1e-6);
  const listPosition = {x: holder._x, y: holder._y, scale: holder._xscale};
  for (const [state, frame] of [
    ["CharacterLoadStartAnim", 30], ["CharacterLoad", 37], ["CharacterSelection", 41],
    ["SaveLoad", 41], ["SaveLoadConfirm", 59], ["Main", 86], ["Main", 90]
  ]) {
    menu.currentState = state;
    menu._currentframe = frame;
    holder._x = -250;
    holder._y = -390;
    entries.context.ESUIFrameDriver.onEnterFrame();
    assert.equal(holder._x, listPosition.x, state);
    assert.equal(holder._y, listPosition.y, state);
    assert.equal(holder._xscale, listPosition.scale, state);
  }
  if (process.argv[3] === "in-place") {
    menu.currentState = "MainConfirm";
    menu._currentframe = 23;
    entries.context.ESUILayoutPanels();
    entries.context.ESUILayoutInPlace();
    assert.equal(holder._alpha, 25);
    const bounds = ["ConfirmPanel_mc", "SaveLoadPanel_mc", "ButtonRect", "SaveLoadConfirmText"]
      .filter(name => menu[name]._visible).map(name => menu[name].getBounds());
    assert.ok(Math.abs(Math.max(...bounds.map(b => b.yMax)) + 189) < 1e-6);
    assert.ok(Math.abs((Math.min(...bounds.map(b => b.xMin)) + Math.max(...bounds.map(b => b.xMax))) / 2 + 625) < 1e-6);
    assert.ok(menu.ConfirmPanel_mc._xscale <= 100);
    assert.deepEqual(menu.ESUIPageBacking.fill, {color: 0, alpha: 35});
    assert.ok(menu.ConfirmPanel_mc.ESUINativeBacking);
    assert.ok(menu.SaveLoadPanel_mc.ESUINativeBacking);
    assert.equal(menu.ConfirmPanel_mc.ESUINativeBacking.enabled, false);
    assert.equal(menu.SaveLoadPanel_mc.ESUINativeBacking.tabEnabled, false);
    assert.equal(menu.ESUIPageBacking.enabled, false);
    for (const rect of [{x: 0, y: 0, width: 1280, height: 720},
      {x: -640, y: 0, width: 2560, height: 720}]) {
      entries.context.Stage.visibleRect = rect;
      menu.currentState = "SaveLoad";
      menu._currentframe = 41;
      entries.context.ESUILayoutPanels();
      entries.context.ESUILayoutInPlace();
      const page = menu.SaveLoadPanel_mc.getBounds();
      assert.ok(page.yMax - page.yMin <= 432 + 1e-6);
      assert.ok(Math.abs(page.yMax + 189) < 1e-6);
      assert.ok(Math.abs((page.xMin + page.xMax) / 2 + 625) < 1e-6);
      const hint = menu.DeleteMouseButton.getBounds();
      assert.ok(hint.yMin > page.yMax);
      assert.ok(hint.yMax < -165);
    }
    menu.currentState = "Main";
    entries.context.ESUILayoutInPlace();
    assert.equal(holder._alpha, 100);
    assert.equal(menu.ESUIPageBacking._visible, false);
  }
}

if (process.argv[3] === "timed") {
  const timed = movie();
  timed.frame(0);
  assert.equal(timed.alpha(), 100);
  timed.frame(500);
  assert.equal(timed.alpha(), 100);
  timed.frame(1000);
  assert.equal(timed.alpha(), 50);
  timed.context.ESMenuReady();
  assert.equal(timed.context.ESUIFadeStarted, 0);
  timed.frame(1500);
  assert.equal(timed.alpha(), 0);
  console.log(JSON.stringify({ timedHold: true, timedFade: true }));
  process.exit(0);
}
const callback = movie();
callback.frame(10000);
assert.equal(callback.alpha(), 100);
callback.context.ESMenuReady();
callback.frame(10500);
assert.equal(callback.alpha(), 50);
callback.context.ESMenuReady();
callback.context.ESMenuPending();
assert.equal(callback.context.ESUIFadeStarted, 10000);
callback.frame(11000);
assert.equal(callback.alpha(), 0);
callback.frame(12000);
assert.equal(callback.alpha(), 0);

const missing = movie();
missing.frame(19999);
assert.equal(missing.alpha(), 100);
missing.frame(20000);
assert.equal(missing.alpha(), 100);
missing.frame(20500);
assert.equal(missing.alpha(), 50);
missing.frame(21000);
assert.equal(missing.alpha(), 0);

const pending = movie();
pending.frame(1000);
pending.context.ESMenuPending();
pending.frame(20000);
pending.context.ESMenuPending();
assert.equal(pending.context.ESUIReadyTimeout, 120000);
pending.frame(119999);
assert.equal(pending.alpha(), 100);
pending.frame(120000);
assert.equal(pending.alpha(), 100);
pending.frame(120500);
assert.equal(pending.alpha(), 50);
pending.frame(121000);
assert.equal(pending.alpha(), 0);
console.log(JSON.stringify({ callback: true, idempotent: true, missingDllTimeout: true,
  pendingTimeout: true, overlayDoesNotHandleInput: true }));
