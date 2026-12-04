// Runs the compiled and exported AS2 decisions, not a renderer or a game simulation.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const script = process.argv[2];
if (!script) throw new Error('Usage: node verify_menu.cjs exported/scripts/frame_1/DoAction.as');
const events = [];
function clip(parent) {
  return {
    _parent: parent, depth: 10,
    getNextHighestDepth() { return this.depth++; },
    createEmptyMovieClip(name) { return this[name] = clip(this); },
    createTextField(name) { this[name] = {text: '', setNewTextFormat() {}, setTextFormat() {}}; },
    clear() {}, beginFill() {}, moveTo() {}, lineTo() {}, endFill() {}, loadMovie() {},
  };
}
const root = clip(null);
const context = {
  _global: {}, _root: root,
  TrainingMenuObj: {},
  Shared: {GlobalFunc: {MaintainTextFormat() {}}},
  TextFormat: function () {},
  skse: {SendModEvent(...args) { events.push(args); }, CloseMenu() {}},
  gfx: {managers: {FocusHandler: {instance: {setFocus() {}}}}},
  stop() {},
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(script, 'utf8').replace(/arguments\.slice\(/g, 'Array.prototype.slice.call(arguments,'), context);
context.InitExtensions();
assert.equal(events[0][0], 'ElderSouls_TrainingReady');
context.ES_InitSession(17);
context.ES_SetRanks(...Array(18).fill(15));
context.ES_SetSum(285);
context.ES_SetGold(100000);
for (let s = 0; s <= 10000; s++) {
  const expected = Math.trunc(Math.fround(Math.fround(Math.fround(Math.fround(s * s) * Math.fround(0.018)) - s) - 300));
  assert.equal(context.price(s), expected, `Float32 price at S=${s}`);
}
for (const s of [285, 300, 950, 1900]) assert.ok(Number.isInteger(context.price(s)));
const first = context.price(285), second = context.price(286);
context.ES_SetGold(first + second);
context.change(0, 1);
context.change(1, 1);
assert.equal(context.count, 2);
assert.equal(context.spent, first + second);
context.change(2, 1);
assert.equal(context.count, 2, 'Unaffordable increment');
context.change(0, -1);
assert.equal(context.spent, first);
context.change(0, -1);
assert.equal(context.pending[0], 0, 'Current rank cannot be reduced');
context.panel.row2.plus.onRelease.call(context.panel.row2.plus);
assert.equal(context.pending[2], 1, 'Mouse increment');
context.handleInput({value: 'keyDown', navEquivalent: 'up'}, []);
assert.equal(context.focused, 1);
context.handleInput({value: 'keyDown', navEquivalent: 'left'}, []);
assert.equal(context.pending[1], 0, 'Directional decrement');
context.confirm();
const submitted = events.at(-1);
assert.equal(submitted[0], 'ElderSouls_TrainingConfirm');
assert.equal(submitted[2], 17);
assert.equal(submitted[1].split(',').length, 19);
assert.equal(Number(submitted[1].split(',')[18]), first);
context.confirm();
assert.equal(events.at(-1), submitted, 'No repeated confirmation');
context.ES_InitSession(18);
context.ES_SetRanks(...Array(18).fill(100));
context.ES_SetGold(100000000);
context.change(0, 1);
assert.equal(context.count, 0, 'Rank 100 is capped');
context.ES_SetRanks(...Array(18).fill(15));
context.ES_SetSum(0);
context.change(0, 1);
assert.equal(context.count, 0, 'Invalid nonpositive price');
context.SetPlatform(1);
assert.match(context.panel.help.text, /D-pad/);
context.handleInput({value: 'keyDown', navEquivalent: 'gamepad_B'}, []);
assert.equal(events.at(-1)[0], 'ElderSouls_TrainingCancel');
console.log('Compiled menu checks passed. Float32 prices, affordability, cap, pending decrement, mouse, directional input, Confirm, and Cancel.');
