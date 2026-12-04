"""Resolve death-plugin consumers and stock effect candidates in the selected load order."""
import json
from .config import OUT


def run():
    data = json.loads((OUT / 'scan-cache.json').read_text(encoding='utf-8'))
    scripts = json.loads((OUT / 'script-evidence.json').read_text(encoding='utf-8'))
    consumers = [plugin for plugin in data['plugins']
                 if any(master.casefold() == 'elder souls - death.esp' for master in plugin['masters'])]
    bindings = []
    for record in [*data['records'].values(), *data['attachments'].values(),
                   *json.loads((OUT / 'extra-attachments.json').read_text(encoding='utf-8')).values()]:
        for binding in record.get('scripts', []):
            if 'eldersouls_death' in binding['name'].casefold():
                bindings.append({'record': record['id'], 'edid': record.get('edid'), 'binding': binding})
    script_consumers = []
    for script in scripts:
        functions = [function for function in script['functions']
                     if 'eldersouls_death' in json.dumps(function).casefold()]
        if functions:
            script_consumers.append({'script': script['name'], 'source': script['source'],
                                     'sha256': script['sha256'], 'functions': functions, 'bindings': script['bindings']})
    effects = [record for record in data['records'].values()
               if record['type'] in ('STAT', 'ACTI', 'ARTO', 'EFSH', 'RFCT')
               and any(token in ((record.get('edid') or '') + ' ' + (record.get('model') or '')).casefold()
                       for token in ('beam', 'lightpillar', 'magicfirepillar', 'lightcolumn', 'sunshaft', 'fog'))]
    result = {'plugin_consumers': consumers, 'death_bindings': bindings,
              'script_consumers': script_consumers, 'effect_candidates': effects,
              'method': 'Selected active winners only; plugin masters and exact VMAD bindings, not untyped byte-pattern FormID guesses.'}
    (OUT / 'integration.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
