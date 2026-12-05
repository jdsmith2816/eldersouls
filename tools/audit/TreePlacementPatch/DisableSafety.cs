using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Skyrim;

static class DisableSafety
{
    public static void Run(string input, string output)
    {
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
        var request = JsonSerializer.Deserialize<SafetyRequest>(File.ReadAllText(input), options)!;
        var targets = request.References.Select(value => FormKey.Factory(value)).ToHashSet();
        var facts = new Dictionary<FormKey, SafetyFact>();
        var dependencies = new Dictionary<FormKey, (string Reason, string Type, FormKey[] Targets)>();
        var scriptedBases = new Dictionary<FormKey, bool>();
        var formLists = new HashSet<FormKey>();
        foreach (var path in request.Paths)
        {
            if (Path.GetFileName(path).Equals("DynDOLOD.esp", StringComparison.OrdinalIgnoreCase)) continue;
            using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
            foreach (var list in mod.FormLists) formLists.Add(list.FormKey);
        }
        var tracked = targets.Concat(formLists).ToHashSet();
        foreach (var path in request.Paths)
        {
            if (Path.GetFileName(path).Equals("DynDOLOD.esp", StringComparison.OrdinalIgnoreCase)) continue;
            using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
            foreach (var record in mod.EnumerateMajorRecords())
            {
                if (record is ICellGetter or IWorldspaceGetter) continue;
                var scripts = record is IHaveVirtualMachineAdapterGetter holder && holder.VirtualMachineAdapter?.Scripts.Count > 0;
                if (!record.IsDeleted && scripts) scriptedBases[record.FormKey] = true;
                else scriptedBases.Remove(record.FormKey);
                var links = record.IsDeleted ? [] : record.EnumerateFormLinks()
                    .Select(link => link.FormKey).Where(key => tracked.Contains(key) && key != record.FormKey).Distinct().ToArray();
                if (links.Length > 0 || dependencies.ContainsKey(record.FormKey))
                    dependencies[record.FormKey] = (record is IQuestGetter ? "used by a quest" : "other objects depend on it", record.GetType().Name, links);
                if (targets.Contains(record.FormKey) && record is IPlacedObjectGetter placed)
                    facts[record.FormKey] = new SafetyFact(placed.Base.FormKey, placed.MajorRecordFlagsRaw,
                        placed.EnableParent != null, scripts);
            }
        }
        var readLists = dependencies.Where(pair => !formLists.Contains(pair.Key))
            .SelectMany(pair => pair.Value.Targets).Where(formLists.Contains).ToHashSet();
        foreach (var value in request.ExternalReaders?.Keys.AsEnumerable() ?? Enumerable.Empty<string>())
            readLists.Add(FormKey.Factory(value));
        var pending = new Queue<FormKey>(readLists);
        while (pending.TryDequeue(out var source))
            if (dependencies.TryGetValue(source, out var list))
                foreach (var linked in list.Targets)
                    if (formLists.Contains(linked) && readLists.Add(linked)) pending.Enqueue(linked);
        foreach (var list in formLists.Where(key => !readLists.Contains(key))) dependencies.Remove(list);
        var reasons = targets.ToDictionary(key => key, _ => new List<string>());
        foreach (var dependency in dependencies.Values)
            foreach (var target in dependency.Targets)
                if (reasons.TryGetValue(target, out var found)) found.Add(dependency.Reason);
        foreach (var target in targets)
        {
            if (!facts.TryGetValue(target, out var fact)) { reasons[target].Add("source reference is missing"); continue; }
            if ((fact.Flags & 0x20) != 0 || (fact.Flags & 0x800) != 0) reasons[target].Add("already deleted or disabled");
            if ((fact.Flags & 0x400) != 0) reasons[target].Add("persistent reference");
            if (fact.EnableParent) reasons[target].Add("has an enable parent");
            if (fact.Scripts || scriptedBases.GetValueOrDefault(fact.Base)) reasons[target].Add("has scripts");
            if (target.ModKey.FileName.String.Equals("DynDOLOD.esp", StringComparison.OrdinalIgnoreCase)) reasons[target].Add("generated DynDOLOD output");
        }
        var result = reasons.ToDictionary(pair => pair.Key.ToString(), pair => pair.Value.Distinct().Order().ToArray());
        File.WriteAllText(output, JsonSerializer.Serialize(result, options));
        File.WriteAllText(output + ".links.json", JsonSerializer.Serialize(dependencies
            .Where(pair => pair.Value.Targets.Length > 0)
            .Select(pair => new { source = pair.Key.ToString(), type = pair.Value.Type, reason = pair.Value.Reason,
                targets = pair.Value.Targets.Select(key => key.ToString()).ToArray() }), options));
        Console.WriteLine($"Checked disable safety for {targets.Count} references; {result.Count(pair => pair.Value.Length > 0)} blocked.");
    }

    record SafetyRequest(string[] Paths, string[] References, Dictionary<string, string[]>? ExternalReaders = null);
    record SafetyFact(FormKey Base, int Flags, bool EnableParent, bool Scripts);
}
