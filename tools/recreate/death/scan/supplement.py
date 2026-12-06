"""Index all references and remaining VMAD attachments for the realm audit."""
import hashlib, json, struct
from .config import ROOT, OUT
from . import inventory
from esp_edit import Record
from .review import GENERATED_PLUGINS

def run():
 d=json.loads((OUT/'scan-cache.json').read_text(encoding='utf-8'));canonical={p['name'].casefold():p['name'] for p in d['plugins']}
 refs={};source_refs={};extra={};quests={};errors=[]
 for plugin in d['plugins']:
  resolve=inventory.resolver(plugin,canonical)
  for tag,raw,cell,world in inventory.walk((ROOT/plugin['path']).read_bytes()):
   r=Record(raw);identity=resolve(r.fid)
   extra.pop(identity, None)
   if tag in (b'REFR',b'ACHR'):
    x={'id':identity,'type':r.type,'edid':r.text(b'EDID'),'winner':plugin['name'],'cell':resolve(cell),'world':resolve(world),'base':resolve(inventory.u32(r.get(b'NAME'))),'flags':r.flags}
    if r.get(b'XTEL') or r.get(b'VMAD'):x['record_sha256']=hashlib.sha256(raw).hexdigest()
    if (x['base'] in ('Skyrim.esm:000034','Skyrim.esm:00003B') or r.get(b'XTEL')) and r.get(b'DATA') and len(r.get(b'DATA'))>=24:x['position']=list(struct.unpack_from('<6f',r.get(b'DATA')))
    if r.get(b'XTEL') and len(r.get(b'XTEL'))>=28:x['teleport_arrival']=list(struct.unpack_from('<6f',r.get(b'XTEL'),4))
    if r.get(b'XLKR'):x['linked_refs']=[resolve(inventory.u32(v[-4:])) for t,v in r.subs if t==b'XLKR']
    if r.get(b'XESP'):x['enable_parent']=resolve(inventory.u32(r.get(b'XESP')))
    if r.get(b'XLOC'):x['lock_data']=r.get(b'XLOC').hex()
    if r.get(b'XTEL'):x['target']=resolve(inventory.u32(r.get(b'XTEL')))
    refs[identity]=x
    if plugin['name'].casefold() not in GENERATED_PLUGINS:source_refs[identity]=x
   if tag==b'QUST':
    stages=[];stage=None
    for t,v in r.subs:
     if t==b'INDX':stage={'index':struct.unpack_from('<H',v)[0],'flags':v[2:].hex(),'logs':[]};stages.append(stage)
     if t==b'CNAM' and stage is not None:stage['logs'].append(v.rstrip(b'\0').decode('cp1252','replace'))
    quests[identity]={'stages':stages,'conditions':[v.hex() for t,v in r.subs if t==b'CTDA']}
   if r.get(b'VMAD') and identity not in d['records'] and identity not in d['attachments']:
    x={'id':identity,'type':r.type,'edid':r.text(b'EDID'),'winner':plugin['name'],'cell':resolve(cell)}
    x['record_sha256']=hashlib.sha256(raw).hexdigest()
    try:x['scripts']=inventory.attached_vmad(r.get(b'VMAD'),resolve,quest=False)
    except Exception as e:errors.append({'id':identity,'error':repr(e)})
    extra[identity]=x
 sources={key:source_refs.get(key) for key,row in refs.items() if row['winner'].casefold() in GENERATED_PLUGINS}
 sources.update(d.get('source_records',{}))
 (OUT/'review-records.json').write_text(json.dumps(sources,ensure_ascii=False),encoding='utf-8')
 for n,obj in [('references.json',refs),('extra-attachments.json',extra),('quest-stages.json',quests),('supplement-errors.json',errors)]:
  (OUT/n).write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
 print('References',len(refs),'additional attachments',len(extra),'quests',len(quests),'errors',len(errors))
