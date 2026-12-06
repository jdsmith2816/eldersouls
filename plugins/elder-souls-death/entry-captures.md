# Guarded entry capture list

Candidate defaults. All four require in-game comparison before curator approval.

Each row is a static candidate, not permission to enable a disabled or debug reference. Enter through its owning quest.
For each row, capture all four candidates using `SetEntryShaderCandidate`, then restore candidate -1 and capture the type default.
Record the capture ID, reference, chosen shader, and any per-object exception. Confirm cancellation before continuing the quest.

| Capture | Reference | Destination | Domain | Type default | Evidence |
|---|---|---|---|---|---|
| E0001 | `Dragonborn.esm:016FE9` | `Dragonborn.esm:016E30` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0002 | `Dragonborn.esm:017F8C` | `Dragonborn.esm:016E2E` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0003 | `Dragonborn.esm:017FF1` | `Dragonborn.esm:01EE05` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0004 | `Dragonborn.esm:01DC54` | `Dragonborn.esm:01EE15` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0005 | `Dragonborn.esm:01EE1A` | `Dragonborn.esm:01EDE7` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0006 | `Dragonborn.esm:01EE1C` | `Dragonborn.esm:01EDE5` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0007 | `Dragonborn.esm:01EE1E` | `Dragonborn.esm:016E2F` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0008 | `Dragonborn.esm:02C583` | `Dragonborn.esm:016E2E` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0009 | `Dragonborn.esm:02C584` | `Dragonborn.esm:01EE15` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0010 | `Dragonborn.esm:02C585` | `Dragonborn.esm:016E30` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0011 | `Dragonborn.esm:02C586` | `Dragonborn.esm:01EDE7` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0012 | `Dragonborn.esm:02C587` | `Dragonborn.esm:01EDE5` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0013 | `Dragonborn.esm:02C588` | `Dragonborn.esm:01EE05` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0014 | `Dragonborn.esm:02C589` | `Dragonborn.esm:016E2F` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0015 | `Dragonborn.esm:030C8B` | `Dragonborn.esm:01EE15` | apocrypha | `Skyrim.esm:064D67 GhostEtherealFXShader` | dlc2blackbookscript |
| E0016 | `Skyrim.esm:01E7D6` | `Skyrim.esm:093791` | azuras-star | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Nelacar consent INFO 092E0C confirms before stage 75 starts the soul-trap scene; Malyn's stage-80 choices stay unchanged inside the Star |
| E0017 | `Skyrim.esm:092493` | `Skyrim.esm:093791` | azuras-star | `Skyrim.esm:054223 SoulTrapTargetActFXS` | DA01 shrine dialogue INFO 093775 confirms before stage 70; the unattached portal script has no override |
| E0018 | `arnima.esm:0DB439` | `arnima.esm:1DD65A` | beyond-reach-dagon | `Skyrim.esm:054223 SoulTrapTargetActFXS` | ArnimaDestroyonactivate sets Mainquest13 stage70; quarry scene starts Dagon quest before the later forced bleedout transport. |
| E0019 | `arnima.esm:6BD4E2` | `arnima.esm:1DD65A` | beyond-reach-dagon | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Exact quarry walk-in trigger requested by DeathEntryCoverage. Confirm before stage 70 starts the quarry scene and Dagon arena quest; Turn back preserves quest and trigger state. |
| E0020 | `arnima.esm:0032F2` | `arnima.esm:02AEA2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0021 | `arnima.esm:003304` | `arnima.esm:003313` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0022 | `arnima.esm:003C0E` | `arnima.esm:003C2B` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0023 | `arnima.esm:00479A` | `arnima.esm:0047AB` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0024 | `arnima.esm:0051E3` | `arnima.esm:005449` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0025 | `arnima.esm:005454` | `arnima.esm:00960B` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0026 | `arnima.esm:005455` | `arnima.esm:00960C` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0027 | `arnima.esm:005458` | `arnima.esm:00557C` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0028 | `arnima.esm:005500` | `arnima.esm:00557D` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0029 | `arnima.esm:006DDA` | `arnima.esm:006DF1` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0030 | `arnima.esm:006DDB` | `arnima.esm:007E05` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0031 | `arnima.esm:007744` | `arnima.esm:00781A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0032 | `arnima.esm:007820` | `arnima.esm:00791B` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0033 | `arnima.esm:00792B` | `arnima.esm:0079C0` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0034 | `arnima.esm:0079D5` | `arnima.esm:007AA9` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0035 | `arnima.esm:007AB5` | `arnima.esm:007C0B` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0036 | `arnima.esm:007CBA` | `arnima.esm:007CBB` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0037 | `arnima.esm:007D44` | `arnima.esm:007D46` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0038 | `arnima.esm:007D4B` | `arnima.esm:007DA5` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0039 | `arnima.esm:009533` | `arnima.esm:00957F` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0040 | `arnima.esm:009583` | `arnima.esm:00960A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0041 | `arnima.esm:009739` | `arnima.esm:0098D4` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0042 | `arnima.esm:009A2C` | `arnima.esm:0096F2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0043 | `arnima.esm:009A34` | `arnima.esm:009A2E` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0044 | `arnima.esm:009A36` | `arnima.esm:009CE4` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0045 | `arnima.esm:009CF1` | `arnima.esm:009CE5` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0046 | `arnima.esm:009FD9` | `arnima.esm:009FD5` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0047 | `arnima.esm:00A11C` | `arnima.esm:009FD6` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0048 | `arnima.esm:00A20B` | `arnima.esm:009FD4` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0049 | `arnima.esm:00A301` | `arnima.esm:00A2FE` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0050 | `arnima.esm:011497` | `arnima.esm:011491` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0051 | `arnima.esm:011D53` | `arnima.esm:011D50` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0052 | `arnima.esm:012973` | `arnima.esm:01BA06` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0053 | `arnima.esm:012B52` | `arnima.esm:01375A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0054 | `arnima.esm:012D00` | `arnima.esm:012D02` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0055 | `arnima.esm:0140BF` | `arnima.esm:0141F5` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0056 | `arnima.esm:01447F` | `arnima.esm:014EB0` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0057 | `arnima.esm:014B78` | `arnima.esm:014EB5` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0058 | `arnima.esm:0150C5` | `arnima.esm:0152DC` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0059 | `arnima.esm:016024` | `arnima.esm:01608A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0060 | `arnima.esm:016338` | `arnima.esm:014328` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0061 | `arnima.esm:016377` | `arnima.esm:0163A6` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0062 | `arnima.esm:016378` | `arnima.esm:016289` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0063 | `arnima.esm:0163D1` | `arnima.esm:016287` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0064 | `arnima.esm:016B36` | `arnima.esm:00C416` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0065 | `arnima.esm:016B6D` | `arnima.esm:0186BA` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0066 | `arnima.esm:0192B2` | `arnima.esm:0192BD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0067 | `arnima.esm:019474` | `arnima.esm:01948A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0068 | `arnima.esm:019743` | `arnima.esm:019745` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0069 | `arnima.esm:0197A3` | `arnima.esm:019754` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0070 | `arnima.esm:01C5DE` | `arnima.esm:02A3EE` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0071 | `arnima.esm:01F8C5` | `arnima.esm:01F8D2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0072 | `arnima.esm:020E33` | `arnima.esm:020E7E` | beyond-reach-main | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Teleportarnima, Teleportarnima selects the destination and confirms before enabling its stone or starting effects. |
| E0073 | `arnima.esm:021CAC` | `arnima.esm:02330F` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0074 | `arnima.esm:022407` | `arnima.esm:022404` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0075 | `arnima.esm:02246D` | `arnima.esm:02246E` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0076 | `arnima.esm:02247E` | `arnima.esm:022488` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0077 | `arnima.esm:0228CC` | `arnima.esm:0228C5` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0078 | `arnima.esm:0228CD` | `arnima.esm:01A723` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0079 | `arnima.esm:022D43` | `arnima.esm:020E7E` | beyond-reach-main | `Skyrim.esm:054223 SoulTrapTargetActFXS` | teleportvalleyarnima, teleportvalleyarnima selects the destination and confirms before enabling its stone or starting effects. |
| E0080 | `arnima.esm:022D47` | `arnima.esm:022D46` | beyond-reach-main | `Skyrim.esm:054223 SoulTrapTargetActFXS` | teleportdividearnima, teleportdividearnima selects the destination and confirms before enabling its stone or starting effects. |
| E0081 | `arnima.esm:022D48` | `arnima.esm:020E7E` | beyond-reach-main | `Skyrim.esm:054223 SoulTrapTargetActFXS` | lowerlaketeleport, lowerlaketeleport selects the destination and confirms before enabling its stone or starting effects. |
| E0082 | `arnima.esm:022D4A` | `arnima.esm:020E7E` | beyond-reach-main | `Skyrim.esm:054223 SoulTrapTargetActFXS` | outpostteleport, outpostteleport selects the destination and confirms before enabling its stone or starting effects. |
| E0083 | `arnima.esm:023768` | `arnima.esm:023A41` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0084 | `arnima.esm:0264EF` | `arnima.esm:0265A1` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0085 | `arnima.esm:0265AB` | `arnima.esm:0266FB` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0086 | `arnima.esm:027CE2` | `arnima.esm:027CF0` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0087 | `arnima.esm:028853` | `arnima.esm:028854` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0088 | `arnima.esm:0297E5` | `arnima.esm:0297E6` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0089 | `arnima.esm:0298F4` | `arnima.esm:0297E7` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0090 | `arnima.esm:0298FD` | `arnima.esm:0297E8` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0091 | `arnima.esm:02A3DF` | `arnima.esm:02A3E3` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0092 | `arnima.esm:02BB40` | `arnima.esm:014EC2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0093 | `arnima.esm:02C789` | `arnima.esm:02CA42` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0094 | `arnima.esm:02C78A` | `arnima.esm:02CA41` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0095 | `arnima.esm:02C78B` | `arnima.esm:02CA40` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0096 | `arnima.esm:02C78C` | `arnima.esm:02CA43` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0097 | `arnima.esm:02CFCE` | `arnima.esm:014EB1` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0098 | `arnima.esm:02CFF7` | `arnima.esm:014EAF` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0099 | `arnima.esm:02DC79` | `arnima.esm:014EB4` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0100 | `arnima.esm:02DD79` | `arnima.esm:014EB2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0101 | `arnima.esm:02DD83` | `arnima.esm:014EB3` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0102 | `arnima.esm:02E024` | `arnima.esm:014EAD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0103 | `arnima.esm:02E119` | `arnima.esm:014EAC` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0104 | `arnima.esm:031ED5` | `arnima.esm:030319` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0105 | `arnima.esm:031EE4` | `arnima.esm:032299` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0106 | `arnima.esm:0321B9` | `arnima.esm:0C0D74` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0107 | `arnima.esm:033CE7` | `arnima.esm:033CE6` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0108 | `arnima.esm:036B39` | `arnima.esm:036B38` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0109 | `arnima.esm:03841B` | `arnima.esm:0384C2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0110 | `arnima.esm:03881D` | `arnima.esm:038520` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0111 | `arnima.esm:041BAE` | `arnima.esm:041BD2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0112 | `arnima.esm:045F11` | `arnima.esm:045F6A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0113 | `arnima.esm:045F12` | `arnima.esm:04732F` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0114 | `arnima.esm:048722` | `arnima.esm:04472E` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0115 | `arnima.esm:04873C` | `arnima.esm:04472D` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0116 | `arnima.esm:048756` | `arnima.esm:04472C` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0117 | `arnima.esm:048770` | `arnima.esm:04878E` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0118 | `arnima.esm:048771` | `arnima.esm:04878F` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0119 | `arnima.esm:0487B0` | `arnima.esm:0487BD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0120 | `arnima.esm:0487C2` | `arnima.esm:0487BE` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0121 | `arnima.esm:04E8E1` | `arnima.esm:04E8D4` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0122 | `arnima.esm:056BE3` | `arnima.esm:056BFC` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0123 | `arnima.esm:059DB4` | `arnima.esm:059DD9` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0124 | `arnima.esm:059DBC` | `arnima.esm:059DDB` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0125 | `arnima.esm:05C13A` | `arnima.esm:111B21` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0126 | `arnima.esm:05C150` | `arnima.esm:05C148` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0127 | `arnima.esm:05C16A` | `arnima.esm:05C33A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0128 | `arnima.esm:05DFB9` | `arnima.esm:05DFBC` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0129 | `arnima.esm:05DFBE` | `arnima.esm:05DFBD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0130 | `arnima.esm:06592F` | `arnima.esm:06BC0F` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0131 | `arnima.esm:06BC15` | `arnima.esm:06BC14` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0132 | `arnima.esm:06F97F` | `arnima.esm:06F980` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0133 | `arnima.esm:0729C8` | `arnima.esm:0729CD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0134 | `arnima.esm:079B81` | `arnima.esm:079C6D` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0135 | `arnima.esm:0848D4` | `arnima.esm:0848D6` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0136 | `arnima.esm:08540C` | `arnima.esm:08E327` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0137 | `arnima.esm:085DBA` | `arnima.esm:085E2A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0138 | `arnima.esm:085DBD` | `arnima.esm:085E2C` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0139 | `arnima.esm:0939AB` | `arnima.esm:093ADE` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0140 | `arnima.esm:093ADD` | `arnima.esm:093AE0` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0141 | `arnima.esm:0A9A71` | `arnima.esm:0A9A77` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0142 | `arnima.esm:0BE2BE` | `arnima.esm:0BE2BD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0143 | `arnima.esm:0CE762` | `arnima.esm:0CE763` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0144 | `arnima.esm:0D6563` | `arnima.esm:0D6565` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0145 | `arnima.esm:0D6564` | `arnima.esm:0D6573` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0146 | `arnima.esm:0D7B3C` | `arnima.esm:0D7B31` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0147 | `arnima.esm:0DA8B1` | `arnima.esm:0DA8B2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0148 | `arnima.esm:0DB64C` | `arnima.esm:0DB64D` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0149 | `arnima.esm:0ECCAF` | `arnima.esm:0E393A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0150 | `arnima.esm:0EFE50` | `arnima.esm:0EFE52` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0151 | `arnima.esm:10331A` | `arnima.esm:102F40` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0152 | `arnima.esm:10331C` | `arnima.esm:103320` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0153 | `arnima.esm:1051E0` | `arnima.esm:10559F` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0154 | `arnima.esm:1052CF` | `arnima.esm:1055A2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0155 | `arnima.esm:1053BE` | `arnima.esm:1055A3` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0156 | `arnima.esm:1054AD` | `arnima.esm:1055A4` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0157 | `arnima.esm:1055A7` | `arnima.esm:100FEA` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0158 | `arnima.esm:1055D0` | `arnima.esm:100FE9` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0159 | `arnima.esm:105861` | `arnima.esm:0E5999` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0160 | `arnima.esm:105A3A` | `arnima.esm:0E599A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0161 | `arnima.esm:107CA4` | `arnima.esm:107CAD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0162 | `arnima.esm:10DBC8` | `arnima.esm:0E194A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0163 | `arnima.esm:10FA8F` | `arnima.esm:10FB54` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0164 | `arnima.esm:118D9C` | `arnima.esm:112DDC` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0165 | `arnima.esm:12540C` | `arnima.esm:1254B0` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0166 | `arnima.esm:1276F5` | `arnima.esm:1276FB` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0167 | `arnima.esm:12B54C` | `arnima.esm:12B7C1` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0168 | `arnima.esm:12D3DC` | `arnima.esm:12D392` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0169 | `arnima.esm:143176` | `arnima.esm:143229` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0170 | `arnima.esm:152BEF` | `arnima.esm:152B03` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0171 | `arnima.esm:152BFD` | `arnima.esm:152BFC` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0172 | `arnima.esm:166386` | `arnima.esm:0529C2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0173 | `arnima.esm:1780D5` | `arnima.esm:1781A1` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0174 | `arnima.esm:17FAEC` | `arnima.esm:17FA8A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0175 | `arnima.esm:17FCEC` | `arnima.esm:17FAA0` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0176 | `arnima.esm:1F1451` | `arnima.esm:036FC1` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0177 | `arnima.esm:1F147A` | `arnima.esm:036FC2` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0178 | `arnima.esm:2864F6` | `arnima.esm:28657A` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0179 | `arnima.esm:28657D` | `arnima.esm:286699` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0180 | `arnima.esm:3763A3` | `arnima.esm:3763AD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0181 | `arnima.esm:6BD4E8` | `arnima.esm:6BD72D` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0182 | `arnima.esm:6BD732` | `arnima.esm:666F1E` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0183 | `arnima.esm:6BD96E` | `arnima.esm:666F1B` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0184 | `arnima.esm:6BD972` | `arnima.esm:666EDD` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0185 | `arnima.esm:6E0238` | `arnima.esm:6E0724` | beyond-reach-main | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0186 | `arnima.esm:01948A` | `arnima.esm:019474` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0187 | `arnima.esm:0297E6` | `arnima.esm:0297E5` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0188 | `arnima.esm:0297E7` | `arnima.esm:0298F4` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0189 | `arnima.esm:0297E8` | `arnima.esm:0298FD` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0190 | `arnima.esm:033CE6` | `arnima.esm:033CE7` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0191 | `arnima.esm:0F8B8E` | `arnima.esm:0F8B8F` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0192 | `arnima.esm:3476CA` | `arnima.esm:3476C9` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0193 | `arnima.esm:6D7809` | `arnima.esm:6CED61` | beyond-reach-pockets | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0194 | `ArtifactsOfBoethiah.esp:0387F9` | `ArtifactsOfBoethiah.esp:0387FB` | boethiah-plane | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0195 | `ArtifactsOfBoethiah.esp:0387F9` | `ArtifactsOfBoethiah.esp:00DD52` | boethiah-plane | `Skyrim.esm:03B6CB GhostFXShader` | Visible FFAOBTombPortal leads into the tomb. Its invisible entrance trigger 0387FD, not the portal activation, confirms the actual tournament commitment before stage 40. |
| E0196 | `ArtifactsOfBoethiah.esp:0387FD` | `ArtifactsOfBoethiah.esp:00DD52` | boethiah-plane | `Skyrim.esm:054223 SoulTrapTargetActFXS` | FFAOBTournamentEntrance uses defaultsetStageTrigSCRIPT. Its override confirms before stage 40 and preserves the trigger on cancellation. This trigger volume has no visible 3D; use the tomb portal for the visible shader. |
| E0197 | `ArtifactsOfBoethiah.esp:03AFC0` | `ArtifactsOfBoethiah.esp:03AFBE` | boethiah-plane | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0198 | `Skyrim.esm:03D4E3` | `Skyrim.esm:0505BE` | cidhna-mine | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0199 | `Skyrim.esm:03EF57` | `Skyrim.esm:03EF04` | cidhna-mine | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0200 | `Skyrim.esm:04E9A2` | `Skyrim.esm:04E9A3` | cidhna-mine | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0201 | `Glenmoril.esm:0073D4` | `Glenmoril.esm:0073ED` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0202 | `Glenmoril.esm:0077AA` | `Glenmoril.esm:008401` | glenmoril-hubs | `Skyrim.esm:054223 SoulTrapTargetActFXS` | defaultsetStageActSCRIPT sets zzzLrhMq01 stage70. Confirmation precedes the stage-owned guarded hub sequence. |
| E0203 | `Glenmoril.esm:007B91` | `Glenmoril.esm:007B8E` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0204 | `Glenmoril.esm:00D5FB` | `Glenmoril.esm:00DCEF` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0205 | `Glenmoril.esm:00DCF4` | `Glenmoril.esm:00DCF0` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0206 | `Glenmoril.esm:00DCFA` | `Glenmoril.esm:00DCF1` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0207 | `Glenmoril.esm:00DCFB` | `Glenmoril.esm:00DCF2` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0208 | `Glenmoril.esm:00DD16` | `Glenmoril.esm:00DCF3` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0209 | `Glenmoril.esm:00DE26` | `Glenmoril.esm:00DE25` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0210 | `Glenmoril.esm:01719B` | `Glenmoril.esm:017198` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0211 | `Glenmoril.esm:017737` | `Glenmoril.esm:017738` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0212 | `Glenmoril.esm:0552B6` | `Glenmoril.esm:009B43` | glenmoril-hubs | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0213 | `Glenmoril.esm:009810` | `Glenmoril.esm:009752` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0214 | `Glenmoril.esm:00DCEF` | `Glenmoril.esm:00D5FB` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0215 | `Glenmoril.esm:00DCF0` | `Glenmoril.esm:00DCF4` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0216 | `Glenmoril.esm:00DCF1` | `Glenmoril.esm:00DCFA` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0217 | `Glenmoril.esm:00DCF2` | `Glenmoril.esm:00DCFB` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0218 | `Glenmoril.esm:00DCF3` | `Glenmoril.esm:00DD16` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0219 | `Glenmoril.esm:00DE25` | `Glenmoril.esm:00DE26` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0220 | `Glenmoril.esm:017198` | `Glenmoril.esm:01719B` | glenmoril-missions | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0221 | `Glenmoril.esm:007B8E` | `Glenmoril.esm:007B91` | glenmoril-void | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0222 | `GrimmerReaper.esp:1DE65B` | `GrimmerReaper.esp:1DE65E` | grim-reaper-realm | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0223 | `Skyrim.esm:05423B` | `Skyrim.esm:054239` | irkngthand-flood | `Skyrim.esm:03B6CB GhostFXShader` | XTEL; Prospective TG08B Sanctuary entrance. Confirm before the stage45 Mercer/flood sequence; stage60 releases this guard. |
| E0224 | `Skyrim.esm:10DE05` | `Skyrim.esm:0B647C` | irkngthand-flood | `Skyrim.esm:03B6CB GhostFXShader` | TG08BLastDoorScript; Prospective TG08B Sanctuary entrance. Confirm before the stage45 Mercer/flood sequence; stage60 releases this guard. |
| E0225 | `Skyrim.esm:052280` | `Skyrim.esm:05227E` | japhets-folly | `Skyrim.esm:054223 SoulTrapTargetActFXS` | MS10 TransitMerc alias 11, MS10StartAssaultMercREF. Sailor topic TIF__0006BC16 calls SetSail directly; the override confirms before any ship, quest, follower, or player changes. |
| E0226 | `Tools of Kagrenac.esp:32BC0A` | `Tools of Kagrenac.esp:330D0E` | kagrenac-chamber | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0227 | `Tools of Kagrenac.esp:8A59ED` | `Tools of Kagrenac.esp:8AAC36` | kagrenac-chamber | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0228 | `Tools of Kagrenac.esp:8A5A14` | `Tools of Kagrenac.esp:8A5A16` | kagrenac-chamber | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0229 | `Tools of Kagrenac.esp:32BC01` | `Tools of Kagrenac.esp:83ED9A` | kagrenac-pass | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0230 | `Tools of Kagrenac.esp:8A5A16` | `Tools of Kagrenac.esp:8A5A14` | kagrenac-pass | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0231 | `Tools of Kagrenac.esp:8AAC36` | `Tools of Kagrenac.esp:8A59ED` | kagrenac-pass | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0232 | `Lucien.esp:26D7C1` | `Lucien.esp:26D7C0` | lucien-oblivion | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0233 | `Lucien.esp:29736D` | `Lucien.esp:297342` | lucien-oblivion | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0234 | `Lucien.esp:2C0D6F` | `Lucien.esp:2972B0` | lucien-oblivion | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0235 | `WheelsOfLull.esp:18580D` | `WheelsOfLull.esp:18AB3E` | lull-foundry-encounter | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0236 | `WheelsOfLull.esp:18AB54` | `WheelsOfLull.esp:18AB39` | lull-foundry-encounter | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0237 | `WheelsOfLull.esp:2FB6F4` | `WheelsOfLull.esp:18AB39` | lull-foundry-encounter | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Whistling King trigger confirms before either door locks, controls disable, the boss moves, or doOnce changes. The trigger volume can have no visible geometry. |
| E0238 | `WheelsOfLull.esp:49E1B1` | `WheelsOfLull.esp:49E1A0` | lull-foundry-encounter | `Skyrim.esm:054223 SoulTrapTargetActFXS` | _Lull_IdiotScript confirms the selected destination in its owning script; shader-only binding. |
| E0239 | `WheelsOfLull.esp:000899` | `WheelsOfLull.esp:3571F9` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | MQ06 portal dialogue TIF__0403E17F confirms before stage10 and siege setup. Shader on the moving portal or talk activator. |
| E0240 | `WheelsOfLull.esp:00089A` | `WheelsOfLull.esp:3571F9` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | MQ06 portal dialogue TIF__0403E17F confirms before stage10 and siege setup. Shader on the moving portal or talk activator. |
| E0241 | `WheelsOfLull.esp:0BE75C` | `WheelsOfLull.esp:048B50` | lull-hub | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0242 | `WheelsOfLull.esp:18AB39` | `WheelsOfLull.esp:18AB54` | lull-hub | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0243 | `WheelsOfLull.esp:18AB3E` | `WheelsOfLull.esp:18580D` | lull-hub | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0244 | `WheelsOfLull.esp:247F86` | `WheelsOfLull.esp:247F84` | lull-hub | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0245 | `WheelsOfLull.esp:2C3745` | `WheelsOfLull.esp:37154A` | lull-hub | `Skyrim.esm:01C858 WardFXShader` | _lull_returnGateScript |
| E0246 | `WheelsOfLull.esp:2C3747` | `WheelsOfLull.esp:37154A` | lull-hub | `Skyrim.esm:01C858 WardFXShader` | _lull_returnGateScript |
| E0247 | `WheelsOfLull.esp:2C88D7` | `WheelsOfLull.esp:2C374A` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | _lull_UpgateMainScript, _lull_UpgateMainScript confirms the selected destination in its owning script; shader-only binding. |
| E0248 | `WheelsOfLull.esp:300999` | `WheelsOfLull.esp:30099E` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| E0249 | `WheelsOfLull.esp:30099A` | `WheelsOfLull.esp:30099E` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| E0250 | `WheelsOfLull.esp:352077` | `WheelsOfLull.esp:048B4F` | lull-hub | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0251 | `WheelsOfLull.esp:361DCF` | `WheelsOfLull.esp:37154A` | lull-hub | `Skyrim.esm:01C858 WardFXShader` | _Lull_ReturnToSea |
| E0252 | `WheelsOfLull.esp:36C34D` | `WheelsOfLull.esp:30099E` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| E0253 | `WheelsOfLull.esp:36C34E` | `WheelsOfLull.esp:30099E` | lull-hub | `Skyrim.esm:054223 SoulTrapTargetActFXS` | _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| E0254 | `WheelsOfLull.esp:5217E7` | `WheelsOfLull.esp:5217E0` | lull-hub | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0255 | `Skyrim.esm:085C55` | `Skyrim.esm:085C53` | pelagius-mind | `Skyrim.esm:054223 SoulTrapTargetActFXS` | DA15 alias 8 defaultsetStageAliasScript trigger; no visible 3D is expected on this trigger volume |
| E0256 | `quest_pitfighter.esp:0088BA` | `quest_pitfighter.esp:001519` | pit-fighter-arenas | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Gerich, base 007005 with voice 00945D, supplies the five base-game arena travel topics. Each topic confirms before starting its arena quest. The shared domain representative is used only for warning policy, never travel. |
| E0257 | `quest_pitfighter.esp:0197A0` | `quest_pitfighter.esp:001519` | pit-fighter-arenas | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Windhelm Doorman, base 018CA5 with voice 018CA6, supplies wager topics 019229/01922B/01922D. Confirm before the wager global, spectator quest startup, or gold debit. |
| E0258 | `RelicsofHyruleDragonborn.esp:165768` | `RelicsofHyruleDragonborn.esp:F16AF5` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0259 | `RelicsofHyruleDragonborn.esp:1CFC0F` | `RelicsofHyruleDragonborn.esp:1CFA3D` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0260 | `RelicsofHyruleDragonborn.esp:61A0FD` | `RelicsofHyruleDragonborn.esp:0FDD29` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0261 | `RelicsofHyruleDragonborn.esp:62E674` | `RelicsofHyruleDragonborn.esp:684AF7` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0262 | `RelicsofHyruleDragonborn.esp:62E675` | `RelicsofHyruleDragonborn.esp:684AF6` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0263 | `RelicsofHyruleDragonborn.esp:62E6B4` | `RelicsofHyruleDragonborn.esp:694FE8` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0264 | `RelicsofHyruleDragonborn.esp:64CEEB` | `RelicsofHyruleDragonborn.esp:684CC3` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0265 | `RelicsofHyruleDragonborn.esp:6571EB` | `RelicsofHyruleDragonborn.esp:684CD3` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0266 | `RelicsofHyruleDragonborn.esp:684CBC` | `RelicsofHyruleDragonborn.esp:684C14` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0267 | `RelicsofHyruleDragonborn.esp:694287` | `RelicsofHyruleDragonborn.esp:6C2562` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0268 | `RelicsofHyruleDragonborn.esp:694288` | `RelicsofHyruleDragonborn.esp:6C25E8` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0269 | `RelicsofHyruleDragonborn.esp:69975F` | `RelicsofHyruleDragonborn.esp:69978C` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0270 | `RelicsofHyruleDragonborn.esp:69976F` | `RelicsofHyruleDragonborn.esp:694359` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0271 | `RelicsofHyruleDragonborn.esp:6A57FB` | `RelicsofHyruleDragonborn.esp:64CE91` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0272 | `RelicsofHyruleDragonborn.esp:6B5330` | `RelicsofHyruleDragonborn.esp:6BFC0B` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0273 | `RelicsofHyruleDragonborn.esp:6B5331` | `RelicsofHyruleDragonborn.esp:6DF089` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0274 | `RelicsofHyruleDragonborn.esp:6BA838` | `RelicsofHyruleDragonborn.esp:64CEB2` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0275 | `RelicsofHyruleDragonborn.esp:6F5993` | `RelicsofHyruleDragonborn.esp:6BFD33` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0276 | `RelicsofHyruleDragonborn.esp:6F5A41` | `RelicsofHyruleDragonborn.esp:7793FD` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0277 | `RelicsofHyruleDragonborn.esp:6FADB0` | `RelicsofHyruleDragonborn.esp:7057E7` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0278 | `RelicsofHyruleDragonborn.esp:718AD4` | `RelicsofHyruleDragonborn.esp:64CEB1` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0279 | `RelicsofHyruleDragonborn.esp:72D9B7` | `RelicsofHyruleDragonborn.esp:666914` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0280 | `RelicsofHyruleDragonborn.esp:730B97` | `RelicsofHyruleDragonborn.esp:73B7FC` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0281 | `RelicsofHyruleDragonborn.esp:73D279` | `RelicsofHyruleDragonborn.esp:73D27C` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0282 | `RelicsofHyruleDragonborn.esp:740ACE` | `RelicsofHyruleDragonborn.esp:73B806` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0283 | `RelicsofHyruleDragonborn.esp:7793BF` | `RelicsofHyruleDragonborn.esp:7793E7` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0284 | `RelicsofHyruleDragonborn.esp:C5084E` | `RelicsofHyruleDragonborn.esp:C40DE2` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0285 | `RelicsofHyruleDragonborn.esp:E75DC1` | `RelicsofHyruleDragonborn.esp:E7614B` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0286 | `RelicsofHyruleDragonborn.esp:E75DC2` | `RelicsofHyruleDragonborn.esp:E75F85` | ruptured-towers | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0287 | `Skyrim.esm:045921` | `Skyrim.esm:04DE49` | skuldafn | `Skyrim.esm:054223 SoulTrapTargetActFXS` | OdahviingREF. TIF__0004DE3C confirms before stage 50 disables controls or starts flight. The shader does not veto ordinary dialogue with the dragon. |
| E0288 | `Skyrim.esm:04DE5A` | `Skyrim.esm:0E2D48` | skuldafn | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0289 | `Dawnguard.esm:00289B` | `Dawnguard.esm:002922` | soul-cairn | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0290 | `GrimmerReaper.esp:1DE65E` | `GrimmerReaper.esp:1DE65B` | soul-cairn | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0291 | `GrimmerReaper.esp:29F27E` | `Dawnguard.esm:0066E0` | soul-cairn | `Skyrim.esm:01C858 WardFXShader` | _00_Reaper_TPDoorScript |
| E0292 | `Skyrim.esm:0E2D48` | `Skyrim.esm:04DE5A` | sovngarde | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0293 | `TSR_TeldrynSerious.esp:02F8C5` | `TSR_TeldrynSerious.esp:02F690` | teldryn-realms | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0294 | `TSR_TeldrynSerious.esp:0A4A70` | `TSR_TeldrynSerious.esp:09F96A` | teldryn-realms | `Skyrim.esm:01C858 WardFXShader` | TSR_TeleBoatScript |
| E0295 | `TSR_TeldrynSerious.esp:949579` | `TSR_TeldrynSerious.esp:94E6FF` | teldryn-realms | `Skyrim.esm:01C858 WardFXShader` | TSRVampireBoxTeleportScript |
| E0296 | `TSR_TeldrynSerious.esp:94E706` | `TSR_TeldrynSerious.esp:94955E` | teldryn-realms | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0297 | `Alternate Start - Live Another Life.esp:052B42` | `Alternate Start - Live Another Life.esp:052B41` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0298 | `Skyrim.esm:013485` | `Skyrim.esm:0368C6` | thalmor-embassy | `Skyrim.esm:054223 SoulTrapTargetActFXS` | DelphineREF. The ready-to-leave topic TIF__000361DC confirms before stage 95; the shader does not interrupt unrelated dialogue. |
| E0299 | `Skyrim.esm:0361EE` | `Skyrim.esm:07C98F` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0300 | `Skyrim.esm:036320` | `Skyrim.esm:07C98E` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0301 | `Skyrim.esm:036329` | `Skyrim.esm:02FB8E` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0302 | `Skyrim.esm:036516` | `Skyrim.esm:07CB74` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0303 | `Skyrim.esm:03654A` | `Skyrim.esm:07DD00` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0304 | `Skyrim.esm:074069` | `Skyrim.esm:075A4B` | thalmor-embassy | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0305 | `Skyrim.esm:1070EA` | `Skyrim.esm:0368C6` | thalmor-embassy | `Skyrim.esm:054223 SoulTrapTargetActFXS` | MQ201 PlayerCarriageMarker alias 117. Veto picked-reference activation before furniture boarding and MQ201CarriageMarker sets stage 95. Delphine topic TIF__000361DC separately confirms before starting the same scene. |
| E0306 | `Unslaad.esm:020129` | `Unslaad.esm:020128` | unslaad | `Skyrim.esm:03B6CB GhostFXShader` | XTEL; CrbMq01 stage15 enables entrance marker020131. Exterior XTEL020129 enters020128 before the stage30 locked interval. |
| E0307 | `Skyrim.esm:017081` | `Skyrim.esm:09AE7D` | vaermina-torpor | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0308 | `Skyrim.esm:09DD91` | `Skyrim.esm:09DDE1` | vaermina-torpor | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Vaermina's Torpor potion; DA16TorporEffectScript confirms before stage 145 and refunds on cancellation |
| E0309 | `Vigilant.esm:03B67B` | `Vigilant.esm:036E5D` | vigilant-act2-dream | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Exact Lamae dream trigger requested by DeathEntryCoverage. Owning defaultsetStageTrigSCRIPT confirms before quest stage 20, one-shot state, or disable. Trigger volumes without visible 3D cannot display a shader. |
| E0310 | `Vigilant.esm:033C55` | `Vigilant.esm:034E6B` | vigilant-act2-matron | `Skyrim.esm:03B6CB GhostFXShader` | XTEL; Matron Chamber doorway confirms before the stage20 Lamae capture and dream; its later landing is a return to this chamber. |
| E0311 | `Vigilant.esm:049730` | `Vigilant.esm:048B7C` | vigilant-act3 | `Skyrim.esm:03B6CB GhostFXShader` | XTEL; Estate exterior XTEL; interior trigger 066A20 sets stage 30 and disables Mansion01IntDoor 04C5C2 |
| E0312 | `Vigilant.esm:0B2BD6` | `Vigilant.esm:093F35` | vigilant-coldharbour | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0313 | `Vigilant.esm:13C072` | `Vigilant.esm:13C06F` | vigilant-coldharbour | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0314 | `Vigilant.esm:1435CB` | `Vigilant.esm:08F2F3` | vigilant-coldharbour | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHImapaledMolagBalScript activation sets Vigilant.esm:08F2F4 stage 10 before QF_zzzCHMQ02_0208F2F4.Fragment_0 |
| E0315 | `Vigilant.esm:32622D` | `Vigilant.esm:081E4C` | vigilant-coldharbour | `Skyrim.esm:054223 SoulTrapTargetActFXS` | defaultsetStageActSCRIPT sets COSubQ01 stage50, whose fragment starts Coldharbour before changing rescue/curse state. |
| E0316 | `Vigilant.esm:365229` | `Vigilant.esm:081E4C` | vigilant-coldharbour | `Skyrim.esm:054223 SoulTrapTargetActFXS` | AoMEp04StartPaintingScript owning-script confirmation precedes StartEp4 side effects. |
| E0317 | `Vigilant.esm:36522E` | `Vigilant.esm:36522F` | vigilant-coldharbour | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0318 | `Vigilant.esm:442D8C` | `Vigilant.esm:081E4C` | vigilant-coldharbour | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Exact owl-dream walk-in choice requested by DeathEntryCoverage. Confirm before stage 40 starts Coldharbour quest stage 0; preserve trigger state on Turn back. |
| E0319 | `Vigilant.esm:4454B8` | `Vigilant.esm:081E4C` | vigilant-coldharbour | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Exact owl-dream walk-in choice requested by DeathEntryCoverage. Confirm before stage 40 starts Coldharbour quest stage 0; preserve trigger state on Turn back. |
| E0320 | `Vigilant.esm:4D039F` | `Vigilant.esm:081E4C` | vigilant-coldharbour | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Exact final walk-in choice requested by DeathEntryCoverage. Confirm before stage 70 starts Coldharbour quest stage 0; preserve trigger state on Turn back. |
| E0321 | `Vigilant.esm:093F35` | `Vigilant.esm:0B2BD6` | vigilant-segment-0b2aee | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0322 | `Vigilant.esm:025053` | `Vigilant.esm:0255F4` | vigilant-unclassified-segment | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0323 | `Vigilant.esm:025055` | `Vigilant.esm:026806` | vigilant-unclassified-segment | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0324 | `Vigilant.esm:13C06F` | `Vigilant.esm:13C072` | vigilant-unclassified-segment | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0325 | `Vigilant.esm:106679` | `Vigilant.esm:13712A` | zzzchmemoryquest02 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHHasaamaCorpseScript activation sets Vigilant.esm:13712B stage 10 before QF_zzzCHMemoryQuest02_0213712B.Fragment_0 |
| E0326 | `Vigilant.esm:0E6A49` | `Vigilant.esm:137E61` | zzzchmemoryquest03 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | Enola skull is created in Knight alias 6 (unique actor 0E6A48, placed 0E6A49); alias 7 defaultSetStageOnPlayerAcquire starts memory stage 10. Confirm before opening the corpse. |
| E0327 | `Vigilant.esm:0CAAAD` | `Vigilant.esm:13FC5D` | zzzchmemoryquest04 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHJohanTombScript activation sets Vigilant.esm:140225 stage 10 before QF_zzzCHMemoryQuest04_02140225.Fragment_0 |
| E0328 | `Vigilant.esm:05AE06` | `Vigilant.esm:05ADFE` | zzzchmemoryquest05 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHHasaamaCorpseScript activation sets Vigilant.esm:05AE03 stage 10 before QF_zzzCHMemoryQuest05_0205AE03.Fragment_2 |
| E0329 | `Vigilant.esm:06B546` | `Vigilant.esm:06B549` | zzzchmemoryquest06 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHHasaamaCorpseScript activation sets Vigilant.esm:06A23B stage 10 before QF_zzzCHMemoryQuest06_0206A23B.Fragment_0 |
| E0330 | `Vigilant.esm:06F53A` | `Vigilant.esm:06CA17` | zzzchmemoryquest07 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHHasaamaCorpseScript activation sets Vigilant.esm:06F53C stage 10 before QF_zzzCHMemoryQuest07_0206F53C.Fragment_0 |
| E0331 | `Vigilant.esm:08220D` | `Vigilant.esm:07FA2D` | zzzchmemoryquest08 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHHasaamaCorpseScript activation sets Vigilant.esm:080E91 stage 10 before QF_zzzCHMemoryQuest08_02080E91.Fragment_0 |
| E0332 | `Vigilant.esm:366594` | `Vigilant.esm:366596` | zzzchmemoryquest08 | `Skyrim.esm:03B6CB GhostFXShader` | XTEL |
| E0333 | `Vigilant.esm:2CC218` | `Vigilant.esm:2C9AF5` | zzzchmemoryquest09 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHHasaamaCorpseScript starts memory09 stage10; its Bard scene reaches stage20 and moves the player to StartMarker. Confirm before starting that scene. |
| E0334 | `Vigilant.esm:2A5332` | `Vigilant.esm:292EAB` | zzzchmemoryquest10 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHPelinalMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| E0335 | `Vigilant.esm:2B9BB1` | `Vigilant.esm:2B8836` | zzzchmemoryquest11 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHMorihausMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| E0336 | `Vigilant.esm:2BC399` | `Vigilant.esm:2BC385` | zzzchmemoryquest12 | `Skyrim.esm:054223 SoulTrapTargetActFXS` | CHPelinalMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |

## Owning-script test cases

For every case, start from an unwarned save. Record the script pin, quest stage, player inventory, and trigger state before and after cancellation.

| Test | Entry | Steps |
|---|---|---|
| S-TIF__04038EB8 | TIF__04038EB8 | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-TIF__0403E185 | TIF__0403E185 | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-TIF__0429596E | TIF__0429596E | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-TIF__0429596F | TIF__0429596F | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_SQ_LullMorTeleportScript | _Lull_SQ_LullMorTeleportScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_ArcheronTeleportBall | _Lull_ArcheronTeleportBall | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_IdiotScript | _Lull_IdiotScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_TramScript | _Lull_TramScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_lull_UpgateMainScript | _lull_UpgateMainScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-CHPelinalMemoryTriggerScript | CHPelinalMemoryTriggerScript | Walk into the memory trigger and accept its original menu. Choose Turn back at the death warning. Verify the quest is not started or advanced and the trigger stays enabled. Leave and re-enter, then accept both prompts and verify one teleport. |
| S-CHMorihausMemoryTriggerScript | CHMorihausMemoryTriggerScript | Walk into the memory trigger and accept its original menu. Choose Turn back at the death warning. Verify the quest is not started or advanced and the trigger stays enabled. Leave and re-enter, then accept both prompts and verify one teleport. |
| S-GHReplayChalice | Glenmoril replay chalices for missions 2 through 6 | Use each completed-mission chalice from an unwarned save. Decline its original menu and verify no death warning. Then select Yes and Turn back at the warning. Verify the quest stays stopped and unreset, no sleep registration occurs, and the chalice leaves BUSY. Retry Yes and Enter, then complete its original sleep-driven travel. |
| S-AoM06_TIF__0100A3DA | AoM06_TIF__0100A3DA | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-AoMqOwl_TIF__02442D7D | AoMqOwl_TIF__02442D7D | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-COqOwl_TIF__02444129 | COqOwl_TIF__02444129 | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-GhMq02_TIF__0484A21E | GhMq02_TIF__0484A21E | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-GHMq03_TIF__0494D5B5 | GHMq03_TIF__0494D5B5 | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-GHMq04_TIF__04B0D831 | GHMq04_TIF__04B0D831 | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-Teleportarnima | Teleportarnima destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-lowerlaketeleport | lowerlaketeleport destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-outpostteleport | outpostteleport destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-teleportdividearnima | teleportdividearnima destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-teleportvalleyarnima | teleportvalleyarnima destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-HyliasDenialSpell | Tune of Ages entry choice | Cast Tune of Ages outside its pocket cells and choose its travel option. Turn back must leave HyliasDenialGlobal and the return marker unchanged. Enter must run the original branch once. Test the return choice separately. |
| S-BM03_TIF__0103BC24 | BM03_TIF__0103BC24 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-CO_TIF__01066A3F | CO_TIF__01066A3F | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-CO_TIF__01066A38 | CO_TIF__01066A38 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoM09_TIF__01011B53 | AoM09_TIF__01011B53 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D0386 | AoMqGE_TIF__024D0386 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D0388 | AoMqGE_TIF__024D0388 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D038A | AoMqGE_TIF__024D038A | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D038C | AoMqGE_TIF__024D038C | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D038E | AoMqGE_TIF__024D038E | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-UnslaadFirstDoor | Unslaad.esm:020129 at CrbMq01 stage15 through49 | Enter through the enabled entrance from Skyrim. Turn back must retain the quest stage and exterior position. Enter must warn before loading Unslaad; subsequent falling safety resets and later quest relocation must not prompt again. |
| S-LullSiege | TIF__0403E17F starts MQ06 stage10 | Take the portal dialogue before the siege. Turn back must leave MQ06 below10, the portal and Thalmor markers unchanged, and the player outside. Enter must perform the original siege setup once. |
| S-ARNA_TIF__042D3143 | ARNA_TIF__042D3143 quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-ARNA_TIF__04142E5F | ARNA_TIF__04142E5F quest dialogue | This line belongs to a scene that does not replay, so it shows the no-respawn notice (Continue only) instead of a Turn back choice. Verify the notice appears once before stage 30, the scene and quest continue unchanged, and no second warning appears on arrival. |
| S-ARNA_TIF__04076CCC | ARNA_TIF__04076CCC quest dialogue | This line belongs to a scene that does not replay, and the scene's own fragment also sets stage 140, so it shows the no-respawn notice (Continue only) instead of a Turn back choice. Verify the notice appears once before the Void transport, the transport runs once, and no second warning appears on arrival. |
| S-TIF__04092260 | TIF__04092260 quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-ARNA_TIF__042D312F | ARNA_TIF__042D312F quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-ARNA_TIF__0403BA04 | ARNA_TIF__0403BA04 quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-CidhnaSurrender | TIF__000871B1 surrender during the MS01 guard ambush | Choose surrender while unwarned. Require the pre-entry warning to offer Continue only. While it is open, require ambush stage5, MS02 stopped and unchanged cell/position. Continue must run setup then stage100, start MS02 and reach Cidhna Mine with no repeated warning. Repeat with the acknowledgement open longer than ten seconds. The original resist branch remains the alternative to choosing surrender. |
| coverage-b-pit-travel | Pit Fighter and Travels, all eleven arena quest-start choices | Start unwarned at each quest-start topic: travel topics TIF__02009A03/05/07/09, 020114DB, 04012409/0B/0D, 0403CDB5 and champion topics TIF__02010418 and 0403CDB7. Choose Turn back. Verify the arena quest stays stopped, tos_ChampionRunning and other globals are unchanged, and the player and NPCs stay in place. Repeat and choose Enter. Verify preparation travel runs once. Then start a fight in another arena and verify no second warning for this shared domain. |
| coverage-b-pit-start | Pit Fighter and Travels, fights after first entry | From the preparation room after an accepted first entry, choose the normal or champion fight topic. StartArena must not prompt. EndArena, ReturnToBase, and QuitArena must not prompt. Load a pre-mod save already standing in a preparation room and confirm that the fight starts without a prompt, because the player is already inside the domain. |
| coverage-b-pit-spectator | Windhelm spectator wagers of 50, 100, and 300 gold | Start unwarned at Doorman reference quest_pitfighter.esp:0197A0. Test all three wager topics. Turn back must preserve the wager global, gold, stopped spectator quest, and player location. Enter must start the original spectator match and debit gold once. Match-end payout and return must not prompt. |
| coverage-b-boethiah | Boethiah tomb tournament trigger ArtifactsOfBoethiah.esp:0387FD | At quest 003DFB stage 30, enter the tomb portal and approach its tournament trigger. Turn back must leave stage 40 undone, the trigger enabled and reusable, the tomb portal enabled, objectives unchanged, and no summon effect or teleport. Leave the volume and re-enter. Enter must run the original stage 40 once. Opponent round teleports must not prompt. |
| coverage-b-skuldafn | Odahviing ready-to-leave topic Skyrim.esm:04DE3C | At MQ303 stage 40 or 45, choose the final flight dialogue. Turn back must leave stage 50 undone, controls enabled, the player unmounted, and Odahviing unchanged. The dialogue must remain available. Enter must mount and fly once. The stage-60 teleport must not show a second warning. |
| coverage-b-japhet | Rise in the East sailor topic Skyrim.esm:06BC16 | At MS10 stage 40 or 41, speak to TransitMerc Skyrim.esm:052280 and choose departure. Turn back must preserve the quest stage, player and follower positions, Haldyn, and both ships. Enter must perform the original SetSail once and set stage 42. Return travel must not prompt. |
| coverage-b-embassy | Delphine ready-to-leave topic Skyrim.esm:0361DC and carriage seat 1070EA | At MQ201 stage 90, test Delphine's ready dialogue and direct seat activation separately. Turn back must leave stage 95 undone, preserve inventory and player controls, and not start the scene or board the carriage. Repeat both choices. Enter must take the original transport once. Confirm that Skyrim Souls' winning stage-100 script still owns inventory transfer and transport. A later released embassy visit and Alternate Start Thalmor residency must not warn. |
| coverage-b-shared-triggers | USSEP stage triggers, four VIGILANT triggers, and Beyond Reach quarry trigger | Test Vigilant.esm:03B67B at quest 038526 stage 20, 4D039F at quest 4D0376 stage 70, 442D8C at quest 4419E5 stage 40, and 4454B8 at quest 444115 stage 40. Test arnima.esm:6BD4E2 before quest 3B67E6 stage 70. Turn back must preserve quest and trigger state before each target stage. Leave and re-enter, then accept. Verify one entry and no second warning downstream. Unrelated defaultsetStageTrigSCRIPT uses must retain USSEP's prerequisite and already-done checks. |
| coverage-b-shaders | New visible entry precursors in coverage-b.json | Capture each visible precursor's fog shader before acceptance, after Turn back, and after Enter. Turn back must retain the shader and Enter must stop it. The tomb portal supplies Boethiah's visible shader; its trigger volume has no visible 3D. Review the carriage, dragon, sailor, Gerich, and Doorman independently. Keep shader exceptions only when a capture shows the shader looks wrong. |
| S-FoundryLockTrigger | _Lull_Boiling_WhistlingKingFight on WheelsOfLull.esp:2FB6F4 | Before the Whistling King trigger fires, send a follower into it first, unwarned. The warning must appear for that entry too. Turn back must leave doOnce false, both doors unlocked, controls enabled, and the boss unmoved. Walk the player in while the follower stands in the trigger and verify no second box stacks. Retry Enter; verify the original lock and boss sequence runs once. |
| S-Painting | VIGILANT act IV painting Yes choice | Select Yes then Turn back. Verify karma, quests, player position, and the painting BUSY state return unchanged. Activate it again and accept. The original Coldharbour startup must execute once. |
| S-Irkngthand | Skyrim.esm:05423B and Skyrim.esm:10DE05 before TG08B stage60 | Use each Sanctuary entrance before the Mercer encounter starts. Turn back must leave the stage below45 and the doors and scene unchanged. Enter must run the original encounter. Revisit after stage60 and verify the released domain does not warn. |
| P-Vigilant.esm:08220D | Vigilant.esm:08220D to Vigilant.esm:07FA2D | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:06F53A | Vigilant.esm:06F53A to Vigilant.esm:06CA17 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:06B546 | Vigilant.esm:06B546 to Vigilant.esm:06B549 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:05AE05 | Vigilant.esm:05AE05 to Vigilant.esm:05ADFE | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:106678 | Vigilant.esm:106678 to Vigilant.esm:13712A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:1435CA | Vigilant.esm:1435CA to Vigilant.esm:08F2F3 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:0CAA73 | Vigilant.esm:0CAA73 to Vigilant.esm:13FC5D | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:0E6A49 | Vigilant.esm:0E6A49 to Vigilant.esm:137E61 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Glenmoril.esm:0077A9 | Glenmoril.esm:0077A9 to Glenmoril.esm:008401 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:363ED1 | Vigilant.esm:363ED1 to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:020E33 | arnima.esm:020E33 to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D48 | arnima.esm:022D48 to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D4A | arnima.esm:022D4A to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D47 | arnima.esm:022D47 to arnima.esm:022D46 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D43 | arnima.esm:022D43 to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:36718E | WheelsOfLull.esp:36718E to WheelsOfLull.esp:59186A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:25D29A | WheelsOfLull.esp:25D29A to WheelsOfLull.esp:59186A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:49E199 | WheelsOfLull.esp:49E199 to WheelsOfLull.esp:49E1A0 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:300998 | WheelsOfLull.esp:300998 to WheelsOfLull.esp:30099E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:36C34C | WheelsOfLull.esp:36C34C to WheelsOfLull.esp:30099E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:2C372C | WheelsOfLull.esp:2C372C to WheelsOfLull.esp:2C374A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2B9BAF | Vigilant.esm:2B9BAF to Vigilant.esm:2B8836 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2A5330 | Vigilant.esm:2A5330 to Vigilant.esm:292EAB | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2BC397 | Vigilant.esm:2BC397 to Vigilant.esm:2BC385 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:32622C | Vigilant.esm:32622C to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Unslaad.esm:020129 | Unslaad.esm:020129 to Unslaad.esm:020128 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2C9AE8 | Vigilant.esm:2C9AE8 to Vigilant.esm:2C9AF5 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:033C55 | Vigilant.esm:033C55 to Vigilant.esm:034E6B | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:0DB439 | arnima.esm:0DB439 to arnima.esm:1DD65A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:000899 | WheelsOfLull.esp:000899 to WheelsOfLull.esp:3571F9 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:00089A | WheelsOfLull.esp:00089A to WheelsOfLull.esp:3571F9 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:1070EA | Skyrim.esm:1070EA to Skyrim.esm:0368C6 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:013485 | Skyrim.esm:013485 to Skyrim.esm:0368C6 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:045921 | Skyrim.esm:045921 to Skyrim.esm:04DE49 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:052280 | Skyrim.esm:052280 to Skyrim.esm:05227E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-ArtifactsOfBoethiah.esp:0387F9 | ArtifactsOfBoethiah.esp:0387F9 to ArtifactsOfBoethiah.esp:00DD52 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-ArtifactsOfBoethiah.esp:0387FD | ArtifactsOfBoethiah.esp:0387FD to ArtifactsOfBoethiah.esp:00DD52 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-quest_pitfighter.esp:0088BA | quest_pitfighter.esp:0088BA to quest_pitfighter.esp:001519 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-quest_pitfighter.esp:0197A0 | quest_pitfighter.esp:0197A0 to quest_pitfighter.esp:001519 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:03B67B | Vigilant.esm:03B67B to Vigilant.esm:036E5D | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:4D039F | Vigilant.esm:4D039F to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:442D8C | Vigilant.esm:442D8C to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:4454B8 | Vigilant.esm:4454B8 to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:6BD4E2 | arnima.esm:6BD4E2 to arnima.esm:1DD65A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:2FB6F4 | WheelsOfLull.esp:2FB6F4 to WheelsOfLull.esp:18AB39 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:05423B | Skyrim.esm:05423B to Skyrim.esm:054239 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:10DE05 | Skyrim.esm:10DE05 to Skyrim.esm:0B647C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
