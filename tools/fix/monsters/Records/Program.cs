using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Plugins.Assets;
using Mutagen.Bethesda.Skyrim.Assets;
using Mutagen.Bethesda.Skyrim;

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), json)!;
using var monsters = SkyrimMod.CreateFromBinaryOverlay(plan.Input, SkyrimRelease.SkyrimSE);
var changes = new List<object>();
if (!plan.AuditOnly)
{
    var patch = new SkyrimMod(ModKey.FromFileName(Path.GetFileName(plan.Output)), SkyrimRelease.SkyrimSE);
    patch.ModHeader.Author = "Elder Souls";
    patch.ModHeader.Description = "Approved source-key monster repairs.";
    var masters = monsters.ModHeader.MasterReferences.Select(m => m.Master).ToList();
    if (patch.ModKey != monsters.ModKey) masters.Add(monsters.ModKey);
    foreach (var master in masters) patch.ModHeader.MasterReferences.Add(new MasterReference { Master = master });
    bool Present(uint id) => plan.Keys.ContainsKey(id.ToString("X6"));
    FormKey Monster(uint id)
    {
        var parts = plan.Keys[id.ToString("X6")].Split(':');
        return new FormKey(ModKey.FromNameAndExtension(parts[0]), Convert.ToUInt32(parts[1], 16));
    }
    void Changed(ISkyrimMajorRecordGetter record, string field, string reason)
    {
        changes.Add(new { record = record.FormKey.ToString(), field, reason });
    }
    MagicEffect Effect(uint id)
    {
        var record = monsters.MagicEffects[Monster(id)].DeepCopy();
        patch.MagicEffects.Add(record);
        return record;
    }
    Npc Actor(uint id)
    {
        var record = monsters.Npcs[Monster(id)].DeepCopy();
        patch.Npcs.Add(record);
        return record;
    }
    ScriptEntry Script(VirtualMachineAdapter? adapter, string name)
    {
        return adapter?.Scripts.Single(s => s.Name.Equals(name, StringComparison.OrdinalIgnoreCase))
            ?? throw new InvalidDataException($"Missing script {name}");
    }
    if (Present(0x153A))
    {
    var corprus = Effect(0x153A);
    if (corprus.ImpactData.FormKey != new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x276))
        throw new InvalidDataException("Corprus input no longer has the reviewed invalid impact link");
    corprus.ImpactData.Clear();
    Changed(corprus, "DATA.ImpactData", "R1");
    }
    foreach (var id in new uint[] { 0x1FAD, 0x14C2A, 0x14C2B, 0x14C32, 0x14C33, 0x14C34 }.Where(Present))
    {
        var effect = Effect(id);
        var script = Script(effect.VirtualMachineAdapter, "HowlWerewolfSummonWolvesSCRIPT");
        if (script.Properties.Count != 2 || script.Properties.OfType<ScriptIntProperty>().Single(p => p.Name == "numToPlace").Data != 1)
            throw new InvalidDataException($"Summon contract changed: {effect.FormKey}");
        script.Name = "ESMonstersSummonEffect";
        Changed(effect, "VMAD.script", "MS01/MS02; keep all properties and spell durations");
    }
    foreach (var id in new uint[] { 0x167C, 0x167D }.Where(Present))
    {
        var effect = Effect(id);
        var script = Script(effect.VirtualMachineAdapter, "shaderparticlegeometryscript");
        if (script.Properties.Count != 3) throw new InvalidDataException($"Hypnosis bindings changed: {effect.FormKey}");
        script.Name = "ESMonstersHypnosisParticles";
        Changed(effect, "VMAD.script", "MS05; apply existing particles during the Czart's self hypnosis");
    }
    foreach (var id in new uint[] { 0x20D4, 0x20D9, 0x20DC, 0x20DD, 0x20E0, 0x20ED, 0x20F1, 0x2153, 0x2176, 0x2179, 0x217A }.Where(Present))
    {
        var actor = Actor(id);
        var script = Script(actor.VirtualMachineAdapter, "WitchlightActorScript");
        var properties = script.Properties.Select(p => p.Name).Order().ToArray();
        if (!properties.SequenceEqual(new[] { "ExplosionIllusionLight01", "ingredientDrop" }.Order()))
            throw new InvalidDataException($"Necrophage contract changed: {actor.FormKey}");
        script.Name = "ESMonstersNecrophageDeath";
        Changed(actor, "VMAD.script", "MS03; keep explosion and ingredient bindings");
    }
    foreach (var (id, before, after) in new[] {
        (0xFFE4U, "Kvenel 's Skeleton", "Kvenel's Skeleton"),
        (0x1D5CU, "Hemonculous", "Homunculus"),
        (0x1098U, "Arachnomorph Colossi", "Arachnomorph Colossus"),
        (0x2961U, "Lesser Skaafin Miscreal", "Lesser Skaafin Miscreant") }.Where(row => Present(row.Item1)))
    {
        var actor = Actor(id);
        if (actor.Name?.String != before) throw new InvalidDataException($"Name changed: {actor.FormKey}");
        actor.Name = after;
        Changed(actor, "FULL", "Approved spelling correction");
    }
    if (Present(0x2C67A))
    {
    var pet = Actor(0x2C67A);
    var petScript = Script(pet.VirtualMachineAdapter, "ogbm_PetActorScript");
    petScript.Properties.Remove(petScript.Properties.Single(p => p.Name == "Sacrifice"));
    Changed(pet, "VMAD.ogbm_PetActorScript.Sacrifice", "MS11");
    }
    if (Present(0x1FDA))
    {
    var mimic = monsters.Races[Monster(0x1FDA)].DeepCopy();
    if (!mimic.SkeletalModel!.Female!.File.GivenPath.EndsWith(@"chutlhoid\skeletoncthulhoid.nif", StringComparison.OrdinalIgnoreCase))
        throw new InvalidDataException("Mimic female skeleton input changed");
    mimic.SkeletalModel.Female.File = mimic.SkeletalModel.Male!.File.GivenPath;
    patch.Races.Add(mimic);
    Changed(mimic, "ANAM", "Use the supplied mimic skeleton for both sexes");
    }
    if (Present(0x16F7))
    {
    var shield = monsters.Armors[Monster(0x16F7)].DeepCopy();
    if (!shield.WorldModel!.Male!.Model!.File.GivenPath.Equals(@"Armor\Draugr\shielddraugr.nif", StringComparison.OrdinalIgnoreCase))
        throw new InvalidDataException("Draugr Patrols shield input changed");
    shield.WorldModel.Male.Model.File = @"Mihail Monsters and Animals\Draugr\Draugr Patrols\shielddraugr.nif";
    patch.Armors.Add(shield);
    Changed(shield, "MOD2", "Use the source mod's supplied inventory shield model");
    }
    foreach (var id in new uint[] { 0x21B5, 0x21DE }.Where(Present))
    {
        var shield = monsters.Armors[Monster(id)].DeepCopy();
        if (!shield.WorldModel!.Male!.Model!.File.GivenPath.Equals(@"Actors\FrostAtronach\shield.nif", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException($"Rock shield input changed: {shield.FormKey}");
        shield.WorldModel.Male.Model.File = @"Actors\AtronachFrost\Character Assets\shield.nif";
        patch.Armors.Add(shield);
        Changed(shield, "MOD2", "Use the vanilla frost atronach shield that the worn model uses");
    }
    if (Present(0x180E))
    {
    var driller = monsters.ArmorAddons[Monster(0x180E)].DeepCopy();
    if (!driller.WorldModel!.Female!.File.GivenPath.EndsWith(@"Dwarven Driller\1.nif", StringComparison.OrdinalIgnoreCase))
        throw new InvalidDataException("Driller female model input changed");
    driller.WorldModel.Female.File = driller.WorldModel.Male!.File.GivenPath;
    patch.ArmorAddons.Add(driller);
    Changed(driller, "MOD3", "Use the supplied driller model for the unused female field");
    }
    foreach (var (id, before, after) in new[] {
        (0x183EU, @"fx\MM - Dwarven Driller.esp\voicemagetta.wav", @"fx\MM - Dwarven Magetta.esp\voicemagetta.wav"),
        (0x18B0U, @"fx\MM - Falmer Abyssraiders.esp\draugrhorsemansound.wav", @"fx\MM - Draugr Cavalry.esp\draugrhorsemansound.wav"),
        (0xFB0AU, @"fx\MM - Giantesses\npc_giant_conscious_01_lp.wav", @"fx\MM - Giantesses.esp\npc_giant_conscious_01_lp.wav") })
    {
        if (!Present(id)) continue;
        var sound = monsters.SoundDescriptors[Monster(id)].DeepCopy();
        var index = sound.SoundFiles.FindIndex(file => file.GivenPath.EndsWith(before, StringComparison.OrdinalIgnoreCase));
        if (index < 0) throw new InvalidDataException($"Sound filename input changed: {sound.FormKey}");
        var prefix = sound.SoundFiles[index].GivenPath[..^before.Length];
        sound.SoundFiles[index] = new AssetLink<SkyrimSoundAssetType>(prefix + after);
        patch.SoundDescriptors.Add(sound);
        Changed(sound, "ANAM", "Correct the proven source folder without changing attenuation");
    }
    foreach (var (id, before, after) in new[] {
        (0x125DU, @"MM - Capra Demon.esp\mihailcapramusic.xwm", @"mihailcaprademon.esp\mihailcapramusic.xwm"),
        (0xF8CU, @"MM - Guardian Spectres.esp\18. Witch Hunters.xwm", @"mihailspectres.esp\18. Witch Hunters.xwm"),
        (0x24B8BU, @"MM - Lords of Necromancy.esp\sound1.xwm", @"mihaillon.esp\sound1.xwm"),
        (0x294EU, @"MM - Shadow Atronachs.esp\1.xwm", @"mihailshadowatronach.esp\1.xwm"),
        (0x2B64U, @"mihailtaurusdemon.esp\mihailcapramusic.xwm", @"MM - Taurus Demon.esp\mihailcapramusic.xwm") })
    {
        if (!Present(id)) continue;
        var track = monsters.MusicTracks[Monster(id)].DeepCopy();
        var given = track.TrackFilename?.GivenPath ?? "";
        if (!given.EndsWith(before, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException($"Music track input changed: {track.FormKey}");
        track.TrackFilename = new AssetLink<SkyrimMusicAssetType>(given[..^before.Length] + after);
        patch.MusicTracks.Add(track);
        Changed(track, "ANAM", "Point the track at the installed music folder");
    }
    var audio = JsonSerializer.Deserialize<AudioPlan>(File.ReadAllText(plan.Audio), json)!;
    foreach (var row in audio.Changes)
    {
        var id = Convert.ToUInt32(row.Form.Split(':')[1], 16);
        if (!Present(id)) continue;
        var sound = monsters.SoundDescriptors[Monster(id)].DeepCopy();
        if ((ushort)Math.Round(sound.StaticAttenuation * 100) != row.Old)
            throw new InvalidDataException($"Audio attenuation input changed: {sound.FormKey}");
        sound.StaticAttenuation = row.New / 100f;
        patch.SoundDescriptors.Add(sound);
        Changed(sound, "BNAM", "Approved loudness correction; audio payload and any source distortion are unchanged");
    }
    foreach (var id in new uint[] { 0x1ED7, 0x1FDE }.Where(Present))
    {
        var activator = monsters.Activators[Monster(id)].DeepCopy();
        var stage = activator.Destructible!.Stages.Single(s => s.Model?.File.GivenPath ==
            @"DLC01\Dungeons\Castle\Clutter\CasGargoyleStatueChunks01.nif");
        stage.Model!.File = @"ElderSouls\Monsters\HiddenGargoyleDebris.nif";
        patch.Activators.Add(activator);
        Changed(activator, "DMDL", "Keep monster hidden debris separate from vanilla gargoyle fragments");
    }
    patch.BeginWrite.ToPath(plan.Output).WithNoLoadOrder()
        .WithMastersListContent(MastersListContentOption.NoCheck).WithMastersListOrdering(masters).Write();
    File.WriteAllText(plan.Report, JsonSerializer.Serialize(new { changes }, json));
    Console.WriteLine($"Built {changes.Count} typed record edits");
    return;
}
using var written = SkyrimMod.CreateFromBinaryOverlay(plan.Output, SkyrimRelease.SkyrimSE);
var patchedRecords = written.EnumerateMajorRecords().ToArray();
var links = patchedRecords.SelectMany(r => r.EnumerateFormLinks()).Where(l => !l.FormKey.IsNull).ToArray();
var needed = links.Select(l => l.FormKey).Concat(patchedRecords.Select(r => r.FormKey)).ToHashSet();
var known = new Dictionary<FormKey, Type>();
var slots = plan.Providers.Select((path, index) => (ModKey.FromFileName(Path.GetFileName(path)), index))
    .ToDictionary(row => row.Item1, row => row.index);
foreach (var master in written.ModHeader.MasterReferences)
    if (!slots.ContainsKey(master.Master)) throw new InvalidDataException($"Missing master {master.Master}");
foreach (var path in plan.Providers)
{
    using var provider = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    foreach (var record in provider.EnumerateMajorRecords())
        if (needed.Contains(record.FormKey))
        {
            known[record.FormKey] = record.GetType();
        }
}
foreach (var record in patchedRecords) known[record.FormKey] = record.GetType();
var problems = new List<string>();
foreach (var link in links)
{
    if (link.FormKey.ModKey == ModKey.FromNameAndExtension("Skyrim.esm") && link.FormKey.ID is 0x14 or 0x28) continue;
    if (!known.TryGetValue(link.FormKey, out var type) || !link.Type.IsAssignableFrom(type))
        problems.Add($"{link.FormKey} does not resolve to {link.Type.Name}");
}
if (problems.Count != 0) throw new InvalidDataException(string.Join("\n", problems));
File.WriteAllText(plan.Report, JsonSerializer.Serialize(new {
    masters = written.ModHeader.MasterReferences.Select(m => m.Master.ToString()), changes,
    referenceAudit = new { providers = plan.Providers.Length, records = patchedRecords.Length,
        references = links.Length, problems },
}, json));
Console.WriteLine($"Wrote {changes.Count} approved record overrides");
record Plan(string Input, string Output, string Report, string[] Providers, string Audio, Dictionary<string, string> Keys, bool AuditOnly = false);
record AudioPlan(AudioRow[] Changes);
record AudioRow(string Form, ushort Old, ushort New);
