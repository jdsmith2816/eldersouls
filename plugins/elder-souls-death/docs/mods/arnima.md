# Beyond Reach

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `arnima`. Required plugins: `arnima.esm`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/3008)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| An arena realm | A door, portal, or scripted interaction | Enter or Turn back |
| An arena realm | Scripted travel | Enter or Turn back |
| The province and towns | A door or portal | Enter or Turn back |
| The province and towns | A door, portal, or scripted interaction | Enter or Turn back |
| The province and towns | Scripted travel | Acknowledgement before travel |
| The province and towns | Scripted travel | Enter or Turn back |
| Pocket realms | A door or portal | Enter or Turn back |
| Pocket realms | Scripted travel | Acknowledgement before travel |
| Pocket realms | Scripted travel | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/arnima.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

The main province is guarded only during the pack's quest windows. The Hollow and Void remain locked pocket realms. A return route in the province does not make those pockets safe for outside-bed respawn.

The two scene commitments in ARNA_TIF__04076CCC and ARNA_TIF__04142E5F show Continue only. Cancelling either scene would leave quest progression incomplete. Other reviewed choices retain Enter and Turn back.

Quarry trigger arnima.esm:6BD4E2 uses the stage-70 confirmation for quest arnima.esm:3B67E6 before the later Dagon transport. Teleport stones confirm their script-selected destination.

### Beyond Reach, Dagon arena

Domain `beyond-reach-dagon`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `arnima.esm:1BCA5B` |

| Entry route | Warning | Evidence |
|---|---|---|
| `arnima.esm:0DB439` to `arnima.esm:1DD65A` (E0018) | Enter or Turn back | Pre-entry confirmation. ArnimaDestroyonactivate sets Mainquest13 stage70; quarry scene starts Dagon quest before the later forced bleedout transport. |
| `arnima.esm:6BD4E2` to `arnima.esm:1DD65A` (E0019) | Enter or Turn back | Pre-entry confirmation. Exact quarry walk-in trigger requested by DeathEntryCoverage. Confirm before stage 70 starts the quarry scene and Dagon arena quest; Turn back preserves quest and trigger state. |
| `QF_ArnimaDagonArenaQuest_041DD48B.Fragment_5` on `arnima.esm:1DD48B` to `arnima.esm:1DD65A` | Enter or Turn back | pre-entry. The quarry stage70 dialogue, trigger, and activation confirm before combat setup. The Orc rescue stage55 dialogue also confirms before its arrest/unequip sequence. The later bleedout/scene arena transport is already accepted. |

### Beyond Reach main province and towns

Domain `beyond-reach-main`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `arnima.esm:000D62`, `arnima.esm:00CA74`, `arnima.esm:024CD9`, `arnima.esm:0D9829`, `arnima.esm:1E224D`, `arnima.esm:1F3ED9` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "arnima.esm:3B67E7", "ends": [150], "quest": "arnima.esm:3B67E7", "require_running": false, "residence_release": false, "start_stages": [1]}` |
| `{"door": null, "end_quest": "arnima.esm:0E70A9", "ends": [55], "quest": "arnima.esm:0E70A9", "require_running": false, "residence_release": false, "start_stages": [30]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `arnima.esm:0032F2` to `arnima.esm:02AEA2` (E0020) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:003304` to `arnima.esm:003313` (E0021) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:003C0E` to `arnima.esm:003C2B` (E0022) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:00479A` to `arnima.esm:0047AB` (E0023) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0051E3` to `arnima.esm:005449` (E0024) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:005454` to `arnima.esm:00960B` (E0025) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:005455` to `arnima.esm:00960C` (E0026) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:005458` to `arnima.esm:00557C` (E0027) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:005500` to `arnima.esm:00557D` (E0028) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:006DDA` to `arnima.esm:006DF1` (E0029) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:006DDB` to `arnima.esm:007E05` (E0030) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:007744` to `arnima.esm:00781A` (E0031) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:007820` to `arnima.esm:00791B` (E0032) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:00792B` to `arnima.esm:0079C0` (E0033) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0079D5` to `arnima.esm:007AA9` (E0034) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:007AB5` to `arnima.esm:007C0B` (E0035) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:007CBA` to `arnima.esm:007CBB` (E0036) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:007D44` to `arnima.esm:007D46` (E0037) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:007D4B` to `arnima.esm:007DA5` (E0038) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009533` to `arnima.esm:00957F` (E0039) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009583` to `arnima.esm:00960A` (E0040) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009739` to `arnima.esm:0098D4` (E0041) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009A2C` to `arnima.esm:0096F2` (E0042) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009A34` to `arnima.esm:009A2E` (E0043) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009A36` to `arnima.esm:009CE4` (E0044) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009CF1` to `arnima.esm:009CE5` (E0045) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:009FD9` to `arnima.esm:009FD5` (E0046) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:00A11C` to `arnima.esm:009FD6` (E0047) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:00A20B` to `arnima.esm:009FD4` (E0048) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:00A301` to `arnima.esm:00A2FE` (E0049) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:011497` to `arnima.esm:011491` (E0050) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:011D53` to `arnima.esm:011D50` (E0051) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:012973` to `arnima.esm:01BA06` (E0052) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:012B52` to `arnima.esm:01375A` (E0053) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:012D00` to `arnima.esm:012D02` (E0054) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0140BF` to `arnima.esm:0141F5` (E0055) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:01447F` to `arnima.esm:014EB0` (E0056) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:014B78` to `arnima.esm:014EB5` (E0057) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0150C5` to `arnima.esm:0152DC` (E0058) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:016024` to `arnima.esm:01608A` (E0059) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:016338` to `arnima.esm:014328` (E0060) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:016377` to `arnima.esm:0163A6` (E0061) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:016378` to `arnima.esm:016289` (E0062) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0163D1` to `arnima.esm:016287` (E0063) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:016B36` to `arnima.esm:00C416` (E0064) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:016B6D` to `arnima.esm:0186BA` (E0065) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0192B2` to `arnima.esm:0192BD` (E0066) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:019474` to `arnima.esm:01948A` (E0067) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:019743` to `arnima.esm:019745` (E0068) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0197A3` to `arnima.esm:019754` (E0069) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:01C5DE` to `arnima.esm:02A3EE` (E0070) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:01F8C5` to `arnima.esm:01F8D2` (E0071) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:020E33` to `arnima.esm:020E7E` (E0072) | Enter or Turn back | Pre-entry confirmation. Teleportarnima, Teleportarnima selects the destination and confirms before enabling its stone or starting effects. |
| `arnima.esm:021CAC` to `arnima.esm:02330F` (E0073) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:022407` to `arnima.esm:022404` (E0074) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02246D` to `arnima.esm:02246E` (E0075) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02247E` to `arnima.esm:022488` (E0076) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0228CC` to `arnima.esm:0228C5` (E0077) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0228CD` to `arnima.esm:01A723` (E0078) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:022D43` to `arnima.esm:020E7E` (E0079) | Enter or Turn back | Pre-entry confirmation. teleportvalleyarnima, teleportvalleyarnima selects the destination and confirms before enabling its stone or starting effects. |
| `arnima.esm:022D47` to `arnima.esm:022D46` (E0080) | Enter or Turn back | Pre-entry confirmation. teleportdividearnima, teleportdividearnima selects the destination and confirms before enabling its stone or starting effects. |
| `arnima.esm:022D48` to `arnima.esm:020E7E` (E0081) | Enter or Turn back | Pre-entry confirmation. lowerlaketeleport, lowerlaketeleport selects the destination and confirms before enabling its stone or starting effects. |
| `arnima.esm:022D4A` to `arnima.esm:020E7E` (E0082) | Enter or Turn back | Pre-entry confirmation. outpostteleport, outpostteleport selects the destination and confirms before enabling its stone or starting effects. |
| `arnima.esm:023768` to `arnima.esm:023A41` (E0083) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0264EF` to `arnima.esm:0265A1` (E0084) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0265AB` to `arnima.esm:0266FB` (E0085) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:027CE2` to `arnima.esm:027CF0` (E0086) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:028853` to `arnima.esm:028854` (E0087) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0297E5` to `arnima.esm:0297E6` (E0088) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0298F4` to `arnima.esm:0297E7` (E0089) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0298FD` to `arnima.esm:0297E8` (E0090) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02A3DF` to `arnima.esm:02A3E3` (E0091) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02BB40` to `arnima.esm:014EC2` (E0092) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02C789` to `arnima.esm:02CA42` (E0093) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02C78A` to `arnima.esm:02CA41` (E0094) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02C78B` to `arnima.esm:02CA40` (E0095) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02C78C` to `arnima.esm:02CA43` (E0096) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02CFCE` to `arnima.esm:014EB1` (E0097) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02CFF7` to `arnima.esm:014EAF` (E0098) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02DC79` to `arnima.esm:014EB4` (E0099) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02DD79` to `arnima.esm:014EB2` (E0100) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02DD83` to `arnima.esm:014EB3` (E0101) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02E024` to `arnima.esm:014EAD` (E0102) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:02E119` to `arnima.esm:014EAC` (E0103) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:031ED5` to `arnima.esm:030319` (E0104) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:031EE4` to `arnima.esm:032299` (E0105) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0321B9` to `arnima.esm:0C0D74` (E0106) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:033CE7` to `arnima.esm:033CE6` (E0107) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:036B39` to `arnima.esm:036B38` (E0108) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:03841B` to `arnima.esm:0384C2` (E0109) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:03881D` to `arnima.esm:038520` (E0110) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:041BAE` to `arnima.esm:041BD2` (E0111) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:045F11` to `arnima.esm:045F6A` (E0112) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:045F12` to `arnima.esm:04732F` (E0113) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:048722` to `arnima.esm:04472E` (E0114) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:04873C` to `arnima.esm:04472D` (E0115) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:048756` to `arnima.esm:04472C` (E0116) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:048770` to `arnima.esm:04878E` (E0117) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:048771` to `arnima.esm:04878F` (E0118) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0487B0` to `arnima.esm:0487BD` (E0119) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0487C2` to `arnima.esm:0487BE` (E0120) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:04E8E1` to `arnima.esm:04E8D4` (E0121) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:056BE3` to `arnima.esm:056BFC` (E0122) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:059DB4` to `arnima.esm:059DD9` (E0123) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:059DBC` to `arnima.esm:059DDB` (E0124) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:05C13A` to `arnima.esm:111B21` (E0125) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:05C150` to `arnima.esm:05C148` (E0126) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:05C16A` to `arnima.esm:05C33A` (E0127) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:05DFB9` to `arnima.esm:05DFBC` (E0128) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:05DFBE` to `arnima.esm:05DFBD` (E0129) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:06592F` to `arnima.esm:06BC0F` (E0130) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:06BC15` to `arnima.esm:06BC14` (E0131) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:06F97F` to `arnima.esm:06F980` (E0132) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0729C8` to `arnima.esm:0729CD` (E0133) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:079B81` to `arnima.esm:079C6D` (E0134) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0848D4` to `arnima.esm:0848D6` (E0135) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:08540C` to `arnima.esm:08E327` (E0136) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:085DBA` to `arnima.esm:085E2A` (E0137) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:085DBD` to `arnima.esm:085E2C` (E0138) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0939AB` to `arnima.esm:093ADE` (E0139) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:093ADD` to `arnima.esm:093AE0` (E0140) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0A9A71` to `arnima.esm:0A9A77` (E0141) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0BE2BE` to `arnima.esm:0BE2BD` (E0142) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0CE762` to `arnima.esm:0CE763` (E0143) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0D6563` to `arnima.esm:0D6565` (E0144) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0D6564` to `arnima.esm:0D6573` (E0145) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0D7B3C` to `arnima.esm:0D7B31` (E0146) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0DA8B1` to `arnima.esm:0DA8B2` (E0147) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0DB64C` to `arnima.esm:0DB64D` (E0148) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0ECCAF` to `arnima.esm:0E393A` (E0149) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0EFE50` to `arnima.esm:0EFE52` (E0150) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:10331A` to `arnima.esm:102F40` (E0151) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:10331C` to `arnima.esm:103320` (E0152) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1051E0` to `arnima.esm:10559F` (E0153) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1052CF` to `arnima.esm:1055A2` (E0154) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1053BE` to `arnima.esm:1055A3` (E0155) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1054AD` to `arnima.esm:1055A4` (E0156) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1055A7` to `arnima.esm:100FEA` (E0157) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1055D0` to `arnima.esm:100FE9` (E0158) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:105861` to `arnima.esm:0E5999` (E0159) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:105A3A` to `arnima.esm:0E599A` (E0160) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:107CA4` to `arnima.esm:107CAD` (E0161) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:10DBC8` to `arnima.esm:0E194A` (E0162) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:10FA8F` to `arnima.esm:10FB54` (E0163) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:118D9C` to `arnima.esm:112DDC` (E0164) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:12540C` to `arnima.esm:1254B0` (E0165) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1276F5` to `arnima.esm:1276FB` (E0166) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:12B54C` to `arnima.esm:12B7C1` (E0167) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:12D3DC` to `arnima.esm:12D392` (E0168) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:143176` to `arnima.esm:143229` (E0169) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:152BEF` to `arnima.esm:152B03` (E0170) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:152BFD` to `arnima.esm:152BFC` (E0171) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:166386` to `arnima.esm:0529C2` (E0172) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1780D5` to `arnima.esm:1781A1` (E0173) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:17FAEC` to `arnima.esm:17FA8A` (E0174) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:17FCEC` to `arnima.esm:17FAA0` (E0175) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1F1451` to `arnima.esm:036FC1` (E0176) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:1F147A` to `arnima.esm:036FC2` (E0177) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:2864F6` to `arnima.esm:28657A` (E0178) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:28657D` to `arnima.esm:286699` (E0179) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:3763A3` to `arnima.esm:3763AD` (E0180) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:6BD4E8` to `arnima.esm:6BD72D` (E0181) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:6BD732` to `arnima.esm:666F1E` (E0182) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:6BD96E` to `arnima.esm:666F1B` (E0183) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:6BD972` to `arnima.esm:666EDD` (E0184) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:6E0238` to `arnima.esm:6E0724` (E0185) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `lowerlaketeleport.OnActivate` on `arnima.esm:022D48` to `arnima.esm:020E7E` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `lowerlaketeleport.OnActivate` on `arnima.esm:022D48` to `arnima.esm:020E60` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `lowerlaketeleport.OnActivate` on `arnima.esm:022D48` to `arnima.esm:020E3F` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `lowerlaketeleport.OnActivate` on `arnima.esm:022D48` to `arnima.esm:022D46` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `outpostteleport.OnActivate` on `arnima.esm:022D4A` to `arnima.esm:020E7E` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `outpostteleport.OnActivate` on `arnima.esm:022D4A` to `arnima.esm:022D46` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `outpostteleport.OnActivate` on `arnima.esm:022D4A` to `arnima.esm:020E3F` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `outpostteleport.OnActivate` on `arnima.esm:022D4A` to `arnima.esm:020E6D` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `Teleportarnima.onACTIVATE` on `arnima.esm:020E33` to `arnima.esm:020E7E` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `Teleportarnima.onACTIVATE` on `arnima.esm:020E33` to `arnima.esm:020E60` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `Teleportarnima.onACTIVATE` on `arnima.esm:020E33` to `arnima.esm:020E3F` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `Teleportarnima.onACTIVATE` on `arnima.esm:020E33` to `arnima.esm:020E6D` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportdividearnima.OnActivate` on `arnima.esm:022D47` to `arnima.esm:022D46` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportdividearnima.OnActivate` on `arnima.esm:022D47` to `arnima.esm:020E60` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportdividearnima.OnActivate` on `arnima.esm:022D47` to `arnima.esm:020E3F` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportdividearnima.OnActivate` on `arnima.esm:022D47` to `arnima.esm:020E6D` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportvalleyarnima.OnActivate` on `arnima.esm:022D43` to `arnima.esm:020E7E` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportvalleyarnima.OnActivate` on `arnima.esm:022D43` to `arnima.esm:020E60` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportvalleyarnima.OnActivate` on `arnima.esm:022D43` to `arnima.esm:022D46` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| `teleportvalleyarnima.OnActivate` on `arnima.esm:022D43` to `arnima.esm:020E6D` | Enter or Turn back | pre-entry. After the original destination menu, the selected branch confirms before enabling the stone, creating explosions, playing effects, or moving the player. |
| ARNA_TIF__042D3143 stage220 and ARNA_TIF__04142E5F stage30 | Acknowledgement before travel | Pre-entry. Owning dialogue confirms before starting the late MQ14 province lockdown or OrcMQ4 guarded rescue interval. |

### Beyond Reach, Hollow and Void

Domain `beyond-reach-pockets`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `arnima.esm:0178A4`, `arnima.esm:05E764` |
| Locations and descendants | `arnima.esm:070CF1`, `arnima.esm:505C5B` |
| Cells | `arnima.esm:098FDE`, `arnima.esm:09D2C6` |

| Entry route | Warning | Evidence |
|---|---|---|
| `arnima.esm:01948A` to `arnima.esm:019474` (E0186) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0297E6` to `arnima.esm:0297E5` (E0187) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0297E7` to `arnima.esm:0298F4` (E0188) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0297E8` to `arnima.esm:0298FD` (E0189) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:033CE6` to `arnima.esm:033CE7` (E0190) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:0F8B8E` to `arnima.esm:0F8B8F` (E0191) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:3476CA` to `arnima.esm:3476C9` (E0192) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `arnima.esm:6D7809` to `arnima.esm:6CED61` (E0193) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `ARNA_QF_ArnimaMainquest13_043B67E6.Fragment_10` on `arnima.esm:3B67E6` to `arnima.esm:6CED48` | Acknowledgement before travel | pre-entry. ARNA_TIF__04076CCC shows the no-respawn notice before stage140 changes objectives, scenes, or the Void transport. |
| `ARNA_QF_ArnimaOrcMainQuest5_040E70AA.Fragment_8` on `arnima.esm:0E70AA` to `arnima.esm:0F5C41` | Enter or Turn back | pre-entry. TIF__04092260 confirms the Void at the last clean stage65 dialogue, before the later forced stage100 transport. |

## Other pack rules

| Rule | Records |
|---|---|
| Prison cells that block ordinary respawn | `arnima.esm:12738A` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[plugins/elder-souls-death/scripts/patches/ARNA_TIF__04076CCC.patch](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/patches/ARNA_TIF__04076CCC.patch)

[plugins/elder-souls-death/scripts/patches/ARNA_TIF__04142E5F.patch](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/patches/ARNA_TIF__04142E5F.patch)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
