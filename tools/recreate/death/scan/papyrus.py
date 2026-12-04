"""Read Skyrim PEX instructions without executing the script."""
import sys, json, hashlib
from .config import ROOT
sys.path.insert(0, str(ROOT / 'tools/fix/serana'))
from pex import Reader, ARGS, VARIADIC
OPS = 'nop iadd fadd isub fsub imul fmul idiv fdiv imod not ineg fneg assign cast cmp_eq cmp_lt cmp_lte cmp_gt cmp_gte jmp jmpt jmpf callmethod callparent callstatic return strcat propget propset array_create array_length array_getelement array_setelement array_findelement array_rfindelement'.split()

def pex(data):
    r = Reader(data)
    assert r.take('I') == 0xFA57C0DE
    header = dict(zip(['major','minor','game','time'],r.take('BBHQ')))
    header.update(zip(['source','user','computer'],[r.wstring() for _ in range(3)]))
    strings = [r.wstring() for _ in range(r.take('H'))]
    s = lambda: strings[r.take('H')]
    debug = []
    if r.take('B'):
        header['debug_time'] = r.take('Q')
        for _ in range(r.take('H')):
            o,st,f = s(),s(),s()
            typ = r.take('B')
            lines = [r.take('H') for _ in range(r.take('H'))]
            debug.append(dict(object=o,state=st,function=f,type=typ,lines=lines))
    flags = {s():r.take('B') for _ in range(r.take('H'))}
    def value():
        kind = r.take('B')
        v = {0:lambda:None,1:s,2:s,3:lambda:r.take('i'),4:lambda:r.take('f'),5:lambda:bool(r.take('B'))}[kind]()
        return {'kind':kind,'value':v}
    def fn():
        f = dict(returns=s(),doc=s(),user_flags=r.take('I'),flags=r.take('B'))
        f['params'] = [(s(),s()) for _ in range(r.take('H'))]
        f['locals'] = [(s(),s()) for _ in range(r.take('H'))]
        ins = []
        for _ in range(r.take('H')):
            offset = r.pos
            op = r.take('B')
            args = [value() for _ in range(ARGS[op])]
            if op in VARIADIC:
                count = value()
                args.append(count)
                args += [value() for _ in range(count['value'])]
            ins.append(dict(offset=offset,op=OPS[op],args=args))
        f['instructions'] = ins
        return f
    objects=[]
    for _ in range(r.take('H')):
        o = dict(name=s())
        size=r.take('I'); end=r.pos+size-4
        o.update(parent=s(),doc=s(),user_flags=r.take('I'),auto_state=s())
        o['variables'] = [dict(name=s(),type=s(),flags=r.take('I'),value=value()) for _ in range(r.take('H'))]
        props=[]
        for _ in range(r.take('H')):
            p=dict(name=s(),type=s(),doc=s(),user_flags=r.take('I'),flags=r.take('B'))
            if p['flags'] & 4:p['auto_var']=s()
            else:
                if p['flags'] & 1:p['get']=fn()
                if p['flags'] & 2:p['set']=fn()
            props.append(p)
        o['properties']=props
        states=[]
        for _ in range(r.take('H')):
            state=dict(name=s(),functions=[])
            for _ in range(r.take('H')):
                name=s(); f=fn();f['name']=name;state['functions'].append(f)
            states.append(state)
        o['states']=states
        assert r.pos==end,(r.pos,end)
        objects.append(o)
    assert r.pos==len(data)
    return dict(header=header,strings=strings,debug=debug,flags=flags,objects=objects)

def code_sha256(data):
    """Hash a PEX's compiled code without its build stamps or the order the compiler emits members in.

    The Papyrus compiler writes the compile and source times into the header and emits
    variables, properties and functions in no fixed order, so two builds of one source differ
    in bytes. Header, string table, debug lines and byte offsets are left out.
    """
    p = pex(data)
    def function(f):
        return {**f, 'instructions': [{'op': i['op'], 'args': i['args']} for i in f['instructions']]}
    def named(rows):
        return sorted(rows, key=lambda row: row['name'].casefold())
    objects = [{**o, 'variables': named(o['variables']),
                'properties': named([{k: function(v) if k in ('get', 'set') else v for k, v in prop.items()} for prop in o['properties']]),
                'states': named([{'name': state['name'], 'functions': named([function(f) for f in state['functions']])} for state in o['states']])}
               for o in p['objects']]
    return hashlib.sha256(json.dumps({'flags': p['flags'], 'objects': objects}, sort_keys=True).encode()).hexdigest()

def assembly(p):
    lines=['; Complete instruction disassembly exported by audit.py. Not Papyrus source.', '; Values retain identifier/string distinctions. @ offsets are byte offsets in the PEX.', '.info',json.dumps(p['header']),'.endInfo','.userFlags',json.dumps(p['flags']),'.endUserFlags','.stringTable']
    lines += [f'{i}: {json.dumps(s)}' for i,s in enumerate(p['strings'])]
    lines += ['.endStringTable','.debugInfo']+[json.dumps(x) for x in p['debug']]+['.endDebugInfo']
    def val(a):
        return json.dumps(a['value']) if a['kind']==2 else 'None' if a['kind']==0 else str(a['value'])
    def function(f):
        ls=[f".function {f.get('name','accessor')} returns {f['returns']} flags {f['flags']} userflags {f['user_flags']}",f".docString {json.dumps(f['doc'])}"]
        ls += [f'.param {n} {t}' for n,t in f['params']]+[f'.local {n} {t}' for n,t in f['locals']]
        ls += [f"{i:04d} @{x['offset']:06X}: {x['op']} "+' '.join(val(a) for a in x['args']) for i,x in enumerate(f['instructions'])]
        return ls+['.endFunction']
    for o in p['objects']:
        lines += [f".object {o['name']} extends {o['parent']} auto_state {json.dumps(o['auto_state'])} userflags {o['user_flags']}",f".docString {json.dumps(o['doc'])}"]
        lines += [f".variable {v['name']} {v['type']} flags {v['flags']} = {val(v['value'])}" for v in o['variables']]
        for pr in o['properties']:
            lines += ['.property '+json.dumps({k:v for k,v in pr.items() if k not in ('get','set')})]
            for a in ('get','set'):
                if a in pr:lines+=function(pr[a])
            lines+=['.endProperty']
        for st in o['states']:
            lines += [f".state {json.dumps(st['name'])}"]
            for f in st['functions']:lines+=function(f)
            lines+=['.endState']
        lines+=['.endObject']
    return '\n'.join(lines)+'\n'

