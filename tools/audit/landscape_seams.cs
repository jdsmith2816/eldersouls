using System.IO.Compression;
using System.Text.Json;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Skyrim;
using Noggog;

var scratch = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../../.scratch")) + Path.DirectorySeparatorChar;
if (args.Length < 2 || !Path.GetFullPath(args[^1]).StartsWith(scratch, StringComparison.OrdinalIgnoreCase))
    throw new ArgumentException("All exporter and patch outputs must remain under the repository .scratch directory.");

if (args is ["--build-patch", var patchPlan, var patchOutput])
{
    LandscapePatch.Build(patchPlan, patchOutput);
    return;
}

if (args.Length != 2) throw new ArgumentException("Usage: landscape_seams <plan.json> <export.jsonl.gz>");
var paths = JsonSerializer.Deserialize<string[]>(File.ReadAllText(args[0]))!;
var knownMarkers = new HashSet<FormKey>();
using var compressed = new GZipStream(File.Create(args[1]), CompressionLevel.Fastest);
using var output = new StreamWriter(compressed);
void Emit(object row) => output.WriteLine(JsonSerializer.Serialize(row));
foreach (var path in paths)
{
    using var mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    var plugin = mod.ModKey.ToString();
    var cells = 0;
    foreach (var texture in mod.LandscapeTextures)
        Emit(new { kind = "ltex", key = texture.FormKey.ToString(), edid = texture.EditorID,
            txst = texture.TextureSet.FormKey.ToString(), plugin, deleted = texture.IsDeleted });
    foreach (var texture in mod.TextureSets)
        Emit(new { kind = "txst", key = texture.FormKey.ToString(), edid = texture.EditorID,
            diffuse = texture.Diffuse?.GivenPath, normal = texture.NormalOrGloss?.GivenPath, plugin, deleted = texture.IsDeleted });
    foreach (var location in mod.Locations)
        Emit(new { kind = "location", key = location.FormKey.ToString(), edid = location.EditorID,
            name = location.Name?.String, keywords = location.Keywords?.Select(k => k.FormKey.ToString()), plugin });
    foreach (var keyword in mod.Keywords)
        Emit(new { kind = "keyword", key = keyword.FormKey.ToString(), edid = keyword.EditorID });
    foreach (var world in mod.Worldspaces)
    {
        Emit(new { kind = "world", key = world.FormKey.ToString(), edid = world.EditorID,
            name = world.Name?.String, parent = world.Parent?.Worldspace.FormKey.ToString(),
            parentFlags = world.Parent?.Flags.ToString(), flags = world.Flags.ToString(), deleted = world.IsDeleted,
            defaultHeight = world.LandDefaults?.DefaultLandHeight, plugin });
        var worldCells = world.SubCells.SelectMany(b => b.Items).SelectMany(b => b.Items);
        if (world.TopCell is { } top) worldCells = worldCells.Prepend(top);
        foreach (var cell in worldCells)
        {
            cells++;
            var land = cell.Landscape;
            Emit(new { kind = "cell", world = world.FormKey.ToString(), key = cell.FormKey.ToString(),
                edid = cell.EditorID, name = cell.Name?.String, topCell = cell.FormKey == world.TopCell?.FormKey,
                x = cell.Grid?.Point.X, y = cell.Grid?.Point.Y,
                location = cell.Location.FormKey.ToString(), deleted = cell.IsDeleted, plugin,
                land = land == null ? null : new {
                    key = land.FormKey.ToString(), deleted = land.IsDeleted, flags = land.Flags?.ToString(),
                    offset = land.VertexHeightMap?.Offset,
                    gradients = land.VertexHeightMap == null ? null : Bytes(land.VertexHeightMap.HeightMap),
                    normals = Triples(land.VertexNormals), colors = Triples(land.VertexColors),
                    layers = land.Layers.Select(layer => new {
                        quadrant = (int)(layer.Header ?? throw new InvalidDataException($"Missing layer header in {land.FormKey}")).Quadrant,
                        texture = layer.Header.Texture.FormKey.ToString(),
                        number = layer.Header.LayerNumber, alpha = layer is IAlphaLayerGetter,
                        values = layer is IAlphaLayerGetter alpha ? alpha.AlphaLayerData?.Select(v => new {
                            position = v.Position, opacity = v.Opacity }).ToArray() : null
                    }).ToArray()
                }
            });
            foreach (var placed in cell.Persistent.Concat(cell.Temporary).OfType<IPlacedObjectGetter>())
                if (placed.MapMarker != null || placed.IsDeleted || knownMarkers.Contains(placed.FormKey))
                {
                    knownMarkers.Add(placed.FormKey);
                    Emit(new { kind = "marker", key = placed.FormKey.ToString(), world = world.FormKey.ToString(),
                        name = placed.MapMarker?.Name?.String, type = placed.MapMarker?.Type.ToString(),
                        flags = placed.MapMarker?.Flags.ToString(), deleted = placed.IsDeleted,
                        x = placed.Placement?.Position.X, y = placed.Placement?.Position.Y,
                        z = placed.Placement?.Position.Z, edid = placed.EditorID, plugin });
                }
        }
    }
    output.Flush();
    Console.WriteLine($"{plugin}: {cells} exterior CELL overrides");
}

static byte[] Bytes(IReadOnlyArray2d<byte> grid)
{
    var result = new byte[1089];
    for (var y = 0; y < 33; y++)
        for (var x = 0; x < 33; x++) result[y * 33 + x] = grid[x, y];
    return result;
}

static byte[]? Triples(IReadOnlyArray2d<P3UInt8>? grid)
{
    if (grid == null) return null;
    var result = new byte[3267];
    for (var y = 0; y < 33; y++)
        for (var x = 0; x < 33; x++)
        {
            var value = grid[x, y];
            var i = (y * 33 + x) * 3;
            result[i] = value.X; result[i + 1] = value.Y; result[i + 2] = value.Z;
        }
    return result;
}
