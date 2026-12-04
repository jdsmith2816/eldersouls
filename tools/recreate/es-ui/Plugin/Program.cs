using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Skyrim;

if (args.Length != 2)
    throw new ArgumentException("Usage: Plugin <output.esp> <preset-input.esp>");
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
quest.VirtualMachineAdapter.Scripts.Add(new ScriptEntry { Name = "ESUI_Quest" });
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
alias.Scripts.Add(new ScriptEntry { Name = "ESUI_Player" });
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
var obsolete = ModKey.FromNameAndExtension("LessIntrusiveHUD.esp");
var removed = preset.Globals.Where(record => record.FormKey.ModKey == obsolete).ToArray();
if (removed.Length != 173)
    throw new InvalidDataException($"Expected 173 LIH preset globals, got {removed.Length}.");
foreach (var record in removed)
    preset.Globals.Remove(record.FormKey);
if (preset.EnumerateMajorRecords().Any(record =>
    record.FormKey.ModKey == obsolete || record.EnumerateFormLinks().Any(link => link.FormKey.ModKey == obsolete)))
    throw new InvalidDataException("A retained preset record still depends on Less Intrusive HUD.");
foreach (var master in preset.ModHeader.MasterReferences.Where(master => master.Master == obsolete).ToArray())
    preset.ModHeader.MasterReferences.Remove(master);
var presetPath = Path.Combine(Path.GetDirectoryName(args[0])!, preset.ModKey.ToString());
preset.BeginWrite.ToPath(presetPath).WithNoLoadOrder()
    .WithMastersListContent(MastersListContentOption.NoCheck).Write();
using var cleaned = SkyrimMod.CreateFromBinaryOverlay(presetPath, SkyrimRelease.SkyrimSE);
var retained = preset.EnumerateMajorRecords().ToDictionary(record => record.FormKey);
foreach (var record in cleaned.EnumerateMajorRecords())
    if (!retained.Remove(record.FormKey, out var expected) || !expected.Equals(record))
        throw new InvalidDataException($"Preset round-trip changed {record.FormKey}.");
if (retained.Count != 0 || cleaned.ModHeader.MasterReferences.Any(master => master.Master == obsolete))
    throw new InvalidDataException("Preset cleanup lost a retained record or retained the LIH master.");
Console.WriteLine($"Removed {removed.Length} LIH globals and its master; retained all other preset records.");