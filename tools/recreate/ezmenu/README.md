# Elder Souls dialogue menu

This is the dialogue menu for Elder Souls Classic. It replaces the EZ2C SWF, which is no longer available. It reads the list's existing `Interface/dialoguemenu.cfg`.

The built file is `dist/Interface/dialoguemenu.swf`. Static checks pass. **It is not yet an in-game-validated replacement.** Nothing in this directory installs into a lane or changes a profile.

## Evidence and scope

The menu follows these local inputs:

- `lanes/classic/mods/EZ2C Dialogue Menu - ES Config/Interface/dialoguemenu.cfg`, decoded as UTF-16LE.
- The player's `interface/dialoguemenu.swf` extracted from `lanes/classic/Stock Game/Data/Skyrim - Interface.bsa`. Its callback and input interfaces were inspected with FFDec 26.6.0.
- The prior installed-file and permissions investigation at `.scratch/wj_group_c_round2.md`, especially its navigation description.

The build constructs its own empty SWF and compiles `src/DialogueMenu.as` into it. The game supplies `$EverywhereFont` at runtime.

One menu object owns the topic array, selected row, visible range, CFG map, and `greeting`, `list`, `clicked`, or `closed` state.

It reproduces the selected preset and navigation. The only supported `font` value is `Default`.

## Game interface

***REMOVED***

### Entry points

The root defines `InitExtensions()` and `SetPlatform(platform, ps3Switch)`. `DialogueMenu_mc` owns the menu. `InitExtensions` registers the ExternalInterface callbacks `call` and `respond`. The engine dispatches `call(callbackName, ...arguments)`.

| Incoming callback | Arguments and behavior |
| --- | --- |
| `PopulateDialogueList` | Repeated triples of `text`, `topicIsNew`, and `topicIndex`, followed by a single previously selected topic ID or `-1`. Topic IDs are not row indices. The list is replaced, not appended. |
| `ShowDialogueList` | `newList`, `hideExitButton`. Reveal the current topics and honor the engine's exit-prompt visibility restriction. |
| `ShowDialogueText` | One subtitle string. |
| `HideDialogueText` | Clear the subtitle. |
| `SetSpeakerName` | One speaker-name string. |
| `NotifyVoiceReady` | Allow activation/skip after a 750 ms accidental-activation guard. |
| `Cancel` | Skip the greeting when allowed; otherwise close dialogue. |
| `StartHideMenu` | Hide the menu and notify the game. |
| `AdjustForPALSD` | Apply the vanilla interface's 35-unit horizontal correction. |
| `SetButtonMapping` | An array of `{mapName, buttonName}` entries. `Activate` supplies a remapped single-character activation key. |

Outgoing calls use the native delegate envelope `ExternalInterface.call(methodName, requestID, ...arguments)`. Request IDs increase for each call. No asynchronous response is requested, so `respond` has no response handlers.

| Outgoing method | Payload |
| --- | --- |
| `TopicClicked` | The highlighted entry's `topicIndex`, never its array position. |
| `SkipText` | No payload. Advance/skip the current spoken text after the voice guard. |
| `CloseMenu` | No payload. |
| `FadeDone` | No payload. This movie hides immediately, so this follows `CloseMenu` without a fade timeline. |

The observed topic tuple has no disabled-topic flag. The engine controls which topics it enumerates. The implementation does not invent another payload field or send an unlisted topic ID.

### Navigation and display behavior

- Up and Down move the highlight by one topic. Home and End select the first and last topics. Page Up and Page Down move by the visible page size, with one row of overlap.
- Selection moves inside a stationary visible range. Scrolling starts only when the highlighted topic no longer fits. Topic text wraps using its measured height.
- Mouse movement selects the visible row under the pointer. A stationary pointer does not override a later keyboard or wheel selection when rows are rebuilt.
- A click selects that row before activating it. Enter, the default E activation key, a remapped single-character activation key, and the game's gamepad-A virtual key activate the current highlight.
- The wheel changes selection. A topic taller than the viewport first scrolls its own text field. Its text does not draw beyond the topic viewport.
- Gamepad navigation uses the same selection function through Scaleform virtual keys or `handleInput` navigation equivalents. Tab, Escape, or gamepad B cancel. Insert or gamepad L3 toggles the real-time clock.
- New and old topics use their separate selected/unselected styles. After activation, only the activated text remains and uses the `topiclist` style until the game supplies another list.
- An empty topic list remains in greeting state. Input cannot select an absent row. Closing twice does not send duplicate close notifications.
- The movie uses a 1280 by 720 coordinate system. CFG positions use the documented center-origin percentage coordinates. The list's left edge is clamped to keep its configured width inside the stage. The subtitle is placed above the topic list.

### Selected CFG contract

The active file has 42 assignments. Keys are case sensitive. Blank lines, `#` comments, whitespace, CRLF, and a decoded BOM are accepted. The parser also handles a byte-preserving UTF-16LE string. Unknown keys and invalid values leave the current value unchanged. Missing files retain this preset's built-in values and set `cfgStatus` to `missing`.

| Keys | Selected values |
| --- | --- |
| `font` | `Default` |
| `subtitle_font_size`, `subtitle_font_color`, `subtitle_font_alpha`, `subtitle_dropshadow` | `20`, `0xFFFFFF`, `100`, `false` |
| `speaker_font_size`, `speaker_font_color`, `speaker_font_alpha` | `24`, `0xFFFFFF`, `100` |
| `speaker_text_pos_x`, `speaker_text_pos_y`, `speaker_text_width` | `0`, `-25`, `200` |
| `speaker_text_vertical`, `speaker_name_enable`, `speaker_name_dropshadow` | `false`, `false`, `false` |
| `exitbutton_font_size`, `exitbutton_font_color`, `exitbutton_font_alpha`, `exitbutton_enable` | `20`, `0xFFFFFF`, `100`, `false` |
| `bulleted_topics`, `topiclist_dropshadow` | `false`, `false` |
| `newtopic_selected_font_size`, `newtopic_selected_font_color`, `newtopic_selected_font_alpha` | `24`, `0x00AA7F`, `100` |
| `newtopic_unselected_font_size`, `newtopic_unselected_font_color`, `newtopic_unselected_font_alpha` | `24`, `0xFFFFFF`, `100` |
| `oldtopic_selected_font_size`, `oldtopic_selected_font_color`, `oldtopic_selected_font_alpha` | `24`, `0x00AA7F`, `100` |
| `oldtopic_unselected_font_size`, `oldtopic_unselected_font_color`, `oldtopic_unselected_font_alpha` | `24`, `0xA0A0A0`, `100` |
| `topiclist_font_size`, `topiclist_font_color`, `topiclist_font_alpha` | `24`, `0xFFFFFF`, `100` |
| `topiclist_pos_x`, `topiclist_pos_y`, `topiclist_width` | `20`, `-27`, `600` |
| `clock_enable`, `clock_font_size`, `clock_font_color`, `clock_font_alpha` | `false`, `20`, `0xFFFFFF`, `100` |

The renderer supports these keys, including options disabled by the preset. Font size is limited to 8 through 96, width to 40 through 1280, alpha to 0 through 200, and RGB color to `0x000000` through `0xFFFFFF`. Alpha above 100 uses bold text; lower values dim text. Optional shadows are black. Non-default fonts and exact high-alpha typography are outside the selected preset.

## Build and static test

Requirements are Python 3.11 or newer, Java 21, Node.js, and the free FFDec 26.6.0 release from its GitHub releases page. Extract FFDec outside this source directory. No Adobe tools, MTASC, Flex SDK, game data, or network connection is needed once FFDec is available.

Run from the repository root. Replace the FFDec path with your extracted `ffdec.jar`.

```text
python tools/recreate/ezmenu/build.py --ffdec .scratch/ezmenu-tools/ffdec/ffdec.jar --export .scratch/ezmenu-tools/rebuilt
node tools/recreate/ezmenu/verify.cjs .scratch/ezmenu-tools/rebuilt/scripts/frame_1/DoAction.as "lanes/classic/mods/EZ2C Dialogue Menu - ES Config/Interface/dialoguemenu.cfg"
```

`--out` changes the destination SWF. The default is `tools/recreate/ezmenu/dist/Interface/dialoguemenu.swf`. `--export` exports the compiled script for the static logic check.

The build checks the actual SWF signature, declared length, tag boundaries, frame count, frame rate, AS2 flag, absence of imported or embedded assets, and native interface names in the compiled action data. There are no asset-library exports because the movie creates its named clips at runtime. The engine-callable exports are the root functions and ExternalInterface callback registrations.

`verify.cjs` executes FFDec's compiled output with a small display/delegate model. It checks every active CFG key with a changed value, invalid-value handling, UTF-16LE, callback registration, topic IDs, long wrapped lists, hover followed by keyboard/wheel input, page navigation, gamepad navigation equivalents, activation timing, subtitles, remapped activation, and close notifications. It adapts only AS2's MovieClip type test and array-valued `arguments` to JavaScript. Text metrics and native functions are modeled. This does not prove GFx rendering or native input delivery.

Observed result was `PASS compiled AS2, 42 installed CFG keys, callback payloads, selection, scrolling, input, voice guard, subtitles, and close`.

## Deferred in-game test

Do not take another agent's game slot. Launch and close only with `tools/dev/lane.py`. The Classic lane's designated installer must install the SWF into a separate development-only mod while its MO2 is closed. Keep the existing ES Config override. Do not remove the original archive or change the release profile before validation.

1. Launch `Dev - Classic` through `tools/dev/lane.py` when the machine-wide slot is free. Load an expendable save. Do not save this test session.
2. Run `python tools/recreate/ezmenu/test_devbench.py --run` against that session. Use `--url` if its DevBench port differs.
3. The script negotiates input capabilities, moves to QASmoke, brings Lydia's persistent reference to the player, and starts conversation. It requires our `cfgStatus == "loaded"` and a real NPC-supplied topic list.
4. The script tests Home, End, arrows, and page keys. It records the selected real topic, activates it with Enter, and records state, subtitles, and captures. It writes `.scratch/ezmenu-devbench.json`, including failures. It never injects synthetic topic IDs or calls `NotifyVoiceReady` to bypass the real voice guard.
5. Compare the spoken response and captured selection against `expectedTopicActivation` in that transcript. The script cannot automatically prove that a particular spoken response belongs to that topic.
6. Exercise a longer natural dialogue list, wrapped topics, mouse hover followed by keyboard and wheel input, clicking, the configured activation key, Tab exit, and a physical gamepad. Confirm no clipped text or stale highlight. DevBench's keyboard injection is not proof of physical gamepad behavior.
7. Confirm the preset's teal highlight, white new topics, gray old topics, hidden speaker/exit prompt, subtitle size, and absent clock/bullets/shadows. Confirm `cfgStatus` reflects an actual CFG load rather than built-in defaults. Check 16:9 and ultrawide rendering.

No in-game test has run. CFG file resolution through the virtual filesystem, native callback delivery, actual font substitution/metrics, visual layout, remapped non-character keys, physical gamepad behavior, and long-list rendering remain unproven. The selected list uses the default activation mapping. Do not mark the Wabbajack source blocker resolved on static checks alone.

Build the Lever changed this work into a rerunnable source build and compiled-artifact check. Model the Domain put selection and dialogue phases in one menu object. Prove It Works separated the passing static checks from the deferred native/game proof.
