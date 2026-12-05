using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), json)!;
var targets = plan.Targets.ToHashSet(StringComparer.OrdinalIgnoreCase);
using var output = new StreamWriter(args[1]);
foreach (var path in plan.Paths)
{
    using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    foreach (var record in mod.EnumerateMajorRecords())
    {
        if (!targets.Contains(record.FormKey.ToString())) continue;
        var links = record.EnumerateFormLinks().Where(link => !link.FormKey.IsNull)
            .Select(link => new { key = link.FormKey.ToString(), expected = link.Type.Name })
            .Distinct().ToArray();
        output.WriteLine(JsonSerializer.Serialize(new {
            path, key = record.FormKey.ToString(), type = record.Registration.Name, links
        }, json));
    }
    output.Flush();
}

record Plan(string[] Paths, string[] Targets);
