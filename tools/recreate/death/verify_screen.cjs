const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = process.argv[2];
if (!source) throw new Error('Usage: node verify_screen.cjs exported/scripts/frame_1/DoAction.as');
let now = 0;
const events = [];
function clip(parent) {
  return {_parent:parent, _alpha:100, _width:1024, _height:1024,
    createEmptyMovieClip(name, depth) { const child = clip(this); child.depth = depth; return this[name] = child; },
    attachMovie(id, name, depth) { assert.equal(id, 'ESDeathLettering'); return this.createEmptyMovieClip(name, depth); },
    clear() { this.points = []; }, beginFill(color, alpha) { this.fill = [color, alpha]; },
    moveTo(x, y) { this.points.push([x,y]); }, lineTo(x, y) { this.points.push([x,y]); }, endFill() {}};
}
const root = clip(null);
const context = Object.assign(root, {
  Stage:{width:1280, height:720, addListener(listener) { this.listener = listener; }},
  Math, isNaN, getTimer:() => now, stop() {},
  flash:{external:{ExternalInterface:{call(name, responseId, ...args) {
    assert.equal(responseId, 0, 'FxDelegate consumes a numeric response ID before payload arguments');
    events.push({name, args});
  }}}}
});
context._root = root;
vm.createContext(context);
vm.runInContext(fs.readFileSync(source, 'utf8'), context);
assert.equal(events.length, 0, 'Ready waits for initialized embedded art on an enter-frame tick');
assert.equal(root.youDied.blendMode, 'add');
assert.ok(root.black.depth > root.youDied.depth, 'Black covers the title');
assert.equal(root.black._alpha, 0);
assert.equal(root.youDied._alpha, 0);
root.onEnterFrame();
assert.equal(events.at(-1).name, 'DeathScreenReady');
root.setLayer('black', 1, 0, 10);
assert.equal(root.black._alpha, 0, 'Zero duration waits for a frame');
root.onEnterFrame();
assert.equal(root.black._alpha, 100);
assert.deepEqual(events.at(-1), {name:'DeathScreenLayerDone', args:['black',1,10]});
root.setLayer('youDied', 1, 1000, 11);
now = 500; root.onEnterFrame();
assert.equal(root.youDied._alpha, 50);
root.setLayer('youDied', 0, 1000, 12);
now = 1000; root.onEnterFrame();
assert.equal(root.youDied._alpha, 25);
now = 1500; root.onEnterFrame();
assert.equal(root.youDied._alpha, 0);
assert.deepEqual(events.at(-1), {name:'DeathScreenLayerDone', args:['youDied',0,12]});
assert.ok(!events.some(event => event.name === 'DeathScreenLayerDone' && event.args[2] === 11));
const completed = events.length;
root.setLayer('black', 0, 1000, 13);
root.setLayer('youDied', 1, 0, 14);
root.clear(); now = 3000; root.onEnterFrame();
assert.equal(events.length, completed, 'Clear cancels without completion callbacks');
assert.equal(root.black._alpha, 0);
assert.equal(root.youDied._alpha, 0);
for (const [width,height] of [[1280,720],[2560,1080],[1280,800]]) {
  root.resize(width,height);
  const xs = Array.from(root.black.points, point => point[0]);
  const ys = Array.from(root.black.points, point => point[1]);
  assert.ok(Math.min(...xs) < 0 && Math.max(...xs) > width, 'Black overscans both horizontal edges');
  assert.ok(Math.min(...ys) < 0 && Math.max(...ys) > height, 'Black overscans both vertical edges');
  assert.ok(Math.abs(root.youDied._x + root.youDied.art._width / 2 - width / 2) < 1e-6);
  assert.ok(Math.abs(root.youDied._y + root.youDied.art._height * 511.5 / 1024 - height / 2) < 1e-6);
  assert.ok(Math.abs(root.youDied.art._width / root.youDied.art._height - 1036.3076923076924 / 1115.0222222222221) < 1e-6);
}
context.Stage.width = 1920; context.Stage.height = 1080;
context.Stage.listener.onResize();
assert.ok(root.black.points[1][0] > context.Stage.width);
assert.equal(typeof context.imageLoader, 'undefined', 'No external texture loader remains');
const failedEvents = [];
const failed = Object.assign(clip(null), {
  Stage:context.Stage, Math, isNaN, getTimer:() => 0, stop() {},
  flash:{external:{ExternalInterface:{call(name, responseId, ...args) {
    assert.equal(responseId, 0); failedEvents.push({name, args});
  }}}}
});
failed._root = failed;
vm.createContext(failed);
vm.runInContext(fs.readFileSync(source, 'utf8'), failed);
failed.art = undefined;
failed.onEnterFrame();
assert.deepEqual(failedEvents, [{name:'DeathScreenError', args:['Embedded lettering initialization failed']}]);
console.log('Compiled AS2 checks passed: embedded art ready/error, FxDelegate envelope, additive title, opaque black, frame-fenced completion, tween replacement, cancellation, resize at 16:9/21:9/16:10; no external loader.');
