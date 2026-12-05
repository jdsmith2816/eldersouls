using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Skyrim;
using Noggog;

static class LandscapePatch
{
    public static void Build(string planPath, string outputPath)
    {
        var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
        var plan = JsonSerializer.Deserialize<PatchPlan>(File.ReadAllText(planPath), json)!;
        if (plan.Operations.Length == 0) throw new InvalidDataException("A patch needs explicit operations and an area-owning source side.");
        if (plan.Operations.GroupBy(o => o.TargetCell).Any(group => group.Select(o => o.Mode).Distinct().Count() > 1))
            throw new InvalidDataException("Do not mix vanilla forwards and edge matches on one CELL.");
        var keys = plan.Operations.SelectMany(o => new[] { o.TargetCell, o.SourceCell }).Select(key => FormKey.Factory(key)).ToHashSet();
        var worlds = new Dictionary<FormKey, Worldspace>();
        var cells = new Dictionary<FormKey, Cell>();
        var lands = new Dictionary<FormKey, Landscape>();
        var selected = new Dictionary<(FormKey Cell, string Plugin), Landscape>();
        var cellWorlds = new Dictionary<FormKey, FormKey>();
        var worldMask = new Worldspace.TranslationMask(true) {
            TopCell = new Cell.TranslationMask(false, false), SubCells = new WorldspaceBlock.TranslationMask(false, false)
        };
        var cellMask = new Cell.TranslationMask(true) {
            Landscape = new Landscape.TranslationMask(false, false),
            NavigationMeshes = new NavigationMesh.TranslationMask(false, false), Persistent = false, Temporary = false
        };
        foreach (var path in plan.Paths)
        {
            using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
            foreach (var world in mod.Worldspaces)
            {
                if (plan.Operations.Any(o => FormKey.Factory(o.World) == world.FormKey))
                    worlds[world.FormKey] = world.DeepCopy(worldMask);
                foreach (var cell in world.SubCells.SelectMany(b => b.Items).SelectMany(b => b.Items))
                {
                    if (!keys.Contains(cell.FormKey)) continue;
                    cells[cell.FormKey] = cell.DeepCopy(cellMask);
                    cellWorlds[cell.FormKey] = world.FormKey;
                    if (cell.Landscape is not { } terrain) continue;
                    var copy = terrain.DeepCopy();
                    lands[cell.FormKey] = copy;
                    selected[(cell.FormKey, mod.ModKey.ToString().ToLowerInvariant())] = copy;
                }
            }
        }
        var changed = new Dictionary<FormKey, Landscape>();
        var assigned = new Dictionary<(FormKey Cell, int X, int Y), double>();
        foreach (var operation in plan.Operations)
        {
            var world = FormKey.Factory(operation.World);
            var target = FormKey.Factory(operation.TargetCell);
            var source = FormKey.Factory(operation.SourceCell);
            if (!worlds.TryGetValue(world, out var metadata) || metadata.IsDeleted || metadata.Flags.HasFlag(Worldspace.Flag.NoLandscape))
                throw new InvalidDataException($"No terrain world {operation.World}");
            if (metadata.Parent?.Flags.HasFlag(WorldspaceParent.Flag.UseLandData) == true)
                throw new InvalidDataException("Patch the parent world that owns UseLandData terrain, not its child.");
            if (!cells.TryGetValue(target, out var cell) || cell.IsDeleted || cell.Grid == null || cellWorlds[target] != world)
                throw new InvalidDataException($"Invalid target CELL {target}");
            if (!lands.TryGetValue(target, out var original) || original.IsDeleted)
                throw new InvalidDataException($"Target {target} has no winning LAND");
            var authority = operation.SourcePlugin is { Length: > 0 } plugin
                ? selected.GetValueOrDefault((source, plugin.ToLowerInvariant()))
                : lands.GetValueOrDefault(source);
            if (authority == null || authority.IsDeleted) throw new InvalidDataException($"No source LAND for {source}");
            if (operation.Mode == "vanilla")
            {
                if (source != target || operation.SourcePlugin is not ("Skyrim.esm" or "Update.esm" or "Dawnguard.esm" or "HearthFires.esm" or "Dragonborn.esm"))
                    throw new InvalidDataException("Vanilla forwarding requires the same CELL and an explicit official source plugin.");
                if (authority.FormKey != original.FormKey)
                    throw new InvalidDataException("A vanilla forward cannot replace the LAND FormKey.");
                if (changed.ContainsKey(target)) throw new InvalidDataException("Do not mix a vanilla forward with another operation on the same CELL.");
                changed[target] = authority.DeepCopy();
                continue;
            }
            if (operation.Mode is not ("edge" or "corner")) throw new InvalidDataException("Patch mode must be edge, corner or vanilla.");
            if (cellWorlds.GetValueOrDefault(source) != world || !cells.TryGetValue(source, out var sourceCell) || sourceCell.Grid == null)
                throw new InvalidDataException("Edge authority must be a CELL in the same world.");
            var targetPoints = Edge(operation.TargetEdge);
            var sourcePoints = Edge(operation.SourceEdge);
            var expectedPoints = operation.Mode == "corner" ? 1 : 33;
            if (targetPoints.Length != expectedPoints || sourcePoints.Length != expectedPoints)
                throw new InvalidDataException("Edge operations need cardinal edges; corner operations need diagonal corner names.");
            var t = cell.Grid.Point;
            var s = sourceCell.Grid.Point;
            for (var i = 0; i < targetPoints.Length; i++)
                if (t.X * 32 + targetPoints[i].X != s.X * 32 + sourcePoints[i].X ||
                    t.Y * 32 + targetPoints[i].Y != s.Y * 32 + sourcePoints[i].Y)
                    throw new InvalidDataException("Source and target must describe the same shared edge or corner.");
            if (!changed.TryGetValue(target, out var terrain)) changed[target] = terrain = original.DeepCopy();
            var heights = Decode(terrain);
            var sourceHeights = Decode(authority);
            for (var i = 0; i < targetPoints.Length; i++)
            {
                var (x, y) = targetPoints[i];
                var (sx, sy) = sourcePoints[i];
                var value = sourceHeights[sx, sy];
                if (assigned.TryGetValue((target, x, y), out var previous) && Math.Abs(previous - value) > 0.0001)
                    throw new InvalidDataException("Selected edges disagree at a shared corner. Choose one consistent owner.");
                assigned[(target, x, y)] = value;
                heights[x, y] = value;
                if (terrain.VertexNormals != null && authority.VertexNormals != null)
                    terrain.VertexNormals[x, y] = authority.VertexNormals[sx, sy];
                if (terrain.VertexColors != null && authority.VertexColors != null)
                    terrain.VertexColors[x, y] = authority.VertexColors[sx, sy];
            }
            Encode(terrain, heights);
        }
        var patch = new SkyrimMod(ModKey.FromNameAndExtension(Path.GetFileName(outputPath)), SkyrimRelease.SkyrimSE);
        patch.ModHeader.Flags |= SkyrimModHeader.HeaderFlag.Small;
        foreach (var (key, terrain) in changed)
        {
            var worldKey = cellWorlds[key];
            if (!patch.Worldspaces.TryGetValue(worldKey, out var world))
            {
                world = worlds[worldKey];
                patch.Worldspaces.Add(world);
            }
            var cell = cells[key];
            cell.Landscape = terrain;
            var grid = cell.Grid!.Point;
            var blockX = (short)Math.Floor(grid.X / 32.0);
            var blockY = (short)Math.Floor(grid.Y / 32.0);
            var subX = (short)Math.Floor(grid.X / 8.0);
            var subY = (short)Math.Floor(grid.Y / 8.0);
            var block = world.SubCells.FirstOrDefault(b => b.BlockNumberX == blockX && b.BlockNumberY == blockY);
            if (block == null) world.SubCells.Add(block = new WorldspaceBlock { BlockNumberX = blockX, BlockNumberY = blockY, GroupType = GroupTypeEnum.ExteriorCellBlock });
            var sub = block.Items.FirstOrDefault(b => b.BlockNumberX == subX && b.BlockNumberY == subY);
            if (sub == null) block.Items.Add(sub = new WorldspaceSubBlock { BlockNumberX = subX, BlockNumberY = subY, GroupType = GroupTypeEnum.ExteriorCellSubBlock });
            sub.Items.Add(cell);
        }
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outputPath))!);
        patch.WriteToBinary(outputPath, new BinaryWriteParameters {
            MastersListOrdering = new MastersListOrderingByLoadOrder(plan.Paths.Select(p => ModKey.FromNameAndExtension(Path.GetFileName(p))).ToArray())
        });
        Console.WriteLine($"Staged {changed.Count} LAND overrides at {outputPath}. Nothing installed. Edge operations preserve interior terrain and texture layers and match the authority's boundary normals and colors where present.");
    }

    static (int X, int Y)[] Edge(string? name) => name switch {
        "W" => Enumerable.Range(0, 33).Select(i => (0, i)).ToArray(),
        "E" => Enumerable.Range(0, 33).Select(i => (32, i)).ToArray(),
        "S" => Enumerable.Range(0, 33).Select(i => (i, 0)).ToArray(),
        "N" => Enumerable.Range(0, 33).Select(i => (i, 32)).ToArray(),
        "SW" => new[] { (0, 0) },
        "SE" => new[] { (32, 0) },
        "NW" => new[] { (0, 32) },
        "NE" => new[] { (32, 32) },
        _ => throw new InvalidDataException("Select a cardinal edge or a diagonal corner.")
    };

    static double[,] Decode(ILandscapeGetter terrain)
    {
        var map = terrain.VertexHeightMap ?? throw new InvalidDataException("Source and target need VHGT.");
        var result = new double[33, 33];
        double row = map.Offset;
        for (var y = 0; y < 33; y++)
        {
            row += unchecked((sbyte)map.HeightMap[0, y]);
            var height = row;
            for (var x = 0; x < 33; x++)
            {
                if (x > 0) height += unchecked((sbyte)map.HeightMap[x, y]);
                result[x, y] = height * 8;
            }
        }
        return result;
    }

    static void Encode(Landscape terrain, double[,] heights)
    {
        var map = terrain.VertexHeightMap!;
        map.Offset = (float)(heights[0, 0] / 8);
        for (var y = 0; y < 33; y++)
            for (var x = 0; x < 33; x++)
            {
                var predecessor = x > 0 ? heights[x - 1, y] : y > 0 ? heights[0, y - 1] : heights[0, 0];
                var delta = (heights[x, y] - predecessor) / 8;
                if (Math.Abs(delta - Math.Round(delta)) > 0.0001 || delta < -128 || delta > 127)
                    throw new InvalidDataException("Edge cannot be represented by signed-byte VHGT without smoothing or quantization; no plugin was written.");
                map.HeightMap[x, y] = unchecked((byte)(sbyte)Math.Round(delta));
            }
    }

    record PatchPlan(string[] Paths, PatchOperation[] Operations);
    record PatchOperation(string Mode, string World, string TargetCell, string SourceCell, string? TargetEdge, string? SourceEdge, string? SourcePlugin);
}
