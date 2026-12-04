"""Read-only release scanners. Generated evidence belongs to .scratch/death-audit."""
import hashlib
import json
from pathlib import Path
import shutil
from .config import OUT, MO2, GAME, MODS, OVERWRITE, PROFILES, PROFILE, source_path


def fingerprint():
    profile = PROFILES / PROFILE
    enabled = [line[1:] for line in (profile / 'modlist.txt').read_text(encoding='utf-8-sig').splitlines() if line.startswith('+')]
    files = [profile / name for name in ('modlist.txt', 'plugins.txt', 'loadorder.txt')]
    files.extend(Path(__file__).parent.glob('*.py'))
    files.extend(Path(__file__).parent / name for name in ('policy.json', 'report-notes.md'))
    for folder in [GAME / 'Data', *[MODS / mod for mod in reversed(enabled)], OVERWRITE]:
        if not folder.exists():
            continue
        files.extend(path for path in folder.iterdir() if path.suffix.casefold() in ('.esm', '.esp', '.esl', '.bsa'))
        for name in ('scripts', 'Scripts'):
            scripts = folder / name
            if scripts.exists():
                files.extend(scripts.rglob('*.pex'))
                break
    rows = [(source_path(path), path.stat().st_size, path.stat().st_mtime_ns) for path in sorted(set(files))]
    return hashlib.sha256(json.dumps([str(MO2), PROFILE, rows]).encode()).hexdigest()


def run(cached=False):
    from . import inventory, supplement, audit, transitions, report, integration
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = fingerprint()
    marker = OUT / 'inputs.json'
    if cached:
        if not marker.exists() or json.loads(marker.read_text())['fingerprint'] != stamp:
            raise ValueError('The selected instance changed or has no audit cache. Run without --cached.')
        return
    marker.unlink(missing_ok=True)
    inventory.scan()
    supplement.run()
    audit.run()
    transitions.run()
    for name in ('policy.json', 'report-notes.md'):
        shutil.copyfile(Path(__file__).parent / name, OUT / name)
    report.run()
    integration.run()
    marker.write_text(json.dumps({'instance': source_path(MO2), 'profile': PROFILE, 'fingerprint': stamp}, indent=2), encoding='utf-8')
