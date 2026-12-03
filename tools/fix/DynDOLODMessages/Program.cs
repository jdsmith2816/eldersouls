using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;
using Noggog;
using Noggog.StructuredStrings;

// inspect <request.json> <out.json>: dump the requested records and where placed references sit.
// cells <request.json> <out.json>: list the plugins, in the given order, that define each worldspace cell.
// patch <plan.json> <out.json>: apply the planned edits to each input plugin, write it to its output,
// then reopen the output and compare every record with the intended result and with the input.
var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };

if (args[0] == "inspect")
{
    var request = JsonSerializer.Deserialize<InspectRequest[]>(File.ReadAllText(args[1]), options)!;
    var output = new List<object>();
    foreach (var plugin in request)
    {
        using var mod = SkyrimMod.CreateFromBinaryOverlay(plugin.Plugin, SkyrimRelease.SkyrimSE);
        var wanted = plugin.Keys.Select(k => FormKey.Factory(k)).ToHashSet();
        var places = Placements(mod).Where(row => wanted.Contains(row.Placed.FormKey)).ToDictionary(row => row.Placed.FormKey);
        var cells = wanted.Count == 0 ? new Dictionary<FormKey, Site>() :
            Cells(mod).Where(row => wanted.Contains(row.Cell.FormKey)).ToDictionary(row => row.Cell.FormKey, row => row);
        foreach (var record in mod.EnumerateMajorRecords().Where(record => wanted.Contains(record.FormKey)))
        {
            places.TryGetValue(record.FormKey, out var place);
            cells.TryGetValue(record.FormKey, out var cellPlace);
            var site = place ?? cellPlace;
            output.Add(new
            {
                plugin = mod.ModKey.FileName.String, key = record.FormKey.ToString(), type = record.GetType().Name,
                record.EditorID, flags = record.MajorRecordFlagsRaw, deleted = record.IsDeleted,
                cell = site is null ? null : new
                {
                    key = site.Cell.FormKey.ToString(), site.Cell.EditorID, x = site.Cell.Grid?.Point.X, y = site.Cell.Grid?.Point.Y,
                    world = site.World?.FormKey.ToString(), list = site.List,
                },
                scripts = (record as IHaveVirtualMachineAdapterGetter)?.VirtualMachineAdapter?.Scripts.Select(s => new
                {
                    s.Name,
                    properties = s.Properties.Select(p => new { p.Name, kind = p.GetType().Name,
                        value = p is IScriptObjectPropertyGetter o ? o.Object.FormKey.ToString() : null }),
                }),
                dump = Dump(record),
            });
        }
        output.Add(new { plugin = mod.ModKey.FileName.String, masters = mod.ModHeader.MasterReferences.Select(m => m.Master.FileName.String),
            headerFlags = (int)mod.ModHeader.Flags, records = mod.EnumerateMajorRecords().Count(),
            largeReferences = mod.Worldspaces.SelectMany(w => w.LargeReferences.SelectMany(g => g.References
                .Where(r => wanted.Contains(r.Reference.FormKey))
                .Select(r => new { world = w.FormKey.ToString(), key = r.Reference.FormKey.ToString(), x = r.Position.X, y = r.Position.Y }))) });
    }
    File.WriteAllText(args[2], JsonSerializer.Serialize(output, options));
    return;
}

if (args[0] == "cells")
{
    // For each worldspace grid query, list every plugin (in the given load order) that defines that cell.
    var request = JsonSerializer.Deserialize<CellsRequest>(File.ReadAllText(args[1]), options)!;
    var answers = request.Queries.Select(q => new { q.World, q.X, q.Y, owners = new List<object>() }).ToArray();
    foreach (var path in request.Plugins)
    {
        using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
        foreach (var answer in answers)
        {
            var world = mod.Worldspaces.FirstOrDefault(w => w.FormKey == FormKey.Factory(answer.World));
            if (world is null) continue;
            if (FindCell(world, answer.X, answer.Y) is { } cell)
                answer.owners.Add(new { plugin = mod.ModKey.FileName.String, path, cell = cell.FormKey.ToString(),
                    masters = mod.ModHeader.MasterReferences.Select(m => m.Master.FileName.String) });
        }
    }
    File.WriteAllText(args[2], JsonSerializer.Serialize(answers, options));
    return;
}

if (args[0] != "patch")
    throw new ArgumentException("Usage: inspect|cells|patch <in.json> <out.json>");

var plan = JsonSerializer.Deserialize<PatchPlan>(File.ReadAllText(args[1]), options)!;
var results = new List<object>();
foreach (var plugin in plan.Plugins)
{
    var mod = SkyrimMod.CreateFromBinary(plugin.Input, SkyrimRelease.SkyrimSE);
    using var original = SkyrimMod.CreateFromBinaryOverlay(plugin.Input, SkyrimRelease.SkyrimSE);
    var expected = new Dictionary<FormKey, Func<IMajorRecordGetter, IMajorRecordGetter, bool>>();
    var expectedParents = new Dictionary<FormKey, (FormKey World, int X, int Y)>();
    var removed = new HashSet<FormKey>();
    foreach (var edit in plugin.Edits)
    {
        var key = FormKey.Factory(edit.Record);
        switch (edit.Op)
        {
            case "removeEmptyDeleted":
            {
                // A deleted reference that kept no base or position cannot be undeleted; the plugin's own
                // record is removed instead, as dyndolod.info allows for unreferenced deleted references.
                if (key.ModKey != mod.ModKey) throw new InvalidDataException($"{key} is not {mod.ModKey}'s own record");
                var (_, cell, placed, list) = FindPlaced(mod, key);
                var reference = placed as PlacedObject ?? throw new InvalidDataException($"{key} is not a placed object");
                if (!reference.IsDeleted || !reference.Base.IsNull || reference.Placement is not null)
                    throw new InvalidDataException($"{key} is not an empty deleted reference");
                (list == "Temporary" ? cell.Temporary : cell.Persistent).Remove(placed);
                removed.Add(key);
                break;
            }
            case "moveToCell":
            {
                var world = mod.Worldspaces.TryGetValue(FormKey.Factory(edit.World!), out var found) ? found
                    : throw new InvalidDataException($"{mod.ModKey} does not contain {edit.World}");
                var (_, cell, placed, list) = FindPlaced(mod, key);
                if (list != "Temporary") throw new InvalidDataException($"{key} is not a temporary reference");
                var target = FindCell(world, edit.X, edit.Y) ?? throw new InvalidDataException($"{mod.ModKey} has no cell {edit.X},{edit.Y} for {key}");
                if (ReferenceEquals(target, cell)) throw new InvalidDataException($"{key} already sits in {edit.X},{edit.Y}");
                cell.Temporary.Remove(placed);
                target.Temporary.Add(placed);
                expectedParents[key] = (world.FormKey, edit.X, edit.Y);
                expected[key] = (before, after) => before.Equals(after);
                break;
            }
            case "removeProperty":
            case "removeScript":
            {
                var record = mod.EnumerateMajorRecords().First(r => r.FormKey == key);
                var vmad = (record as IHaveVirtualMachineAdapter)?.VirtualMachineAdapter ?? throw new InvalidDataException($"{key} has no scripts");
                var script = vmad.Scripts.Single(s => s.Name.Equals(edit.Script, StringComparison.OrdinalIgnoreCase));
                if (edit.Op == "removeScript")
                    vmad.Scripts.Remove(script);
                else if (script.Properties.RemoveAll(p => p.Name.Equals(edit.Property, StringComparison.OrdinalIgnoreCase)) != 1)
                    throw new InvalidDataException($"{key} {edit.Script} lacks property {edit.Property}");
                if (vmad.Scripts.Count == 0 && record is IHaveVirtualMachineAdapter holder && vmad.GetType() == typeof(VirtualMachineAdapter))
                    holder.GetType().GetProperty("VirtualMachineAdapter")!.SetValue(holder, null);
                var edits = plugin.Edits.Where(e => (e.Op == "removeProperty" || e.Op == "removeScript") && FormKey.Factory(e.Record) == key).ToArray();
                expected[key] = (before, after) =>
                {
                    var copy = (IMajorRecord)before.DeepCopy();
                    var adapter = ((IHaveVirtualMachineAdapter)copy).VirtualMachineAdapter!;
                    foreach (var e in edits)
                    {
                        var s = adapter.Scripts.Single(x => x.Name.Equals(e.Script, StringComparison.OrdinalIgnoreCase));
                        if (e.Op == "removeScript") adapter.Scripts.Remove(s);
                        else s.Properties.RemoveAll(p => p.Name.Equals(e.Property, StringComparison.OrdinalIgnoreCase));
                    }
                    if (adapter.Scripts.Count == 0 && adapter.GetType() == typeof(VirtualMachineAdapter))
                        copy.GetType().GetProperty("VirtualMachineAdapter")!.SetValue(copy, null);
                    return copy.Equals(after);
                };
                break;
            }
            default:
                throw new InvalidDataException($"Unknown edit {edit.Op}");
        }
    }
    Directory.CreateDirectory(Path.GetDirectoryName(plugin.Output)!);
    mod.BeginWrite.ToPath(plugin.Output)
        .WithNoLoadOrder()
        .WithMastersListContent(MastersListContentOption.NoCheck)
        .WithMastersListOrdering(original.ModHeader.MasterReferences.Select(m => m.Master))
        .Write();

    // Reopen the written file. It must equal the edited model, and differ from the input only by the plan.
    using var written = SkyrimMod.CreateFromBinaryOverlay(plugin.Output, SkyrimRelease.SkyrimSE);
    var intended = mod.EnumerateMajorRecords().ToDictionary(record => record.FormKey);
    var before = original.EnumerateMajorRecords().ToDictionary(record => record.FormKey);
    var seen = new HashSet<FormKey>();
    foreach (var record in written.EnumerateMajorRecords())
    {
        if (!seen.Add(record.FormKey)) throw new InvalidDataException($"Duplicate record in output: {record.FormKey}");
        if (!intended.TryGetValue(record.FormKey, out var model) || !model.Equals(record))
            throw new InvalidDataException($"Round-trip changed record data: {mod.ModKey} {record.FormKey}");
        if (before.TryGetValue(record.FormKey, out var old))
        {
            var ok = expected.TryGetValue(record.FormKey, out var check) ? check(old, record) : (record is ICellGetter c && old is ICellGetter o ? SameCell(o, c) : old.Equals(record));
            if (!ok) throw new InvalidDataException($"Unplanned change: {mod.ModKey} {record.FormKey}");
        }
        else
            throw new InvalidDataException($"Unplanned new record: {mod.ModKey} {record.FormKey}");
    }
    if (seen.Count != intended.Count || before.Keys.Any(k => !seen.Contains(k) && !removed.Contains(k)) || removed.Any(seen.Contains))
        throw new InvalidDataException($"Round-trip removed records from {mod.ModKey}");
    foreach (var (key, (worldKey, x, y)) in expectedParents)
    {
        var site = Placements(written).Single(row => row.Placed.FormKey == key);
        if (site.World?.FormKey != worldKey || site.Cell.Grid?.Point.X != x || site.Cell.Grid?.Point.Y != y || site.List != "Temporary")
            throw new InvalidDataException($"{key} did not land in {x},{y}");
    }
    if (!written.ModHeader.MasterReferences.Select(m => m.Master).SequenceEqual(original.ModHeader.MasterReferences.Select(m => m.Master)))
        throw new InvalidDataException($"Master list changed: {mod.ModKey}");
    if (written.ModHeader.Flags != original.ModHeader.Flags)
        throw new InvalidDataException($"Header flags changed: {mod.ModKey}");
    results.Add(new { plugin = mod.ModKey.FileName.String, recordsBefore = before.Count, recordsAfter = seen.Count,
        removed = removed.Select(k => k.ToString()), headerFlags = (int)written.ModHeader.Flags,
        masters = written.ModHeader.MasterReferences.Select(m => m.Master.FileName.String), edits = plugin.Edits.Length });
    Console.WriteLine($"Verified {mod.ModKey}: {plugin.Edits.Length} edits, {before.Count} -> {seen.Count} records");
}
File.WriteAllText(args[2], JsonSerializer.Serialize(results, options));

// Cells compare without their child lists: a moved reference changes those lists on purpose,
// and the moved references themselves are checked by key and parent above.
static bool SameCell(ICellGetter before, ICellGetter after)
{
    var a = before.DeepCopy(); var b = after.DeepCopy();
    foreach (var cell in new[] { a, b }) { cell.Temporary.Clear(); cell.Persistent.Clear(); }
    return a.Equals(b);
}

static string Dump(IMajorRecordGetter record)
{
    var sb = new StructuredStringBuilder();
    ((IPrintable)record.DeepCopy()).Print(sb);
    return sb.ToString();
}

static IEnumerable<Site> Placements(ISkyrimModGetter mod)
{
    foreach (var row in Cells(mod))
    {
        foreach (var placed in row.Cell.Persistent) yield return row with { Placed = placed, List = "Persistent" };
        foreach (var placed in row.Cell.Temporary) yield return row with { Placed = placed, List = "Temporary" };
    }
}

static IEnumerable<Site> Cells(ISkyrimModGetter mod)
{
    foreach (var world in mod.Worldspaces)
    {
        if (world.TopCell is { } top) yield return new Site(world, top, top, "Cell");
        foreach (var block in world.SubCells)
            foreach (var sub in block.Items)
                foreach (var cell in sub.Items)
                    yield return new Site(world, cell, cell, "Cell");
    }
    foreach (var block in mod.Cells)
        foreach (var sub in block.SubBlocks)
            foreach (var cell in sub.Cells)
                yield return new Site(null, cell, cell, "Cell");
}

static (Worldspace World, Cell Cell, IPlaced Placed, string List) FindPlaced(SkyrimMod mod, FormKey key)
{
    foreach (var world in mod.Worldspaces)
    {
        var cells = world.SubCells.SelectMany(b => b.Items).SelectMany(s => s.Items).ToList();
        if (world.TopCell is { } top) cells.Insert(0, top);
        foreach (var cell in cells)
        {
            if (cell.Temporary.FirstOrDefault(p => p.FormKey == key) is { } t) return (world, cell, t, "Temporary");
            if (cell.Persistent.FirstOrDefault(p => p.FormKey == key) is { } p) return (world, cell, p, "Persistent");
        }
    }
    throw new InvalidDataException($"{mod.ModKey} has no worldspace reference {key}");
}

static Cell? FindCell(IWorldspaceGetter world, int x, int y)
{
    foreach (var block in world.SubCells)
        foreach (var sub in block.Items)
            foreach (var cell in sub.Items)
                if (cell.Grid?.Point.X == x && cell.Grid?.Point.Y == y)
                    return cell as Cell ?? cell.DeepCopy();
    return null;
}

record Site(IWorldspaceGetter? World, ICellGetter Cell, IMajorRecordGetter Placed, string List);
record InspectRequest(string Plugin, string[] Keys);
record CellQuery(string World, int X, int Y);
record CellsRequest(string[] Plugins, CellQuery[] Queries);
record Edit(string Op, string Record, string? Script, string? Property, string? World, int X, int Y);
record PluginPlan(string Name, string Input, string Output, Edit[] Edits);
record PatchPlan(PluginPlan[] Plugins);
