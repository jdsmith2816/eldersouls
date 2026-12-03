# Dear Diary custom-skill labels

This patch hides skill markers with no Custom Skills data instead of showing `undefined`. It uses vanilla skill modifiers only for a complete skill array. It preserves Dear Diary's Extended UI layout and Wood and Paper artwork.

## Build

Install Java and JPEXS FFDec 20.1.0. From the repository root, select the instance and run the build in PowerShell:

```powershell
$env:ES_MO2 = 'lanes/classic'
python tools\recreate\csf-ui\build.py --ffdec <ffdec.jar>
```

Without `ES_MO2`, the build uses `MO2`. Instance paths come from `tools/reconstruct/paths.py`.

The input is `mods/Dear Diary/interface/statsmenu.swf` in that instance. The build requires Dear Diary 3.0 Extended UI 16:9 with SHA-256 `658999cc9921ff5e2b5c9a604d701e2a52a89fde7791c75ea4ba3b1b2a035a1a`.

FFDec exports scripts into a temporary directory outside the repository. The build applies `StatsMenu.patch` and imports only the changed StatsMenu script. Temporary scripts are removed when the build exits. The repository contains only the patch, not Dear Diary's complete script.

`StatsMenu.patch` contains six added lines, one modified line, and one exact context line. Each line starts with `+` for an addition, `-` for a removal, or a space for context. The context and removed line must match together exactly once or the build fails.

The output is `dist/interface/statsmenu.swf`. The `Dear Diary - Custom Skills Fix` entry in `tools/upgrade/manifest.toml` installs that file above Dear Diary. The build does not change the installed menu or launch MO2 or Skyrim.

`dist/build.log` records FFDec output. `dist/build-audit.json` records the SWF hashes and confirms that only one script tag changed. All non-script tags must remain identical.
