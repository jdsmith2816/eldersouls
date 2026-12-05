using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

if (args.Length != 3)
    throw new ArgumentException("Usage: Plugin <output.esp> <preset-input.esp> <Glenmoril.esm>");
var key = ModKey.FromNameAndExtension(Path.GetFileName(args[0]));
var mod = new SkyrimMod(key, SkyrimRelease.SkyrimSE);
mod.ModHeader.Flags |= SkyrimModHeader.HeaderFlag.Small;
mod.ModHeader.Author = "Elder Souls";
mod.ModHeader.Description = "HUD presentation bridge. No gameplay changes.";
var quest = new Quest(new FormKey(key, 0x800), SkyrimRelease.SkyrimSE)
{
    EditorID = "ESUI_HUD",
    Name = "Elder Souls HUD",
    Flags = Quest.Flag.StartGameEnabled,
    Priority = 10,
    NextAliasID = 1,
    VirtualMachineAdapter = new QuestAdapter { Version = 5, ObjectFormat = 2 }
};
var player = new QuestAlias
{
    ID = 0,
    Name = "Player",
    Type = QuestAlias.TypeEnum.Reference,
    Flags = QuestAlias.Flag.AllowReserved
};
player.ForcedReference.SetTo(new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x14));
quest.Aliases.Add(player);
var alias = new QuestFragmentAlias
{
    Version = 5,
    ObjectFormat = 2,
    Property = new ScriptObjectProperty { Alias = 0 }
};
alias.Property.Object.SetTo(quest.FormKey);
var playerScript = new ScriptEntry { Name = "ESUI_Player" };
var goldProperty = new ScriptObjectProperty { Name = "Gold001", Flags = ScriptProperty.Flag.Edited };
goldProperty.Object.SetTo(new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0xF));
playerScript.Properties.Add(goldProperty);
alias.Scripts.Add(playerScript);
quest.VirtualMachineAdapter.Aliases.Add(alias);
mod.Quests.Add(quest);
mod.WriteToBinary(args[0]);
using var written = SkyrimMod.CreateFromBinaryOverlay(args[0], SkyrimRelease.SkyrimSE);
if (!written.ModHeader.Flags.HasFlag(SkyrimModHeader.HeaderFlag.Small) ||
    written.EnumerateMajorRecords().Count() != 1 ||
    written.Quests.Single().Aliases.Single().ForcedReference.FormKey.ID != 0x14 ||
    written.Quests.Single().VirtualMachineAdapter!.Aliases.Single().Scripts.Single().Name != "ESUI_Player")
    throw new InvalidDataException("The generated HUD quest failed its record contract.");
var seq = Path.Combine(Path.GetDirectoryName(args[0])!, "seq");
Directory.CreateDirectory(seq);
File.WriteAllBytes(Path.Combine(seq, "Elder Souls - UI.seq"), BitConverter.GetBytes(0x01000800u));
Console.WriteLine("Wrote one light-flagged presentation quest with its player alias and SEQ.");
var preset = SkyrimMod.CreateFromBinary(args[1], SkyrimRelease.SkyrimSE);
var lih = ModKey.FromNameAndExtension("LessIntrusiveHUD.esp");
var widgets = ModKey.FromNameAndExtension("WM_WidgetMod.esp");
var obsolete = new HashSet<ModKey> { lih, widgets };
var globals = preset.Globals.Where(record => obsolete.Contains(record.FormKey.ModKey)).ToArray();
var widgetQuests = preset.Quests.Where(record => record.FormKey.ModKey == widgets).ToArray();
if (globals.Length != 173 || widgetQuests.Length != 1 ||
    widgetQuests.Single().EditorID != "WM_WidgedModQuest")
    throw new InvalidDataException("The retired LIH and Widget Mod preset records changed.");
foreach (var record in globals)
    preset.Globals.Remove(record.FormKey);
foreach (var record in widgetQuests)
    preset.Quests.Remove(record.FormKey);
if (preset.EnumerateMajorRecords().Any(record =>
    obsolete.Contains(record.FormKey.ModKey) || record.EnumerateFormLinks().Any(link => obsolete.Contains(link.FormKey.ModKey))))
    throw new InvalidDataException("A retained preset record still depends on LIH or Widget Mod.");
foreach (var master in preset.ModHeader.MasterReferences.Where(master => obsolete.Contains(master.Master)).ToArray())
    preset.ModHeader.MasterReferences.Remove(master);
var presetPath = Path.Combine(Path.GetDirectoryName(args[0])!, preset.ModKey.ToString());
using var glenmoril = SkyrimMod.CreateFromBinaryOverlay(args[2], SkyrimRelease.SkyrimSE);
var gimmick = glenmoril.Globals.OfType<IGlobalShortGetter>()
    .Single(record => record.EditorID == "zRevKeyGimmickWeapon");
if (gimmick.FormKey.ID != 0x015B1B || gimmick.Data != 34 ||
    preset.Globals.Any(record => record.FormKey == gimmick.FormKey))
    throw new InvalidDataException("The pinned GLENMORIL gimmick global changed.");
var patchedGimmick = gimmick.DeepCopy();
patchedGimmick.Data = 35;
preset.Globals.Add(patchedGimmick);
if (preset.ModHeader.MasterReferences.All(master => master.Master != glenmoril.ModKey))
    preset.ModHeader.MasterReferences.Add(new MasterReference { Master = glenmoril.ModKey });
var masterOrder = preset.ModHeader.MasterReferences.Select(master => master.Master).ToArray();
preset.BeginWrite.ToPath(presetPath).WithNoLoadOrder()
    .WithMastersListContent(MastersListContentOption.NoCheck).WithMastersListOrdering(masterOrder).Write();
using var cleaned = SkyrimMod.CreateFromBinaryOverlay(presetPath, SkyrimRelease.SkyrimSE);
if (!cleaned.ModHeader.MasterReferences.Select(master => master.Master).SequenceEqual(masterOrder))
    throw new InvalidDataException("The cleaned preset masters changed load order.");
var retained = preset.EnumerateMajorRecords().ToDictionary(record => record.FormKey);
foreach (var record in cleaned.EnumerateMajorRecords())
    if (!retained.Remove(record.FormKey, out var expected) || !expected.Equals(record))
        throw new InvalidDataException($"Preset round-trip changed {record.FormKey}.");
if (retained.Count != 0 || cleaned.ModHeader.MasterReferences.Any(master => obsolete.Contains(master.Master)))
    throw new InvalidDataException("Preset cleanup lost a retained record or retained a retired master.");
Console.WriteLine($"Removed {globals.Length} LIH globals, the Widget Mod quest and both masters; retained all other preset records.");