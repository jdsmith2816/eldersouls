# FaceGen

Read this guide before you generate or package FaceGen. `AGENTS.md` holds the rules that apply to every task. The editor that exports the faces is covered in [the Creation Kit guide](creation-kit.md).

Regenerate FaceGen only after the repaired plugins are installed (see "Classic archive and patch order" in `AGENTS.md`).

## Generate

1. Before launching CK for generation, hide existing loose target faces with `python tools\facegen\loose.py hide`. MO2 otherwise directs writes to their original mod instead of `overwrite`.
2. Generate the faces in CK.
3. After closing CK and MO2, restore them with `python tools\facegen\loose.py restore`. The hash-checked originals remain under `.scratch\facegen\hidden` until restoration; generated faces stay in `overwrite`.

## Actors without generated faces

- Chargen presets and the Player base record are excluded because CK does not export their FaceGen.
- The audit also excludes headless DefaultRace/invisible actors and zero-headpart males of specific mannequin or creature races whose defaults are empty or use fixed non-tint meshes.
- Preserve those excluded actors' shipped FaceGen providers.
- The player's face is built from the save at runtime.

## Package

1. Package generated FaceGen with the lane closed: `python tools\facegen\package.py --prepare`, then `--open-cao` and press Run once in Cathedral Assets Optimizer, then `--verify` and `--install`. Archives stay under 1.96 GB and load through light-flagged empty plugins. Beasts and children stay loose.
2. Then run `python tools\facegen\providers.py --apply`: a generated pair replaces another mod's loose FaceGen unless no generated pair exists or the loose face uses textures only its own mod ships, because loose files override archives.
