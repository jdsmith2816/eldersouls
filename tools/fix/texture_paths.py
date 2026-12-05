"""Point broken texture paths in creature-reached NIFs at the files their own mods ship.

tools/audit/asset_paths.py finds each path: an absolute desktop path, or a folder the mod never
shipped while the same file ships in another folder of that mod. Each input is a hash-pinned
download member. Each change replaces one texture-set slot or one effect-shader texture string,
and the new path must resolve to its pinned provider. Every other byte stays unchanged. Outputs
go to .scratch/asset-path-fixes/mod; python tools/upgrade/apply.py installs them.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.fix.monsters import nif
from tools.reconstruct.paths import MO2
from tools.reconstruct.wjlib import BsaReader

OUT = ROOT / ".scratch/asset-path-fixes"
MOD = OUT / "mod"

ARCHIVES = {
    "sotg": dict(file="Song of the Green 1.2 sfts fix-11278-1-2-1578412852.7z",
                 sha256="6c7546ec56c57e659d4c1d2c211a73bd0aae01d6a0b2c46a8cc2369685e03e76"),
    "ccor": dict(file="Complete Crafting Overhaul Remastered-28608-2-2-1576910374.zip",
                 sha256="c699b2c24cfc66f258d10c776e333b0f36dd24157346a65317a33ddc158b40bc",
                 bsa="Complete Crafting Overhaul_Remastered.bsa",
                 bsa_sha256="f64cfc679ad67d928c37928f54eff259b1e0696e2da8ba34f3a1ba6c31425bf9"),
    "grim": dict(file="G.R.I.M.-41816-1-5-1-1604514601.7z",
                 sha256="be41ef5452bdf583673137c6d03d546445126ca34d14f8bac66b5ea5bc02967b",
                 bsa="GrimmerReaper.bsa",
                 bsa_sha256="edc90594d894b9b6f53a1dac0f4a976a601f8eed30390b70abf95ee08d08e745"),
    "pitfighter": dict(file="Faction - Pit Figher Travels Add-on-22513-1-0T-1553170351.7z",
                       sha256="6b462f1414b87ac133718cced14795aaa30615c8746bcb8fe9c47ab394e4db82",
                       bsa="quest_pitfighter_dlc01.bsa",
                       bsa_sha256="311cb8d85b5b31691633464d32c33463eed480aff2ea9f607a6dad30faacf348"),
    "darkend": dict(file="DarkenD 1.4 SSE-10423-1-4.rar",
                    sha256="22129c1fa91ad79c1bcf034a288bfbc61eaed6b3bfab9c44b9a33207ccdae122"),
    "relics": dict(file="Relics of Hyrule Special Edition 6.6.1 - March 2021-12244-6-6-1-1616551924.7z",
                   sha256="caa22eca36dd051e63c4ab62ba67d6377482d0f619accfec60dbb517fe91d218"),
    "lull": dict(file="The Wheels of Lull SE Unwound Edition-748-5-0-1-1612039570.7z",
                 sha256="8a7cb12be99ae1bbc12db66ce7c792ac5fbf1f9e319da759fefa51c3f7599c58",
                 bsa="00 Main\\WheelsOfLull.bsa",
                 bsa_sha256="7da92df803f4fa404d3b22b16e4eb8ae67e6ace22a1cb07f10c3c6b6214f0f89"),
    "metallurgy": dict(file="Metallurgy - Ingots Ore and Veins HD 1K (LOOSE)-30738-1-3-1595068495.rar",
                       sha256="883735be89a911ff3d21bf4fa2d3ad3a9ce04c31b765320cf2f4cceb5f1d6c16"),
}


PROVIDER_SHA256 = {
    "textures\\_00Reaper\\newarmor\\rags\\clothscraps_ns.dds": "5a1f7466c01e55a294c2a68fb007d407a031b9f0831d96c74f06bc228b93667f",
    "textures\\_00Reaper\\newarmor\\ore_ebony_e.dds": "e2da40cad9b86294af92994ace55c26647c69a685cdc0602722d6c322a889b0b",
    "textures\\_00Reaper\\00SPAkhBurn.dds": "e00fe04df52b7e49e661c3c0fc7061153ca8cc2e2b6819da88d4f4e0e6810ba6",
    "textures\\_00Reaper\\00SPGradChaosExplosion.dds": "30b286ea39fcfd2749f0fd5c3bd7bfce206aae9e288fe606e20f7ce0cb38b880",
    "textures\\tos_dlc_pitfighter\\actors\\stripedguar.dds": "c8be28956112169bc28bec4c8b97b2187d3309fa8e2fd365038412067e258adb",
    "textures\\tos_dlc_pitfighter\\actors\\stripedguar_n.dds": "11e57876555877d84c7b4044e6d09148844e26bd7a135e088790be971cafd779",
    "textures\\tos_dlc_pitfighter\\actors\\durzog.dds": "30dc511f300ef34dbc5c54555bfa83afdffcc43a1047f9824ed18b82d2f81582",
    "textures\\tos_dlc_pitfighter\\actors\\durzog_n.dds": "0c402ce4c9fcf1dd1c699a8138e9b56fe8a42e28ab5a3b5afaf9a3ab441bf4d8",
    "textures\\tos_dlc_pitfighter\\actors\\durzog_g.dds": "0f3b3758686499f11a6e4887d1310c4a4a094983dae26bff69a63a8e41698a2d",
    "textures\\actors\\dragon\\black\\behemothwings.dds": "76840aefaa4f47e12e1e1c2f4c3fbbb3fe9c319e33eb98069e2e8dc765dc5bbb",
    "textures\\actors\\dragon\\black\\behemothwings_n.dds": "7da3e08751d5bf33efb0b9a234b6134acdc8c4b79c17f2b3bdde55c04d40b20c",
    "textures\\actors\\dragon\\black\\behemothwings_g.dds": "75b0d764a7b334f783aa2248c6314f11c00d169c21f19aba22c4de4aec70797b",
    "textures\\clutter\\triforce\\SoulGems\\soulgemOcean_n.dds": "4765621ef245c581d69d67521fe32ee5026f55dc20b94a18655a99a402816fc0",
    "textures\\actors\\character\\rschildrenassets\\child\\hands_1_s.dds": "d55dd27887de58327a998e888d3bc138b3fdc24d2f3a2698a73caed51e10026d",
    "textures\\fadingsignal\\OreIngotsHD\\OreCorundum01_em.dds": "4020864139ef60b83cf5aec5e07f4eabf13bfea13bed0e7d64e2b30fd4722b8b",
}


def loose(path: str, sha256: str) -> dict:
    return dict(loose=path, sha256=sha256)


def packed(archive: str, member: str, sha256: str) -> dict:
    return dict(bsa=archive, member=member, sha256=sha256)


ABSOLUTE = object()
DRIVE = re.compile(r"^[a-z]:\\", re.I)


def slots(blocks, pairs):
    return [dict(block=block, texture_slot=slot, old=old, new=new) for block in blocks for slot, old, new in pairs]


REAPER_ARMOR = (
    (1, "textures\\_00Reaper\\newarmor\\srags\\clothscraps_ns.dds", "textures\\_00Reaper\\newarmor\\rags\\clothscraps_ns.dds"),
)
REAPER_ORE = ((4, "textures\\ore_ebony_e.dds", "textures\\_00Reaper\\newarmor\\ore_ebony_e.dds"),)
REAPER_PROVIDERS = {
    "textures\\_00Reaper\\newarmor\\rags\\clothscraps_ns.dds": packed(
        "mods/G.R.I.M/GrimmerReaper - Textures.bsa", "textures\\_00reaper\\newarmor\\rags\\clothscraps_ns.dds", None),
    "textures\\_00Reaper\\newarmor\\ore_ebony_e.dds": packed(
        "mods/G.R.I.M/GrimmerReaper - Textures.bsa", "textures\\_00reaper\\newarmor\\ore_ebony_e.dds", None),
}

FIXES = [
    dict(ledger="song-of-the-green-elk-mount-texture-folder", archive="sotg",
         member="Meshes\\018Auri\\elk_mount.nif",
         member_sha256="d4f8f2a36f7a3b134d3ca377c56e7ebc940d3fcb9ba9013e7b04c21c44b5757b",
         output="meshes/018Auri/elk_mount.nif",
         changes=slots([23], [(0, "textures\\spinat\\actors\\elk\\dragonbonehelmet.dds", "textures\\018Auri\\dragonbonehelmet.dds")])
         + slots([65], [(0, "textures\\spinat\\actors\\elk\\gazela.dds", "textures\\018Auri\\gazela.dds")]),
         providers={
             "textures\\018Auri\\dragonbonehelmet.dds": loose(
                 "mods/Song of the Green/textures/018Auri/dragonbonehelmet.dds",
                 "168d7287a90445184634852a601e5f2abd2927dafbc3e98a1a2950092825edd8"),
             "textures\\018Auri\\gazela.dds": loose(
                 "mods/Song of the Green/textures/018Auri/gazela.dds",
                 "16e9be86f04e29228c8b0cf97755cc5dc9485751f890ebc0938e694db962dd98"),
         }),
    # Every slot names a drive-letter path ending in the new path. 1.5.3 shipped block 9 (gem_outer)
    # already rewritten; block 14 (gem_inner) kept the absolute paths.
    dict(ledger="ccor-emerald-cabochon-desktop-texture-paths", archive="ccor",
         member="meshes\\clutter\\gemstones\\emeraldcabochon.nif",
         member_sha256="a176290fc959a437462d11bb849d49b046deb45913f4f28d03443d0d7aee452b",
         output="meshes/clutter/gemstones/emeraldcabochon.nif",
         changes=slots([9, 14], [
             (0, ABSOLUTE, "textures\\saeri_jewelry\\ring_gems.dds"),
             (1, ABSOLUTE, "textures\\default_n.dds"),
             (4, ABSOLUTE, "textures\\armor\\circlets\\emerald_e.dds"),
         ]),
         providers={
             "textures\\saeri_jewelry\\ring_gems.dds": loose(
                 "mods/Complete Crafting Overhaul Remastered - Gem Textures & Meshes Only/textures/saeri_jewelry/ring_gems.dds",
                 "e154cc149bef1338ddc8797b56abc14b79c0713705ea8de5c9291caee899c08b"),
             "textures\\default_n.dds": loose(
                 "mods/Cleaned Skyrim SE Textures/textures/default_n.dds",
                 "537fbe4d57e30ca092b2ad3491e17c69b952b9ec802d4781d3a1840ee2f0bc50"),
             "textures\\armor\\circlets\\emerald_e.dds": loose(
                 "mods/Gemling Queen Jewelry/textures/armor/circlets/emerald_e.dds",
                 "97b61695e5282588ac26b062431fd47db9abafcc60965e1184799171bbad8baf"),
         }),
    dict(ledger="grim-reaper-texture-folders", archive="grim",
         member="meshes\\_00reaper\\reapernewarmor\\000reaperfullarmor.nif",
         member_sha256="d87990447c1f5081f1072f7afcc7a7f956e567f94c6969089e08ca16c6b6b729",
         output="meshes/_00Reaper/reapernewarmor/000reaperfullarmor.nif",
         changes=slots([123, 137, 139, 141], REAPER_ARMOR) + slots([121, 125, 129, 135, 164, 166], REAPER_ORE),
         providers=REAPER_PROVIDERS),
    dict(ledger="grim-reaper-texture-folders", archive="grim",
         member="meshes\\_00reaper\\reapernewarmor\\000reaperfullarmornohood.nif",
         member_sha256="38ff5e3e543c37b6248fba4eec6ad5792335a494b6d13473eef3fd01b5a0bb65",
         output="meshes/_00Reaper/reapernewarmor/000reaperfullarmornohood.nif",
         changes=slots([123, 137, 139, 141], REAPER_ARMOR) + slots([121, 125, 129, 135, 157, 159], REAPER_ORE),
         providers=REAPER_PROVIDERS),
    dict(ledger="grim-reaper-texture-folders", archive="grim",
         member="meshes\\_00reaper\\reaperdeathhazard.nif",
         member_sha256="b68c7b25a97bd0d5ed3af1d3b342175c39473097e0874b719230e40a6ab96680",
         output="meshes/_00Reaper/reaperdeathhazard.nif",
         changes=[dict(block=52, old="Textures\\00SPSpells\\00SPAkhBurn.dds", new="textures\\_00Reaper\\00SPAkhBurn.dds")],
         providers={"textures\\_00Reaper\\00SPAkhBurn.dds": packed(
             "mods/G.R.I.M/GrimmerReaper - Textures.bsa", "textures\\_00reaper\\00spakhburn.dds", None)}),
    dict(ledger="grim-reaper-texture-folders", archive="grim",
         member="meshes\\_00reaper\\00spfirepillar.nif",
         member_sha256="cd26f1925c42af942015ea53d7a14424598b2866485ea87e51ba1f223ba00a19",
         output="meshes/_00Reaper/00SPFirePillar.nif",
         changes=[dict(block=173, old="textures\\effects\\gradients\\00SPGradChaosExplosion.dds",
                       new="textures\\_00Reaper\\00SPGradChaosExplosion.dds")],
         providers={"textures\\_00Reaper\\00SPGradChaosExplosion.dds": packed(
             "mods/G.R.I.M/GrimmerReaper - Textures.bsa", "textures\\_00reaper\\00spgradchaosexplosion.dds", None)}),
    dict(ledger="pit-fighter-travels-creature-texture-folder", archive="pitfighter",
         member="meshes\\tos_dlc_pitfighter\\actors\\guar.nif",
         member_sha256="e01704668002ad66a541d1c36937d3ec2b0a2665a43d5a3406e2d62a28b57543",
         output="meshes/tos_dlc_pitfighter/actors/guar.nif",
         changes=slots([6], [
             (0, "textures\\smm\\actors\\werewolf\\stripedguar.dds", "textures\\tos_dlc_pitfighter\\actors\\stripedguar.dds"),
             (1, "textures\\smm\\actors\\werewolf\\stripedguar_n.dds", "textures\\tos_dlc_pitfighter\\actors\\stripedguar_n.dds"),
         ]),
         providers={
             "textures\\tos_dlc_pitfighter\\actors\\stripedguar.dds": loose(
                 "mods/Faction - Pit Fighter/textures/tos_dlc_pitfighter/actors/stripedguar.dds", None),
             "textures\\tos_dlc_pitfighter\\actors\\stripedguar_n.dds": loose(
                 "mods/Faction - Pit Fighter/textures/tos_dlc_pitfighter/actors/stripedguar_n.dds", None),
         }),
    dict(ledger="pit-fighter-travels-creature-texture-folder", archive="pitfighter",
         member="meshes\\tos_dlc_pitfighter\\actors\\durzog.nif",
         member_sha256="f03b8c8413f807e0c1adb4ba2bfe155394472ada430d1ea71373671d0ac9a5de",
         output="meshes/tos_dlc_pitfighter/actors/durzog.nif",
         changes=slots([6], [
             (0, "textures\\smm\\actors\\wolf\\durzog.dds", "textures\\tos_dlc_pitfighter\\actors\\durzog.dds"),
             (1, "textures\\smm\\actors\\wolf\\durzog_n.dds", "textures\\tos_dlc_pitfighter\\actors\\durzog_n.dds"),
             (2, "textures\\smm\\actors\\wolf\\durzog_g.dds", "textures\\tos_dlc_pitfighter\\actors\\durzog_g.dds"),
         ]),
         providers={
             f"textures\\tos_dlc_pitfighter\\actors\\{name}": loose(
                 f"mods/Faction - Pit Fighter/textures/tos_dlc_pitfighter/actors/{name}", None)
             for name in ("durzog.dds", "durzog_n.dds", "durzog_g.dds")
         }),
    dict(ledger="darkend-behemoth-wing-texture-folder", archive="darkend",
         member="DarkenD 1.4\\meshes\\actors\\dragon\\behemothjill.nif",
         member_sha256="ea0bd62d81cc208504298839df1ccc6c1d90f2401573751eeb61ff8dbd614dab",
         output="meshes/actors/dragon/behemothjill.nif",
         changes=slots([21], [
             (0, "textures\\actors\\dragon\\Behemothwings.dds", "textures\\actors\\dragon\\black\\behemothwings.dds"),
             (1, "textures\\actors\\dragon\\Behemothwings_n.dds", "textures\\actors\\dragon\\black\\behemothwings_n.dds"),
             (2, "textures\\actors\\dragon\\Behemothwings_g.dds", "textures\\actors\\dragon\\black\\behemothwings_g.dds"),
         ]),
         providers={
             f"textures\\actors\\dragon\\black\\{name}": packed(
                 "mods/Darkend/Darkend0 - Textures.bsa", f"textures\\actors\\dragon\\black\\{name}", None)
             for name in ("behemothwings.dds", "behemothwings_n.dds", "behemothwings_g.dds")
         }),
    dict(ledger="relics-of-hyrule-ocean-soul-gem-normal-folder", archive="relics",
         member="meshes\\clutter\\soulgem\\soulgemOcean.nif",
         member_sha256="2c644e3d7ddd5eb78c8f2a0a2869b3aa6b47b835d417722edf37324ccb03e520",
         output="meshes/clutter/soulgem/soulgemOcean.nif",
         changes=slots([19], [(1, "textures\\clutter\\soulgem\\SoulGemOcean_n.dds", "textures\\clutter\\triforce\\SoulGems\\soulgemOcean_n.dds")]),
         providers={"textures\\clutter\\triforce\\SoulGems\\soulgemOcean_n.dds": loose(
             "mods/Relics of Hyrule/textures/clutter/triforce/SoulGems/soulgemOcean_n.dds", None)}),
    dict(ledger="wheels-of-lull-child-hands-specular-folder", archive="lull",
         member="meshes\\actors\\character\\rschildrenassets\\character assets\\childhands.nif",
         member_sha256="2135f8afaf77880139857a614a75b8d1f098686fc63bf8f60035f3c74b333cfe",
         output="meshes/actors/character/rschildrenassets/character assets/childhands.nif",
         changes=slots([6], [(7, "textures\\actors\\character\\ranaline\\child\\Hands_1_S.dds",
                                "textures\\actors\\character\\rschildrenassets\\child\\hands_1_s.dds")]),
         providers={"textures\\actors\\character\\rschildrenassets\\child\\hands_1_s.dds": packed(
             "mods/The Wheels of Lull/WheelsOfLull - Textures.bsa",
             "textures\\actors\\character\\rschildrenassets\\child\\hands_1_s.dds", None)}),
    dict(ledger="metallurgy-corundum-ore-glow-folder", archive="metallurgy",
         member="data\\meshes\\dungeons\\mines\\ore\\ore_corundum.nif",
         member_sha256="1e0e9533ee2d14e6ab81d933204b1a6ca44fc04c5b20fe9382e245160efd5d92",
         output="meshes/dungeons/mines/ore/ore_corundum.nif",
         changes=slots([8], [(5, "textures\\clutter\\OreCorundum01_em.dds", "textures\\fadingsignal\\OreIngotsHD\\OreCorundum01_em.dds")]),
         providers={"textures\\fadingsignal\\OreIngotsHD\\OreCorundum01_em.dds": loose(
             "mods/Metallurgy - Ingots and Ore HD/textures/fadingsignal/OreIngotsHD/OreCorundum01_em.dds", None)}),
]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract(key: str, member: str, cache: dict) -> bytes:
    archive = ARCHIVES[key]
    if key not in cache:
        path = MO2 / "downloads" / archive["file"]
        digest = sha256(path.read_bytes())
        if digest != archive["sha256"]:
            raise ValueError(f"{archive['file']} hash changed: {digest}")
        cache[key] = tempfile.TemporaryDirectory()
        if "bsa" in archive:
            subprocess.run(["7z", "e", "-y", f"-o{cache[key].name}", str(path), archive["bsa"]], check=True, capture_output=True)
            bsa = Path(cache[key].name) / Path(archive["bsa"].replace("\\", "/")).name
            if sha256(bsa.read_bytes()) != archive["bsa_sha256"]:
                raise ValueError(f"{archive['bsa']} hash changed")
    folder = Path(cache[key].name)
    if "bsa" in archive:
        reader = BsaReader(folder / Path(archive["bsa"].replace("\\", "/")).name)
        try:
            return reader.read(member)
        finally:
            reader.f.close()
    subprocess.run(["7z", "e", "-y", f"-o{folder}", str(MO2 / "downloads" / archive["file"]), member], check=True, capture_output=True)
    return (folder / Path(member.replace("\\", "/")).name).read_bytes()


def provider_bytes(provider: dict) -> bytes:
    if "loose" in provider:
        return (MO2 / provider["loose"]).read_bytes()
    reader = BsaReader(MO2 / provider["bsa"])
    try:
        return reader.read(provider["member"])
    finally:
        reader.f.close()


def patch_string(data: bytes, change: dict) -> bytes:
    """Replace one length-prefixed string inside a non-texture-set block, such as an effect shader's source texture."""
    mesh = nif.parse(data)
    index = change["block"]
    old, new = (struct.pack("<I", len(s)) + s.encode("cp1252") for s in (change["old"], change["new"]))
    if mesh.blocks[index].count(old) != 1:
        raise ValueError(f"Expected one {change['old']!r} in block {index}")
    mesh.blocks[index] = mesh.blocks[index].replace(old, new)
    header = bytearray(mesh.header)
    struct.pack_into("<I", header, mesh.size_offset + index * 4, len(mesh.blocks[index]))
    result = bytes(header) + b"".join(mesh.blocks) + mesh.tail
    if nif.parse(result).blocks != mesh.blocks:
        raise ValueError("String edit changed unrelated content")
    return result


def resolve(source: bytes, changes: list[dict]) -> list[dict]:
    """Fill each ABSOLUTE old value from the source slot, which must be a drive-letter path ending in the new path."""
    mesh = nif.parse(source)
    resolved = []
    for change in changes:
        if change.get("old") is ABSOLUTE:
            old = nif.textures(mesh.blocks[change["block"]])[change["texture_slot"]]
            if not (DRIVE.match(old) and old.lower().endswith("\\" + change["new"].lower())):
                raise ValueError(f"Block {change['block']} slot {change['texture_slot']} is not an absolute copy of {change['new']}")
            change = dict(change, old=old)
        resolved.append(change)
    return resolved


def patch(source: bytes, changes: list[dict]) -> bytes:
    changes = resolve(source, changes)
    patched = nif.patch_textures(source, [change for change in changes if "texture_slot" in change])
    for change in changes:
        if "texture_slot" not in change:
            patched = patch_string(patched, change)
    return patched


def build() -> dict:
    report, cache = [], {}
    try:
        for fix in FIXES:
            source = extract(fix["archive"], fix["member"], cache)
            if sha256(source) != fix["member_sha256"]:
                raise ValueError(f"{fix['member']} does not match its pin")
            for path, provider in fix["providers"].items():
                if not any(change["new"] == path for change in fix["changes"]):
                    raise ValueError(f"Unused provider {path}")
                data = provider_bytes(provider)
                if sha256(data) != (provider["sha256"] or PROVIDER_SHA256[path]):
                    raise ValueError(f"Provider for {path} changed")
            if {change["new"] for change in fix["changes"]} - fix["providers"].keys():
                raise ValueError(f"{fix['member']} has a change without a provider")
            changes = resolve(source, fix["changes"])
            patched = patch(source, changes)
            target = MOD / fix["output"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(patched)
            report.append(dict(ledger=fix["ledger"], member=fix["member"], member_sha256=fix["member_sha256"],
                               output=target.relative_to(ROOT).as_posix(), output_sha256=sha256(patched),
                               changes=changes))
    finally:
        for folder in cache.values():
            folder.cleanup()
    (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return dict(meshes=report)


def preflight(mo2, dry) -> None:
    report = build()
    if dry:
        for row in report["meshes"]:
            print(f"would install {row['output']} {row['output_sha256']}")


def apply(mo2, dry) -> None:
    return None


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
