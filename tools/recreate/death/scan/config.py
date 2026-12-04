"""Selected read-only instance and the audit's generated output directory."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'tools/reconstruct'))
from paths import MO2, GAME, instance_path

OUT = ROOT / '.scratch/death-audit'
PROFILE = '1. Elder Souls'
MODS = instance_path(MO2, 'mod_directory', MO2 / 'mods')
PROFILES = instance_path(MO2, 'profiles_directory', MO2 / 'profiles')
OVERWRITE = instance_path(MO2, 'overwrite_directory', MO2 / 'overwrite')


def source_path(path):
    path = Path(path)
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
