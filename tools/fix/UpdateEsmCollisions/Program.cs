using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[1]), options)!;
var mapping = plan.Mappings.ToDictionary(row => FormKey.Factory(row.Old), row => FormKey.Factory(row.New));
var hits = new List<object>();
foreach (var plugin in plan.Plugins)
{
    using var overlay = SkyrimMod.CreateFromBinaryOverlay(plugin.Input, SkyrimRelease.SkyrimSE);
    var affected = false;
    foreach (var record in overlay.EnumerateMajorRecords())
    {
        var references = record.EnumerateFormLinks().Where(link => mapping.ContainsKey(link.FormKey)).ToArray();
        var own = mapping.ContainsKey(record.FormKey);
        if (!own && references.Length == 0) continue;
        hits.Add(new { plugin = overlay.ModKey.ToString(), record = record.FormKey.ToString(),
            type = record.GetType().Name, record.EditorID,
            references = references.Select(link => new { key = link.FormKey.ToString(), type = link.Type.Name }) });
        // A new vanilla dialogue topic legitimately has the old key. Only perks move.
        if ((own && record is IPerkGetter) || references.Any(link => link.Type == typeof(IPerkGetter)))
            affected = true;
        if (args[0] == "patch" && references.Any(link => link.Type != typeof(IPerkGetter)) && overlay.ModKey.Name.StartsWith("Forceful Tongue"))
            throw new InvalidDataException($"Ambiguous non-perk reference in {overlay.ModKey}: {record.FormKey}");
    }
    if (args[0] != "patch" || !affected) continue;
    var mod = SkyrimMod.CreateFromBinary(plugin.Input, SkyrimRelease.SkyrimSE);
    foreach (var entry in mapping)
    {
        if (!mod.Perks.TryGetValue(entry.Key, out var perk)) continue;
        mod.Perks.DuplicateInAsNewRecord(perk, entry.Value);
        mod.Perks.Remove(entry.Key);
    }
    mod.RemapLinks(mapping);
    foreach (var target in mapping.Values.Select(key => key.ModKey).Distinct())
        if (target != mod.ModKey && !mod.ModHeader.MasterReferences.Any(master => master.Master == target))
            mod.ModHeader.MasterReferences.Add(new MasterReference { Master = target });
    foreach (var perk in mod.Perks)
        if (perk.FormKey.ModKey == mod.ModKey && mod.ModHeader.Flags.HasFlag(SkyrimModHeader.HeaderFlag.Small) && perk.FormKey.ID > 0xFFF)
            throw new InvalidDataException($"Renumbering would invalidate ESL status: {perk.FormKey}");
    Directory.CreateDirectory(Path.GetDirectoryName(plugin.Output)!);
    mod.BeginWrite.ToPath(plugin.Output)
        .WithNoLoadOrder()
        .WithMastersListContent(MastersListContentOption.NoCheck)
        .WithMastersListOrdering(plan.Plugins.Select(row => ModKey.FromNameAndExtension(Path.GetFileName(row.Input))))
        .Write();
    var written = SkyrimMod.CreateFromBinary(plugin.Output, SkyrimRelease.SkyrimSE);
    var expected = mod.EnumerateMajorRecords().ToDictionary(record => record.FormKey);
    foreach (var record in written.EnumerateMajorRecords())
        if (!expected.Remove(record.FormKey, out var original) || !original.Equals(record))
            throw new InvalidDataException($"Round-trip changed record data: {mod.ModKey} {record.FormKey}");
    if (expected.Count != 0)
        throw new InvalidDataException($"Round-trip removed records from {mod.ModKey}");
    Console.WriteLine($"Patched {mod.ModKey}");
}
File.WriteAllText(args[2], JsonSerializer.Serialize(hits, options));
Console.WriteLine($"Inspected {plan.Plugins.Length} plugins; {hits.Count} records with mapped keys or links");

record Mapping(string Old, string New);
record Plugin(string Input, string Output);
record Plan(Mapping[] Mappings, Plugin[] Plugins);
