using System.Collections;
using System.Reflection;
using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), json)!;
var targets = plan.Targets?.ToHashSet(StringComparer.OrdinalIgnoreCase);
var edids = (plan.Edids ?? []).ToHashSet(StringComparer.OrdinalIgnoreCase);
using var output = new StreamWriter(args[1]);
foreach (var path in plan.Paths)
{
    using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    var count = 0;
    var excluded = Fields.ChildGroups.SelectMany(row => row.Value.Select(field => row.Key + "." + field))
        .ToDictionary(field => field, _ => 0);
    foreach (var record in mod.EnumerateMajorRecords())
    {
        if (targets != null && !targets.Contains(record.FormKey.ToString())
            && (record.EditorID == null || !edids.Contains(record.EditorID))) continue;
        if (plan.IndexOnly)
        {
            output.WriteLine(JsonSerializer.Serialize(new {
                path, plugin = mod.ModKey.ToString(), key = record.FormKey.ToString(),
                type = record.Registration.Name, edid = record.EditorID
            }, json));
            count++;
            continue;
        }
        var fields = (SortedDictionary<string, object?>)Fields.Read(record, true, excluded: excluded)!;
        fields["RecordFlags"] = (uint)record.MajorRecordFlagsRaw & ~0x00040000u;
        fields["IsDeleted"] = record.IsDeleted;
        fields["EditorID"] = record.EditorID;
        var row = new {
            path, plugin = mod.ModKey.ToString(), key = record.FormKey.ToString(),
            type = record.Registration.Name, edid = record.EditorID, fields,
            links = record.EnumerateFormLinks().Where(l => !l.FormKey.IsNull)
                .Select(l => l.FormKey.ToString()).Distinct().Order().ToArray()
        };
        output.WriteLine(JsonSerializer.Serialize(row, json));
        count++;
    }
    output.WriteLine(JsonSerializer.Serialize(new {
        path, plugin = mod.ModKey.ToString(), header = true, count, excluded_child_groups = excluded,
        masters = mod.ModHeader.MasterReferences.Select(m => m.Master.ToString()).ToArray()
    }, json));
    output.Flush();
    Console.WriteLine($"{path}: {count} records");
}

record Plan(string[] Paths, string[]? Targets, string[]? Edids, bool IndexOnly = false);

static class Fields
{
    static readonly Dictionary<Type, PropertyInfo[]> Cache = new();
    public static readonly Dictionary<string, string[]> ChildGroups = new(StringComparer.Ordinal) {
        ["Cell"] = ["Persistent", "Temporary"],
        ["Worldspace"] = ["SubCells", "SubCellsUnknown"],
        ["DialogTopic"] = ["Responses"]
    };
    static readonly HashSet<string> Skip = new(StringComparer.Ordinal) {
        "FormKey", "FormVersion", "Version2", "VersionControl", "Timestamp",
        "Registration", "StaticRegistration", "BinaryWriteTranslator", "BinaryReadTranslator",
        "IsCompressed", "IsModified", "IsGroup", "Group", "ContainedFormLinks", "FormLinks",
        "MajorFlags", "SkyrimMajorRecordFlags", "Fluff"
    };

    public static object? Read(object? value, bool root = false, int depth = 0, Dictionary<string, int>? excluded = null)
    {
        if (value == null) return null;
        if (depth > 40) throw new InvalidDataException($"Typed field recursion exceeded at {value.GetType()}");
        if (value is IFormLinkGetter link) return new Dictionary<string, object?> { ["$form"] = link.FormKey.ToString() };
        if (value is FormKey key) return new Dictionary<string, object?> { ["$form"] = key.ToString() };
        if (value is ModKey mod) return mod.ToString();
        if (value is Type reflectedType) return reflectedType.FullName;
        if (value is IMajorRecordGetter major && !root)
            return new Dictionary<string, object?> { ["$record"] = major.FormKey.ToString() };
        var type = value.GetType();
        if (value is Noggog.Percent percent) return percent.Value;
        if (type.Namespace == "Noggog" && (type.Name.StartsWith("P2") || type.Name.StartsWith("P3")))
            return type.GetProperties().Where(p => p.Name is "X" or "Y" or "Z")
                .ToDictionary(p => p.Name, p => Read(p.GetValue(value), depth: depth + 1));
        if (value is string || type.IsPrimitive || value is decimal) return value;
        if (type.IsEnum) return Convert.ToInt64(value);
        if (value is IEnumerable<byte> bytes)
            return new Dictionary<string, object?> { ["$bytes"] = Convert.ToBase64String(bytes.ToArray()) };
        if (value is IEnumerable enumerable)
        {
            var items = new List<object?>();
            foreach (var item in enumerable) items.Add(Read(item, depth: depth + 1));
            return items;
        }
        if (type.Namespace?.StartsWith("Mutagen.Bethesda.Strings") == true)
            return value.ToString();
        if (!Cache.TryGetValue(type, out var properties))
        {
            var interfaces = type.GetInterfaces().Where(t =>
                t.Namespace == "Mutagen.Bethesda.Skyrim" && t.Name.EndsWith("Getter")
                && t.Name != "IConditionParametersGetter").ToArray();
            var candidates = interfaces.Length > 0
                ? interfaces.SelectMany(t => t.GetProperties())
                : type.GetProperties(BindingFlags.Public | BindingFlags.Instance).AsEnumerable();
            properties = candidates.Where(p => p.CanRead && p.GetIndexParameters().Length == 0
                && !Skip.Contains(p.Name) && !p.Name.Contains("Unused")
                && !p.Name.EndsWith("Timestamp") && !p.Name.EndsWith("UnknownGroupData"))
                .GroupBy(p => p.Name).Select(g => g.First()).OrderBy(p => p.Name).ToArray();
            Cache.Add(type, properties);
        }
        var result = new SortedDictionary<string, object?>();
        foreach (var property in properties)
        {
            if (root && value is IMajorRecordGetter parent
                && ChildGroups.TryGetValue(parent.Registration.Name, out var groups) && groups.Contains(property.Name))
            {
                excluded![parent.Registration.Name + "." + property.Name]++;
                continue;
            }
            try { result[property.Name] = Read(property.GetValue(value), depth: depth + 1); }
            catch (Exception e) { throw new InvalidDataException($"Cannot read {type.Name}.{property.Name}", e); }
        }
        if (result.Count == 0) throw new InvalidDataException($"No typed fields for {type}");
        return result;
    }
}
