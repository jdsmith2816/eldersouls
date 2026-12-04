"""Winning Papyrus providers, bindings, complete functions, and call evidence."""
from pathlib import Path
import json, re, hashlib
from .config import ROOT, OUT, GAME, MODS, OVERWRITE, source_path
from . import inventory
from .papyrus import pex, assembly
from wjlib import BsaReader
PAT=re.compile(r'enable|disable|setessential|startdeferredkill|enddeferredkill|setnodeath|setcriticalstage|killessential|onenterbleedout|onplayerloadgame|ondeath|moveto|fasttravel|setplayeraidriven|setghost|setinvulnerable|setnobleedoutrecovery|showracemenu|resurrect|setstage|blockactivation|lock|unlock|activate|addspell|removespell|setactorowner|setfactionowner|rentroom|clearroom|purchasehouse|setfactionrank|addtofaction|eldersouls_death|start|stop',re.I)

def save(name,obj):
    (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')

def run():
    d=json.loads((OUT/'scan-cache.json').read_text(encoding='utf-8'))
    records=d['records']; plugins=d['plugins']; enabled=d['enabled_mods']
    worlds=[r for r in records.values() if r['type']=='WRLD']
    save('worlds.json',worlds)
    extras=json.loads((OUT/'extra-attachments.json').read_text(encoding='utf-8')) if (OUT/'extra-attachments.json').exists() else {}
    # Archive loading follows plugin order; all loose files override archives.
    providers={}; archives={}; errors=[]
    _,_,rootfiles=inventory.release()
    for plugin in plugins:
        stem=Path(plugin['name']).stem.casefold()
        for name,path in rootfiles.items():
            if name.endswith('.bsa') and (name[:-4]==stem or name.startswith(stem+' - ')):
                try:
                    b=BsaReader(path); archives[str(path)]=b
                    for member in b.files:
                        if member.endswith('.pex') and member.startswith('scripts\\'):
                            providers[member.replace('\\','/').casefold()]=(str(path),member)
                except Exception as e:errors.append({'archive':str(path),'error':repr(e)})
    for folder in [GAME/'Data']+[MODS/m for m in reversed(enabled)]+[OVERWRITE]:
        scripts=folder/'scripts'
        if not scripts.exists():scripts=folder/'Scripts'
        if scripts.exists():
            for path in scripts.rglob('*.pex'):
                providers['scripts/'+path.relative_to(scripts).as_posix().casefold()]=(str(path),None)
    bindings={}
    for r in list(records.values())+list(d['attachments'].values())+list(extras.values()):
        if r.get('flags', 0) & 0x20:continue
        for s in r.get('scripts',[]):bindings.setdefault(s['name'].casefold(),[]).append({'record':r['id'],'edid':r.get('edid'),'cell':r.get('cell'),'binding':s})
    hits=[]; source_index={}; summaries=[]
    for key,(path,member) in sorted(providers.items()):
        try:
            raw=archives[path].read(member) if member else Path(path).read_bytes()
            # Every winning script provider is read; PAT selects the scripts to parse.
            if not PAT.search(raw.decode('latin1')):continue
            p=pex(raw); name=p['objects'][0]['name']; funcs=[]
            for obj in p['objects']:
                for state in obj['states']:
                    for fn in state['functions']:
                        calls=[]
                        for ins in fn['instructions']:
                            args=[v['value'] for v in ins['args']]
                            if ins['op'] in ('callmethod','callstatic','callparent'):
                                target=str(args[0])+('.'+str(args[1]) if ins['op']=='callstatic' else '')
                                if PAT.search(target):calls.append({'target':target,'args':args,'offset':ins['offset'] if 'offset' in ins else None})
                        funcs.append({'state':state['name'],'name':fn['name'],'calls':calls,'instructions':fn['instructions']})
            if not funcs:continue
            rel=source_path(path)+('::'+member if member else '')
            entry={'name':name,'source':rel,'sha256':hashlib.sha256(raw).hexdigest(),'functions':funcs,'bindings':bindings.get(name.casefold(),[])}
            hits.append(entry)
            critical=any(re.search(r'enablefasttravel|setessential|startdeferredkill|enddeferredkill|resurrect',c['target'],re.I) for f in funcs for c in f['calls'])
            summaries.append({'name':name,'source':rel,'sha256':entry['sha256'],'critical':critical,'functions':[{'name':f['name'],'calls':f['calls']} for f in funcs],'bindings':entry['bindings']})
            dest=OUT/'scripts'/f'{name}.pas';dest.parent.mkdir(exist_ok=True);dest.write_text(assembly(p),encoding='utf-8');source_index[name]=str(dest.relative_to(OUT))
        except Exception as e:errors.append({'script':key,'source':path,'error':repr(e)})
    for b in archives.values():b.close()
    save('script-provider-inventory.json',{key:{'path':source_path(path),'member':member} for key,(path,member) in providers.items()})
    save('script-evidence.json',hits);save('script-summary.json',summaries);save('script-errors.json',errors);save('script-files.json',source_index)
    print('Worlds',len(worlds),'winning PEX providers',len(providers),'relevant scripts',len(hits),'errors',len(errors),flush=True)

