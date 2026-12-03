using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;
using Noggog;
using Noggog.StructuredStrings;

var root = Path.GetFullPath(args[0]);
var instance = Path.GetFullPath(args[1]);
var state = Path.Combine(root, ".scratch", "facegen");
var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var inputs = JsonSerializer.Deserialize<Input[]>(File.ReadAllText(Path.Combine(state, "input-plugins.json")), json)!;
var mods = inputs.Select(p => SkyrimMod.CreateFromBinaryOverlay(Path.Combine(state, "input-data", p.Plugin), SkyrimRelease.SkyrimSE)).ToArray();
try
{
    var byMod = mods.ToDictionary(m => m.ModKey);
    var winners = new Dictionary<FormKey, ISkyrimMajorRecordGetter>();
    foreach (var mod in mods)
        foreach (var record in FaceRecords(mod)) winners[record.FormKey] = record;
    var loader = SkyrimMod.CreateFromBinary(Path.Combine(state, "loader", "SynthNPCsWithFaces.esp"), SkyrimRelease.SkyrimSE);
    foreach (var record in loader.EnumerateMajorRecords())
        if (!winners.TryGetValue(record.FormKey, out var winner) || !SameRecord(winner, (ISkyrimMajorRecordGetter)record))
            throw new InvalidDataException($"Pinned loader record differs from final winner: {record.FormKey} {record.EditorID}");
    var reducedKeys = loader.ModHeader.MasterReferences.Select(m => m.Master).ToHashSet();
    bool added;
    do
    {
        added = false;
        foreach (var key in reducedKeys.ToArray())
        {
            if (!byMod.TryGetValue(key, out var master)) throw new InvalidDataException($"Missing loader master: {key}");
            foreach (var dependency in master.ModHeader.MasterReferences)
                added |= reducedKeys.Add(dependency.Master);
        }
    } while (added);
    var reduced = new Dictionary<FormKey, ISkyrimMajorRecordGetter>();
    foreach (var mod in mods.Where(m => reducedKeys.Contains(m.ModKey)))
        foreach (var record in FaceRecords(mod)) reduced[record.FormKey] = record;
    foreach (var record in FaceRecords(loader)) reduced[record.FormKey] = record;
    var kidsSource = SkyrimMod.CreateFromBinary(Path.Combine(instance, "mods", "Simple Children", "optional", "FacegenForKids.esp"), SkyrimRelease.SkyrimSE);
    var kids = kidsSource.Npcs.Select(n => (INpcGetter)winners[n.FormKey]).ToArray();
    if (kids.Length != 44) throw new InvalidDataException($"Expected 44 child records, found {kids.Length}");
    var astrid = (INpcGetter)winners[FormKey.Factory("04D6D0:Skyrim.esm")];
    var beastPlan = JsonSerializer.Deserialize<Beast[]>(File.ReadAllText(Path.Combine(root, ".scratch", "groupb", "beast", "facegen-plan.json")), json)!;
    var beastKeys = beastPlan.Select(b => { var p = b.Key.Split('|'); return FormKey.Factory(p[1] + ":" + p[0]); }).ToHashSet();
    var draba = FormKey.Factory("1C3B8A:OCW_Obscure's_CollegeofWinterhold.esp");
    var player = FormKey.Factory("000007:Skyrim.esm");
    var statsOnlyPoacher = FormKey.Factory("C3F89B:Heritage.esp");
    loader.Npcs.Remove(draba);
    var customChildren = loader.Npcs.Where(n =>
        ((IRaceGetter)winners[n.Race.FormKey]).EditorID?.Contains("Child", StringComparison.OrdinalIgnoreCase) == true).ToArray();
    kids = kids.Concat(customChildren).GroupBy(n => n.FormKey).Select(g => g.First()).ToArray();
    foreach (var child in kids) loader.Npcs.Remove(child.FormKey);
    var todo = new Queue<FormKey>(loader.Npcs.SelectMany(n => n.EnumerateFormLinks()).Select(l => l.FormKey)
        .Concat(kids.SelectMany(n => n.EnumerateFormLinks()).Select(l => l.FormKey))
        .Concat(astrid.EnumerateFormLinks().Select(l => l.FormKey))
        .Concat(loader.HeadParts.Select(n => n.FormKey)).Concat(loader.Colors.Select(n => n.FormKey)));
    var visited = new HashSet<FormKey>();
    var overrides = new List<object>();
    while (todo.TryDequeue(out var key))
    {
        if (key.IsNull || !visited.Add(key) || !winners.TryGetValue(key, out var winner) || winner is INpcGetter) continue;
        if (!reduced.TryGetValue(key, out var current) || !SameRecord(winner, current))
        {
            Copy(loader, winner);
            overrides.Add(new { key = key.ToString(), type = winner.GetType().Name, edid = winner.EditorID });
        }
        foreach (var link in winner.EnumerateFormLinks()) todo.Enqueue(link.FormKey);
    }
    var accepted = new List<object>();
    var generatedKeys = new HashSet<FormKey>();
    var excludedTraits = beastKeys.Where(k => ((INpcGetter)winners[k]).Configuration.TemplateFlags.HasFlag(NpcConfiguration.TemplateFlag.Traits)).ToHashSet();
    Write(loader, "SynthNPCsWithFaces", loader.Npcs.Cast<INpcGetter>().ToArray(), "adult");
    Write(loader, "FaceGenChildren", kids, "children");
    Write(loader, "FaceGenAstridEnd", [astrid], "astrid");
    var traitChains = excludedTraits.Select(k => (INpcGetter)winners[k])
        .Select(n => {
            var chain = new List<FormKey> { n.FormKey };
            var current = n;
            while (current.Configuration.TemplateFlags.HasFlag(NpcConfiguration.TemplateFlag.Traits))
            {
                if (current.Template.IsNull || !winners.TryGetValue(current.Template.FormKey, out var parent) || parent is not INpcGetter next)
                    throw new InvalidDataException($"Missing NPC trait template for {current.FormKey}");
                if (chain.Contains(next.FormKey)) throw new InvalidDataException($"Trait template cycle at {next.FormKey}");
                chain.Add(next.FormKey);
                current = next;
            }
            if (!generatedKeys.Contains(current.FormKey))
                throw new InvalidDataException($"Trait template endpoint is not a generation target: {current.FormKey}");
            return new { npc = n.FormKey.ToString(), chain = chain.Select(k => k.ToString()).ToArray(), target = current.FormKey.ToString() };
        }).ToArray();
    File.WriteAllText(Path.Combine(state, "trait-template-chains.json"), JsonSerializer.Serialize(traitChains, json));
    File.WriteAllText(Path.Combine(state, "loader-audit.json"), JsonSerializer.Serialize(new {
        pinnedNpcFaceFieldsMatchWinners = true, addedWinningOverrides = overrides,
        excludedTraitTemplates = excludedTraits.Select(k => k.ToString()),
        excludedPlayer = player.ToString(),
        excludedNonRenderingTemplates = new[] { statsOnlyPoacher.ToString() },
        preservedDraba = draba.ToString(), children = kids.Select(k => new { key = k.FormKey.ToString(), edid = k.EditorID }),
        outputs = accepted
    }, json));
    Console.WriteLine($"Audited generation loaders for adults, children, and AstridEnd; excluded Player and chargen presets and copied {overrides.Count} missing winning face overrides.");

    void Write(SkyrimMod source, string name, INpcGetter[] npcs, string pass)
    {
        var presets = npcs.Where(n => n.Configuration.Flags.HasFlag(NpcConfiguration.Flag.IsCharGenFacePreset)).ToArray();
        var traits = npcs.Where(n => ((INpcGetter)winners[n.FormKey]).Configuration.TemplateFlags.HasFlag(NpcConfiguration.TemplateFlag.Traits)).ToArray();
        excludedTraits.UnionWith(traits.Select(n => n.FormKey));
        var defaultRaceWithoutHeadParts = npcs.Where(n => n.HeadParts.Count == 0 &&
            ((IRaceGetter)winners[n.Race.FormKey]).EditorID == "DefaultRace").ToArray();
        var headlessInvisible = npcs.Where(n => n.HeadParts.Count == 0 &&
            ((IRaceGetter)winners[n.Race.FormKey]).EditorID is
                "InvisibleRace" or "InvisibleRaceArmoredRoH" or "InvisibleRaceArmosRoH" or "InvisibleRaceGhostlyRoH").ToArray();
        var nonFaceGenMales = npcs.Where(n => n.HeadParts.Count == 0 &&
            !n.Configuration.Flags.HasFlag(NpcConfiguration.Flag.Female) &&
            ((IRaceGetter)winners[n.Race.FormKey]).EditorID is
                "_SRE_PhantomRace" or "000AntiquarianRace" or "aaaLucDweWarriorRace" or
                "AKNordRaceCuno" or "AKNordRaceCunoMaid" or "HPSManakinRace" or "ManakinRace" or "XJKSkelLordRace").ToArray();
        var excludedKeys = presets.Concat(traits).Concat(defaultRaceWithoutHeadParts).Concat(headlessInvisible).Concat(nonFaceGenMales).Select(n => n.FormKey).ToHashSet();
        excludedKeys.Add(player);
        excludedKeys.Add(statsOnlyPoacher);
        npcs = npcs.Where(n => !excludedKeys.Contains(n.FormKey)).ToArray();
        generatedKeys.UnionWith(npcs.Select(n => n.FormKey));
        var output = new SkyrimMod(ModKey.FromNameAndExtension(name + ".esp"), SkyrimRelease.SkyrimSE);
        foreach (var record in FaceRecords(source).Where(r => r is not INpcGetter)) Copy(output, record);
        foreach (var npc in npcs) output.Npcs.Set(npc.DeepCopy());
        var path = Path.Combine(state, "audited", name + ".esp");
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        output.BeginWrite.ToPath(path).WithNoLoadOrder()
            .WithMastersListOrdering(mods.Select(m => m.ModKey)).Write();
        var written = SkyrimMod.CreateFromBinary(path, SkyrimRelease.SkyrimSE);
        foreach (var record in written.EnumerateMajorRecords())
            if (!winners.TryGetValue(record.FormKey, out var winner) || !SameRecord(winner, (ISkyrimMajorRecordGetter)record))
                throw new InvalidDataException($"Audited round-trip differs from winner: {record.FormKey} {record.EditorID}");
        var used = written.EnumerateMajorRecords().Select(r => r.FormKey.ModKey)
            .Concat(written.EnumerateMajorRecords().SelectMany(r => r.EnumerateFormLinks()).Select(l => l.FormKey.ModKey))
            .Where(k => !k.IsNull && k != written.ModKey).ToHashSet();
        var masters = written.ModHeader.MasterReferences.Select(m => m.Master).ToHashSet();
        if (!used.SetEquals(masters)) throw new InvalidDataException($"Unclean masters in {name}");
        var rows = npcs.Select(n => {
            var race = (IRaceGetter)winners[n.Race.FormKey];
            return new { key = n.FormKey.ToString(), plugin = n.FormKey.ModKey.ToString(), formId = n.FormKey.ID.ToString("X8"),
                edid = n.EditorID, race = race.EditorID, sex = n.Configuration.Flags.HasFlag(NpcConfiguration.Flag.Female) ? "female" : "male",
                pass, loose = pass == "children" || beastKeys.Contains(n.FormKey),
                nif = $"meshes/actors/character/facegendata/facegeom/{n.FormKey.ModKey}/{n.FormKey.ID:X8}.nif",
                dds = $"textures/actors/character/facegendata/facetint/{n.FormKey.ModKey}/{n.FormKey.ID:X8}.dds" };
        }).OrderBy(n => n.race).ThenBy(n => n.sex).ThenBy(n => n.key).ToArray();
        File.WriteAllText(Path.Combine(state, name + "-targets.json"), JsonSerializer.Serialize(rows, json));
        accepted.Add(new { plugin = name + ".esp", count = npcs.Length, records = written.EnumerateMajorRecords().Count(),
            excludedCharGenFacePresets = presets.Select(n => n.FormKey.ToString()).ToArray(),
            excludedTraitTemplates = traits.Select(n => n.FormKey.ToString()).ToArray(),
            excludedDefaultRaceWithoutHeadParts = defaultRaceWithoutHeadParts.Select(n => n.FormKey.ToString()).ToArray(),
            excludedHeadlessInvisible = headlessInvisible.Select(n => n.FormKey.ToString()).ToArray(),
            excludedNonFaceGenMales = nonFaceGenMales.Select(n => n.FormKey.ToString()).ToArray(),
            masters = masters.Select(k => k.ToString()).ToArray(), mastersClean = true, winningFaceRecordsEqual = true });
    }
}
finally { foreach (var mod in mods) mod.Dispose(); }

static bool SameRecord(ISkyrimMajorRecordGetter left, ISkyrimMajorRecordGetter right)
{
    if (left is INpcGetter npcLeft && right is INpcGetter npcRight)
    {
        var face = new Npc.TranslationMask(false) {
            Race = true, Configuration = true, FaceMorph = true, FaceParts = true,
            HairColor = true, HeadParts = true, HeadTexture = true, TextureLighting = true,
            TintLayers = true, Weight = true, Height = true, AttackRace = true,
            FarAwayModel = true, WornArmor = true
        };
        return npcLeft.DeepCopy(face).Equals(npcRight.DeepCopy(face));
    }
    var a = left.DeepCopy();
    var b = right.DeepCopy();
    a.IsCompressed = false;
    b.IsCompressed = false;
    if (a.Equals(b)) return true;
    var aa = new StructuredStringBuilder();
    var bb = new StructuredStringBuilder();
    ((IPrintable)a).Print(aa);
    ((IPrintable)b).Print(bb);
    return aa.ToString() == bb.ToString();
}

static IEnumerable<ISkyrimMajorRecordGetter> FaceRecords(ISkyrimModGetter mod) =>
    mod.Npcs.Cast<ISkyrimMajorRecordGetter>().Concat(mod.HeadParts).Concat(mod.Colors).Concat(mod.Races)
        .Concat(mod.TextureSets).Concat(mod.Armors).Concat(mod.ArmorAddons);

static void Copy(SkyrimMod mod, ISkyrimMajorRecordGetter record)
{
    switch (record)
    {
        case IHeadPartGetter r: mod.HeadParts.Set(r.DeepCopy()); break;
        case IColorRecordGetter r: mod.Colors.Set(r.DeepCopy()); break;
        case IRaceGetter r: mod.Races.Set(r.DeepCopy()); break;
        case ITextureSetGetter r: mod.TextureSets.Set(r.DeepCopy()); break;
        case IArmorGetter r: mod.Armors.Set(r.DeepCopy()); break;
        case IArmorAddonGetter r: mod.ArmorAddons.Set(r.DeepCopy()); break;
        default: throw new InvalidDataException($"Unexpected face dependency {record.GetType().Name}");
    }
}

record Input(string Plugin, string Provider, string Sha256);
record Beast(string Key, string Edid);
