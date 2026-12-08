# Known issues

These limits apply to Elder Souls 1.6. Report a problem in the [issue tracker](https://github.com/jdsmith2816/eldersouls/issues). Include your list version, what happened, and whether you changed the list.

## Outdoor saves can freeze while loading

Skyrim can freeze when loading an outdoor save made near a cell border. Loading the save again normally works. An indoor save or a save made just after arriving through a door or by fast travel avoids the off-centre outdoor save involved in the reported freezes.

This is an engine deadlock, not a save-corruption message. If the game freezes while you travel outdoors, report where it happened and keep the save. There may be no crash log.

## A final-death warning can repeat after a reload

In a guarded place such as Cidhna Mine, death reloads your last save instead of returning you to a checkpoint. If that save is inside the guarded place, the "Death here is final" warning can appear again after every reload. Answer the warning as usual. The place's death rules have not changed.

## Kill rewards have two limits

A follower's own kill awards no gold. Kills by your summons and reanimated thralls do award gold.

Kills that happen together can miss a gold reward. The exact timing is not established. Two enemies dying close together do not always lose a reward.

Both rules are inherited from Elder Souls 1.5.3. Changes are planned for the first update after 1.6.

## Respawn can finish away from the checkpoint if another effect keeps moving you

The death system checks your destination during recovery. It does not check again after its final forced arrival. Repeated movement during that last part can leave you away from the checkpoint when the screen returns. This has only been reproduced with repeated test teleports, not ordinary play. Report it if you encounter it without console movement.

## Respawn waits for the normal get-up animation

The screen stays black until your character stands and the camera is ready. Elder Souls 1.6 uses the normal get-up animation. A faster animation used only during black-screen recovery is planned for the first update.

## Entry warnings have timing limits

The [Death guide](plugins/elder-souls-death/docs/index.html#warning-limits) lists the warning limits and what to do. An automatic door can show a notice after arrival rather than a cancellable choice while its area is still loading. Two simultaneous entries can produce two warning boxes. A second guarded door can require another press after the first warning closes.

Do not replace the Death mod's scripts, packs, or DLL separately. A mismatched installation can cancel a guarded door without showing its warning. Run the installer again to restore matching files.

## Installation and updates

- Use the exact downloads Wabbajack requests. A newer mod version is not a replacement for a missing file.
- A command-line installation keeps the shipped 2560×1440 resolution. Follow [Display settings](README.md#display-settings) to change it.
- Existing saves keep their saved MCM settings. New default bindings do not replace them.
- Wabbajack can replace personal changes during an update. Back up your saves and changes first.
- The list uses Skyrim 1.6.1170 from its separate Stock Game folder. Do not copy a newer Steam runtime into that folder.

The older entries in the [changelog](CHANGELOG.md) describe their own releases. Their game-folder copy instructions do not apply to 1.6. Follow the current [installation guide](README.md#installation).
