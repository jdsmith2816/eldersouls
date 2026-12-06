# Elder Souls

- [Elder Souls](#elder-souls)
- [Preamble](#preamble)
- [Installation](#installation)
  - [Pre-Installation](#pre-installation)
    - [Installing Microsoft Visual C++ Redistributable Package](#installing-microsoft-visual-c-redistributable-package)
    - [Steam Config](#steam-config)
      - [Disable the Steam Overlay](#disable-the-steam-overlay)
      - [Change Steams Update Behavior](#change-steams-update-behavior)
      - [Set the Game language to English](#set-the-game-language-to-english)
    - [Clean Skyrim](#clean-skyrim)
    - [Start Skyrim](#start-skyrim)
  - [Using Wabbajack](#using-wabbajack)
    - [Preparations](#preparations)
    - [Downloading and Installing](#downloading-and-installing)
      - [Problems with Wabbajack](#problems-with-wabbajack)
  - [Post-Installation](#post-installation)
    - [Copy Game Folder Files](#copy-game-folder-files)
- [Starting the Game](#starting-the-game)
- [Updating](#updating)
- [Noteworthy Mods](#noteworthy-mods)
  - [Elder Souls - Death](#elder-souls---death)
  - [Camera](#camera)
  - [Combat - Melee](#combat---melee)
  - [Combat - Archery](#combat---archery)
  - [Combat - Magic](#combat---magic)
  - [Skills, Perks and More](#skills-perks-and-more)
  - [Quest and Encounter Mods](#quest-and-encounter-mods)
  - [Monster Mods](#monster-mods)
  - [NPC Retextures](#npc-retextures)
  - [Followers](#followers)
  - [Audio and Weather](#audio-and-weather)
  - [New Equippables](#new-equippables)
  - [ENB: Ominous](#enb-ominous)
- [In-Game MCM Options](#in-game-mcm-options)
  - [All Geared Up Derivative](#all-geared-up-derivative)
  - [The Ultimate Dodge Mod](#the-ultimate-dodge-mod)
  - [Less Intrusive HUD](#less-intrusive-hud)
  - [Simple Offense Suppression](#Simple-Offense-Suppression)
  - [SmoothCam](#smoothcam)
- [Creating your Character](#creating-your-character)
- [FAQ](#faq)
- [Tweaking Performance](#tweaking-performance)
  - [Tweaking the ENB](#tweaking-the-enb)
  - [Tweaking the Game Settings](#tweaking-the-game-settings)
- [Removing the Modlist](#removing-the-modlist)
- [Credits and Thanks](#credits-and-thanks)
- [Contact](#contact)
- [Contributing](#contributing)
- [Changelog](#changelog)

# Preamble

![elder-souls-banner](list/elder-souls.png)

Elder Souls is an attempt to bring some Soulsborne flavor to Skyrim.

You should expect challenging but fair combat, an awesome dark fantasy vibe and a plethora of new content.

Among this new content you will find a variety of new hand placed monster types, atleast four player houses per hold and many new dungeons and quests.

Leveling and death are modelled after the Dark Souls system but utilizing gold rather than souls. Sleep to raise skills and level up.

# Installation

## Pre-Installation

These steps are only needed if you install this Modlist for the first time. If you update the Modlist, jump straight to [Updating](#updating).

### Installing Microsoft Visual C++ Redistributable Package

I doubt you need to do this since you likely already have this installed. The package is required for MO2 and you can download it from [Microsoft](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist). Download the x64 version under "Visual Studio 2015, 2017 and 2019". [Direct link](https://aka.ms/vs/16/release/vc_redist.x64.exe) if you can't find it.

### Steam Config

#### Disable the Steam Overlay

The Steam Overlay can cause issues with ENB and is recommended to be turned off.

Open the Properties window (right click the game in your Library->Properties), navigate to the _General_ tab and un-tick the _Enable the Steam Overlay while in-game_ checkbox.

#### Change Steams Update Behavior

SSE is still being updated by Bethesda (they only add Creation Club content). Whenever the game updates, the entire modding community goes silent for the next one or two weeks because some mods need to be updated to the latest game runtime version.

To ensure that Steam does not automatically updates the game for you, head over to the Properties window, navigate to the _Updates_ tab and change _Automatic updates_ to _Only update this game when I launch it_. You should also disable the Steam Cloud while you're at it.

#### Set the Game language to English

Just do it. This entire Modlist is in English and 99% of all mods you will find are also in English. I highly recommend playing the game in English and **I will not give support to people with a non-English game**.

Open the Steam Properties window, navigate to the _Language_ tab and select _English_ from the dropdown menu.

### Clean Skyrim

I highly recommend uninstalling the game through Steam, deleting the game folder and reinstalling it. You should also clean up the `Skyrim Special Edition` folder in `Documents/My Games/`.

### Start Skyrim

After you have done everything above and got a clean SSE installation ready, start the Launcher and open the _Options_ menu.

1. Click on _High_
2. Set the _Aspect Ratio_ and _Resolution_ to your monitor's native values
3. Set _Antialiasing_ to _Off_
4. Check _Windowed Mode_ and _Borderless_

Start the game and exit once you're in the main menu.

## Using Wabbajack

### Preparations

Grab the latest release of Wabbajack from [here](https://github.com/wabbajack-tools/wabbajack/releases) and place the `Wabbajack.exe` file in a blank folder on the root of your drive such as C:/Wabbajack. This is your _working folder_ when the term is used again.

Go to (NSFW warning) https://www.Loverslab.com and register an account in order to download the mods that come from this website.

Go to (NSFW warning) https://www.loverslab.com/files/file/6203-dark-souls-3-weapon-pack/ and register for a Lovers Lab account so you can download the file DS3WeaponPack1.1.3.rar. This file should be placed in the downloads folder you use for the installation of the list. Yes it is the LE version of the mod, don't worry about it. This is a temporary workaround till the SE version comes back. 


Let's get to the actual installation. Grab the latest release of Elder Souls by running Wabbajack and selecting Browse Modlists.

If Downloading From Browse Modlists
After clicking Browse Modlists, scroll until you find Elder Souls and click the download modlist button, an arrow pointing down with a horizontal arrow. After downloading it will take you to a new screen to select Download Location and Installation Location.


### Downloading and Installing

The download and installation process can take a very long time depending on your system specs. Wabbajack will calculate the amount of threads it will use at the start of the installation. To have the highest amount of threads and thus the fastest speed, it is advised to have the working folder on an SSD.

1. Open Wabbajack
2. Load the Modlist by clicking the download button on the Browse Modlists page inside the Wabbajack app. 
3. Adjust the download and installation paths to where you wish to have the list installed and for its downloads to be stored. A single download location can be used for multiple lists if you wish to do so.
4. Click the Go/Begin button
5. Wait for Wabbajack to finish

The Installation Location must NOT be your Skyrim folder. Your Download Location by default will be a folder inside your Installation Location. Using the same Download Location for multiple lists will help prevent downloading mods shared by the lists multiple times but is not necessary.

#### Problems with Wabbajack

There are a lot of different scenarios where Wabbajack will produce an error. I recommend re-running Wabbajack before posting anything. Wabbajack will continue where it left off so you loose no progress.

**Could not download x**:

If a mod updated and the old files got deleted, it is impossible to download them. In this case just wait till I update the Modlist. Some mods are known to have difficulty downloading through Wabbajack for some people and are linked here for convenience.

[SHIT Mod](https://www.loverslab.com/files/file/6981-shit-mod-mesh-improvement-mod/?do=download&r=714144&confirm=1&t=1)

[DS3 Weapon Pack](https://www.loverslab.com/files/file/8567-ds3-weapon-pack-se/?do=download&r=701641&confirm=1&t=1)

[Dark Souls Sound Overhaul](https://www.loverslab.com/files/file/990-dark-souls-sound-overhaul/?do=download&r=100225&confirm=1&t=1)

**x is not a whitelisted download**:

This can happen when I update the modlist. Check if a new update is available and wait if there is none.

**Wabbajack could not find my game folder**:

Wabbajack will not work with a pirated version of the game. If you own the game on Steam, go back to the [Pre-Installation](#pre-installation) step.

## Post-Installation

### Copy Game Folder Files

Download the latest ENB Series from [here](http://enbdev.com/download_mod_tesskyrimse.html) and copy `d3d11.dll` and `d3dcompiler_46e.dll` from it to your game folder.

Inside of your Elder Souls installation folder is a folder named 'Game Folder Files.' Copy the all of the files from the 'Game Folder Files' directory into your Skyrim Special Edition folder. If you see skse64+loader.exe in the folder, you're in the right folder.


# Starting the Game

Go into the list's instalation folder and find modorganizer.exe. Run this program to launch Mod Organizer 2. Once open, you can launch Elder Souls by selecting "THE GAME (AKA SKSE)" in the dropdown menu next to the Run button and than pressing run. The game may take a few moments to actually open after hitting run, this is normal.
If you have a 21x9 aspect ratio monitor, enable the following mods in Mod Organizer 2's left panel before running the game.
  EZ2C Diaglogue Menu - 21x9
  Race Menu - Complete Widescreen Fix - 21x9
  Dear Diary - Dark Mode - 21x9
  Elder Souls - MCM Configuration - 21x9

# Updating

If this Modlist receives an update please check the Changelog before doing anything. Always backup your saves or start a new game after updating.

**Wabbajack will delete all files that are not part of the Modlist when updating!**

This means that any additional mods you have installed on top of the Modlist will be deleted. Your downloads folder will not be touched!

Updating is like installing. You only have to make sure that you select the same path and tick the _overwrite existing Modlist_ button.

## Updating a mod

Maintainers can audit later plugin overrides before or after an upgrade without changing either instance. The audit compares the old version, the new version, the earlier load-order value, and every later override. It also lists the mod's entries from `tools/upgrade/fixes.toml`, including what to re-check and re-apply.

- Audit all third-party replacements in the Classic manifest: `python tools/upgrade/stale_forwards.py`.
- Audit one installed upgrade: `python tools/upgrade/stale_forwards.py --mod "Serana Dialogue Add-On" --old "lanes/original/mods/Serana Dialogue Add-On"`.
- Assess a candidate before installing it: `python tools/upgrade/stale_forwards.py --mod "Serana Dialogue Add-On" --old "old-version.zip" --new "candidate-version.7z" --out ".scratch/stale-forwards/sda-candidate"`.
- Verify staged repairs against the release load order: `python tools/upgrade/stale_forwards.py --overlay-dir ".scratch/groupb/combined/first/out/Elder Souls - Patches" --out ".scratch/stale-forwards/staged"`.

`--old` and `--new` accept a plugin file, a mod folder, or an archive. Archive basenames resolve in `MO2/downloads` if they are not found in the working directory. The tool extracts only plugins into `.scratch`. If an archive has several installer variants with the same plugin name, select the intended extracted plugin or folder instead. Omit `--new` to use the installed version. Use `--current` and `--profile` for another instance or load order. Use `--original` for a preserved pre-upgrade instance when historical downstream provenance matters.

Repeat `--overlay` for individual staged plugins or `--overlay-dir` for directories of top-level plugins. Same-named active plugins keep their release positions. Directories are not searched recursively. Overlay the mirrored merged plugin to verify merge-input repairs; do not enable inactive merge-input fixes plugins.

For a new active plugin, supply `--insert-after "Existing.esp"` with `--overlay "staged/New.esp"`. New `--overlay` plugins keep their flag order, followed by directory plugins sorted by filename within each directory. For separate anchors, use `--overlay-manifest overlays.json` with a JSON array such as `[{"name":"New.esp","path":"staged/New.esp","after":"Existing.esp"}]`. Manifest paths are relative to the manifest file. Anchors can name another inserted plugin. Missing anchors, cycles, and duplicate overlay names are errors. The reference check uses the same staged candidate graph.

The report header lists each applied overlay's path, zero-based load-order position, and SHA-256 hash. It also counts excluded CELL Persistent/Temporary, WRLD SubCells/SubCellsUnknown, and DIAL Responses group containers. These containers add child records; a missing child is not a deletion. Scalar fields on these records and the child records themselves remain audited.

A stale or reverting field is "shadowed (not effective)" when the final winning plugin restores the new value. The report keeps these findings under a separate heading and names the final plugin. Shadowed findings do not contribute to stale or possible counts and do not fail the audit.

The default reports are `.scratch/stale-forwards/report.md` and `report.json`. `--json` also prints the complete JSON report. Exit code 0 means no reverting findings, 1 means stale, reverting, or reference findings, and 2 means an input or tool error. Repository-built manifest successors are explicitly excluded from the third-party sweep. An explicitly requested ad-hoc input is always audited.

Review gameplay fields first. A stale forward matches the old mod's change. A possible stale field reverts the new change and also appears in the historical downstream plugin. An intentional field differs from the old version, new version, and earlier value. These verdicts propose work; they do not authorize replacing deliberate list edits. Generated outputs need regeneration, the General Patch needs the Group B pass, and third-party fixes need a list patch and a fix-ledger entry.

For a manual spot-check, use SSEEdit's "Create delta patch using..." on scratch copies of OLD and NEW. Reopen OLD, its delta, the other mod, and the compatibility patch. Inspect only the reported changed fields. A delta contains whole changed records, not a safe field-level merge, so do not load it last as an automatic fix. The report lists the exact input files for its top findings.

# Noteworthy Mods

## Elder Souls - Death

Read the [Elder Souls - Death guide](plugins/elder-souls-death/docs/index.html) for death, grave recovery, guarded-realm warnings, settings, and maintenance.

This mod implements Soulsborne-style death and skill training. Gold replaces Souls. After an uninterrupted sleep, the training panel lists all 18 skills. Add or remove pending ranks, check the remaining gold, then Confirm or Cancel. Loading the save that sleep made opens the panel again; Cancel or Escape closes it without spending gold or changing ranks. Each rank raises the next rank's price. Training books also increase skills.

An uninterrupted sleep in an owned or rented bed sets your respawn point. Dungeon beds do not set a checkpoint unless their location is also marked as a player home. On an ordinary death, you lose the gold you carry and return to your respawn point. One grave holds the recoverable amount, with a pale soul flame, a matching light and the quest objective "Recover your lost gold". Recovering the grave pays once. Dying again replaces the previous grave and its gold.

Some quest areas and jails cannot safely return you to a bed. A warning appears the first time you enter a guarded location. Defeat there, or while a quest disables fast travel, causes a normal death and reload without changing your previous grave.

Saving is limited. An uninterrupted sleep saves after updating your respawn point; an interrupted sleep does neither. Reading the Elder Scroll (Break) saves where you stand and removes the scroll. You cannot read it in combat, while jumping or falling, or while a quest or another mod has disabled saving: the scroll stays in your inventory and a message says why. If the game cannot write the save, the scroll also stays and a message says so. A missing scroll returns about every 15 minutes of play, and an uninterrupted sleep also returns it. You never hold more than one. The game also saves when you start a new character, when you first reach a safe place after a jail or other unsafe start, and when you light a bonfire. Each of these saves is a new numbered save; none replaces an older one. To save normally instead, set `bRestrictSaving=0` in `SKSE\Plugins\ElderSoulsDeath.ini`; sleep and bonfires then still set your respawn point, and the scroll is removed.

## Camera

This little section will go over some of the installed mods that effect the camera in a subtle or substantial way. They get their own section because it can feel very weird playing with them for the first time.

[SmoothCam](https://www.nexusmods.com/skyrimspecialedition/mods/41252) overhauls third person camera movement to make it feel more like a typical action adventure type camera. It's fully configurable via MCM; tweak it till things feel right.

[SmoothCam - Modern Camera Preset](https://www.nexusmods.com/skyrimspecialedition/mods/41636) is an over the shoulder SmoothCam preset best suited for a modern action combat experience.

## Combat - Melee

[Blade and Blunt](https://www.nexusmods.com/skyrimspecialedition/mods/34549) is a streamlined combat overhaul designed to enhance Skyrim’s difficulty and encourage active resource management. Unlike other combat overhauls, it does not seek to import mechanics from other games into Skyrim. Instead, it enhances the existing mechanics of Skyrim’s combat and focuses on tightening the gameplay to allow for more player skill and RPG-like character development.

You should read this mod page.

## Combat - Archery

[Legendary Skyrim Crossbows](https://www.nexusmods.com/skyrimspecialedition/mods/8273) adds in crossbows as a full crossbow weapon expansion to Skyrim. There are crossbows for each material type, artifact crossbows, faction crossbows and they have been added seamlessly into the whole of Skyrim. Enemies now have a chance of using crossbows and you will find them just like you would any other type of weapon.

## Combat - Magic

[Mysticism](https://www.nexusmods.com/skyrimspecialedition/mods/27839) completely overhauls and rebalances vanilla magic while adding in 200ish new spells to flesh things out a bit.

[Forgotten Magic Redone](https://www.nexusmods.com/skyrimspecialedition/mods/12711) provides a unique and build defining progression system for magic users. Additionally there are many new spells added by the various content mods ranging from summons to elemental based magic.

## Skills, Perks and More

[Wintersun](https://www.nexusmods.com/skyrimspecialedition/mods/22506) adds religion and worship.

I chose [Adamant](https://www.nexusmods.com/skyrimspecialedition/mods/30191) for our perk overhaul since it pairs so very nicely with both Mysticism and Blade and Blunt by the same author.

Werewolves are overhauled by [Growl](https://www.nexusmods.com/skyrimspecialedition/mods/31245) while [Scion](https://www.nexusmods.com/skyrimspecialedition/mods/41639) takes care of our bloody friends of the night.

[Aetherius](https://www.nexusmods.com/skyrimspecialedition/mods/26686) is a streamlined race overhaul designed to make races more meaningful without making them more restrictive.

[Shout](https://www.nexusmods.com/skyrimspecialedition/mods/12149) improves upon all shouts in Skyrim in a fair and balanced way by cutting down the cooldown timer effects, thus allowing the player to use a host of shouts in innovative, devastating combinations.

[Mundus](https://www.nexusmods.com/skyrimspecialedition/mods/33411) is a streamlined Standing Stone overhaul designed to ensure that every stone fills a niche and offers competitive bonuses to different playstyles.

## Quest and Encounter Mods

Elder Souls comes with a wide variety of new quest and encounters.

[Beyond Reach](https://www.nexusmods.com/skyrimspecialedition/mods/3008) is a DLC sized mod that takes place in the east of High Rock, commonly known as The Reach. Beyond Reach is a dark story of intrigue and conspiracies sown by both men and gods as well as the struggles of those in the most squalid of situations.

[Darkend](https://www.nexusmods.com/skyrimspecialedition/mods/10423) allows you to travel to the new island of Pharos, explore detailed environments, fight new enemies and discover an Ancient set of weapons of incredible power. There is no quest or hand holding and is heavily inspired by the Soulsborne games.

[Vigilant](https://www.nexusmods.com/skyrimspecialedition/mods/11849), [Glenmoril](https://www.nexusmods.com/skyrimspecialedition/mods/32998) and [Unslaad](https://www.nexusmods.com/skyrimspecialedition/mods/11789) are an interconnected set of super mods that add a dark and awesome storyline with a ton of Soulsborne inspired content. Glenmoril is still in development but it's worth adding for the current content. Vigilant and Glenmoril creatures and items have been integrated into the rest of the game.

[Forgotten Dungeons](https://www.nexusmods.com/skyrimspecialedition/mods/449) adds over sixty new radiant quest enabled dungeons with entirely new monsters to encounter. It has been updated to pull in additional monsters from the Elder Souls monster merge.

[Glenmoril](https://www.nexusmods.com/skyrimspecialedition/mods/32998) is Vicn's second large quest mod, a sort of spiritual successor to VIGILANT and a prequel (possibly) to UNSLAAD.

[Hammet's Dungeons](https://www.nexusmods.com/skyrimspecialedition/mods/12186) and [Land of Vominheim](https://www.nexusmods.com/skyrimspecialedition/mods/31472) add another 60ish high quality dungeons and a landmass the size of solstheim to explore.

[Missives](https://www.nexusmods.com/skyrimspecialedition/mods/17576?tab=files) adds a large number of localized radiant quests found at Missive Boards of varying difficulty and with varying rewards. Missives has been extended to Solstheim.

[Skyrim Sewers](https://www.nexusmods.com/skyrimspecialedition/mods/9320) adds an accessible sewer system to the towns of Solitude, Whiterun, Windhelm and Markarth and also small sewage tunnels to Fort Sungard and Greenwall. Don't let the name fool you as this is by far some of the best made dungeon content available for Skyrim.

[Bleak Falls Barrow - Revisited](https://www.nexusmods.com/skyrimspecialedition/mods/33251), [Embershard Mine - Revisited](https://www.nexusmods.com/skyrimspecialedition/mods/34468), [Halted Stream Camp - Revisited](https://www.nexusmods.com/skyrimspecialedition/mods/39199), [Steepfall Burrow - Revisited](https://www.nexusmods.com/skyrimspecialedition/mods/34594), [Ustengrav - Revisited](https://www.nexusmods.com/skyrimspecialedition/mods/33878) and [White River Watch - Revisited](https://www.nexusmods.com/skyrimspecialedition/mods/39294) add some new spice to the tired old dungeons that we've all done a hundred times. Enjoy!

## Monster Mods

I've included a variety of hand placed monster encounters from various people including mihail and opusglass. I mostly focused on dark fantasy, horror, soulsborne type content when possible. There are too many mods to list them all out here so just check the modlist itself. Monsters from this massive monster merge have been distributed all throughout the game including some of the mod added content like Forgotten Dungeons.

[Here There Be Monsters](https://www.nexusmods.com/skyrimspecialedition/mods/35929) The Sea of Ghosts, they call it. An emptiness of ice and fog, lifeless and haunted. But the icy depths hide horrors even the Dragonborn has never faced. Legends tell of the beasts that dwell in the deep. Monsters of such immensity, that even the dragons fear them. And now, like the dragons, the monsters have awoken.

Draugr's have been given an overhaul via [Briraka's Draugr Overhaul](https://www.nexusmods.com/skyrimspecialedition/mods/26188), [Cannibal Draugr on Solstheim](https://www.nexusmods.com/skyrimspecialedition/mods/21238) and [Draugr Upgrades and Improvements](https://www.nexusmods.com/skyrimspecialedition/mods/21775)

## NPC Retextures

[Beards of Power - NPC Replacer](https://www.nexusmods.com/skyrimspecialedition/mods/43293) is a male npc replacer mod that also distributes beards from Beards of Power.

[BeastHHBB - Beast Hair Horn Beard and Brow](https://www.nexusmods.com/skyrimspecialedition/mods/38480)

[Cathedral Player and NPC Overhaul - HMB II](https://www.nexusmods.com/skyrimspecialedition/mods/24174) is a lore friendly and compatible NPC overhaul that aims to preserve the rugged aesthetic of people in Skyrim.

[Reyliik do Skyrim](https://www.nexusmods.com/skyrimspecialedition/mods/20575) is a npc replacer for females that attempts to mix and match npc diversity by its own to a big part of important and not-so-important important named npcs.

[Simple Children](https://www.nexusmods.com/skyrimspecialedition/mods/22789) is a simple overhaul for children, giving them unique faces, new skin, a wider variety of hair, and unique eye colors.

[VHR - Vanilla Hair Replacer](https://www.nexusmods.com/skyrimspecialedition/mods/25574) is a lore-friendly hair replacer that tries to stay true to the vanilla hairstyles with high-poly replacements. Made for men and mer.

The priority looks like this (similar to MO2, the ones at the bottom overwrites the ones at the top):

1. HMBII
2. VHR
3. Beards of Power - NPC Replacer
4. BeastHHBB
5. Reyliik do Skyrim
6. Simple Children
17. Simple Children

## Followers

[Daanik the Returned](https://www.nexusmods.com/skyrimspecialedition/mods/21728/) is a powerful lich boss that you can summon to fight for you assuming that you can defeat him in combat.

[Inigo](https://www.nexusmods.com/skyrimspecialedition/mods/1461) is a fully voiced khajiit adventuring companion with over 7000 lines of unique dialogue - much of it about you. He'll level alongside you and avoid most traps. If you're sneaking he won't chatter and he'll whisper if you talk to him. He can run out of arrows. He's highly skilled in archery, one-handed, and sneak.

[Lucien](https://www.nexusmods.com/skyrimspecialedition/mods/20035) is a fully voiced Imperial follower with around 3000 lines of immersive, lore-friendly dialogue. Though he arrives in Skyrim as a cowardly scholar, he'll gradually gain strength and confidence by your side until he grows into a hero in his own right.

[Song of the Green - Auri Follower](https://www.nexusmods.com/skyrimspecialedition/mods/11278) is a fully voiced follower and quest mod, which centers around Bosmer culture and tradition. Auri, a traditionalist Wood Elf archer, will follow you, do your bidding, and offer occasional snarky commentary about your surroundings and actions.

[The Pale Lord](https://www.nexusmods.com/skyrimspecialedition/mods/21003) is a uniquely designed vampire follower with both a custom appearance featuring claws and a black textured outfit as well as scripted powers which include the ability to transform into a swarm of bats as well as being able to assume a monstrous War-form.

In addition to the above custom followers all of the vanilla followers have been overhauled by [Special Edition Followers](https://www.nexusmods.com/skyrimspecialedition/mods/7622) to fill unique roles as combat companions.

## Audio and Weather

[Audio Overhaul Skyrim](https://www.nexusmods.com/skyrimspecialedition/mods/12466) and [Immersive Sounds Compendium](https://www.nexusmods.com/skyrimspecialedition/mods/523) offer an amazing base for skyrim's ambiance and foley.

[Soulmancer Music Merge](https://www.nexusmods.com/skyrimspecialedition/mods/22551) thoughtfully merges soundtracks of Celtic Music, Extra Music, Musical Lore, Hun Lovaas, Still, Melodies of Civilization, Vindsvept, Northern & Southern Diaries, Fanmade Nordic Music, Dreams and Nightmares, Elder Songs, Dawn of Hope, and JDR. Additional tracks from Enderal, Two Step's From Hell, Icewind Dale and Baldur's Gate series!

[Dark Souls 3 Main Menu Replacer](https://www.nexusmods.com/skyrimspecialedition/mods/23180) and [Dark Souls Sound Overhaul](https://www.loverslab.com/files/file/990-dark-souls-sound-overhaul/) replace the main menu background, main menu music and various UI sounds with those from Dark Souls.

The full Enigma series minus Disciple of Molag Bal from [Satafinix](https://www.nexusmods.com/skyrimspecialedition/users/21706239?tab=user+files) is used to overhaul dragonic and daedric voices. While other odds and ends update draugr voices, skeleton sounds and the like.

[Obsidian Weathers and Seasons](https://www.nexusmods.com/skyrimspecialedition/mods/12125) provides sharp, ominous, and atmospheric weathers that accentuate proximal detail while obscuring distant landscapes with mysterious fogs.

## New Equippables

All of the Dark Souls weapons from [FunkyGandalfCat](https://www.nexusmods.com/skyrimspecialedition/users/31528195) have been added as well as those from the [Dark Souls 3 Weapon Pack](https://www.loverslab.com/files/file/6203-dark-souls-3-weapon-pack/) Currently the DS3 weapon pack is craft only but will eventually become loot hand placed in the various new dungeons.

In addition to the above Glenmoril, Darkend, Unslaad and Vigilant add in many more Soulsborne flavored weapons, armor and jewelry.

[Heavy Armory](https://www.nexusmods.com/skyrimspecialedition/mods/15394) adds nearly 100 new weapons to Skyrim. You will find all new Halberds, Spears, Glaives, Shortswords, Quarter staves, Mauls, Hatchets and Clubs. These weapons are fully integrated into the rest of the game.

[Animated Armoury](https://www.nexusmods.com/skyrimspecialedition/mods/15394) adds halberds, rapiers, claws, pikes, quarterstaves and chain whips along with entirely new third and first person animations for each. These new animations have been extended to the relevant weapons from Heavy Armory and other content. All of these weapons have been fully integrated into the game.

[Skyrim Weapon Expansion](https://www.nexusmods.com/skyrimspecialedition/mods/32500) integrates over 100 high quality and balanced weapon variants into the vanilla game through crafting and leveled lists.

[Legendary Skyrim Crossbows](https://www.nexusmods.com/skyrimspecialedition/mods/8273) is a full crossbow expansion for Skyrim. There are crossbows for each material type, artifact crossbows, faction crossbows and they have been added seamlessly into the whole of Skyrim. Enemies will now have a chance of using crossbows and you will find them just like you would any other type of weapon.

[Warmonger Armory](https://www.nexusmods.com/skyrimspecialedition/mods/17809) aims to add immersion to your Skyrim experience adding new lore friendly Armors, Weapons and Clothes for both Vanilla Game and DLCs. All the added content is inspired from the classic Elder Scrolls Archetypes and is made with compatibility in mind.

[Common Clothes and Armors](https://www.nexusmods.com/skyrimspecialedition/mods/21305) is a combined and continued version of Common Clothes and Brigandage. It features 51 new armors and 80 new clothes, created by Franklin Zunge. The clothes are worn by the common people of Skyrim: Farmers, merchants, miners, patrons, workers and some of the wealthier citizens. They can also be bought at Radiant Raiment. The armors are worn by bandits. Since all new armors cover the whole body, half-naked bandits chilling in the cold climate of Skyrim are almost completely eliminated. The armors can be improved at a workbench, but they cannot be crafted or bought.

## ENB: Ominous

[Ominous](https://www.nexusmods.com/skyrimspecialedition/mods/27333) brings a grim feel to the world of Skyrim with its gloomy color palette, subtle lighting and dark skies.

# In-Game MCM Options

Everything not listed below is already configured for you. Feel free to peruse the settings and change them as you like.
     
## All Geared Up Derivative
 - Weapons - Player
  - Staff, Disabledd or set to a number not from 52 to 54.
  - Two-Hander, Disabledd or set to a number not from 52 to 54.
 
 ## The Ultimate Dodge Mod
 - You can change the button you use to sneak here. The one in the normal settings menu is instead used for dodging.
 - One keybind is to set G. This is used to swap between dodge rolls, side steps, and both. Rebind it a different button to no longer conflict with the Souls Like Quick Menu
 
 ## Less Intrusive HUD
 - Turn on Show Alternate Sneak Crosshair. This allows your crosshair to remain while you're sneaking.

## Simple Offense Suppression
 - Turn it on.

## SmoothCam
- Presets
  - Load preset
    - On the ***right page*** click `Slot 4: Modern Preset`

# Creating your Character

Simply step up to the statue of mara and choose a start.

# FAQ

- My character is stuck dodging

  - This happens occasionally on load but rarely in gameplay. Press 'G' to fix it.

- I'm a 21:9 resolution user and my screen looks weird
  - Search 21x9 in mod organizer and activate all of those mods. Do this before creating your character or you'll need to do alot of configuration to get the UI looking right!!

# Tweaking Performance

My Setup:

- Intel i7-8700k
- 2080ti
- 32GB DDR4-3200 RAM (CL 14)
- Game and MO2 running on a Samsung 860 EVO SSD

## Tweaking the ENB

This should always be the first thing you tweak. Disabling the ENB entirely can give you anything from 20 to >70 FPS. The ENB this Modlist comes with (see [ENB: Ominous](#enb-ominous)) is rather performance intensive. Open the ENB GUI using `Right Shift + Enter` (`Right Shift` is under the `Enter` key). This will open up the ENB GUI where you can enable and disable certain effects in the left panel.

- `Bloom`: Can give you up to 3 FPS, will make light sources less bright
- `DepthOfField`: Can give you up to 10 FPS, disabled by default and not really suited for gameplay
- `Ambient Occlusion`: This one is a big hitter. You can get up to 20 FPS by disabling this but the effect is very noticeable
- `Distant/DetailedShadow`: Those two can really give you a lot of FPS back depending on your shader settings (game settings). They are very noticeable.
- `ComplexFire/ParticleLights`: You won't see a lot of difference at first when disabling those two, but when particles are on screen (eg using magic or near light sources such as fires), they can _burn_ through your FPS

## Tweaking the Game Settings

I highly recommend using [BethINI](https://www.nexusmods.com/skyrimspecialedition/mods/4875) which is included in this Modlist (can be found in `MO2/tools/BethINI`). I recommend tweaking the `Detail` section for more FPS:

- `Shadow Resolution`: Very big one. A good balance is `2048` which is the borderline between high FPS drainage and garbage looking shadows.
- `Ambient Occlusion`: Highly recommended to leave this at `None`. The ENB this Modlist comes with, uses the ENB SAO.
- `Detailed Draw Distance`: Maybe try `2000` instead of `2800` but you won't notice a lot of FPS gain (maybe 1-3)
- `Remove Shadows`: If you really struggle, use this. This will disable all Shadows (not recommended)

# Removing the Modlist

You can just remove the MO2 folder and be done with it. SKSE and ENB files will still be in your game folder so I recommend using [ENB and ReShade Manager](https://www.nexusmods.com/skyrimspecialedition/mods/4143) if you want to remove the ENB.

# Credits and Thanks

- _YOU_ for actually reading the readme. Thanks a ton!!
- The Phoenix Flavor by Phoenix - General ideas and awesomesauce derived therefrom
- Lotus by erri120 - Repository template and NPC visuals
- Total - Being a really helpful guy.
- Halgari and everyone the WJ Team - Wabbajack is awesome and so are you

Elder Souls Classic hosts these files on its own GitHub release because their original downloads are gone and their authors permit uploads with credit:

- BriDO - Cannibal Draugr Patch by Briraka, with Cannibal Draugr meshes by opusGlass
- Sovngarde HD by LoD7995
- Dwemer Gates Don't Reset by tarlazo
- Forceful Tongue - Dragonborn Perk Tree by Delta
- Nilheim by tarlazo
- Skyrim Particle Patch for ENB by mindflux
- Markarth HD and Windhelm HD by elecgs

Elder Souls - UI adapts other authors' work:

- Horse Stamina HUD by Parapets ([source](https://github.com/Exit-9B/Horse-Stamina-HUD), MIT license) - the mount stamina meter hook in `ElderSoulsUI.dll`
- Breath Meter by Ckw25 - the idea of a breath bar; no code or art is used

Elder Souls - Death adapts other authors' work:

- [You Died SE](https://www.nexusmods.com/skyrimspecialedition/mods/22463) by PhysicsFish - the Soulsborne Replacer, optional file 77757, with lettering by butidigress

# Contact

While I'm always available on the [Wabbajack Discord](https://discord.gg/wabbajack), I would advise checking the [Issues](https://github.com/jdsmith2816/eldersouls/issues) (open **and** closed ones) on GitHub first if you have any problems. The same goes for _Enhancements_ or _Feature/Mod Requests_. **DO NOT DM ME ON DISCORD. I WILL NOT PROVIDE SUPPORT FOR YOU IN DMS AND I WILL BLOCK YOU**.

# Contributing

See [Contributing](CONTRIBUTING.md).

# Changelog

See [Changelog](CHANGELOG.md).
