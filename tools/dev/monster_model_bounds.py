"""Read live actor/body or dropped-model NIF geometry when record bounds are unusable."""
from pathlib import Path
import hashlib
import sys
from types import SimpleNamespace

import devbench_rows as rows
sys.path.insert(0, str(rows.ROOT))
from tools.audit.tree_geometry import Geometry
from tools.reconstruct.wjlib import BsaReader


def model_bounds(row, target):
    base = rows.reference(row.papyrus("ObjectReference", "GetBaseObject", (), target))
    kind = row.papyrus("Form", "GetType", (), base)
    if kind == 43:
        models = row.subject_models.get(target["form"], [])
    else:
        model = (row.papyrus("Armor", "GetModelPath", (False,), base) if kind == 26
                 else row.papyrus("Form", "GetWorldModelPath", (), base))
        models = [model] if isinstance(model, str) and model else []
    if not models:
        raise RuntimeError("The zero-bound subject has no base model")
    geometries = [model_geometry(row, "meshes/" + model.replace("\\", "/").removeprefix("meshes/")) for model in models]
    low = [min(value["min"][axis] for value in geometries) for axis in range(3)]
    high = [max(value["max"][axis] for value in geometries) for axis in range(3)]
    scale = float(row.papyrus("ObjectReference", "GetScale", (), target))
    info = dict(geometries[0]) if len(geometries) == 1 else dict(source="base-nif", models=geometries)
    info.update(min=low, max=high, scale=scale)
    dimensions = [(high[axis] - low[axis]) * scale for axis in range(3)]
    return dict(Width=dimensions[0], Length=dimensions[1], Height=dimensions[2]), info


def model_geometry(row, member):
    if Path(member).is_absolute() or ".." in Path(member).parts:
        raise RuntimeError("The model path leaves the lane")
    lane = Path(getattr(row, "target", None) or row.instance)
    data_dir = lane / "Game/Data"
    loose = data_dir / member
    if loose.is_file():
        data, source = loose.read_bytes(), str(loose)
    else:
        matches = []
        for archive in data_dir.glob("*.bsa"):
            reader = BsaReader(archive)
            try:
                found = next((name for name in reader.files if name.replace("\\", "/").casefold() == member.casefold()), None)
                if found is not None:
                    matches.append((reader.read(found), str(archive)))
            finally:
                reader.close()
        if not matches:
            raise RuntimeError("The base model is absent from the lane: " + member)
        if len({hashlib.sha256(value).digest() for value, _ in matches}) != 1:
            raise RuntimeError("Conflicting archived models require a winning provider: " + member)
        data, source = matches[-1]
    work = rows.ROOT / ".scratch/monster-sweep/model-bounds"
    geometry = Geometry(SimpleNamespace(asset=lambda _model: (source, data)), work)
    result = geometry.load(member)
    if result is None:
        raise RuntimeError("Cannot read base NIF bounds: " + str(geometry.errors))
    low, high = result["bounds"]
    return dict(source="base-nif", model=member, provider=source, sha256=hashlib.sha256(data).hexdigest(),
                min=low.tolist(), max=high.tolist())
