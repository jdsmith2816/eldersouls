using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Skyrim;
using Noggog;

if (args[0] == "disable-safety")
{
    DisableSafety.Run(args[1], args[2]);
    return;
}

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), json)!;
var selected = plan.Disables.Concat(plan.Navcuts).Select(r => FormKey.Factory(r.Tree)).ToHashSet();
var wantedWorlds = plan.References.Values.Select(r => FormKey.Factory(r.World!)).ToHashSet();
var wantedCells = plan.References.Values.Select(r => FormKey.Factory(r.Cell!)).ToHashSet();
var worlds = new Dictionary<FormKey, Worldspace>();
var cells = new Dictionary<FormKey, Cell>();
var references = new Dictionary<FormKey, PlacedObject>();
PlacedObject? template = null;
var worldMask = new Worldspace.TranslationMask(true) {
    TopCell = new Cell.TranslationMask(false, false), SubCells = new WorldspaceBlock.TranslationMask(false, false)
};
var cellMask = new Cell.TranslationMask(true) {
    Landscape = new Landscape.TranslationMask(false, false), NavigationMeshes = new NavigationMesh.TranslationMask(false, false),
    Persistent = false, Temporary = false
};
if (selected.Count > 0)
    foreach (var path in plan.Paths)
    {
        using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
        foreach (var world in mod.Worldspaces)
        {
            if (wantedWorlds.Contains(world.FormKey)) worlds[world.FormKey] = world.DeepCopy(worldMask);
            foreach (var cell in world.SubCells.SelectMany(b => b.Items).SelectMany(b => b.Items).Concat(world.TopCell is {} top ? [top] : []))
            {
                if (wantedCells.Contains(cell.FormKey)) cells[cell.FormKey] = cell.DeepCopy(cellMask);
                foreach (var placed in cell.Temporary.Concat(cell.Persistent).OfType<IPlacedObjectGetter>())
                {
                    if (selected.Contains(placed.FormKey)) references[placed.FormKey] = placed.DeepCopy();
                    if (plan.NavcutTemplate != null && placed.FormKey == FormKey.Factory(plan.NavcutTemplate)) template = placed.DeepCopy();
                }
            }
        }
    }
Directory.CreateDirectory(plan.Output);
if (plan.ModelBases is { Length: > 0 } || plan.TestOnlyStaticBases is { Length: > 0 })
{
    var keys = (plan.ModelBases ?? []).Select(value => FormKey.Factory(value)).ToHashSet();
    var staticKeys = (plan.TestOnlyStaticBases ?? []).Select(value => FormKey.Factory(value)).ToHashSet();
    var statics = new Dictionary<FormKey, Static>();
    var trees = new Dictionary<FormKey, Tree>();
    foreach (var path in plan.Paths)
    {
        using var source = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
        foreach (var tree in source.Trees)
            if (keys.Contains(tree.FormKey)) trees[tree.FormKey] = tree.DeepCopy();
        foreach (var item in source.Statics)
            if (staticKeys.Contains(item.FormKey)) statics[item.FormKey] = item.DeepCopy();
    }
    if (trees.Count != keys.Count) throw new InvalidDataException("Missing winning prototype TREE bases");
    if (statics.Count != staticKeys.Count) throw new InvalidDataException("Missing winning test-only STAT bases");
    var patch = new SkyrimMod(ModKey.FromNameAndExtension("Elder Souls - Model Navcuts.esp"), SkyrimRelease.SkyrimSE);
    patch.ModHeader.Flags |= SkyrimModHeader.HeaderFlag.Small;
    foreach (var tree in trees.Values)
    {
        tree.MajorRecordFlagsRaw |= 0x02000000;
        patch.Trees.Add(tree);
    }
    foreach (var item in statics.Values)
    {
        item.MajorRecordFlagsRaw |= 0x02000000;
        patch.Statics.Add(item);
    }
    var output = Path.Combine(plan.Output, patch.ModKey.ToString());
    patch.WriteToBinary(output, new BinaryWriteParameters {
        MastersListOrdering = new MastersListOrderingByLoadOrder(plan.Paths.Select(p => ModKey.FromNameAndExtension(Path.GetFileName(p))).ToArray())
    });
    using var check = SkyrimMod.CreateFromBinaryOverlay(output, SkyrimRelease.SkyrimSE);
    if (check.Trees.Count != keys.Count || check.Trees.Any(t => (t.MajorRecordFlagsRaw & 0x02000000) == 0))
        throw new InvalidDataException("Model NAVCUT base-flag round-trip failed");
    if (check.Statics.Count != staticKeys.Count || check.Statics.Any(t => (t.MajorRecordFlagsRaw & 0x02000000) == 0))
        throw new InvalidDataException("Test-only STAT obstacle-flag round-trip failed");
    Console.WriteLine($"Staged {keys.Count} TREE obstacle-flag overrides at {output}. Nothing installed.");
    return;
}
Build("Elder Souls - Tree Placement.esp", plan.Disables, false);
Build("Elder Souls - Tree Navcuts.esp", plan.Navcuts, true);

void Build(string name, Approval[] approvals, bool navcut)
{
    var patch = new SkyrimMod(ModKey.FromNameAndExtension(name), SkyrimRelease.SkyrimSE);
    var count = approvals.Length + approvals.Select(r => plan.References[r.Tree].Cell).Distinct().Count()
        + approvals.Select(r => plan.References[r.Tree].World).Distinct().Count();
    var small = !navcut || count < 4096;
    if (small) patch.ModHeader.Flags |= SkyrimModHeader.HeaderFlag.Small;
    var nextId = small ? 1u : 0x800u;
    var attached = new Dictionary<FormKey, Cell>();
    var manifest = new List<object>();
    foreach (var approval in approvals)
    {
        var key = FormKey.Factory(approval.Tree);
        if (!references.TryGetValue(key, out var source) || source.IsDeleted || (source.MajorRecordFlagsRaw & 0x800) != 0)
            throw new InvalidDataException($"No active winning tree {key}");
        var row = plan.References[approval.Tree];
        var worldKey = FormKey.Factory(row.World!);
        var cellKey = FormKey.Factory(row.Cell!);
        if (!worlds.ContainsKey(worldKey) || !cells.ContainsKey(cellKey))
            throw new InvalidDataException($"Missing world/cell metadata for {key}");
        if (!attached.TryGetValue(cellKey, out var cell))
        {
            cell = cells[cellKey].DeepCopy();
            attached[cellKey] = cell;
            if (!patch.Worldspaces.TryGetValue(worldKey, out var world))
            {
                world = worlds[worldKey].DeepCopy();
                patch.Worldspaces.Add(world);
            }
            if (cell.Grid == null)
                world.TopCell = cell;
            else
            {
                var grid = cell.Grid.Point;
                var bx = (short)Math.Floor(grid.X / 32.0);
                var by = (short)Math.Floor(grid.Y / 32.0);
                var sx = (short)Math.Floor(grid.X / 8.0);
                var sy = (short)Math.Floor(grid.Y / 8.0);
                var block = world.SubCells.FirstOrDefault(b => b.BlockNumberX == bx && b.BlockNumberY == by);
                if (block == null) world.SubCells.Add(block = new WorldspaceBlock { BlockNumberX = bx, BlockNumberY = by, GroupType = GroupTypeEnum.ExteriorCellBlock });
                var sub = block.Items.FirstOrDefault(b => b.BlockNumberX == sx && b.BlockNumberY == sy);
                if (sub == null) block.Items.Add(sub = new WorldspaceSubBlock { BlockNumberX = sx, BlockNumberY = sy, GroupType = GroupTypeEnum.ExteriorCellSubBlock });
                sub.Items.Add(cell);
            }
        }
        PlacedObject output;
        if (navcut)
        {
            if (template?.Primitive == null || template.CollisionLayer != 49)
                throw new InvalidDataException("No winning XPRM/XTRI=49 NAVCUT template. Rerun audit before staging boxes.");
            var radius = approval.Trunk.GetProperty("radius").GetDouble() * row.Scale + approval.Margin_units;
            if (!double.IsFinite(radius) || radius <= 0 || radius > 4096 || approval.Margin_units < 0)
                throw new InvalidDataException("Invalid trunk radius or navcut margin");
            output = new PlacedObject(new FormKey(patch.ModKey, nextId++), SkyrimRelease.SkyrimSE) {
                EditorID = "ES_TreeNavcut_" + key.ModKey.Name.Replace(' ', '_') + "_" + key.ID.ToString("X6"),
                Placement = source.Placement?.DeepCopy(), Primitive = template.Primitive.DeepCopy(), CollisionLayer = 49,
            };
            output.Base.SetTo(template.Base.FormKey);
            const float height = 256;
            output.Primitive.Bounds = new P3Float((float)(radius*2), (float)(radius*2), height);
            if (approval.Center is not { Length: 3 } center || output.Placement == null || center.Any(v => !double.IsFinite(v)))
                throw new InvalidDataException("NAVCUT requires a finite trunk center at terrain height");
            output.Placement.Position = new P3Float((float)center[0], (float)center[1], (float)center[2]);
            output.Placement.Rotation = new P3Float(0, 0, output.Placement.Rotation.Z);
            if (source.EnableParent != null) output.EnableParent = source.EnableParent.DeepCopy();
            manifest.Add(new { tree = approval.Tree, reference = output.FormKey.ToString(), radius, height, center, yaw = output.Placement.Rotation.Z, layer = 49 });
        }
        else
        {
            output = source.DeepCopy();
            output.MajorRecordFlagsRaw |= 0x800;
            manifest.Add(new { tree = approval.Tree, source = row.Plugin, sourceFlags = source.MajorRecordFlagsRaw, outputFlags = output.MajorRecordFlagsRaw });
        }
        if ((output.MajorRecordFlagsRaw & 0x400) != 0) cell.Persistent.Add(output);
        else cell.Temporary.Add(output);
    }
    var path = Path.Combine(plan.Output, name);
    patch.WriteToBinary(path, new BinaryWriteParameters {
        MastersListOrdering = new MastersListOrderingByLoadOrder(plan.Paths.Select(p => ModKey.FromNameAndExtension(Path.GetFileName(p))).ToArray())
    });
    using var reread = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    var actual = reread.EnumerateMajorRecords().OfType<IPlacedObjectGetter>().ToArray();
    if (actual.Length != approvals.Length || actual.Any(r => navcut ? r.CollisionLayer != 49 || r.Primitive == null : (r.MajorRecordFlagsRaw & 0x800) == 0))
        throw new InvalidDataException("Staged patch failed record readback");
    File.WriteAllText(path + ".json", JsonSerializer.Serialize(new { installed = false, count = actual.Length, records = manifest }, json));
    Console.WriteLine($"Staged {actual.Length} {(navcut ? "NAVCUT boxes" : "disable overrides")} at {path}. Nothing installed or enabled.");
}

record Plan(string[] Paths, string Output, Approval[] Disables, Approval[] Navcuts, string? NavcutTemplate, Dictionary<string, Reference> References, string[]? ModelBases = null, string[]? TestOnlyStaticBases = null);
record Approval(string Tree, bool Approved, JsonElement Trunk, double Margin_units = 16, double[]? Center = null);
record Reference(string? World, string? Cell, string Plugin, double[] Position, double[] Rotation, double Scale);
