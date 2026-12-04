# Reconstruction

Read this guide before you rebuild or repair the 1.5.3 reference in `lanes\original`, restore the DS3 outputs, or classify SKSE plugins. `AGENTS.md` holds the rules that apply to every task.

## Rebuild the 1.5.3 reference

- Rebuild or repair the 1.5.3 reference from archives: `ES_MO2=lanes/original python tools\reconstruct\install.py` (resumable; reports to `Outputs\reports`). This tool, `placeholders.py` and `fix_ds3_names.py` refuse to write into `MO2`.
- Keep MO2's panes intact with placeholders: `ES_MO2=lanes/original python tools\reconstruct\placeholders.py`.
- Reapply English DS3 names after a DS3 reinstall: `ES_MO2=lanes/original python tools\reconstruct\fix_ds3_names.py`.

## Restore the DS3 outputs in Classic

Restore the exact 1.5.3 DS3 outputs in the closed Classic instance from the manual 1.1.5 archive and original list patches: `python tools\reconstruct\restore_ds3.py`. This verifies all recoverable output hashes, backs up replaced files under `.scratch\ds3\backup`, and omits the unused New Armoury patch and the unreferenced `wp_a_1013` textures, which cannot be rebuilt from that source.

## Classify SKSE plugins

Classify SKSE plugins by declared runtime: `python tools\reconstruct\skse_audit.py [FOLDER]`.
