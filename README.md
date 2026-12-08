# Elder Souls 1.6

- [About Elder Souls](#about-elder-souls)
- [Installation](#installation)
  - [Requirements](#requirements)
  - [Prepare Skyrim](#prepare-skyrim)
  - [Install with Wabbajack 4](#install-with-wabbajack-4)
  - [Display settings](#display-settings)
  - [Installation problems](#installation-problems)
- [Starting the game](#starting-the-game)
- [Updating](#updating)
- [Noteworthy Mods](#noteworthy-mods)
- [Controls and MCM settings](#controls-and-mcm-settings)
- [Creating your Character](#creating-your-character)
- [Tweaking Performance](#tweaking-performance)
- [Removing the modlist](#removing-the-modlist)
- [License](#license)
- [Credits and Thanks](#credits-and-thanks)
- [Contact](#contact)
- [Contributing](#contributing)
- [Known issues](KNOWN_ISSUES.md)
- [Changelog](#changelog)

## About Elder Souls

![elder-souls-banner](list/elder-souls.png)

Elder Souls brings Soulsborne flavor to Skyrim. Elder Souls 1.6 updates the 1.5.3 list to Skyrim runtime 1.6.1170 and keeps its mechanics.

You should expect challenging but fair combat, an awesome dark fantasy vibe and a plethora of new content.

Among this new content you will find a variety of new hand placed monster types, more than twenty player homes across Skyrim and beyond, and many new dungeons and quests.

Leveling and death are modelled after the Dark Souls system but utilizing gold rather than souls. Sleep to raise skills and level up.

## Installation

### Requirements

- A current, English-language Steam installation of Skyrim Special Edition.
- [Wabbajack 4](https://github.com/wabbajack-tools/wabbajack/releases).
- The latest [Microsoft Visual C++ x64 Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe).
- An SSD with space for the list, its separate game folder, and the downloaded archives.
- A Nexus Mods account and accounts for any other download sites that Wabbajack requests.

### Prepare Skyrim

1. Update Skyrim Special Edition through Steam. Do not downgrade it or install SKSE or ENB into the Steam game folder.
2. In Skyrim's Steam properties, set the game language to **English**.
3. If you have manually installed mods into the Steam game folder, restore a clean installation before continuing.
4. Start Skyrim from Steam once, reach the main menu, and exit.
5. Disable the Steam Overlay for Skyrim in its Steam properties to avoid conflicts with ENB.

Wabbajack prepares a separate `Stock Game` folder inside your Elder Souls installation. Elder Souls 1.6 runs Skyrim 1.6.1170 from that folder. Your Steam installation can stay current. Do not copy files between the two game folders.

### Install with Wabbajack 4

1. Install Wabbajack 4 in its own folder, outside your Skyrim and Elder Souls folders.
2. Open the Elder Souls 1.6 `.wabbajack` file in Wabbajack.
3. Choose an empty installation folder outside your Steam library, Wabbajack folder, and Windows-protected folders.
4. Choose a downloads folder. You can reuse an existing Wabbajack downloads folder.
5. Start the installation. Sign in to download sites and complete manual downloads when Wabbajack requests them.
6. Wait for Wabbajack to report that installation is complete.

Keep manual downloads in the downloads folder you selected, with their original filenames. Use the exact files Wabbajack requests, not newer versions.

SKSE, the ENB binaries, and the Ominous ENB preset are included. No manual game-folder copy or separate ENB installation is needed.

### Display settings

Wabbajack's graphical installer sets the game resolution to your primary monitor's resolution. A command-line installation uses the shipped **2560×1440** default. The game uses borderless mode.

To change the resolution after installation:

1. Open `mods/Display Tweaks - ES Config/SKSE/Plugins/SSEDisplayTweaks.ini` inside your Elder Souls installation.
2. Set `Resolution` under `[Render]` to your desired width and height, such as `Resolution=1920x1080`.
3. Set `iSize W` and `iSize H` under `[Display]` in `profiles/1. Elder Souls/SkyrimPrefs.ini` to the same width and height.

Display Tweaks takes precedence over the profile's resolution settings. Elder Souls 1.6's HUD and main menu adapt to the screen shape without optional widescreen configuration mods.

### Installation problems

If installation fails, keep the installation and downloads folders and run the same list again. Wabbajack reuses completed downloads and installed files.

If a download fails, follow Wabbajack's manual-download prompt and retry. Do not substitute another mod version. If the requested file is unavailable, report its filename and the Wabbajack error in the [issue tracker](https://github.com/jdsmith2816/eldersouls/issues).

If Wabbajack cannot find Skyrim, confirm that the Steam version is installed and has reached its main menu once.

## Starting the game

1. Open `ModOrganizer.exe` in your Elder Souls installation folder.
2. Select the **1. Elder Souls** profile.
3. Select **SKSE** in the executable list and click **Run**.
4. After you start a new game or load a save, wait for **Elder Souls initialization complete** before you configure mods or begin play.

Always launch through this Mod Organizer installation, not Steam or the Skyrim launcher. Leave the release profile's enabled mods and order unchanged. Do not use a `Dev -` profile.

## Updating

Read the [changelog](CHANGELOG.md) before updating. Follow any new-game requirement for that release, and back up your saves first.

Close the game and Mod Organizer. Open the new Elder Souls 1.6 `.wabbajack` file in Wabbajack 4, select your existing installation and downloads folders, and allow Wabbajack to overwrite the installation.

Back up any personal changes before updating. Wabbajack can replace or remove files in the installation folder. Keep your downloaded archives so the installer can reuse them.

# Noteworthy Mods

## Elder Souls - Death

Read the [Elder Souls - Death guide](plugins/elder-souls-death/docs/index.html) for death, grave recovery, guarded-realm warnings, settings, and maintenance.

This mod implements Soulsborne-style death and skill training. Gold replaces Souls. After an uninterrupted sleep, the training panel lists all 18 skills. Add or remove pending ranks, check the remaining gold, then Confirm or Cancel. Loading the save that sleep made opens the panel again; Cancel or Escape closes it without spending gold or changing ranks. Each rank raises the next rank's price. Training books also increase skills.

An uninterrupted sleep in an owned or rented bed sets your respawn point. Dungeon beds do not set a checkpoint unless their location is also marked as a player home. On an ordinary death, you lose the gold you carry and return to your respawn point. One grave holds the recoverable amount, with a pale soul flame, a matching light and the quest objective "Recover your lost gold". Recovering the grave pays once. Dying again replaces the previous grave and its gold.

Some quest areas and jails cannot safely return you to a bed. A warning appears the first time you enter a guarded location. Defeat there, or while a quest disables fast travel, causes a normal death and reload without changing your previous grave.

Saving is limited. An uninterrupted sleep saves after updating your respawn point; an interrupted sleep does neither. Reading the Elder Scroll (Break) saves where you stand and removes the scroll. You cannot read it in combat, while jumping or falling, or while a quest or another mod has disabled saving: the scroll stays in your inventory and a message says why. If the game cannot write the save, the scroll also stays and a message says so. A missing scroll returns about every 15 minutes of play, and an uninterrupted sleep also returns it. You never hold more than one. The game also saves when you start a new character, when you first reach a safe place after a jail or other unsafe start, and when you light a bonfire. Each of these saves is a new numbered save; none replaces an older one. To save normally instead, set `bRestrictSaving=0` in `SKSE\Plugins\ElderSoulsDeath.ini`; sleep and bonfires then still set your respawn point, and the scroll is removed.

## Elder Souls - UI

[Elder Souls - UI](plugins/elder-souls-ui/README.md) provides the 3D main-menu diorama, a vanilla-based start menu, and a black startup cover until the scene is ready.

The HUD stays in a centered 16:9 area. Its bars scale with maximum health, magicka, and stamina. While riding, stamina shows the mount's value. An underwater breath meter appears below stamina. Active effects form a compact row under the bars, with notifications below them.

Menus adapt to wide screens. A renderer fix keeps native menu backdrops from reversing on super-ultrawide displays.

## Water material fix

The [water material fix](plugins/water-material-fix/README.md) repairs an engine memory-lifetime bug that can cause crashes during saving, script processing, or physics. It changes neither gameplay nor normal water rendering.

## Navmesh obstacle fix

The [navmesh obstacle fix](plugins/navmesh-obstacle-fix/README.md) repairs an engine bug that can damage a cell's navmesh when you quit to the main menu, then crash the game after the next load. It changes neither navmesh records nor NPC behavior.

## Path-follower race fix

[Crash Fix Compendium](https://www.nexusmods.com/skyrimspecialedition/mods/198155) prevents the path-clear race that can crash waits, fast travel and distant NPC movement. Elder Souls enables only `PathFollowerRace`. Its other fixes stay off.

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

[Adamant](https://www.nexusmods.com/skyrimspecialedition/mods/30191) overhauls perks and works with Mysticism and Blade and Blunt.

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

Hand-placed monsters by mihail, opusglass, and other authors add dark fantasy and horror encounters. Monsters also appear in mod-added areas such as Forgotten Dungeons. See the modlist for the full list.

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

Elder Souls 1.6's main menu is a 3D Nordic hall with a silver iron Elder Souls sign. Smaller rear pillars carry its strike-line bar, and the letter faces have even shine across both words. The scene expands horizontally on wide screens, with the menu below the sign and startup covered until the renderer is ready. [Dark Souls 3 Main Menu Replacer](https://www.nexusmods.com/skyrimspecialedition/mods/23180) and [Dark Souls Sound Overhaul](https://www.loverslab.com/files/file/990-dark-souls-sound-overhaul/) still supply the main-menu music and various UI sounds.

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

## Controls and MCM settings

Elder Souls 1.6 includes its MCM presets. No additional HUD setup is required.

The keyboard defaults differ from vanilla Skyrim:

| Action | Default |
|---|---|
| Jump | Left Shift |
| Sprint | Left Alt |
| Dodge | Space |
| Sneak | Left Ctrl |
| Cycle the Souls Quick Menu shout slot | X |
| Cycle the Souls Quick Menu potion slot | B |
| Cycle the Souls Quick Menu left-hand slot | C |
| Cycle the Souls Quick Menu right-hand slot | V |
| Consume the selected Souls Quick Menu item or potion | G |

The Ultimate Dodge Mod uses Skyrim's **Sneak** control for dodging. Change the dodge binding in **System > Controls > Sneak**. Change the actual sneak binding in The Ultimate Dodge Mod's MCM. Its dodge-style toggle is unbound by default. G consumes the selected Souls Quick Menu item or potion; it does not reset dodging.

Use each mod's MCM to change its extra bindings. Existing saves keep their saved MCM settings.

## Creating your character

Choose **New** from the main menu. After initialization completes, speak to the Statue of Mara and choose a start.

# Tweaking Performance

ENB effects and shadow settings affect performance. Change one setting at a time and compare the same location.

## Tweaking the ENB

The list includes the [Ominous ENB preset](#enb-ominous). Press `Shift + Enter` to open the ENB settings. Disable individual effects in the left panel to reduce their cost. Ambient occlusion, shadows, and complex particle lights are useful settings to compare.

## Tweaking the Game Settings

I highly recommend using [BethINI](https://www.nexusmods.com/skyrimspecialedition/mods/4875) which is included in this Modlist (can be found in `MO2/tools/BethINI`). I recommend tweaking the `Detail` section for more FPS:

- `Shadow Resolution`: Very big one. A good balance is `2048` which is the borderline between high FPS drainage and garbage looking shadows.
- `Ambient Occlusion`: Highly recommended to leave this at `None`. The ENB this Modlist comes with, uses the ENB SAO.
- `Detailed Draw Distance`: Maybe try `2000` instead of `2800` but you won't notice a lot of FPS gain (maybe 1-3)
- `Remove Shadows`: If you really struggle, use this. This will disable all Shadows (not recommended)

## Removing the modlist

Back up any saves you want to keep, then delete your Elder Souls installation folder. Its `Stock Game`, SKSE, and ENB files are inside that folder; your Steam Skyrim installation is separate. Delete the downloads folder only if no other list uses it and you no longer need the archives.

# License

Elder Souls-owned source and content use [MIT-0 (MIT No Attribution)](LICENSE.md). Attribution is not required for our work. Packaged native DLLs link CommonLibSSE-NG and retain the combined GPL-3.0 license with its modding and linking exceptions, dependency notices, and corresponding source. Other authors' code, game files, mod content, and derivatives retain their original terms.


Native release archives include `SOURCE.zip`, their license, and dependency notices. Download the matching archive and the linked CommonLibSSE-NG source archive from [public releases](https://github.com/jdsmith2816/eldersouls/releases). The working development repository is private.

# Credits and Thanks

- _YOU_ for actually reading the readme. Thanks a ton!!
- The Phoenix Flavor by Phoenix - General ideas and awesomesauce derived therefrom
- Lotus by erri120 - Repository template and NPC visuals
- Total - Being a really helpful guy.
- Halgari and everyone the WJ Team - Wabbajack is awesome and so are you

Additional credits:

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

While I'm always available on the [Wabbajack Discord](https://discord.gg/wabbajack), I would advise checking the [Issues](https://github.com/jdsmith2816/eldersouls/issues) (open **and** closed ones) on GitHub first if you have any problems. The same goes for _Enhancements_ or _Feature/Mod Requests_. Do not DM me on Discord. I will not provide support in DMs, and I will block you.

# Contributing

See [Contributing](CONTRIBUTING.md).

# Changelog

See [Changelog](CHANGELOG.md).
