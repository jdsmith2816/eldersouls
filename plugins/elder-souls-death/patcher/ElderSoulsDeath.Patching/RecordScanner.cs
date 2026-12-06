using System.Buffers.Binary;
using System.Security.Cryptography;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Skyrim;

namespace ElderSoulsDeath.Patching;

public static class RecordScanner
{
    public static IReadOnlyDictionary<string, RecordEvidence> Read(IReadOnlyList<PluginInput> plugins)
    {
        var records = new Dictionary<string, RecordEvidence>(StringComparer.OrdinalIgnoreCase);
        foreach (var plugin in plugins)
        {
            var generated = ReviewApproval.GeneratedPlugins.Contains(plugin.Name);
            using var mod = SkyrimMod.CreateFromBinaryOverlay(plugin.Path, SkyrimRelease.SkyrimSE);
            var parents = new Dictionary<FormKey, (string? Cell, string? World)>();
            void Cell(ICellGetter cell, string? world)
            {
                parents[cell.FormKey] = (null, world);
                foreach (var reference in cell.Persistent.Concat(cell.Temporary))
                    parents[reference.FormKey] = (Identity.Of(cell.FormKey), world);
            }
            foreach (var block in mod.Cells)
                foreach (var sub in block.SubBlocks)
                    foreach (var cell in sub.Cells) Cell(cell, null);
            foreach (var world in mod.Worldspaces)
            {
                var key = Identity.Of(world.FormKey);
                if (world.TopCell is not null) Cell(world.TopCell, key);
                foreach (var block in world.SubCells)
                    foreach (var sub in block.Items)
                        foreach (var cell in sub.Items) Cell(cell, key);
            }
            var raw = RawHashes(plugin.Path, mod.ModHeader.MasterReferences.Select(m => m.Master).Append(mod.ModKey).ToArray());
            foreach (var record in mod.EnumerateMajorRecords())
            {
                var id = Identity.Of(record.FormKey)!;
                var context = parents.GetValueOrDefault(record.FormKey);
                var type = record switch
                {
                    IWorldspaceGetter => "WRLD", ICellGetter => "CELL", ILocationGetter => "LCTN",
                    IPlacedObjectGetter => "REFR", IPlacedNpcGetter => "ACHR", IDoorGetter => "DOOR",
                    IQuestGetter => "QUST", IKeywordGetter => "KYWD", IFurnitureGetter => "FURN",
                    IFactionGetter => "FACT", INpcGetter => "NPC_", IDialogResponsesGetter => "INFO", IDialogTopicGetter => "DIAL",
                    IFormListGetter => "FLST", IStaticGetter => "STAT", IActivatorGetter => "ACTI",
                    IArtObjectGetter => "ARTO", IEffectShaderGetter => "EFSH", IVisualEffectGetter => "RFCT",
                    _ => record.Registration.Name
                };
                var row = new RecordEvidence(id, type, record.EditorID, plugin.Name, (uint)record.MajorRecordFlagsRaw)
                    { Cell = context.Cell, World = context.World, RawSha256 = raw.GetValueOrDefault(id) };
                row = record switch
                {
                    IWorldspaceGetter world => row with { DataFlags = (uint)world.Flags },
                    ICellGetter cell => row with { DataFlags = (uint)cell.Flags, Location = Identity.Of(cell.Location.FormKey),
                        Owner = Identity.Of(cell.Owner.FormKey), Rank = cell.FactionRank },
                    ILocationGetter location => row with { Parent = Identity.Of(location.ParentLocation.FormKey),
                        Keywords = location.Keywords?.Select(k => Identity.Of(k.FormKey)!).ToArray() ?? [] },
                    IDoorGetter door => row with { DataFlags = (uint)door.Flags },
                    IPlacedObjectGetter placed => row with
                    {
                        Base = Identity.Of(placed.Base.FormKey), Target = placed.TeleportDestination is null ? null : Identity.Of(placed.TeleportDestination.Door.FormKey),
                        Location = Identity.Of(placed.LocationReference.FormKey), Owner = Identity.Of(placed.Owner.FormKey), Rank = placed.FactionRank,
                        EnableParent = placed.EnableParent is null ? null : Identity.Of(placed.EnableParent.Reference.FormKey), Locked = placed.Lock is not null,
                        LinkedReferences = placed.LinkedReferences.Select(l => Identity.Of(l.Reference.FormKey)!).Where(l => l is not null).ToArray()
                    },
                    IQuestGetter quest => row with { Aliases = quest.Aliases.ToDictionary(a => checked((int)a.ID),
                        a => (a.Name, Identity.Of(a.ForcedReference.FormKey))) },
                    _ => row
                };
                var scripts = new List<ScriptBinding>();
                void Binding(IScriptEntryGetter script, int alias = -1)
                {
                    if ((int)script.Flags == 3) return;
                    var stages = record is IQuestGetter { VirtualMachineAdapter: { } questVmad }
                        ? questVmad.Fragments.Where(f => f.ScriptName.Equals(script.Name, StringComparison.OrdinalIgnoreCase))
                            .GroupBy(f => f.FragmentName, StringComparer.OrdinalIgnoreCase).ToDictionary(g => g.Key, g => (int)g.Last().Stage, StringComparer.OrdinalIgnoreCase)
                        : new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
                    scripts.Add(new(script.Name, id, alias, script.Properties.ToDictionary(p => p.Name, PropertyValue, StringComparer.OrdinalIgnoreCase)) { Stages = stages });
                }
                IReadOnlyList<IScriptEntryGetter>? attachedScripts = record switch
                {
                    IScriptedGetter scripted => scripted.VirtualMachineAdapter?.Scripts,
                    IQuestGetter quest => quest.VirtualMachineAdapter?.Scripts,
                    IDialogResponsesGetter info => info.VirtualMachineAdapter?.Scripts,
                    ISceneGetter scene => scene.VirtualMachineAdapter?.Scripts,
                    IPerkGetter perk => perk.VirtualMachineAdapter?.Scripts,
                    IPackageGetter package => package.VirtualMachineAdapter?.Scripts,
                    _ => null
                };
                if (attachedScripts is not null)
                    foreach (var script in attachedScripts) Binding(script);
                if (record is IQuestGetter { VirtualMachineAdapter: { } questAdapter })
                    foreach (var alias in questAdapter.Aliases)
                        foreach (var script in alias.Scripts) Binding(script, alias.Property.Alias);
                records[id] = row with { Scripts = scripts, HasVmad = attachedScripts is not null,
                    SourceRecord = generated ? records.GetValueOrDefault(id)?.ReviewRecord : null };
            }
        }
        return records;
    }
    private static object? PropertyValue(IScriptPropertyGetter property) => property switch
    {
        IScriptObjectPropertyGetter p => new FormValue(Identity.Of(p.Object.FormKey), p.Alias),
        IScriptStringPropertyGetter p => p.Data, IScriptIntPropertyGetter p => p.Data,
        IScriptFloatPropertyGetter p => (double)p.Data, IScriptBoolPropertyGetter p => p.Data,
        IScriptObjectListPropertyGetter p => p.Objects.Select(o => new FormValue(Identity.Of(o.Object.FormKey), o.Alias)).ToArray(),
        IScriptStringListPropertyGetter p => p.Data, IScriptIntListPropertyGetter p => p.Data,
        IScriptFloatListPropertyGetter p => p.Data, IScriptBoolListPropertyGetter p => p.Data,
        ScriptProperty => null,
        _ => throw new InvalidDataException($"Unsupported VMAD property {property.GetType().Name}")
    };
    private static Dictionary<string, string> RawHashes(string path, ModKey[] masters)
    {
        var result = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        using var stream = File.OpenRead(path);
        Span<byte> header = stackalloc byte[24];
        var buffer = new byte[64 * 1024];
        while (stream.Position < stream.Length)
        {
            stream.ReadExactly(header);
            if (header[..4].SequenceEqual("GRUP"u8)) continue;
            var length = BinaryPrimitives.ReadUInt32LittleEndian(header[4..]);
            var formId = BinaryPrimitives.ReadUInt32LittleEndian(header[12..]);
            using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            hash.AppendData(header);
            for (long remaining = length; remaining > 0;)
            {
                var size = (int)Math.Min(remaining, buffer.Length);
                stream.ReadExactly(buffer.AsSpan(0, size));
                hash.AppendData(buffer.AsSpan(0, size));
                remaining -= size;
            }
            if (formId == 0 || header[..4].SequenceEqual("GMST"u8)) continue;
            var index = formId >> 24;
            if (index >= masters.Length) throw new InvalidDataException($"Unresolved raw form {formId:X8} in {path}");
            result[$"{masters[index]}:{formId & 0xFFFFFF:X6}"] = Convert.ToHexStringLower(hash.GetHashAndReset());
        }
        return result;
    }
}
