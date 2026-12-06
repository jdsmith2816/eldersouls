# Spell Perk Item Distributor 4.4

This is powerofthree's SPID 4.4 rebuilt for Skyrim 1.5.97 and 1.6.1170 with unchanged distribution behavior.
The source is [revision 0307cfd8fb9c7a9f0931e58427fcfaa7b8bdfbef](https://github.com/powerof3/Spell-Perk-Item-Distributor/tree/0307cfd8fb9c7a9f0931e58427fcfaa7b8bdfbef), under its original [MIT license](LICENSE).

Build with `plugins\build.cmd --target spell-perk-item-distributor`.
The output is `po3_SpellPerkItemDistributor.dll`. It reads the original `Data\*_DISTR.ini` files with the same syntax.
Config discovery checks only the filename and keeps 4.4's case-sensitive `_DISTR` and `.ini` checks.

Build the standalone parser check with `plugins\build.cmd --target spid-parser-check`.
Run `python plugins\spell-perk-item-distributor\tests\check_parser.py` from the repository root.

For an in-game distribution check, copy `tests/SPIDReview_DISTR.ini` into a disposable dev lane's Data folder before launching.
Load a cell, then run `python plugins/spell-perk-item-distributor/tests/check_distribution.py --port <port> --out <evidence-folder>`.
The check places a fresh Lydia and verifies her distributed spell, perk, and seven iron ingots without saving.
Remove the fixture after closing the game.
