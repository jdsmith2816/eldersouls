using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var paths = JsonSerializer.Deserialize<string[]>(File.ReadAllText(args[0]), json)!;
var known = new Dictionary<FormKey, Type>();
var slots = paths.Select((path, index) => (name: Path.GetFileName(path), index))
    .ToDictionary(row => row.name, row => row.index, StringComparer.OrdinalIgnoreCase);
foreach (var path in paths)
{
    using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    foreach (var record in mod.EnumerateMajorRecords())
        known[record.FormKey] = record.GetType();
}
var problems = new List<Problem>();
long records = 0, references = 0;
foreach (var path in paths)
{
    using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    var name = mod.ModKey.ToString();
    foreach (var master in mod.ModHeader.MasterReferences)
        if (!slots.TryGetValue(master.Master.ToString(), out var slot) || slot >= slots[name])
            problems.Add(new(name, "TES4", master.Master.ToString(), "master", "missing or loads later"));
    foreach (var record in mod.EnumerateMajorRecords())
    {
        records++;
        foreach (var link in record.EnumerateFormLinks())
        {
            if (link.FormKey.IsNull) continue;
            references++;
            if (link.FormKey.ModKey == ModKey.FromNameAndExtension("Skyrim.esm") &&
                link.FormKey.ID is 0x14 or 0x28) continue;
            if (!known.TryGetValue(link.FormKey, out var targetType))
                problems.Add(new(name, record.FormKey.ToString(), link.FormKey.ToString(), link.Type.Name, "missing record"));
            else if (!link.Type.IsAssignableFrom(targetType))
                problems.Add(new(name, record.FormKey.ToString(), link.FormKey.ToString(), link.Type.Name, "wrong record type"));
        }
    }
}
var distinct = problems.Distinct().ToArray();
File.WriteAllText(args[1], JsonSerializer.Serialize(new { plugins = paths.Length, records, references, problems = distinct }, json));
Console.WriteLine($"Audited {paths.Length} plugins, {records} records, {references} references; {distinct.Length} problems");

record Problem(string Plugin, string Record, string Target, string Type, string Reason);
