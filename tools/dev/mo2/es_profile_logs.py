"""MO2 plugin: keep the game logs of `Dev - *` profiles inside the profile.

Elder Souls runs an MO2 test game next to an MO2-free one, and both would write the same logs under
Documents\\My Games\\Skyrim Special Edition. For a profile whose name starts with `Dev - `, this maps
`<profile>\\logs\\SKSE` and `<profile>\\logs\\Logs` over that folder's `SKSE` and `Logs`, so SKSE and plugin
logs, Crash Logger's crash-*.log and Logs\\Script\\Papyrus.*.log land in the profile. Other profiles, such as the
release profile, keep the native folder. tools/reconstruct/paths.py `game_logs` reads logs by the same rule.

usvfs sends a new file to the directory mapping's create target only when no file of that name is visible, and
the native folder already holds the other game's logs. So each file present there when a program starts also
gets its own mapping to the profile, which hides the native file from that program.

SKSE's own skse64.log stays native: skse64_loader runs SKSE's StartSKSE in a remote thread while the game's main
thread is still suspended, and usvfs installs its hooks only when that thread resumes, so the file is opened
before any mapping applies. Plugin logs, Crash Logger output and Papyrus logs start later and are redirected.

Source: tools/dev/mo2/es_profile_logs.py in the Elder Souls repo; tools/dev/dev_profiles.py installs it.
Remove the installed copy from MO2\\plugins to turn it off.
"""
from __future__ import annotations

import os

import mobase

PREFIX = "Dev - "
TREES = ("SKSE", "Logs")


def log_mappings(profile: str, profile_path: str, my_games: str) -> list[mobase.Mapping]:
    """The mappings for one program start; creates the profile's log folders they write into."""
    if not profile.startswith(PREFIX):
        return []
    result = []
    for tree in TREES:
        source = os.path.join(profile_path, "logs", tree)
        destination = os.path.join(my_games, tree)
        os.makedirs(source, exist_ok=True)
        os.makedirs(destination, exist_ok=True)
        result.append(mobase.Mapping(source, destination, True, True))
        for folder, _, names in os.walk(destination):
            local = os.path.normpath(os.path.join(source, os.path.relpath(folder, destination)))
            if names:
                os.makedirs(local, exist_ok=True)
            result += [mobase.Mapping(os.path.join(local, name), os.path.join(folder, name), False, False)
                       for name in names]
    return result


class ProfileLogs(mobase.IPluginFileMapper):
    def __init__(self):
        super().__init__()
        self._organizer = None

    def init(self, organizer) -> bool:
        self._organizer = organizer
        return True

    def name(self) -> str:
        return "Elder Souls Profile Logs"

    def author(self) -> str:
        return "jdsmith2816"

    def description(self) -> str:
        return ("Writes SKSE, Crash Logger and Papyrus logs of 'Dev - ' profiles into the profile's logs folder "
                "instead of Documents\\My Games.")

    def version(self):
        return mobase.VersionInfo(1, 0, 0)

    def settings(self) -> list:
        return []

    def mappings(self) -> list[mobase.Mapping]:
        organizer = self._organizer
        my_games = os.path.normpath(organizer.managedGame().documentsDirectory().absolutePath())
        return log_mappings(organizer.profileName(), os.path.normpath(organizer.profilePath()), my_games)


def createPlugin() -> ProfileLogs:
    return ProfileLogs()
