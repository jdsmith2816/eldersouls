const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const work = process.argv[2];
const read = (kind, name) => fs.readFileSync(path.join(work, kind, 'verified/scripts', name), 'utf8');
function method(text, name, anonymous = false) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = anonymous ? `${escaped}\\s*=\\s*function\\(([^)]*)\\)\\s*\\{` : `function\\s+${escaped}\\(([^)]*)\\)\\s*\\{`;
  const match = new RegExp(pattern).exec(text);
  assert.ok(match, `Missing compiled method ${name}`);
  const start = match.index + match[0].length;
  let depth = 1;
  let quote = null;
  for (let i = start; i < text.length; i++) {
    const ch = text[i];
    if (quote) {
      if (ch === '\\') i++;
      else if (ch === quote) quote = null;
    } else if (ch === '"' || ch === "'") quote = ch;
    else if (ch === '{') depth++;
    else if (ch === '}' && --depth === 0) return `(function(${match[1]}) {${text.slice(start, i)}})`;
  }
  throw new Error(`Unclosed compiled method ${name}`);
}
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-7, `${actual} != ${expected}`);
const stats = read('stats', '__Packages/StatsMenu.as');
const race = read('race', '__Packages/RaceMenu.as');
const dialogue = read('dialogue', 'frame_1/DoAction.as');
const results = [];
for (const [width, height] of [[3840,2160],[2560,1600],[5040,2160],[7680,2160]]) {
  const scale = Math.min(width / 1280, height / 720);
  const visible = {x:(1280-width/scale)/2, y:(720-height/scale)/2, width:width/scale, height:height/scale};
  const pixelRect = {x:(width-1280*scale)/2, y:(height-720*scale)/2, width:1280*scale, height:720*scale};
  let checks = 0;
  for (const kind of ['stats', 'race']) {
    function MovieClip() {}
    const context = vm.createContext({Stage:{visibleRect:visible, safeRect:{x:12,y:10}}, Shared:{GlobalFunc:{}}, MovieClip, _global:{ASSetPropFlags(){}}, Math});
    const run = source => vm.runInContext(source, context);
    const global = read(kind, '__Packages/Shared/GlobalFunc.as');
    context.Shared.GlobalFunc.ESUIRect = run(method(global,'ESUIRect'));
    context.Shared.GlobalFunc.SetLockFunction = run(method(global,'SetLockFunction'));
    const rect = context.Shared.GlobalFunc.ESUIRect();
    near(rect.x,0); near(rect.y,0); near(rect.width,1280); near(rect.height,720);
    context.Shared.GlobalFunc.SetLockFunction();
    for (const [x,y,s] of [[0,0,1],[640,360.05,1],[-30,17,0.75]]) {
      const parent = {globalToLocal(p){p.x=(p.x-x)/s;p.y=(p.y-y)/s;}};
      for (const anchor of ['TL','BR','L','R','T','B']) {
        const clip = new MovieClip();
        clip._parent = parent; clip._x=77; clip._y=88;
        clip.Lock(anchor);
        if (anchor.includes('L')) near(clip._x*s+x,12);
        if (anchor.includes('R')) near(clip._x*s+x,1268);
        if (anchor.includes('T')) near(clip._y*s+y,10);
        if (anchor.includes('B')) near(clip._y*s+y,710);
        checks++;
      }
    }
  }
  const StatsMenu = {BG_ALPHA:100,STATS:0,LEVEL_UP:1,MaxPerkNameHeight:16,MaxPerkNameHeightLevelMode:38,MaxPerkNamesDisplayed:64,PerkNamesA:[]};
  const context = vm.createContext({Stage:{visibleRect:visible},StatsMenu,Shared:{GlobalFunc:{Lerp:(a,b,c,d,n)=>a+(n-c)/(d-c)*(b-a)}},Components:{Meter:class {SetPercent(){}}},Math,isNaN});
  const compiled = name => vm.runInContext(method(stats,name),context);
  const projection = compiled('UpdatePerkText');
  for (const [u,v] of [[0.1,0.2],[0.5,0.5],[0.9,0.8]]) {
    StatsMenu.PerkNamesA = ['Perk',u,v];
    const clip = {_x:640,_y:360.05,State:0,CurrentPerkFrame:0,PerkEndFrame:10,globalToLocal(p){p.x-=this._x;p.y-=this._y;}};
    for (let i=0;i<64;i++) clip['PerkName'+i]={PerkNameClipInstance:{NameText:{}},gotoAndStop(){}};
    projection.call(clip,true);
    const label = clip.PerkName0;
    near((label._x+clip._x-visible.x)*scale,width*u);
    near((label._y+clip._y-visible.y)*scale,height*v);
    checks++;
  }
  const grid = compiled('setAspectRatio');
  for (const obsoleteSetting of [0,1,2,3]) {
    const clip = {backgroundBarLower:{background:{_x:-141.55}},backgroundBarUpper:{background:{}},perkNotification:{AddPerkTextInstance:{background:{}}},SkillMarkers:Array.from({length:18},()=>({_width:100,_xscale:69.3}))};
    grid.call(clip,obsoleteSetting);
    const unique = new Set(clip.SkillMarkers.map(marker=>`${marker._x},${marker._y}`));
    assert.equal(unique.size,18);
    for (const marker of clip.SkillMarkers) {
      const globalX = 640 - 793.05 + marker._x;
      const globalY = 360.05 + 253.05 + marker._y;
      assert.ok(globalX>=0 && globalX<=1280);
      assert.ok(globalY>=0 && globalY<=720);
    }
    checks++;
  }
  for (const count of [1,3,18]) {
    StatsMenu.SkillStatsA = Array.from({length:count},(_,i)=>[20+i,`Skill ${i}`,0.2,'#ffffff',0]).flat();
    const clip = {SkillBasesA:Array(18).fill(10),SkillMarkers:Array.from({length:18},()=>({LabelInstance:{},ShortBar:{}}))};
    compiled('setSkillMarkerLabels').call(clip);
    for (let i=0;i<18;i++) {
      assert.equal(clip.SkillMarkers[i]._visible,i<count);
      if (i<count) assert.ok(clip.SkillMarkers[i].LabelInstance.htmlText.includes(`SKILL ${i}`));
    }
    checks++;
  }
  const stage = {visibleRect:{x:0,y:0,width,height}};
  const dcontext = vm.createContext({Stage:stage,Math});
  const layout = vm.runInContext(method(dialogue,'menu.ESUILayout',true),dcontext);
  const menu = {};
  layout.call(menu);
  near(menu._x,pixelRect.x);near(menu._y,pixelRect.y);
  near(menu._xscale,scale*100);near(menu._yscale,scale*100);
  for (const name of ['menu.layout','menu.onEnterFrame','menu.AdjustForPALSD']) {
    const source = method(dialogue,name,true);
    assert.match(source,/this\.ESUILayout\(\)/);
    checks++;
  }
  stage.visibleRect={x:0,y:0,width:1920,height:1080};
  layout.call(menu); near(menu._x,0);near(menu._y,0);near(menu._xscale,150);
  for (const kind of ['race','racebar']) {
    const bar = read(kind,'__Packages/BottomBar.as');
    const bcontext = vm.createContext({Stage:{visibleRect:visible}});
    const background = vm.runInContext(method(bar,'positionBackground'),bcontext);
    const clip = {background:{},globalToLocal(p){p.x-=22;}};
    background.call(clip);
    near(clip.background._x,visible.x-22);near(clip.background._width,visible.width);
    checks++;
  }
  for (const stem of ['RaceMenu','CameraEditor','PresetEditor','VertexEditor']) {
    const text = read('race',`__Packages/${stem}.as`);
    assert.ok(!text.includes('Stage.visibleRect'),`${stem} still anchors to monitor edges`);
    assert.ok(text.includes('Shared.GlobalFunc.ESUIRect()'));
    checks++;
  }
  assert.ok(race.includes('this.partsPanel.InitExtensions') || race.includes('this.partsPanel.setPlatform'));
  assert.match(stats,/Stage\.scaleMode = "showAll"/);assert.match(stats,/Stage\.align = ""/);
  assert.match(race,/Stage\.scaleMode = "showAll"/);assert.match(race,/Stage\.align = ""/);
  assert.match(dialogue,/Stage\.scaleMode = "noScale"/);assert.match(dialogue,/Stage\.align = "TL"/);
  results.push({width,height,contentPixels:pixelRect,checks,result:'pass'});
}
process.stdout.write(JSON.stringify({kind:'compiled AS2 layout model and unchanged artwork/timeline checks; not a game renderer',ratios:results,runtimeVerified:false}));
