"""Generate the classified reference report and implementation data from installed records.
The output separates proved operations, inferred safety policies, and unresolved candidates.
Run audit_mods.py to refresh the installed evidence.
"""
from pathlib import Path
from collections import defaultdict,deque,Counter
import json,re
from .config import OUT
from .player import player_reference
GATE=re.compile(r'Lock|BlockActivation|SetLockLevel|(?:TryTo)?(?:Enable|Disable)(?:NoWait)?',re.I)

def load(name):return json.loads((OUT/name).read_text(encoding='utf-8'))
def write(name,value): (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def md(v):return str(v if v is not None else '').replace('|','\\|').replace('\n',' ')

def run():
 d=load('scan-cache.json');records=d['records'];refs=load('references.json');calls=load('transitions.json');groups=load('policy.json')['groups'];scripts=load('script-evidence.json')
 cells={k:r for k,r in records.items() if r['type']=='CELL'};worlds={k:r for k,r in records.items() if r['type']=='WRLD'}
 def describe(k):
  r=records.get(k) or refs.get(k) or {};return f"{k} {r.get('edid') or ''}".strip()
 def ancestors(k):
  result=[]
  while k and k not in result:result.append(k);k=records.get(k,{}).get('PNAM')
  return result
 def kw(k):return [{'id':x,'edid':records.get(x,{}).get('edid')} for x in records.get(k,{}).get('KWDA',[])]
 def interior(k):return bool(int.from_bytes(bytes.fromhex(cells.get(k,{}).get('data','')),'little')&1)
 # A route that uses an author debug cell, initially disabled door, enable parent,
 # or a locked door is not evidence of ordinary external return.
 excluded={k for k,r in cells.items() if re.search('debug|test|holding|actorroom|creat.*actor|resource',r.get('edid')or'',re.I)}
 adj=defaultdict(set);local_adj=defaultdict(set);edges={}
 for r in refs.values():
  if not r.get('target'):continue
  target=refs.get(r['target'],{});a=r.get('cell');b=target.get('cell')
  if not a or not b or a in excluded or b in excluded:continue
  local_adj[a].add(b)
  if any(x.get('flags',0)&(0x20|0x800) or x.get('enable_parent') or x.get('lock_data') for x in [r,target]):continue
  adj[a].add(b);edges[(a,b)]=[r['id'],target['id']]
 for k,r in cells.items():
  if r.get('world') and k not in excluded:
   w='WORLD:'+r['world'];adj[w].add(k);adj[k].add(w)
 anchors=['WORLD:Skyrim.esm:00003C','WORLD:Dragonborn.esm:000800','WORLD:Wyrmstooth.esp:000D62','WORLD:arnima.esm:000D62']
 reverse_adj=defaultdict(set)
 for source, destinations in adj.items():
  for destination in destinations:reverse_adj[destination].add(source)
 q=deque(anchors);prev={x:None for x in anchors}
 while q:
  x=q.popleft()
  for y in sorted(reverse_adj[x]):
   if y not in prev:prev[y]=x;q.append(y)
 def route(k):
  if k not in prev:return None
  p=[]
  while k is not None:p.append(k);k=prev[k]
  return {'nodes':p,'doors':[edges[(a,b)] for a,b in zip(p,p[1:]) if (a,b)in edges],'qualification':'inferred directed return route; scripts, keys, geometry, and quest state can still block it'}
 def refkey(value):
  if not isinstance(value,dict):return None
  key=value.get('form');alias=value.get('alias',-1)
  if alias>=0:return next((a.get('ALFR') for a in records.get(key,{}).get('aliases',[]) if a['index']==alias),None)
  return key
 # Resolve bound player teleports, including scripts that use a named player reference.
 player_moves=[]
 for c in calls:
  if not re.fullmatch('MoveTo|Game.FastTravel',c['method'],re.I) or not c['args'] or not isinstance(c['args'][0],dict):continue
  if c['method'].lower()!='game.fasttravel' and not player_reference(c['object'], records, activation_arguments=True):continue
  t=refs.get(refkey(c['args'][0]),{})
  if t.get('cell'):player_moves.append(dict(c,target=t['id'],target_cell=t['cell'],target_world=cells.get(t['cell'],{}).get('world'),player_applicability='Exact player reference or inferred player-named alias/activation argument; inspect the retained branch before installing a checkpoint.'))
 # VIGILANT's memories are independent nested one-shot scenes, not one generic Coldharbour checkpoint.
 memory_worlds=set()
 for qrec in records.values():
  if qrec['type']!='QUST' or not re.fullmatch('zzzCHMemoryQuest[0-9]+',qrec.get('edid')or'',re.I):continue
  moves=[m for m in player_moves if m['record']==qrec['id']]
  entries=[m for m in moves if re.search('Start|MemoryMarker|Tower01Marker',refs[m['target']].get('edid')or'',re.I)]
  exits=[m for m in moves if re.search('EndMarker|ReturnMarker',refs[m['target']].get('edid')or'',re.I)]
  if not entries and moves:entries=[min(moves,key=lambda m:m['stage'] if m['stage'] is not None else 99999)]
  memory_worlds.update(m['target_world'] for m in entries if m.get('target_world'))
  groups.append({'key':qrec['edid'].lower(),'name':qrec['edid']+' '+str(qrec.get('full')or''),'classification':'Locked','cells':sorted({m['target_cell'] for m in entries if interior(m['target_cell'])}),'entry':'Scripted memory player teleports: '+', '.join(f"stage {m['stage']} to {m['target']}"for m in entries),'return':'Return branches: '+(', '.join(f"stage {m['stage']} to {m['target']}"for m in exits)or'No direct bound return marker; inspect the retained full function and alias bindings.'),'quest_lock':'Nested in Coldharbour. Protect the resident memory domain even if the overarching Coldharbour checkpoint is active. Entry/exit events below are exact call sites, not a proof that every numeric stage between them is reachable.','stage_windows':[{'quest':qrec['id'],'entry_events':sorted({m['stage']for m in entries if m['stage'] is not None}),'exit_events':sorted({m['stage']for m in exits if m['stage'] is not None}),'confidence':'static call sites; scene lock and branch reachability inferred'}],'checkpoint_ref':entries[0]['target'] if entries else None,'checkpoint_mode':'none','evidence':[f"scripts/{m['script']}.pas::{m['function']}"for m in entries+exits],'confidence':'inferred one-shot memory; no checkpoint recommended'})
 locgroups=defaultdict(list);cellgroups=defaultdict(list);worldgroups=defaultdict(list)
 for g in groups:
  for k in g.get('locations',[]):locgroups[k].append(g)
  for k in g.get('cells',[]):cellgroups[k].append(g)
  for k in g.get('worlds',[]):worldgroups[k].append(g)
 def cell_group(k):
  r=cells.get(k,{})
  return cellgroups.get(k,[])+[g for a in ancestors(r.get('XLCN'))for g in locgroups.get(a,[])]
 # A guarded domain covers every interior cell reachable by door from its seed cells, locationless side rooms included.
 # Traversal stops at a different exterior world and at author utility cells.
 for g in groups:
  if g['classification'] not in ('Locked','Conditional'):continue
  domainworlds=set(g.get('worlds',[]))
  seeds={k for k,r in cells.items() if r.get('world') in domainworlds or k in g.get('cells',[]) or any(a in g.get('locations',[]) for a in ancestors(r.get('XLCN')))}
  visited=set();todo=list(seeds)
  while todo:
   k=todo.pop()
   if k in visited or k in excluded:continue
   if not interior(k) and cells.get(k,{}).get('world') not in domainworlds:continue
   if route(k):continue
   visited.add(k);todo.extend(local_adj[k]-visited)
  g['connected_interior_cells_inferred']=sorted(k for k in visited if interior(k))
  for k in g['connected_interior_cells_inferred']:
   if g not in cellgroups[k]:cellgroups[k].append(g)
 markers_by_cell=defaultdict(list);markers_by_world=defaultdict(list);incoming=defaultdict(list)
 for r in refs.values():
  if r.get('base')in ('Skyrim.esm:000034','Skyrim.esm:00003B') and not r.get('flags',0)&0x20:
   markers_by_cell[r.get('cell')].append(r);markers_by_world[cells.get(r.get('cell'),{}).get('world')].append(r)
  if r.get('target')in refs:incoming[refs[r['target']].get('cell')].append(r)
 player_landings={m['target']for m in player_moves}
 def checkpoint(cellset,preferred=None,mode='earned'):
  allowed=set(cellset);r=refs.get(preferred) if preferred else None
  if r and r.get('cell') not in allowed:r=None
  candidates=[x for k in allowed for x in markers_by_cell.get(k,[]) if x.get('position') and x['id'] in player_landings]
  def score(x):
   name=x.get('edid')or''
   return (bool(x.get('enable_parent')or x.get('flags',0)&0x800),not bool(re.search('entry|entrance|arrival|player.*start|start.*marker',name,re.I)),bool(re.search('boss|combat|dead|death|return|endmarker|debug|test|storage',name,re.I)),not bool(x.get('flags',0)&0x400),x['id'])
  if not r and candidates:r=min(candidates,key=score)
  point=None
  if r:point={'reference':r['id'],'edid':r.get('edid'),'cell':r.get('cell'),'position_xyz_radians':r.get('position'),'basis':'quest player-arrival marker' if r['id']==preferred else 'inferred marker candidate; its position in the progression is not proved'}
  if not point:
   doors=[dr for k in allowed for dr in incoming.get(k,[]) if dr.get('teleport_arrival') and dr.get('cell') not in allowed and dr.get('cell') not in excluded]
   if doors:
    door=min(doors,key=lambda x:x['id']);point={'reference':door['target'],'cell':refs[door['target']]['cell'],'position_xyz_radians':door['teleport_arrival'],'source_door':door['id'],'basis':'winning XTEL arrival transform; use the coordinates, not MoveTo(the door object)'}
  return {'mode':mode,'placement':point,'navmesh_verified':False,'safe_before_boss_verified':False,'past_one_way_gate_verified':False,'status':'inferred proposal, not runtime-approved','automatic':{'recommend':False,'activation':'After the locking quest event AND observed arrival inside this exact domain, never before the teleport finishes.','release':'Observed exit from the domain or its terminal quest branch, with nested-domain stack handling.','risks':['A stage can run before the player arrives.','An entry marker can end up behind a later barrier.','A boss or one-shot scene can advance between retries.']},'earned':{'recommend':mode=='earned','activation':'Player explicitly activates a new local checkpoint placed beside the proposed arrival point. Until then preserve vanilla/quest-owned death.','risks':['The player dies normally before earning it.','A later gate or encounter reset can invalidate it.','Activating an existing quest marker itself can replay quest behavior; use a separate checkpoint activator.']},'restoring_previous_bed':'Save the prior checkpoint once per domain. Restore only on actual external exit, after revalidating the bed. A nested memory exit restores the parent realm checkpoint, not the Tamriel bed.','exception':'No local checkpoint is recommended for a short one-shot scene, flooding arena, or quest-owned death handler.' if mode in ('none','quest-owned') else None}
 worldrows=[]
 for key,w in sorted(worlds.items()):
  if key=='Skyrim.esm:00003C':continue
  gs=worldgroups.get(key,[]);g=gs[0] if gs else None;p=route('WORLD:'+key);nonplayable=bool(re.search('test|holding|fxlight|windhelmpit',w.get('edid')or'',re.I))
  classification=g['classification'] if g else ('Returnable' if p or nonplayable else 'Conditional')
  owncells=[k for k,r in cells.items() if r.get('world')==key]
  locs=sorted({r['XLCN']for k,r in cells.items() if r.get('world')==key and r.get('XLCN')})
  domaincells=set(owncells)
  if g and g.get('worlds',[None])[0]==key:
   domaincells.update(k for k in cells if g in cell_group(k))
  row={'id':key,'edid':w.get('edid'),'winner':w['winner'],'parent_world':w.get('WNAM'),'world_data_flags':w.get('world_flags',0),'cannot_fast_travel':bool(w.get('world_flags',0)&2),'locations':[{'id':k,'edid':records.get(k,{}).get('edid'),'ancestors':ancestors(k),'keywords':kw(k)}for k in locs],'classification':classification,'nonplayable_or_test':nonplayable,'group':g['key']if g else None,'entry':g['entry']if g else ('Door chain shown in route.'if p else'No unconditional ordinary door entry established; inspect scripted entrances below.'),'return':g['return']if g else ('Not a normal player destination.'if nonplayable else'Door chain shown in route; dynamic quest gating remains possible.'if p else'No unconditional usable external return proved. Conservatively guard while resident.'),'quest_lock':g.get('quest_lock')if g else'No specific lock established. Conditional is a conservative unresolved policy, not a proved trap.','confidence':g['confidence']if g else('nonplayable inventory row'if nonplayable else'inferred static route'if p else'inferred conservative classification; exact indirect stage window unproved'),'route':p,'stage_windows':g.get('stage_windows',[])if g else[],'scripted_player_entries':[m for m in player_moves if m['target_world']==key],'evidence':g.get('evidence',[])if g else['scan-cache.json#'+key,'references.json'],'checkpoint':None}
  if classification in ('Locked','Conditional') and not nonplayable:
   mode='none' if key in memory_worlds or re.search('colosseum|boss',w.get('edid')or'',re.I) else g.get('checkpoint_mode','earned')if g else'earned'
   row['checkpoint']=checkpoint(domaincells,g.get('checkpoint_ref')if g else None,mode)
  worldrows.append(row)
 # Every gate call on a placed door or on a door base becomes a gate candidate, whatever mod provides the script.
 gates=defaultdict(list);unresolved_gates=[]
 basekeys={c['object'].get('form') for c in calls if isinstance(c['object'],dict) and GATE.fullmatch(c['method'])}
 base_doors=defaultdict(list)
 for r in refs.values():
  if r.get('base') in basekeys and r.get('target'):base_doors[r['base']].append(r)
 for c in calls:
  if not GATE.fullmatch(c['method']):continue
  key=refkey(c['object'])
  door=refs.get(key,{})
  if door.get('target'):gates[door['id']].append(c)
  elif base_doors.get(key):
   for dr in base_doors[key]:gates[dr['id']].append(dict(c,object={'form':dr['id'],'alias':-1},placement_resolution='base script applied to placed door; branch applicability inferred'))
  else:unresolved_gates.append(c)
 def possible_lock(c):
  if re.fullmatch(r'(?:TryTo)?Enable(?:NoWait)?',c['method'],re.I):return False
  if re.fullmatch(r'(?:TryTo)?Disable(?:NoWait)?',c['method'],re.I):return True
  if not c['args']:return True
  value=c['args'][0]
  if c['method'].lower()=='setlocklevel':return not isinstance(value,(int,float)) or value>=255
  return value is not False and value!=0
 candidate=defaultdict(lambda:{'reasons':[],'gate_calls':[],'player_teleports':[]})
 for doorid,cs in gates.items():
  if not any(possible_lock(c) for c in cs):continue
  door=refs[doorid];dest=refs.get(door['target'],{})
  for ck in {door.get('cell'),dest.get('cell')}:
   if ck in cells and interior(ck) and ck not in excluded:candidate[ck]['reasons'].append('script-controlled door '+doorid);candidate[ck]['gate_calls'].extend(cs)
 for m in player_moves:
  ck=m['target_cell']
  if ck in cells and interior(ck) and ck not in excluded:candidate[ck]['reasons'].append('scripted player destination');candidate[ck]['player_teleports'].append(m)
 for ck in cells:
  if interior(ck) and cell_group(ck):candidate[ck]['reasons'].append('explicit realm/location domain')
 # A scripted isolated interior can contain multiple rooms without LCTN records.
 for seed in list(candidate):
  if route(seed) or cell_group(seed):continue
  todo=[seed];visited=set()
  while todo:
   k=todo.pop()
   if k in visited or k in excluded or not interior(k):continue
   visited.add(k);todo.extend(local_adj[k]-visited)
  for k in visited:candidate[k]['reasons'].append('interior door-chain member of isolated scripted entry '+seed)
 interiorrows=[]
 for ck,c in sorted(candidate.items()):
  r=cells[ck];gs=cell_group(ck);g=gs[0]if gs else None;p=route(ck)
  cls=g['classification']if g else('Conditional'if c['gate_calls']or not p else'Returnable')
  row={'id':ck,'edid':r.get('edid'),'name':r.get('full'),'winner':r['winner'],'cell_data_flags_hex':r.get('data'),'can_travel_from_here':bool(int.from_bytes(bytes.fromhex(r.get('data','')),'little')&4),'cannot_wait':bool(r.get('flags',0)&0x80000),'location':r.get('XLCN'),'location_ancestors':ancestors(r.get('XLCN')),'location_keywords':kw(r.get('XLCN')),'classification':cls,'confidence':g['confidence']if g else'inferred candidate; a locking call does not prove that every alternative entrance is blocked','group':g['key']if g else None,'entry':g['entry']if g else'See the exact door and player-teleport call sites.','return':g['return']if g else('Static ordinary route exists, subject to the gate calls below.'if p else'No unconditional ordinary route proved.'),'quest_lock':g.get('quest_lock')if g else'Guard only when the listed gate/quest event is active. Unresolved event windows require a conservative cell deny, not an invented stage bound.','stage_windows':g.get('stage_windows',[])if g else[],'route':p,'reasons':sorted(set(c['reasons'])),'gate_calls':c['gate_calls'],'player_teleports':c['player_teleports'],'checkpoint':checkpoint([ck],g.get('checkpoint_ref')if g else (c['player_teleports'][0]['target']if c['player_teleports']else None),g.get('checkpoint_mode','none')if g else'none')if cls!='Returnable'else None}
  interiorrows.append(row)
 # Expose exact lock and release events without assuming monotonic quest execution.
 eventrows=[]
 for door,cs in sorted(gates.items()):
  locks=[c for c in cs if possible_lock(c)]
  if not locks:continue
  release=[c for c in cs if re.fullmatch(r'(?:TryTo)?Enable(?:NoWait)?',c['method'],re.I) or re.fullmatch('Lock|BlockActivation',c['method'],re.I) and c['args'] and c['args'][0]is False]
  for c in locks:
   later=[u for u in release if u['record']==c['record'] and isinstance(u['stage'],int)and isinstance(c['stage'],int)and u['stage']>c['stage']]
   end=min((u['stage']for u in later),default=None)
   eventrows.append({'door':door,'source_cell':refs[door].get('cell'),'destination_cell':refs.get(refs[door].get('target'),{}).get('cell'),'quest_or_attachment':c['record'],'quest_edid':records.get(c['record'],{}).get('edid'),'start_stage':c['stage'],'end_stage_exclusive_candidate':end,'start_call':c,'release_calls':release,'confidence':'static call sites; numeric interval is inferred and must be qualified by the door state, branch, and physical side'})
 denyworld=sorted({k for g in groups if g['classification']=='Locked'or g.get('guard_reason')for k in g.get('worlds',[])})
 denyloc=sorted({k for g in groups if g['classification']=='Locked'or g.get('guard_reason')for k in g.get('locations',[])})
 denycell=sorted({k for g in groups if g['classification']=='Locked'or g.get('guard_reason')for k in g.get('cells',[])}|{r['id']for r in interiorrows if r['classification']=='Locked'})
 allow=[{'id':r['id'],'edid':r['edid'],'condition':'Only bypass the WRLD flag. Never override an explicit deny, active quest/cell rule, quest-owned death handler, or global fast-travel disable.','evidence':r['route']or r['evidence'],'confidence':r['confidence']}for r in worldrows if r['cannot_fast_travel']and r['classification']=='Returnable'and not r['nonplayable_or_test']and r['id']not in denyworld]
 result={'schema_version':1,'scope':{'profile':'1. Elder Souls','plugins':d['plugins'],'worldspaces_including_tamriel':len(worlds),'non_tamriel_worldspaces':len(worldrows),'reference_versions_winning':len(refs),'script_evidence_count':len(scripts),'errors':load('script-errors.json')+load('supplement-errors.json')+d['errors'],'exhaustiveness':'Complete WRLD inventory and complete direct scripted teleport/lock-call inventory. This is not a formal proof over arbitrary Papyrus execution. Unresolved dynamic gates remain explicitly inferred.'},'groups':groups,'worldspaces':worldrows,'interiors':interiorrows,'quest_gate_events':eventrows,'implementation':{'identity_format':'origin-plugin:local-FormID, hex; resolve by plugin name at runtime, never hard-code the current load-order prefix','deny':{'worldspaces':denyworld,'location_roots_include_descendants':denyloc,'cells':denycell},'conditional_rules':[{'domain':g['key'],'worldspaces':g.get('worlds',[]),'location_roots':g.get('locations',[]),'cells':g.get('cells',[]),'windows':g.get('stage_windows',[]),'fallback':g.get('quest_lock')}for g in groups if g['classification']=='Conditional'],'flag_allowlist':allow,'conservative_fallback_deny':{'worldspaces':[r['id']for r in worldrows if r['classification']=='Conditional'and not r['nonplayable_or_test']],'cells':[r['id']for r in interiorrows if r['classification']=='Conditional'],'warning':'These include unresolved candidates and are intentionally overinclusive. They are not proof of a quest lock. Prefer the specific stage/event rules where established.'},'quest_owned_death':['Dragonborn.esm:016E21'],'global_fast_travel_false':'Conservative veto only, not proof of geographic isolation.','cell_flag_policy':'Do not veto merely because interior CELL DATA lacks 0x0004.','checkpoint_default':'Earned local checkpoint in a long stable locked domain; vanilla/quest-owned death until activated. No checkpoint in a one-shot memory, cinematic, flooding arena, or quest-owned recovery sequence.'}}
 result['scope']['winning_pex_providers']=len(load('script-provider-inventory.json'))
 result['unresolved_gate_calls']=unresolved_gates
 for rule in result['implementation']['conditional_rules']:
  group=next(g for g in groups if g['key']==rule['domain'])
  rule['inferred_connected_cells']=group.get('connected_interior_cells_inferred',[])
 write('realms.json',result)
 lines=[(OUT/'report-notes.md').read_text(encoding='utf-8'),'','## Inventory coverage','',f"The scan reads {len(d['plugins'])} active plugins and produces {len(worldrows)} non-Tamriel world rows, {len(interiorrows)} interior candidate rows, and {len(eventrows)} script gate-event rows. It indexes {len(refs)} winning placed references. The script scan resolves {result['scope']['winning_pex_providers']} winning PEX providers and retains {len(scripts)} relevant scripts. There are {len(result['scope']['errors'])} parser errors.",'','The rows below are exhaustive for those inventories. Conditional rows without a proved window are conservative candidates, not confirmed traps. They must not be silently presented as proved quest locks.','', '## Classified realm groups','']
 for g in groups:
  lines += [f"### {g['name']}",'',f"Classification: **{g['classification']}**. {g['confidence']}.",'',f"Forms: {', '.join('`'+describe(k)+'`' for field in ['worlds','locations','cells']for k in g.get(field,[])) or 'See the generated interior table.'}",'',f"Entry: {g['entry']}",'',f"Return: {g['return']}",'',f"Quest lock: {g.get('quest_lock','Guard while resident.')}",'',f"Evidence: {'; '.join('`'+x+'`' for x in g['evidence'])}.",'']
  if g.get('stage_windows'):lines+=['Stage/event data: `'+json.dumps(g['stage_windows'],ensure_ascii=False)+'`.','']
 lines+=['## Every non-Tamriel worldspace','','A parent WNAM link is not a travel route. Flags are the winning WRLD DATA byte. All FormIDs are local to their origin plugin. The entry and return columns cite static paths or the group evidence above.','','| Worldspace, origin plugin and FormID | Winner | DATA / cannot fast travel | Location IDs and keywords | Entry | Return | Quest lock | Classification and evidence |','|---|---|---|---|---|---|---|---|']
 for r in worldrows:
  loc='; '.join(describe(x['id'])+' ['+', '.join(y['edid']or y['id']for y in x['keywords'])+']'for x in r['locations'])or'No exterior XLCN; use WRLD identity and interior location rows.'
  ev='; '.join(r['evidence'])
  lines.append('| '+' | '.join(map(md,[describe(r['id']),r['winner'],f"0x{r['world_data_flags']:02X} / {r['cannot_fast_travel']}",loc,r['entry'],r['return'],r['quest_lock'],r['classification']+'; '+r['confidence']+'; '+ev]))+' |')
 lines+=['','## Quest-controlled and scripted interior inventory','','Every row is explicit in `realms.json`. Interior candidates include ordinary teleport destinations and both sides of directly resolved script-controlled doors. A candidate is not automatically an implementer-approved deny. The `gate_calls` and `player_teleports` arrays retain each winning script, function, instruction, attachment, stage, and bound reference.','','| CELL, origin plugin and FormID | Winner | DATA / can travel / cannot wait | Location and keywords | Entry and return | Quest lock | Classification | Checkpoint candidate |','|---|---|---|---|---|---|---|---|']
 for r in interiorrows:
  cp=r['checkpoint'];point=cp.get('placement')if cp else None
  lines.append('| '+' | '.join(map(md,[describe(r['id']),r['winner'],str(r['cell_data_flags_hex'])+' / '+str(r['can_travel_from_here'])+' / '+str(r['cannot_wait']),describe(r['location'])+' ['+', '.join(x['edid']or x['id']for x in r['location_keywords'])+']',r['entry']+' '+r['return'],r['quest_lock']+' '+ '; '.join(f"{c['record']} {c['function']} stage {c['stage']} {c['method']}({c['args']}) door {c['object']}"for c in r['gate_calls']),r['classification']+'; '+r['confidence'],json.dumps(point,ensure_ascii=False)if point else'No safe placement proved; retain true death.']))+' |')
 lines+=['','## Exact quest gate-event data','','These are direct script operations. A lock does not establish which side the player occupies or eliminate alternative entrances. The inferred interval must be qualified by the local domain and the release event. A missing end stage means an event-driven or unresolved release, not an infinite interval.','','| Door | Quest or attachment | Lock stage / function | Release stage candidates | Source / destination CELL |','|---|---|---|---|---|']
 for e in eventrows:lines.append('| '+' | '.join(map(md,[describe(e['door']),describe(e['quest_or_attachment']),str(e['start_stage'])+' '+e['start_call']['script']+'.'+e['start_call']['function'],', '.join(str(c['record'])+' stage '+str(c['stage'])+' '+c['function']for c in e['release_calls'])or'No direct release found',describe(e['source_cell'])+' / '+describe(e['destination_cell'])]))+' |')
 lines+=['','## Checkpoint proposals for every locked or conditional world','','Every proposal is inferred. Existing quest teleport markers establish a real landing point, not a safe navmesh or an encounter-reset contract. Exact transforms use engine XYZ followed by rotation XYZ in radians. No game was launched. The per-interior proposals are in the interior table and JSON.','','| Realm | Proposed marker or arrival | Cell and XYZ | Automatic versus earned | Decision |','|---|---|---|---|---|']
 for r in worldrows:
  if not r['checkpoint']:continue
  cp=r['checkpoint'];p=cp.get('placement')or{}
  lines.append('| '+' | '.join(map(md,[describe(r['id']),describe(p.get('reference'))+' '+str(p.get('basis')or''),describe(p.get('cell'))+' '+str((p.get('position_xyz_radians')or[])[:3]),'Automatic risks moving the checkpoint before arrival or behind a later barrier. Earned preserves true death until explicit activation.',cp['mode']+'; placement inferred, navmesh and quest-gate safety not proved']))+' |')
 lines+=['','## Implementation data','','`realms.json` is the canonical exact data. Its `implementation.deny` contains the named locked domains and the Black Book death-owner exception. `conditional_rules` contains the curated quest windows. `quest_gate_events` contains all directly resolved gate calls. `conservative_fallback_deny` is deliberately broader and contains unresolved cases. Do not confuse it with confirmed lock evidence.','','### Unconditional worldspace and location guards','','Worldspaces: '+', '.join('`'+x+'`'for x in denyworld)+'.','','Location roots, including descendants: '+', '.join('`'+x+'`'for x in denyloc)+'.','','Exact cells: '+', '.join('`'+x+'`'for x in denycell)+'.','','### Flag allow-list','','Only the flag veto is bypassed. Explicit domains, active quest events, and quest-owned recovery still win.','','| Worldspace | Evidence |','|---|---|']
 for a in allow:lines.append('| `'+describe(a['id'])+'` | '+md(a['confidence'])+'; full door chain or group evidence in JSON |')
 lines+=['','### Locked or conditional worlds missed by the WRLD flag','',''+', '.join('`'+describe(r['id'])+'`'for r in worldrows if r['classification']in('Locked','Conditional')and not r['cannot_fast_travel']and not r['nonplayable_or_test'])+'.','','This list includes inferred conditional candidates. Confirmed examples include Coldharbour, Skuldafn, and Pelagius\'s mind. No WRLD-only rule covers the interior table.','','### Unresolved placement and behavior limits','','The machine data lists every conditional row whose direct stage/event window is not proved. A cell or world fallback can prevent external teleport in those cases, at the cost of normal deaths in some returnable places. No amount of inspecting the WRLD byte can turn those cases into proof. Dynamic aliases, linked-reference arrays, quest conditions, geometry, and later gate state can change reachability. No inferred marker is approved for installation without checking its entry-side placement, navigation, and post-stage access.','']
 (OUT/'report.md').write_text('\n'.join(lines),encoding='utf-8')
 print('Generated report.md and realms.json;',len(worldrows),'worlds;',len(interiorrows),'interiors;',len(eventrows),'gate events;',len(allow),'flag exceptions; errors',len(result['scope']['errors']))

if __name__=='__main__':run()
