"""Winning records and bed ownership, keyed by origin-plugin:local-FormID."""
from pathlib import Path
from collections import Counter
import json, struct, re, hashlib
from .config import ROOT, OUT, MO2, GAME, MODS, PROFILES, OVERWRITE, PROFILE, source_path
from esp_edit import Record
from .review import GENERATED_PLUGINS


def u32(b):
    return struct.unpack_from('<I', b)[0] if b and len(b) >= 4 else 0


def vmad(b, resolve, quest=False):
    pos = 0
    def take(fmt):
        nonlocal pos
        v = struct.unpack_from('<' + fmt, b, pos)
        pos += struct.calcsize('<' + fmt)
        return v[0] if len(v) == 1 else v
    def text():
        nonlocal pos
        n = take('H'); v = b[pos:pos+n].decode('cp1252'); pos += n
        return v
    ver, fmt, n = take('HHH')
    def value(k):
        if k == 0: return None
        if k >= 11:
            return [value(k-10) for _ in range(take('I'))]
        if k == 1:
            if fmt == 2: unused, alias, fid = take('HhI')
            else: fid, alias, unused = take('IhH')
            return {'form': resolve(fid), 'alias': alias}
        if k == 2: return text()
        if k == 3: return take('i')
        if k == 4: return take('f')
        if k == 5: return bool(take('B'))
        raise ValueError(k)
    def read_scripts(count):
        scripts = []
        for _ in range(count):
            name = text(); status = take('B') if ver >= 4 else 0
            props = []
            for _ in range(take('H')):
                pn = text(); typ = take('B'); ps = take('B') if ver >= 4 else 0
                props.append({'name': pn, 'type': typ, 'status': ps, 'value': value(typ)})
            scripts.append({'name': name, 'status': status, 'properties': props})
        return scripts
    scripts = read_scripts(n)
    if quest and pos < len(b):
        extra_version = take('B'); count = take('H'); filename = text()
        fragments = []
        for _ in range(count):
            stage, unused, stage_index, unknown = take('HhiB')
            script, function = text(), text()
            fragments.append({'stage':stage,'stage_index':stage_index,'script':script,'function':function})
        for script in scripts:
            script['quest_fragments'] = [f for f in fragments if f['script'].casefold()==script['name'].casefold()]
        if pos < len(b):
            for _ in range(take('H')):
                attachment = value(1)
                outer_ver, outer_fmt = ver, fmt
                ver, fmt, count = take('HHH')
                aliases = read_scripts(count)
                for script in aliases: script['alias_attachment'] = attachment
                scripts.extend(aliases)
                ver, fmt = outer_ver, outer_fmt
        assert pos == len(b), (pos,len(b))
    return scripts


def attached_vmad(b, resolve, quest=False):
    return [script for script in vmad(b, resolve, quest=quest) if script['status'] != 3]


def walk(data, start=0, end=None, cell=None, world=None):
    end = len(data) if end is None else end
    p = start
    while p < end:
        tag = data[p:p+4]; size = u32(data[p+4:p+8])
        if tag == b'GRUP':
            kind = struct.unpack_from('<i', data, p+12)[0]
            label = u32(data[p+8:p+12])
            yield from walk(data, p+24, p+size, label if kind == 6 else cell, label if kind == 1 else world)
            p += size
        else:
            yield tag, data[p:p+24+size], cell, world
            p += 24+size


def release():
    profile = PROFILES / PROFILE
    enabled = [s[1:] for s in (profile/'modlist.txt').read_text(encoding='utf-8-sig').splitlines() if s.startswith('+')]
    active = {s[1:].casefold() for s in (profile/'plugins.txt').read_text(encoding='utf-8-sig').splitlines() if s.startswith('*')}
    implicit = ['Skyrim.esm','Update.esm','Dawnguard.esm','HearthFires.esm','Dragonborn.esm']
    order = [s for s in (profile/'loadorder.txt').read_text(encoding='utf-8-sig').splitlines() if s and not s.startswith('#') and (s.casefold() in active or s in implicit)]
    provider = {p.name.casefold(): p for p in (GAME/'Data').iterdir() if p.is_file()}
    for mod in reversed(enabled):
        for p in (MODS/mod).iterdir():
            if p.is_file(): provider[p.name.casefold()] = p
    if OVERWRITE.exists():
        for p in OVERWRITE.iterdir():
            if p.is_file(): provider[p.name.casefold()] = p
    plugins = []
    for name in order:
        path = provider.get(name.casefold())
        if path is None: raise FileNotFoundError(name)
        with path.open('rb') as f:
            h = f.read(24); h += f.read(u32(h[4:8]))
        head = Record(h)
        ms = [d.rstrip(b'\0').decode('cp1252') for t,d in head.subs if t == b'MAST']
        plugins.append({'name':name,'path':source_path(path),'masters':ms,'localized':bool(head.flags & 0x80),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    return plugins, enabled, provider


def resolver(plugin, canonical):
    ms = plugin['masters'] + [plugin['name']]
    def resolve(fid):
        if not fid: return None
        index = fid >> 24
        if index >= len(ms): return f"UNRESOLVED:{plugin['name']}:{fid:08X}"
        return f"{canonical.get(ms[index].casefold(), ms[index])}:{fid & 0xffffff:06X}"
    return resolve


def scan():
    plugins, enabled, provider = release()
    canonical = {p['name'].casefold():p['name'] for p in plugins}
    records = {}; errors = []; totals = Counter()
    source_records = {}
    selected = {b'FURN',b'CELL',b'WRLD',b'FACT',b'NPC_',b'KYWD',b'QUST',b'FLST',b'LCTN',b'INFO',b'DIAL',b'STAT',b'ACTI',b'ARTO',b'EFSH',b'RFCT'}
    for plugin in plugins:
        resolve = resolver(plugin, canonical)
        for tag, raw, cell, world in walk((ROOT/plugin['path']).read_bytes()):
            totals[tag.decode()] += 1
            if tag not in selected: continue
            r = Record(raw)
            entry = {'id':resolve(r.fid),'type':r.type,'edid':r.text(b'EDID'),'winner':plugin['name'],'provider':plugin['path'],'flags':r.flags}
            entry['record_sha256'] = hashlib.sha256(raw).hexdigest()
            full = r.get(b'FULL')
            if full:
                entry['full'] = {'string_id':u32(full)} if plugin['localized'] else r.text(b'FULL')
            for field in [b'XOWN',b'XLCN',b'WNAM',b'PNAM',b'KNAM']:
                if r.get(field): entry[field.decode()] = resolve(u32(r.get(field)))
            if r.get(b'XRNK'): entry['XRNK'] = struct.unpack('<i', r.get(b'XRNK'))[0]
            if tag in (b'STAT', b'ACTI', b'ARTO', b'EFSH', b'RFCT'):
                entry['model'] = r.text(b'MODL')
            for field in [b'KWDA',b'LNAM']:
                vals = [resolve(v[0]) for t,d in r.subs if t==field for v in struct.iter_unpack('<I',d)]
                if vals: entry[field.decode()] = vals
            if tag == b'FURN':
                entry['model'] = r.text(b'MODL')
                entry['marker_types'] = [struct.unpack_from('<H',d)[0] for t,d in r.subs if t==b'FNPR']
                entry['marker_keywords'] = [resolve(u32(d)) for t,d in r.subs if t==b'FNMK']
            if tag == b'WRLD':
                entry['world_flags'] = u32((r.get(b'DATA') or b'').ljust(4, b'\0'))
            if tag == b'CELL':
                entry['world'] = resolve(world)
                entry['data'] = (r.get(b'DATA') or b'').hex()
                if r.get(b'XCLC'): entry['grid'] = list(struct.unpack_from('<ii',r.get(b'XCLC')))
            if tag == b'NPC_':
                entry['factions'] = [{'faction':resolve(u32(d)),'rank':struct.unpack_from('<b',d,4)[0]} for t,d in r.subs if t==b'SNAM' and len(d)>=5]
            if r.get(b'VMAD'):
                try: entry['scripts'] = attached_vmad(r.get(b'VMAD'),resolve,quest=tag==b'QUST')
                except Exception as e: errors.append({'record':entry['id'],'error':repr(e)})
            if tag == b'QUST':
                aliases = []; alias = None
                for t,d in r.subs:
                    if t in (b'ALST',b'ALLS'):
                        alias = {'index':u32(d),'kind':t.decode()}; aliases.append(alias)
                    elif alias is not None:
                        if t == b'ALID': alias['name'] = d.rstrip(b'\0').decode('cp1252')
                        elif t in (b'ALFR',b'ALCO',b'ALUA',b'ALEQ'): alias[t.decode()] = resolve(u32(d))
                        elif t in (b'ALCA',b'ALEA',b'ALFA'): alias[t.decode()] = u32(d)
                        elif t == b'ALED': alias = None
                        elif t == b'FNAM': alias['flags'] = u32(d)
                if aliases: entry['aliases'] = aliases
            records[entry['id']] = entry
            if plugin['name'].casefold() not in GENERATED_PLUGINS:
                source_records[entry['id']] = entry
    beds = {k:v for k,v in records.items() if v['type']=='FURN' and re.search(r'bed|sleep|coffin|civilwarcot', (v.get('edid') or '')+' '+(v.get('model') or ''), re.I)}
    refs = {}; doors = {}; attachments = {}
    source_attachments = {}
    for plugin in plugins:
        resolve = resolver(plugin,canonical)
        for tag,raw,cell,world in walk((ROOT/plugin['path']).read_bytes()):
            if tag not in (b'REFR',b'ACHR'): continue
            r = Record(raw); identity = resolve(r.fid); base = resolve(u32(r.get(b'NAME')))
            attachments.pop(identity, None)
            doors.pop(identity, None)
            refs.pop(identity, None)
            if plugin['name'].casefold() not in GENERATED_PLUGINS:
                source_attachments.pop(identity, None)
            if r.get(b'VMAD'):
                try:
                    attachments[identity] = {'id':identity,'type':r.type,'edid':r.text(b'EDID'),'winner':plugin['name'],'scripts':attached_vmad(r.get(b'VMAD'),resolve),'cell':resolve(cell),'base':base}
                    attachments[identity]['record_sha256'] = hashlib.sha256(raw).hexdigest()
                except Exception as e: errors.append({'record':identity,'error':repr(e)})
            if plugin['name'].casefold() not in GENERATED_PLUGINS and identity in attachments:
                source_attachments[identity] = attachments[identity]
            if r.get(b'XTEL'):
                doors[identity] = {'id':identity,'cell':resolve(cell),'world':resolve(world),'target':resolve(u32(r.get(b'XTEL'))),'flags':r.flags}
            if base not in beds: continue
            entry = {'id':identity,'base':base,'cell':resolve(cell),'world':resolve(world),'winner':plugin['name'],'provider':plugin['path'],'flags':r.flags,'edid':r.text(b'EDID'),'owner':resolve(u32(r.get(b'XOWN'))),'rank':struct.unpack('<i',r.get(b'XRNK'))[0] if r.get(b'XRNK') else None,'enable_parent':resolve(u32(r.get(b'XESP'))),'location':resolve(u32(r.get(b'XLCN')))}
            if r.get(b'DATA') and len(r.get(b'DATA'))>=24: entry['position'] = list(struct.unpack('<6f',r.get(b'DATA')[:24]))
            refs[identity] = entry
    result = {'plugins':plugins,'enabled_mods':enabled,'records':records,'bed_bases':list(beds),'refs':refs,'doors':doors,'attachments':attachments,'errors':errors,'record_versions_scanned':dict(totals)}
    result['source_records'] = {
        key: source_records.get(key) for key, record in records.items()
        if record['winner'].casefold() in GENERATED_PLUGINS}
    result['source_records'].update({
        key: source_attachments.get(key) for key, record in attachments.items()
        if record['winner'].casefold() in GENERATED_PLUGINS})
    (OUT/'scan-cache.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    print('Scanned',len(plugins),'plugins;',len(beds),'bed-like bases;',len(refs),'references; errors',len(errors),flush=True)
    return result


