/* Run the FFDec-exported compiled AS2 with a small display/delegate model.
 * This is a static logic check, not a GFx renderer or an in-game test. */
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const [scriptPath, cfgPath] = process.argv.slice(2);
if (!scriptPath || !cfgPath) throw new Error('Usage: node verify.cjs exported/DoAction.as installed/dialoguemenu.cfg');
let now = 0;
let key = 0;
const calls = [];
const callbacks = {};
class TextField {
  constructor() { this.text = ''; this._width = 100; this.format = {size:24}; this.scroll = 1; }
  setTextFormat(format) { this.format = format; }
  setNewTextFormat(format) { this.format = format; }
  get textHeight() { return Math.ceil(Math.max(1, this.text.length) / Math.max(1, Math.floor(this._width/(this.format.size*0.55)))) * (this.format.size+4); }
  get maxscroll() { return Math.max(1,Math.ceil((this.textHeight-(this._height || this.textHeight))/(this.format.size+4))+1); }
}
class MovieClip {
  constructor(parent, name) { Object.defineProperty(this,'_parent',{value:parent}); this._name=name; this._visible=true; }
  createEmptyMovieClip(name) { const clip = new MovieClip(this,name); this[name]=clip; return clip; }
  createTextField(name) { this[name] = new TextField(); }
  removeMovieClip() { delete this._parent[this._name]; }
  hitTest() { return false; }
  beginFill() {} moveTo() {} lineTo() {} endFill() {}
}
const root = new MovieClip(null,'root');
const context = {
  _root:root, _global:{}, Stage:{}, stop() {}, MovieClip,
  createEmptyMovieClip:root.createEmptyMovieClip.bind(root),
  TextFormat:function(){}, LoadVars:function(){this.load=()=>true;},
  getTimer:()=>now,
  Key:{getCode:()=>key,addListener(){}}, Mouse:{addListener(){}},
  flash:{external:{ExternalInterface:{call(...args){calls.push(args);},addCallback(name,scope,fn){callbacks[name]=fn.bind(scope);}}},filters:{DropShadowFilter:function(){}}},
};
// AS2 has a MovieClip typeof and array-valued arguments. Adapt those two
// runtime representations, not the menu decisions or callback payloads.
const exported = fs.readFileSync(scriptPath,'utf8');
const script = exported
  .replace(/typeof\s+this\.TopicList\[old\]\s*==\s*"movieclip"/g,'this.TopicList[old] instanceof MovieClip')
  .replace(/arguments\.slice\(/g,'Array.prototype.slice.call(arguments,');
vm.createContext(context);
vm.runInContext(script,context,{filename:path.basename(scriptPath)});
const m = context.menu;
assert.equal(typeof context.InitExtensions,'function');
assert.equal(typeof context.SetPlatform,'function');
assert.deepEqual(Object.keys(callbacks).sort(),['call','respond']);
for (const name of ['Cancel','ShowDialogueText','HideDialogueText','PopulateDialogueList','ShowDialogueList','StartHideMenu','SetSpeakerName','NotifyVoiceReady','AdjustForPALSD','SetButtonMapping']) assert.equal(typeof m[m.callbacks[name]],'function',name);
const buffer = fs.readFileSync(cfgPath);
const cfg = buffer[0] === 0xff && buffer[1] === 0xfe ? buffer.toString('utf16le') : buffer.toString('utf8');
const expected = Object.fromEntries(cfg.split(/\r?\n/).map(line=>line.split('#')[0].trim()).filter(line=>line.includes('=')).map(line=>line.split('=').map(s=>s.trim())));
// A non-default value proves each active setting is read, not merely defaulted.
for (const [name,value] of Object.entries(expected)) {
  assert.ok(Object.hasOwn(m.cfg,name),`Missing CFG key ${name}`);
  const original = m.cfg[name];
  if (typeof original === 'boolean') {
    m.parseConfig(`${name} = ${!original}`);
    assert.equal(m.cfg[name],!original,name);
  } else if (typeof original === 'number') {
    const different = name.includes('_size') ? 30 : name.includes('_width') ? 500 : name.includes('_color') ? 12345 : 50;
    m.parseConfig(`${name} = ${different}`);
    assert.equal(m.cfg[name],different,name);
  }
  m.parseConfig(`${name} = ${value}`);
  assert.equal(m.cfg[name],typeof original === 'boolean' ? value === 'true' : typeof original === 'number' ? Number(value) : value,name);
}
m.parseConfig(cfg);
assert.equal(m.cfgStatus,'loaded');
m.parseConfig('topiclist_width = nope\nsubtitle_font_size = -10\nclock_enable = TRUE\nunknown = 42\nfont = Blocked font');
assert.equal(m.cfg.topiclist_width,600);
assert.equal(m.cfg.subtitle_font_size,20);
assert.equal(m.cfg.clock_enable,false);
assert.equal(m.cfg.font,'Default');
assert.equal(m.cfg.unknown,undefined);
m.parseConfig(buffer.toString('latin1'));
assert.equal(m.cfg.subtitle_font_size,20);
assert.equal(m.cfg.newtopic_selected_font_color,0x00aa7f);
const topicArgs = [];
for (let i=0;i<25;i++) topicArgs.push(`Topic ${i} with a wrapped line `.repeat(i === 8 ? 8 : 2), i%2 === 0, 1000+i);
topicArgs.push(-1);
callbacks.call('PopulateDialogueList',...topicArgs);
callbacks.call('ShowDialogueList',true,false);
assert.equal(m.entries.length,25);
assert.equal(m.selectedIndex,0);
assert.equal(m.SpeakerName._visible,false);
assert.equal(m.ExitButton._visible,false);
const initialScroll = m.firstVisible;
const input = nav=>m.handleInput({value:'keyDown',navEquivalent:nav},[]);
input('down');
assert.equal(m.selectedIndex,1);
assert.equal(m.firstVisible,initialScroll);
input('end');
assert.equal(m.selectedIndex,24);
assert.ok(m.firstVisible>0);
assert.equal(m.lastVisible,24);
input('home');
assert.equal(m.selectedIndex,0);
assert.equal(m.firstVisible,0);
root._xmouse=800; root._ymouse=500;
m.TopicList.row1.hitTest=()=>true;
m.onMouseMove();
assert.equal(m.selectedIndex,1,'Mouse hover did not select its row');
input('down');
assert.equal(m.selectedIndex,2);
m.onMouseMove();
assert.equal(m.selectedIndex,2,'Stationary hover overrode keyboard selection');
input('home');
input('pageDown');
assert.ok(m.selectedIndex>0);
input('pageUp');
assert.equal(m.selectedIndex,0);
m.select(2);
m.onMouseWheel(-1);
assert.equal(m.selectedIndex,3);
input('down');
assert.equal(m.selectedIndex,4);
assert.equal(m.TopicList.row0,undefined,'Offscreen row was not removed');
callbacks.call('NotifyVoiceReady');
input('enter');
assert.equal(calls.length,0,'Voice guard did not block early activation');
now = 751;
input('gamepad_A');
assert.equal(m.menuState,'clicked');
assert.equal(calls.at(-1)[0],'TopicClicked');
assert.equal(calls.at(-1)[2],1004);
assert.equal(m.TopicList.row4.textField.format.color,0xffffff);
callbacks.call('ShowDialogueText','A new subtitle');
assert.equal(m.SubtitleText.text,'A new subtitle');
callbacks.call('HideDialogueText');
assert.equal(m.SubtitleText.text,'');
callbacks.call('SetSpeakerName','Speaker');
assert.equal(m.SpeakerName.text,'Speaker');
callbacks.call('NotifyVoiceReady');
now += 751;
m.activate();
assert.equal(calls.at(-1)[0],'SkipText');
callbacks.call('ShowDialogueList',false,true);
input('gamepad_L3');
assert.equal(m.cfg.clock_enable,true);
input('gamepad_L3');
assert.equal(m.cfg.clock_enable,false);
callbacks.call('PopulateDialogueList',...topicArgs.slice(0,-1),1012);
assert.equal(m.selectedIndex,12,'Last selected topic is an ID, not a row');
callbacks.call('SetButtonMapping',[{mapName:'Activate',buttonName:'F'}]);
callbacks.call('NotifyVoiceReady');
now += 751;
key=70;
m.onKeyDown();
assert.equal(calls.at(-1)[2],1012,'Remapped activation selected the wrong topic');
callbacks.call('ShowDialogueList',false,false);
input('gamepad_B');
assert.equal(m.menuState,'closed');
assert.equal(calls.at(-2)[0],'CloseMenu');
assert.equal(calls.at(-1)[0],'FadeDone');
const closedCallCount=calls.length;
callbacks.call('StartHideMenu');
assert.equal(calls.length,closedCallCount,'Close is not idempotent');
console.log(`PASS compiled AS2, ${Object.keys(expected).length} installed CFG keys, callback payloads, selection, scrolling, input, voice guard, subtitles, and close`);
