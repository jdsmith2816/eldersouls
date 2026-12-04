# Creation Kit

Read this guide before you deploy or launch the Creation Kit. `AGENTS.md` holds the rules that apply to every task. The editor's own reference guides are in `docs\guides\creation-kit`. To generate faces with the editor, read [the FaceGen guide](facegen.md) too.

## Deploy

Deploy the Steam Creation Kit and pinned CKPE: `python tools\upgrade\creation_kit.py [--adapter N] [--gpu-preference 0|1|2]` (all lanes closed).

- The optional adapter index and Windows GPU preference (the curator's is 1, the integrated GPU) belong to the authoring machine; Windows keys the preference by `CreationKit.exe`'s absolute path, and `lane.py rename` and `swap` move it with the instance.
- The command preserves the game executable and masters, records editor files under `.scratch\facegen\editor-deployment`, and sets 2048 tint with NIF/DDS export enabled and TGA/automatic export disabled.
- The Creation Kit stays installed; `tools\wabbajack\compile.py` ignores every recorded editor file.

## Launch

Launch it as the MO2 executable `Creation Kit` (`ckpe_loader.exe`).

## Editor files in the Stock Game root

CKPE loads through `winhttp.dll` in the Stock Game root, and Skyrim 1.6.1170 also loads that file and `CKPE.dll`. Leave both files in place when you launch the game. The game runs normally with them loaded. The compiled list never contains them.
