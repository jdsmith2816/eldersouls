using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), json)!;
var old = SkyrimMod.CreateFromBinary(plan.OldBeast, SkyrimRelease.SkyrimSE);
var originalSource = SkyrimMod.CreateFromBinary(plan.NewBeast, SkyrimRelease.SkyrimSE);
var source = SkyrimMod.CreateFromBinary(plan.NewBeast, SkyrimRelease.SkyrimSE);
var merge = SkyrimMod.CreateFromBinary(plan.Merge, SkyrimRelease.SkyrimSE);
var originalMerge = SkyrimMod.CreateFromBinary(plan.Merge, SkyrimRelease.SkyrimSE);
var sourceRecords = source.EnumerateMajorRecords().Where(r => r.FormKey.ModKey == source.ModKey).ToArray();
var oldRecords = old.EnumerateMajorRecords().Where(r => r.FormKey.ModKey == old.ModKey).ToArray();
var beastEdids = sourceRecords.Concat(oldRecords).Select(r => r.EditorID).ToHashSet();
var mergedByEdid = merge.EnumerateMajorRecords().Where(r => r.EditorID != null && beastEdids.Contains(r.EditorID)).ToDictionary(r => r.EditorID!);
var next = merge.EnumerateMajorRecords().Where(r => r.FormKey.ModKey == merge.ModKey).Max(r => r.FormKey.ID) + 1;
var mappings = new Dictionary<FormKey, FormKey>();
var rows = new List<object>();
foreach (var record in sourceRecords.OrderBy(r => r.FormKey.ID))
{
    var target = mergedByEdid.TryGetValue(record.EditorID!, out var existing)
        ? existing.FormKey : new FormKey(merge.ModKey, next++);
    mappings.Add(record.FormKey, target);
    rows.Add(new { type = record.GetType().Name, edid = record.EditorID,
        old = oldRecords.SingleOrDefault(r => r.EditorID == record.EditorID)?.FormKey.ToString(),
        current = record.FormKey.ToString(), merged = target.ToString() });
}
var replacements = new Dictionary<string, string> {
    ["HairKhajiitFemale33h"] = "HairKhajiitFemale33c",
    ["HairKhajiitFemale33i"] = "HairKhajiitFemale33",
    ["BrowsMaleArgonian48u"] = "BrowsMaleArgonian48zzz"
};
var obsolete = replacements.ToDictionary(p => mergedByEdid[p.Key].FormKey,
    p => mappings[sourceRecords.Single(r => r.EditorID == p.Value).FormKey]);
foreach (var record in originalMerge.EnumerateMajorRecords().Where(r => !beastEdids.Contains(r.EditorID)))
    if (record.EnumerateFormLinks().Any(link => obsolete.ContainsKey(link.FormKey)))
        throw new InvalidDataException($"Removed Beast head part has an unowned user: {record.FormKey}");
foreach (var pair in obsolete) merge.HeadParts.Remove(pair.Key);
var missingMorphs = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
    "mustache07khajiit.tri", "mustache07khajiit_chargen.tri",
    "mustache07khajiitgoate.tri", "mustache07khajiitgoate_chargen.tri",
    "whiskers2.tri", "whiskers2_chargen.tri", "FelBrows_Npc.tri", "FelBrows_Npc_chargen.tri"
};
var stripped = new List<object>();
var relocated = new List<object>();
foreach (var head in source.HeadParts)
{
    foreach (var part in head.Parts.ToArray())
    {
        var path = part.FileName?.GivenPath;
        if (path == null) continue;
        if (path.StartsWith("Saeri\\khajiit_hair\\", StringComparison.OrdinalIgnoreCase))
        {
            var replacement = "actors\\character\\reyliik do skyrim\\saeri\\" + Path.GetFileName(path.Replace('\\', '/'));
            part.FileName = replacement;
            relocated.Add(new { edid = head.EditorID, old = path, current = replacement });
            continue;
        }
        if (!missingMorphs.Contains(Path.GetFileName(path.Replace('\\', '/')))) continue;
        stripped.Add(new { edid = head.EditorID, path });
        head.Parts.Remove(part);
    }
    var key = mappings[head.FormKey];
    merge.HeadParts.Remove(key);
    merge.HeadParts.DuplicateInAsNewRecord(head, key);
}
foreach (var texture in source.TextureSets)
{
    var key = mappings[texture.FormKey];
    merge.TextureSets.Remove(key);
    merge.TextureSets.DuplicateInAsNewRecord(texture, key);
}
merge.RemapLinks(mappings);
merge.RemapLinks(obsolete);
foreach (var npc in source.Npcs) CopyFace(merge.Npcs[npc.FormKey], npc, mappings);
merge.ModHeader.Stats.NextFormID = Math.Max(merge.ModHeader.Stats.NextFormID, next);
var faceSources = source.Npcs.ToDictionary(n => n.FormKey, n => merge.Npcs[n.FormKey]);
var outputMods = new List<(SkyrimMod Before, SkyrimMod After, string Output, HashSet<FormKey> Owned)>();
var mergeOwned = sourceRecords.Where(r => r is HeadPart or TextureSet).Select(r => mappings[r.FormKey])
    .Concat(obsolete.Keys).Concat(source.Npcs.Select(n => n.FormKey)).ToHashSet();
outputMods.Add((originalMerge, merge, plan.MergeOutput, mergeOwned));
outputMods.Add((originalSource, source, plan.SourceOutput, source.HeadParts.Select(h => h.FormKey).ToHashSet()));
foreach (var plugin in plan.Plugins)
{
    var before = SkyrimMod.CreateFromBinary(plugin.Input, SkyrimRelease.SkyrimSE);
    var after = SkyrimMod.CreateFromBinary(plugin.Input, SkyrimRelease.SkyrimSE);
    var owned = new HashSet<FormKey>();
    if (plugin.Source != null)
    {
        var addon = SkyrimMod.CreateFromBinary(plugin.Source, SkyrimRelease.SkyrimSE);
        foreach (var npc in addon.Npcs)
        {
            if (!after.Npcs.TryGetValue(npc.FormKey, out var target))
                throw new InvalidDataException($"Missing addon target {after.ModKey} {npc.FormKey}");
            CopyFace(target, npc, mappings);
            owned.Add(npc.FormKey);
            faceSources[npc.FormKey] = target;
        }
    }
    else
    {
        foreach (var npc in after.Npcs)
        {
            if (!faceSources.TryGetValue(npc.FormKey, out var face)) continue;
            if (after.ModKey.Name == "Elder Souls - General Patch" && npc.FormKey != FormKey.Factory("01C195:Skyrim.esm")) continue;
            CopyFace(npc, face, mappings);
            owned.Add(npc.FormKey);
        }
    }
    outputMods.Add((before, after, plugin.Output, owned));
}
var recordDiffs = new List<object>();
var resolutions = new List<object>();
var providers = plan.Providers.ToDictionary(p => ModKey.FromNameAndExtension(Path.GetFileName(p)), p => p);
var available = new Dictionary<ModKey, ISkyrimModGetter>();
foreach (var item in outputMods) available[item.After.ModKey] = item.After;
var availableRecords = new Dictionary<ModKey, Dictionary<FormKey, IMajorRecordGetter>>();
foreach (var item in outputMods)
{
    var before = item.Before.EnumerateMajorRecords().ToDictionary(r => r.FormKey);
    var after = item.After.EnumerateMajorRecords().ToDictionary(r => r.FormKey);
    foreach (var key in before.Keys.Union(after.Keys))
    {
        before.TryGetValue(key, out var a); after.TryGetValue(key, out var b);
        if (!item.Owned.Contains(key)) continue;
        if (a != null && a.Equals(b)) continue;
        if (a is Npc an && b is Npc bn)
        {
            var restored = bn.DeepCopy();
            CopyFace(restored, an, new Dictionary<FormKey, FormKey>());
            if (!an.Equals(restored)) throw new InvalidDataException($"Non-face NPC fields changed: {key}");
        }
        recordDiffs.Add(new { plugin = item.After.ModKey.ToString(), key = key.ToString(),
            edid = b?.EditorID ?? a?.EditorID, change = a == null ? "added" : b == null ? "removed" : "changed" });
    }
    foreach (var record in after.Values.Where(r => item.Owned.Contains(r.FormKey)))
    foreach (var link in record.EnumerateFormLinks().Where(l => !l.FormKey.IsNull))
    {
        if (!available.TryGetValue(link.FormKey.ModKey, out var provider))
        {
            if (!providers.TryGetValue(link.FormKey.ModKey, out var path))
                throw new InvalidDataException($"Missing master {link.FormKey.ModKey}");
            available.Add(link.FormKey.ModKey, provider = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE));
        }
        if (!availableRecords.TryGetValue(provider.ModKey, out var index))
            availableRecords.Add(provider.ModKey, index = provider.EnumerateMajorRecords().ToDictionary(r => r.FormKey));
        if (!index.TryGetValue(link.FormKey, out var target) || !link.Type.IsInstanceOfType(target))
            throw new InvalidDataException($"Unresolved {link.Type.Name}: {item.After.ModKey} {record.FormKey} -> {link.FormKey}");
    }
    foreach (var master in item.After.ModHeader.MasterReferences)
        if (!providers.ContainsKey(master.Master) && !available.ContainsKey(master.Master))
            throw new InvalidDataException($"Missing master {item.After.ModKey}: {master.Master}");
    Directory.CreateDirectory(Path.GetDirectoryName(item.Output)!);
    item.After.BeginWrite.ToPath(item.Output).WithNoLoadOrder()
        .WithMastersListContent(MastersListContentOption.NoCheck)
        .WithMastersListOrdering(item.Before.ModHeader.MasterReferences.Select(m => m.Master)).Write();
    var written = SkyrimMod.CreateFromBinary(item.Output, SkyrimRelease.SkyrimSE);
    var expected = item.After.EnumerateMajorRecords().Where(r => item.Owned.Contains(r.FormKey)).ToDictionary(r => r.FormKey);
    foreach (var record in written.EnumerateMajorRecords().Where(r => item.Owned.Contains(r.FormKey)))
        if (!expected.Remove(record.FormKey, out var previous) || !previous.Equals(record))
            throw new InvalidDataException($"Round-trip mismatch {written.ModKey} {record.FormKey}");
    if (expected.Count != 0) throw new InvalidDataException($"Missing records after write: {written.ModKey}");
    resolutions.Add(new { plugin = written.ModKey.ToString(), records = written.EnumerateMajorRecords().Count(),
        owned = item.Owned.Select(k => k.ToString()).Order().ToArray(), masters = written.ModHeader.MasterReferences.Select(m => m.Master.ToString()).ToArray(),
        referencesResolved = true, nonFaceNpcFieldsPreserved = true, roundTripEqual = true });
}
File.WriteAllText(plan.Evidence, JsonSerializer.Serialize(new { mappings = rows,
    removed = replacements, strippedMorphs = stripped, relocatedMorphs = relocated, changes = recordDiffs, verification = resolutions,
    facegen = faceSources.Values.Select(n => new { key = n.FormKey.ToString(), edid = n.EditorID }).OrderBy(n => n.key) }, json));
Console.WriteLine($"Rebuilt {merge.ModKey}; wrote {outputMods.Count} plugins and {recordDiffs.Count} record changes");

static void CopyFace(Npc target, INpcGetter source, Dictionary<FormKey, FormKey> mapping)
{
    target.DeepCopyIn(source, new Npc.TranslationMask(false) {
        FaceMorph = true, FaceParts = true, HairColor = true, HeadParts = true,
        HeadTexture = true, TextureLighting = true, TintLayers = true, Weight = true
    });
    foreach (var part in target.HeadParts.ToArray())
    {
        if (!mapping.TryGetValue(part.FormKey, out var key)) continue;
        var index = target.HeadParts.IndexOf(part);
        target.HeadParts[index] = new FormLink<IHeadPartGetter>(key);
    }
    if (mapping.TryGetValue(target.HeadTexture.FormKey, out var texture)) target.HeadTexture.SetTo(texture);
}
record PluginPlan(string Input, string Output, string? Source);
record Plan(string OldBeast, string NewBeast, string Merge, string MergeOutput, string SourceOutput, PluginPlan[] Plugins, string[] Providers, string Evidence);
