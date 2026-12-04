"""Resolve property/alias identities in Papyrus call sites, without executing scripts.
Branches are not evaluated. Each call is evidence of a possible operation, not reachability proof.
"""
import json,re
from .config import OUT


def precursors(script, target):
    """Retain local callers back to activation, trigger, dialogue, and quest events."""
    pending = [target.casefold()]
    visited = set()
    result = []
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        for function in script['functions']:
            for instruction in function['instructions']:
                args = [arg['value'] for arg in instruction['args']]
                if instruction['op'] in ('callmethod', 'callparent') and str(args[0]).casefold() == name:
                    result.append({'function': function['name'], 'calls': name, 'offset': instruction['offset']})
                    pending.append(function['name'].casefold())
    return {'callers': result, 'entry_events': sorted({name for name in visited if re.search(r'^on|^fragment_', name)}),
            'qualification': 'Static caller chain; conditions and player identity still require review.'}

def run():
 d=json.loads((OUT/'scan-cache.json').read_text(encoding='utf-8'));records=d['records'];refs=json.loads((OUT/'references.json').read_text(encoding='utf-8'))
 scripts=json.loads((OUT/'script-evidence.json').read_text(encoding='utf-8'))
 def display(v):
  if isinstance(v,dict) and 'form'in v:
   if not v['form']:return 'None'
   key=v['form'];r=records.get(key) or refs.get(key) or {};alias=v.get('alias',-1)
   if alias>=0:
    a=next((a for a in r.get('aliases',[]) if a['index']==alias),{})
    if a.get('ALFR'):return display({'form':a['ALFR']})
    return key+'.alias('+str(a.get('name',alias))+')'
   return key+' '+str(r.get('edid') or '')
  return str(v)
 calls=[]
 for s in scripts:
  precursor_cache={}
  for binding in s['bindings'] or [{'record':None,'binding':{'properties':[]}}]:
   b=binding['binding'];base={('::'+p['name']+'_var').lower():p['value'] for p in b['properties']}
   inherited={p['name'].casefold():p['value'] for sc in records.get(binding['record'],{}).get('scripts',[]) for p in sc['properties']}
   inherited.update({p['name'].casefold():p['value'] for p in b['properties']})
   base['self']=b.get('alias_attachment') or {'form':binding['record'],'alias':-1}
   stmap={f['function']:f['stage'] for f in b.get('quest_fragments',[])}
   for f in s['functions']:
    env=dict(base)
    def val(v):return env.get(v.lower(),v) if isinstance(v,str) else v
    for idx,i in enumerate(f['instructions']):
     a=[v['value'] for v in i['args']];op=i['op'];obj=None
     if op in ('assign','cast'):env[str(a[0]).lower()]=val(a[1])
     elif op=='propget':
      obj=val(a[1]);key=obj.get('form') if isinstance(obj,dict) else None
      props=inherited if key==binding['record'] else {p['name'].casefold():p['value'] for sc in records.get(key,{}).get('scripts',[]) for p in sc['properties']}
      env[str(a[2]).lower()]=props.get(a[0].casefold(),display(obj)+'.'+a[0])
     elif op in ('callmethod','callstatic'):
      if op=='callmethod':method=a[0];obj=val(a[1]);dest=a[2];args=[val(x) for x in a[4:]];objtxt=display(obj)
      else:method=a[0]+'.'+a[1];dest=a[2];args=[val(x) for x in a[4:]];objtxt=''
      expr=(objtxt+'.'if objtxt else '')+method+'('+', '.join(display(v) for v in args)+')'
      env[str(dest).lower()]=obj if isinstance(obj,dict) and method.lower() in ('getref','getactorref','getreference','getactorreference') else expr[:500]
      if isinstance(obj,dict) and method.lower()=='getlinkedref' and obj.get('form') in refs:
       linked=refs[obj['form']].get('linked_refs',[])
       if len(linked)==1:env[str(dest).lower()]={'form':linked[0],'alias':-1}
      if method.lower()=='getowningquest' and binding['record'] in records and records[binding['record']]['type']=='QUST':
       env[str(dest).lower()]={'form':binding['record'],'alias':-1}
      if re.search('MoveTo|fasttravel|controls|essential|deferredkill|resurrect|Lock|BlockActivation|SetGhost|SetInvulnerable|SetNoBleedoutRecovery|SetNoDeath|SetActorOwner|SetFactionOwner|RentRoom|ClearRoom|PurchaseHouse|SetFactionRank|AddToFaction|SetStage|(?:TryTo)?(?:Enable|Disable)(?:NoWait)?$|^Start$|^Stop$',method,re.I):
       if f['name'] not in precursor_cache:precursor_cache[f['name']]=precursors(s, f['name'])
       calls.append({'script':s['name'],'source':s['source'],'sha256':s['sha256'],'record':binding['record'],'function':f['name'],'state':f['state'],'stage':stmap.get(f['name']),'instruction':idx,'method':method,'object':obj,'args':args,'expression':expr,'player_triggered_precursors':precursor_cache[f['name']]})
 (OUT/'transitions.json').write_text(json.dumps(calls,ensure_ascii=False),encoding='utf-8')
 grouped={}
 for c in calls:
  if re.search(r'getplayer|playerref|alias\(player|000014',c['expression'],re.I) or re.search('fasttravel',c['method'],re.I):
   plugin=(c['record'] or 'unbound').split(':')[0];grouped.setdefault(plugin,[]).append(c)
 for plugin,rows in grouped.items():
  dest=OUT/'calls'/f'{plugin}.txt';dest.parent.mkdir(exist_ok=True)
  dest.write_text('\n'.join(f"{c['record']} {c['script']} {c['function']} stage={c['stage']} instruction={c['instruction']} {c['expression']}" for c in rows)+'\n',encoding='utf-8')
 print('Resolved call sites',len(calls),'player/global groups',len(grouped))
