using System.Globalization;
using System.Reflection;
using System.Text.Json;
using System.Text.RegularExpressions;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;
using Noggog;

if (args is ["statue", var statuePlan])
{
    StatueWarning.Build(statuePlan);
    return;
}
var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), options)!;
var policy = JsonSerializer.Deserialize<Policy>(File.ReadAllText(plan.Policy), options)!;
var realm = JsonSerializer.Deserialize<Realm>(File.ReadAllText(plan.Realm), options)!;
var dialogue = JsonSerializer.Deserialize<DialogueOverrides>(File.ReadAllText(plan.Dialogue), options)!;
var patchFiles = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
foreach (var manifest in Directory.GetFiles(Path.Combine(plan.PatchRoot, "scripts/patches/fragments"), "*.json")
             .Prepend(Path.Combine(plan.PatchRoot, "scripts/patches/manifest.json")))
    foreach (var script in JsonSerializer.Deserialize<PatchManifest>(File.ReadAllText(manifest), options)!.Scripts ?? [])
        patchFiles.Add(Path.GetFileNameWithoutExtension(script.Output), Path.Combine(plan.PatchRoot, script.Patch));
var mod = SkyrimMod.CreateFromBinary(plan.Input, SkyrimRelease.SkyrimSE);
var own = mod.ModKey;
var questIds = new Dictionary<FormKey, string>();
FormKey Key(string identity)
{
    var parts = identity.Split(':');
    return new(ModKey.FromNameAndExtension(parts[0]), Convert.ToUInt32(parts[1], 16));
}
string Id(FormKey key) => $"{key.ModKey}:{key.ID:X6}";
string Value(object? value) => value switch {
    IFormLinkGetter link => questIds.GetValueOrDefault(link.FormKey) ?? Id(link.FormKey),
    not null when value.GetType().GetProperty("Link")?.GetValue(value) is IFormLinkGetter link => Value(link),
    _ => Convert.ToString(value, CultureInfo.InvariantCulture) ?? "",
};
string Describe(IConditionGetter condition)
{
    var data = condition.Data;
    var parameters = data.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance | BindingFlags.DeclaredOnly)
        .Where(property => !property.Name.Contains("Unused")).Select(property => Value(property.GetValue(data)));
    var compared = condition switch {
        IConditionFloatGetter number => Value(number.ComparisonValue),
        IConditionGlobalGetter global => Value(global.ComparisonValue),
        _ => throw new InvalidDataException("Unknown condition type " + condition.GetType().Name),
    };
    var operation = condition.CompareOperator switch {
        CompareOperator.EqualTo => "==", CompareOperator.NotEqualTo => "!=",
        CompareOperator.GreaterThan => ">", CompareOperator.GreaterThanOrEqualTo => ">=",
        CompareOperator.LessThan => "<", _ => "<=",
    };
    var text = $"{data.Function}({string.Join(", ", parameters)}) {operation} {compared}";
    if (data.RunOnType != Condition.RunOnType.Subject)
        text += $" on {data.RunOnType} {Value(data.Reference)} {data.RunOnTypeIndex}";
    return condition.Flags == 0 ? text : $"{text} [{condition.Flags}]";
}
ConditionFloat AddedCondition(string text, FormKey quest)
{
    var match = Regex.Match(text, @"^GetStageDone\((\w+), (\d+)\) == (\d+)$");
    if (!match.Success || match.Groups[1].Value != questIds.GetValueOrDefault(quest))
        throw new InvalidDataException($"Unsupported added condition {text}; only GetStageDone(<owning quest>, <stage>) == <value>");
    var data = new GetStageDoneConditionData { Stage = int.Parse(match.Groups[2].Value) };
    data.Quest.Link.SetTo(quest);
    var condition = new ConditionFloat { ComparisonValue = float.Parse(match.Groups[3].Value, CultureInfo.InvariantCulture), Data = data };
    return Describe(condition) == text ? condition : throw new InvalidDataException($"Built {Describe(condition)} for {text}");
}
var requiredKeys = policy.Cells.Select(row => Key(row.Id))
    .Concat(realm.Forms.Select(row => Key(row.Id))).ToHashSet();
var known = new Dictionary<FormKey, (Type Type, string? Edid)>();
var exteriorCells = new HashSet<FormKey>();
var keywords = new Dictionary<FormKey, string>();
var checkpointCells = new Dictionary<FormKey, CellBlock>();
var ownerQuests = realm.Owners.Select(owner => Key(owner.Quest)).ToHashSet();
var ownerAliases = new Dictionary<FormKey, HashSet<uint>>();
var checkpointCellKeys = realm.Checkpoints.Select(checkpoint => Key(checkpoint.Cell)).ToHashSet();
var loadOrder = plan.Providers.Select(path => ModKey.FromNameAndExtension(Path.GetFileName(path))).ToList();
var ownSlot = loadOrder.IndexOf(own);
if (ownSlot < 0)
    throw new InvalidDataException($"{own} is not in the active load order");
var infoVersions = new Dictionary<FormKey, List<InfoVersion>>();
var topicVersions = new Dictionary<FormKey, List<TopicVersion>>();
string? FragmentFile(IDialogResponsesGetter info) => info.VirtualMachineAdapter?.ScriptFragments?.FileName;
string[] PatchedFunctions(string script)
{
    var source = File.ReadAllLines(Path.Combine(plan.PatchedSources, script + ".psc"));
    var functions = new List<string>();
    var line = 0;
    foreach (var text in File.ReadLines(patchFiles[script]))
    {
        var hunk = Regex.Match(text, @"^@@ -\d+(?:,\d+)? \+(\d+)");
        if (hunk.Success)
            line = int.Parse(hunk.Groups[1].Value) - 1;
        else if (text.StartsWith(' '))
            line++;
        else if (text.StartsWith('+') && !text.StartsWith("+++"))
        {
            if (line >= source.Length || source[line] != text[1..])
                throw new InvalidDataException($"{script}.psc in {plan.PatchedSources} does not match its patch; run compile_scripts.py");
            var header = Regex.Match(source.Take(line).LastOrDefault(row => Regex.IsMatch(row, @"^(End)?Function\b", RegexOptions.IgnoreCase)) ?? "",
                @"^Function (\w+)\(", RegexOptions.IgnoreCase);
            if (header.Success && !functions.Contains(header.Groups[1].Value))
                functions.Add(header.Groups[1].Value);
            line++;
        }
    }
    return [.. functions];
}
foreach (var path in plan.Providers)
{
    // Keep only the winning cell data. Existing placed references remain owned by their providers.
    Console.WriteLine("Scanning " + Path.GetFileName(path));
    using var provider = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE);
    foreach (var record in provider.EnumerateMajorRecords())
    {
        if (requiredKeys.Contains(record.FormKey))
            known[record.FormKey] = (record.GetType(), record.EditorID);
        if (record is ICellGetter cell && requiredKeys.Contains(record.FormKey) && !cell.Flags.HasFlag(Cell.Flag.IsInteriorCell))
            exteriorCells.Add(record.FormKey);
        else if (record is ICellGetter)
            exteriorCells.Remove(record.FormKey);
        if (record is IQuestGetter quest && ownerQuests.Contains(quest.FormKey))
            ownerAliases[quest.FormKey] = quest.Aliases.Where(alias => alias.Type == QuestAlias.TypeEnum.Reference)
                .Select(alias => alias.ID).ToHashSet();
        if (record is IQuestGetter && record.EditorID is string questId)
            questIds[record.FormKey] = questId;
        if (record is IKeywordGetter && record.EditorID is string edid &&
            edid.StartsWith("LocType", StringComparison.OrdinalIgnoreCase))
            keywords[record.FormKey] = edid;
    }
    // The installed Death plugin holds earlier generated overrides; expected originals come from the other providers.
    if (provider.ModKey != own)
        foreach (var topic in provider.DialogTopics)
        {
            foreach (var info in topic.Responses)
                if (infoVersions.TryGetValue(info.FormKey, out var versions) || patchFiles.ContainsKey(FragmentFile(info) ?? ""))
                {
                    if (versions is null)
                        infoVersions[info.FormKey] = versions = [];
                    versions.Add(new(provider.ModKey, topic.FormKey, info.DeepCopy()));
                    topicVersions.TryAdd(topic.FormKey, []);
                }
            if (topicVersions.TryGetValue(topic.FormKey, out var topics))
            {
                var copy = topic.DeepCopy();
                copy.Responses.Clear();
                topics.Add(new(provider.ModKey, copy));
            }
        }
    foreach (var block in provider.Cells)
        foreach (var sub in block.SubBlocks)
            foreach (var cell in sub.Cells.Where(cell => checkpointCellKeys.Contains(cell.FormKey)))
            {
                var copy = block.DeepCopy();
                copy.SubBlocks.Clear();
                var subCopy = sub.DeepCopy();
                subCopy.Cells.Clear();
                var cellCopy = cell.DeepCopy();
                cellCopy.Persistent.Clear();
                cellCopy.Temporary.Clear();
                cellCopy.NavigationMeshes.Clear();
                subCopy.Cells.Add(cellCopy);
                copy.SubBlocks.Add(subCopy);
                checkpointCells[cell.FormKey] = copy;
            }
}
foreach (var owner in realm.Owners)
    if (owner.Alias < 0 || !ownerAliases.TryGetValue(Key(owner.Quest), out var aliases) || !aliases.Contains((uint)owner.Alias))
        throw new InvalidDataException($"Missing player recovery reference alias {owner.Quest}:{owner.Alias}");
void Fill(uint id, Row[] rows, Type expected)
{
    var list = mod.FormLists[new FormKey(own, id)];
    list.Items.Clear();
    foreach (var row in rows)
    {
        var key = Key(row.Id);
        if (!known.TryGetValue(key, out var record) || !expected.IsAssignableFrom(record.Type))
            throw new InvalidDataException($"Invalid {expected.Name} {row.Id} ({row.Edid})");
        if (record.Edid != row.Edid)
            throw new InvalidDataException($"Unexpected editor ID for {row.Id}: {record.Edid}");
        list.Items.Add(new FormLink<ISkyrimMajorRecordGetter>(key));
    }
}
// UnsafeCells tests GetParentCell(), which outdoors is a whole 4096-unit grid cell. Open-world guards belong in a realm domain.
foreach (var row in policy.Cells.Where(row => exteriorCells.Contains(Key(row.Id))))
    throw new InvalidDataException($"UnsafeCells {row.Id} ({row.Edid}) is an exterior cell; guard it with a realm domain");
Fill(0xEA4A6, policy.Cells, typeof(ICellGetter));
var vigilant = new SkyrimMod(ModKey.FromNameAndExtension(Path.GetFileName(plan.Vigilant)), SkyrimRelease.SkyrimSE);
vigilant.ModHeader.Flags |= SkyrimModHeader.HeaderFlag.Small;
foreach (var checkpoint in realm.Checkpoints)
{
    var key = Key(checkpoint.Id);
    var flameKey = Key(checkpoint.Flame_id);
    if (key.ModKey != vigilant.ModKey || flameKey.ModKey != vigilant.ModKey)
        throw new InvalidDataException($"Checkpoint {checkpoint.Id} / {checkpoint.Flame_id} must be new records in {vigilant.ModKey}");
    var block = checkpointCells[Key(checkpoint.Cell)];
    var cell = block.SubBlocks.Single().Cells.Single();
    var position = checkpoint.Position_xyz_radians;
    var offset = checkpoint.Offset_xyz;
    var placed = new PlacedObject(key, SkyrimRelease.SkyrimSE) {
        EditorID = "ElderSouls_Death_Checkpoint_" + checkpoint.Domain,
        MajorRecordFlagsRaw = 0x400 | (checkpoint.Verified ? 0 : 0x800),
        Placement = new Placement {
            Position = new P3Float(position[0] + offset[0], position[1] + offset[1], position[2] + offset[2]),
            Rotation = new P3Float(position[3], position[4], position[5]),
        },
    };
    placed.Base.SetTo(new FormKey(own, 0xEA4AD));
    cell.Persistent.Add(placed);
    var flame = new PlacedObject(flameKey, SkyrimRelease.SkyrimSE) {
        EditorID = "ElderSouls_Death_CheckpointFlame_" + checkpoint.Domain,
        MajorRecordFlagsRaw = 0xC00,
        Placement = new Placement {
            Position = new P3Float(position[0] + offset[0], position[1] + offset[1], position[2] + offset[2] + 64),
            Rotation = new P3Float(0, 0, 0),
        },
    };
    flame.Base.SetTo(Key("Skyrim.esm:033DA9"));
    cell.Persistent.Add(flame);
    vigilant.Cells.Add(block);
}
foreach (var token in realm.Tokens)
    mod.FormLists.Add(new FormList(Key(token.Id), SkyrimRelease.SkyrimSE) {
        EditorID = "ElderSouls_Death_Domain_" + token.Key.Replace('-', '_'),
    });
foreach (var record in mod.EnumerateMajorRecords())
    if (requiredKeys.Contains(record.FormKey))
        known[record.FormKey] = (record.GetType(), record.EditorID);
var realmForms = mod.FormLists[new FormKey(own, 0xEA4AB)];
realmForms.Items.Clear();
foreach (var row in realm.Forms)
{
    var expected = row.Type switch {
        "WorldSpace" => typeof(IWorldspaceGetter), "Location" => typeof(ILocationGetter),
        "Cell" => typeof(ICellGetter), "Quest" => typeof(IQuestGetter),
        "ObjectReference" => typeof(IPlacedObjectGetter),
        "FormList" => typeof(IFormListGetter),
        _ => throw new InvalidDataException("Unknown realm form type " + row.Type),
    };
    var key = Key(row.Id);
    if (!known.TryGetValue(key, out var record) || !expected.IsAssignableFrom(record.Type))
        throw new InvalidDataException($"Invalid realm {row.Type}: {row.Id}");
    realmForms.Items.Add(new FormLink<ISkyrimMajorRecordGetter>(key));
}
string[] dungeonKinds = ["Dungeon", "Crypt", "Bandit", "AnimalDen", "Falmer", "VampireLair", "Warlock",
    "Dwarven", "Hagraven", "GiantCamp", "Forsworn", "Mine", "Cave", "Ruin", "Lair", "Hive", "Nest", "Tomb"];
var blockedKeywords = keywords.Where(row => dungeonKinds.Any(kind => row.Value.Contains(kind, StringComparison.OrdinalIgnoreCase)))
    .OrderBy(row => row.Value, StringComparer.OrdinalIgnoreCase).ThenBy(row => row.Key.ToString()).ToArray();
var dungeonList = mod.FormLists[new FormKey(own, 0xEA4AA)];
dungeonList.Items.Clear();
foreach (var row in blockedKeywords)
    dungeonList.Items.Add(new FormLink<ISkyrimMajorRecordGetter>(row.Key));
const int SayOnce = 0x0004;
var winners = infoVersions.ToDictionary(row => row.Key, row => row.Value[^1]);
var bound = winners.Values.Where(row => patchFiles.ContainsKey(FragmentFile(row.Info) ?? ""))
    .OrderBy(row => FragmentFile(row.Info), StringComparer.OrdinalIgnoreCase).ToArray();
foreach (var script in patchFiles.Keys.Where(name => name.Contains("TIF__", StringComparison.OrdinalIgnoreCase)))
    if (!bound.Any(row => string.Equals(FragmentFile(row.Info), script, StringComparison.OrdinalIgnoreCase)))
        throw new InvalidDataException($"No winning topic info binds patched fragment script {script}");
var overrides = dialogue.Overrides.ToDictionary(row => Key(row.Info));
var audit = bound.Select(row => {
    var script = FragmentFile(row.Info)!;
    var flags = (int)(row.Info.Flags?.Flags ?? 0);
    var topic = topicVersions[row.Topic][^1].Topic;
    overrides.TryGetValue(row.Info.FormKey, out var entry);
    if ((flags & SayOnce) != 0 && (entry is null || (entry.Clear_flags & SayOnce) == 0))
        throw new InvalidDataException($"Patched topic info {Id(row.Info.FormKey)} ({script}) is Say Once without a clearing entry in {plan.Dialogue}");
    var fragments = row.Info.VirtualMachineAdapter!.ScriptFragments!;
    string? begin = fragments.OnBegin?.FragmentName, end = fragments.OnEnd?.FragmentName;
    var patched = PatchedFunctions(script);
    var notes = new List<string>();
    if (entry is not null)
        notes.Add($"Override clears 0x{entry.Clear_flags:X4}" + string.Concat(entry.Add_conditions.Select(text => $", adds {text}")));
    if (topic.Category == DialogTopic.CategoryEnum.Scene)
        notes.Add("Scene line: it plays again only when its scene restarts");
    if (begin is not null && end is not null && patched.Contains(end) && !patched.Contains(begin))
        notes.Add($"Begin {begin} runs before the guard");
    if (begin is not null && end is not null && patched.Contains(begin) && !patched.Contains(end))
        notes.Add($"End {end} runs after Turn back");
    return new DialogueAudit(script, Id(row.Info.FormKey), row.Mod.ToString(),
        infoVersions[row.Info.FormKey].Select(version => version.Mod.ToString()).ToArray(),
        Id(row.Topic), topic.EditorID, topic.Quest.IsNull ? null : questIds.GetValueOrDefault(topic.Quest.FormKey),
        $"0x{flags:X4}", flags == 0 ? "" : ((DialogResponses.Flag)flags).ToString(), row.Info.Flags?.ResetHours ?? 0,
        topic.TopicFlags == 0 ? "no flags" : topic.TopicFlags.ToString(), topic.Category.ToString(), topic.Subtype.ToString(),
        begin, end, patched, notes.Count == 0 ? "Repeatable" : string.Join("; ", notes));
}).ToArray();
var overridden = dialogue.Overrides.Select(entry => {
    var key = Key(entry.Info);
    var sources = infoVersions[key].Where(row => row.Mod != own && row.Mod != vigilant.ModKey).ToArray();
    if (sources.Length == 0 || !string.Equals(FragmentFile(sources[^1].Info), entry.Script, StringComparison.OrdinalIgnoreCase))
        throw new InvalidDataException($"The source topic info {entry.Info} no longer binds {entry.Script}");
    var version = sources[^1];
    var late = infoVersions[key].Where(row => loadOrder.IndexOf(row.Mod) > ownSlot && row.Mod != vigilant.ModKey).Select(row => row.Mod.ToString()).ToArray();
    if (late.Length > 0)
        throw new InvalidDataException($"{string.Join(", ", late)} load after {own}. Only {vigilant.ModKey} may override these infos after {own}, and it would lose {entry.Info}");
    var flags = (int)(version.Info.Flags?.Flags ?? 0);
    if (flags != entry.Flags)
        throw new InvalidDataException($"{entry.Info} has ENAM flags 0x{flags:X4}, expected 0x{entry.Flags:X4}");
    var conditions = version.Info.Conditions.Select(Describe).ToArray();
    if (!conditions.SequenceEqual(entry.Conditions))
        throw new InvalidDataException($"{entry.Info} has conditions [{string.Join("; ", conditions)}], expected [{string.Join("; ", entry.Conditions)}]");
    return (Entry: entry, Version: version);
}).ToArray();
foreach (var group in overridden.GroupBy(row => row.Version.Topic))
{
    var topic = topicVersions[group.Key].Last(row => loadOrder.IndexOf(row.Mod) < ownSlot).Topic.DeepCopy();
    var quest = topic.Quest.IsNull ? null : questIds.GetValueOrDefault(topic.Quest.FormKey);
    foreach (var (entry, version) in group)
    {
        if (quest != entry.Quest)
            throw new InvalidDataException($"Topic {Id(topic.FormKey)} of {entry.Info} belongs to quest {quest}, expected {entry.Quest}");
        var info = version.Info.DeepCopy();
        info.Flags!.Flags = (DialogResponses.Flag)(entry.Flags & ~entry.Clear_flags);
        info.Conditions.AddRange(entry.Add_conditions.Select(text => AddedCondition(text, topic.Quest.FormKey)));
        topic.Responses.Add(info);
    }
    vigilant.DialogTopics.Set(topic);
}
Console.WriteLine("Writing VIGILANT plugin");
vigilant.BeginWrite.ToPath(plan.Vigilant).WithNoLoadOrder()
    .WithMastersListContent(MastersListContentOption.Iterate)
    .WithMastersListOrdering(loadOrder)
    .Write();
Console.WriteLine("Writing guarded plugin");
mod.BeginWrite.ToPath(plan.Output).WithNoLoadOrder()
    .WithMastersListContent(MastersListContentOption.Iterate)
    .WithMastersListOrdering(loadOrder)
    .Write();
using var written = SkyrimMod.CreateFromBinaryOverlay(plan.Output, SkyrimRelease.SkyrimSE);
using var vigilantWritten = SkyrimMod.CreateFromBinaryOverlay(plan.Vigilant, SkyrimRelease.SkyrimSE);
var counts = new[] { 0xEA4A6U, 0xEA4AAU, 0xEA4ABU }
    .Select(id => new { id = id.ToString("X6"), count = written.FormLists[new FormKey(own, id)].Items.Count }).ToArray();
foreach (var group in overridden.GroupBy(row => row.Version.Topic))
{
    if (!vigilantWritten.DialogTopics.TryGetValue(group.Key, out var topic) ||
        !topic.Responses.Select(info => info.FormKey).ToHashSet().SetEquals(group.Select(row => row.Version.Info.FormKey)))
        throw new InvalidDataException($"Written topic override {Id(group.Key)} does not hold exactly its overridden infos");
    foreach (var (entry, _) in group)
    {
        var info = topic.Responses.Single(response => response.FormKey == Key(entry.Info)).DeepCopy();
        if ((int)info.Flags!.Flags != (entry.Flags & ~entry.Clear_flags) ||
            !info.Conditions.Select(Describe).SequenceEqual(entry.Conditions.Concat(entry.Add_conditions)))
            throw new InvalidDataException($"Written override {entry.Info} does not match {plan.Dialogue}");
    }
}
File.WriteAllText(plan.Report, JsonSerializer.Serialize(new {
    masters = written.ModHeader.MasterReferences.Select(master => master.Master.ToString()).ToArray(),
    lists = counts,
    checkpoints = realm.Checkpoints,
    recoveryOwners = realm.Owners,
    dialogue = new { overrides = dialogue.Overrides, audit },
    keywords = keywords.OrderBy(row => row.Value, StringComparer.OrdinalIgnoreCase).Select(row => new {
        id = row.Key.ModKey + ":" + row.Key.ID.ToString("X6"),
        edid = row.Value,
        blocked = blockedKeywords.Any(blocked => blocked.Key == row.Key),
    }).ToArray(),
}, options));
File.WriteAllLines(plan.Audit, [
    "# Say Once audit of patched dialogue fragments", "",
    $"Generated by `python tools/recreate/death/build_plugin.py`. The build fails when a patched topic info is Say Once (ENAM `0x0004`) without a clearing entry in `{Path.GetFileName(plan.Dialogue)}`, when an override no longer matches its winning record, or when a plugin loaded after `{own}` would win over `{vigilant.ModKey}`.", "",
    "| Script | INFO | Winning plugin | ENAM | Reset hours | Topic | DIAL flags, category, subtype | Begin, end fragment | Patched | Verdict |",
    "|---|---|---|---|---|---|---|---|---|---|",
    .. audit.Select(row => $"| `{row.Script}` | `{row.Info}` | {row.Winner} | `{row.Flags}` {row.Flag_names} | {row.Reset_hours} | {(row.Topic_edid is null ? "" : $"`{row.Topic_edid}` ")}`{row.Topic}` | {row.Topic_flags}, {row.Category}, {row.Subtype} | {row.Begin ?? "-"}, {row.End ?? "-"} | {string.Join(", ", row.Patched)} | {row.Verdict} |"),
]);

record Row(string Id, string Edid);
record Policy(Row[] Cells, string Warning);
record Plan(string Input, string Output, string Policy, string Realm, string[] Providers, string Report, string Dialogue,
    string PatchRoot, string PatchedSources, string Audit, string Vigilant);
record DialogueOverrides(DialogueOverride[] Overrides);
record DialogueOverride(string Info, string Script, string Quest, int Flags, int Clear_flags, string[] Conditions,
    string[] Add_conditions, string Reason);
record PatchManifest(PatchScript[]? Scripts);
record PatchScript(string Output, string Patch);
record InfoVersion(ModKey Mod, FormKey Topic, DialogResponses Info);
record TopicVersion(ModKey Mod, DialogTopic Topic);
record DialogueAudit(string Script, string Info, string Winner, string[] Providers, string Topic, string? Topic_edid, string? Quest,
    string Flags, string Flag_names, float Reset_hours, string Topic_flags, string Category, string Subtype, string? Begin,
    string? End, string[] Patched, string Verdict);
record Realm(FormRow[] Forms, DomainToken[] Tokens, RecoveryOwner[] Owners, Checkpoint[] Checkpoints, int Domains);
record RecoveryOwner(string Key, string Quest, int Alias);
record DomainToken(string Id, string Key);
record FormRow(string Id, string Type);
record Checkpoint(string Id, string Flame_id, string Cell, string Reference, int Domain, float[] Position_xyz_radians,
    float[] Offset_xyz, bool Verified);
