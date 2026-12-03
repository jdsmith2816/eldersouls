using System.Collections;
using System.Globalization;
using System.Reflection;
using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Skyrim;
using Mutagen.Bethesda.Strings;

if (args.Length != 2 || args[0] is not ("generate" or "verify"))
    throw new ArgumentException("Usage: ClassicPlugins generate|verify request.json");
var request = JsonSerializer.Deserialize<Request>(File.ReadAllText(args[1]))!;
var options = new JsonSerializerOptions { WriteIndented = true };
var readParameters = new BinaryReadParameters
{
    StringsParam = new StringsReadParameters
    {
        BsaFolderOverride = request.GameData,
        TargetLanguage = Language.English
    }
};
var writeParameters = new BinaryWriteParameters
{
    MastersListOrdering = new MastersListOrderingByLoadOrder(request.LoadOrder.Select(name => ModKey.FromNameAndExtension(name)))
};
var opened = new Dictionary<string, ISkyrimModDisposableGetter>(StringComparer.OrdinalIgnoreCase);
ISkyrimModGetter Open(string path)
{
    if (!opened.TryGetValue(path, out var mod))
        opened[path] = mod = SkyrimMod.CreateFromBinaryOverlay(path, SkyrimRelease.SkyrimSE, readParameters);
    return mod;
}
FormKey Key(string master, uint id) => new(ModKey.FromNameAndExtension(master), id);
Quest ReadQuest(string path, Target target) => Open(path).Quests[Key(target.Master, target.Id)].DeepCopy();
var mannequinPath = Path.Combine(request.Output, "mannequinstayput", "MannequinStayPut.esp");
var questsPath = Path.Combine(request.Output, "miscellaneousquests", "Miscellaneous Quests...as Miscellaneous Quests.esp");
try
{
    if (args[0] == "generate")
    {
        var mod = new SkyrimMod(ModKey.FromNameAndExtension("MannequinStayPut.esp"), SkyrimRelease.SkyrimSE);
        var template = new Package(Key("MannequinStayPut.esp", 0x800), SkyrimRelease.SkyrimSE)
        {
            EditorID = "MannequinStayPut",
            Type = Package.Types.PackageTemplate,
            PreferredSpeed = Package.Speed.Run,
            InterruptOverride = Package.Interrupt.None,
            InterruptFlags = (Package.InterruptFlag)0xFEFF,
            ScheduleMonth = -1,
            ScheduleDayOfWeek = Package.DayOfWeek.Any,
            ScheduleDate = 0,
            ScheduleHour = 0,
            ScheduleMinute = -1,
            ScheduleDurationInMinutes = 6,
            DataInputVersion = 2,
            XnamMarker = new byte[] { 4 }
        };
        template.Data.Add(3, Location("Wait Location", 0));
        template.Data.Add(1, Location("RestrictedArea", 500));
        template.Data.Add(0, new APackageData { Name = "Destination", Flags = APackageData.Flag.Public });
        template.Data.Add(2, new APackageData { Name = "ProtectedObject", Flags = APackageData.Flag.Public });
        template.ProcedureTree.Add(new PackageBranch
        {
            BranchType = "Simultaneous",
            Root = new PackageRoot { BranchCount = 2 }
        });
        var hold = new PackageBranch { BranchType = "Procedure", ProcedureType = "HoldPosition", Flags = 0 };
        hold.DataInputIndices.Add(3);
        template.ProcedureTree.Add(hold);
        var travel = new PackageBranch { BranchType = "Procedure", ProcedureType = "Travel", Flags = 0 };
        travel.DataInputIndices.AddRange(new byte[] { 3, 255, 255 });
        template.ProcedureTree.Add(travel);
        template.OnBegin = EmptyEvent();
        template.OnEnd = EmptyEvent();
        template.OnChange = EmptyEvent();
        mod.Packages.Add(template);
        var stay = Open(request.MannequinSource).Packages[Key("Skyrim.esm", 0xD7510)].DeepCopy();
        stay.PackageTemplate.SetTo(template.FormKey);
        mod.Packages.Add(stay);
        Directory.CreateDirectory(Path.GetDirectoryName(mannequinPath)!);
        mod.WriteToBinary(mannequinPath, writeParameters);

        var quests = new SkyrimMod(ModKey.FromNameAndExtension(Path.GetFileName(questsPath)), SkyrimRelease.SkyrimSE);
        foreach (var target in request.Targets)
        {
            var quest = ReadQuest(target.Source, target);
            if (quest.EditorID != target.EditorId)
                throw new InvalidDataException($"Expected {target.EditorId}, got {quest.EditorID}");
            quest.Type = Quest.TypeEnum.Misc;
            quests.Quests.Add(quest);
        }
        Directory.CreateDirectory(Path.GetDirectoryName(questsPath)!);
        quests.WriteToBinary(questsPath, writeParameters);
        Console.WriteLine($"Generated {mannequinPath} and {questsPath}");
    }
    else
    {
        var evidence = new List<object>();
        var failed = false;
        if (Open(mannequinPath).EnumerateMajorRecords().Count() != 2 ||
            Open(questsPath).EnumerateMajorRecords().Count() != 37)
            throw new InvalidDataException("Expected exactly two package records and 37 quest records");
        foreach (var original in Open(request.MannequinOriginal).Packages)
        {
            var actual = Open(mannequinPath).Packages[original.FormKey].DeepCopy();
            var differences = Differences(original.DeepCopy(), actual);
            failed |= differences.Count != 0;
            evidence.Add(new { kind = "package", key = original.FormKey.ToString(), equal = differences.Count == 0, differences });
        }
        foreach (var target in request.Targets)
        {
            var actual = ReadQuest(questsPath, target);
            var source = ReadQuest(target.Source, target);
            source.Type = Quest.TypeEnum.Misc;
            var sourceDifferences = Differences(source, actual);
            var original = ReadQuest(request.QuestsOriginal, target);
            var originalDifferences = Differences(original, actual);
            var hasLaterWinner = !target.Winner.Equals(request.QuestsOriginal, StringComparison.OrdinalIgnoreCase);
            var before = ReadQuest(target.Winner, target);
            var after = hasLaterWinner ? ReadQuest(target.Winner, target) : actual;
            var finalDifferences = Differences(before, after);
            failed |= sourceDifferences.Count != 0 || finalDifferences.Count != 0 || after.Type != Quest.TypeEnum.Misc;
            evidence.Add(new
            {
                kind = "quest", key = actual.FormKey.ToString(), target.EditorId, target.Source, target.Winner,
                originalType = (int)original.Type, generatedType = (int)actual.Type, effectiveType = (int)after.Type,
                sourceRuleEqual = sourceDifferences.Count == 0, sourceDifferences,
                originalRecordEqual = originalDifferences.Count == 0, originalDifferences,
                finalRecordEqual = finalDifferences.Count == 0, finalDifferences,
                effectiveRecord = Canonical(after)
            });
        }
        File.WriteAllText(request.Evidence, JsonSerializer.Serialize(evidence, options));
        Console.WriteLine($"Record equivalence {(failed ? "FAILED" : "passed")}. Evidence: {request.Evidence}");
        if (failed) Environment.ExitCode = 1;
    }
}
finally
{
    foreach (var mod in opened.Values) mod.Dispose();
}

static PackageDataLocation Location(string name, uint radius) => new()
{
    Name = name,
    Flags = APackageData.Flag.Public,
    Location = new LocationTargetRadius
    {
        Target = new LocationFallback { Type = LocationTargetRadius.LocationType.NearEditorLocation, Data = 0 },
        Radius = radius
    }
};
static PackageEvent EmptyEvent()
{
    var result = new PackageEvent();
    result.Topics.Add(new TopicReference());
    return result;
}
static List<object> Differences(object expected, object actual)
{
    var a = Canonical(expected);
    var b = Canonical(actual);
    return a.Keys.Union(b.Keys).Order().Where(k => a.GetValueOrDefault(k) != b.GetValueOrDefault(k))
        .Select(k => (object)new { field = k, expected = a.GetValueOrDefault(k), actual = b.GetValueOrDefault(k) }).ToList();
}
static SortedDictionary<string, string?> Canonical(object record)
{
    var result = new SortedDictionary<string, string?>();
    Visit(record, "$", result);
    return result;
}
static void Visit(object? value, string path, SortedDictionary<string, string?> result, bool useIndices = false)
{
    if (value is null) { result[path] = null; return; }
    var type = value.GetType();
    if (value is IConditionDataGetter condition) useIndices = condition.UseAliases || condition.UsePackageData;
    if (type.Name.StartsWith("FormLinkOrIndex`", StringComparison.Ordinal))
    {
        var member = type.GetProperty(useIndices ? "Index" : "Link")!;
        Visit(member.GetValue(value), path, result, useIndices);
        return;
    }
    if (value is IFormLinkGetter link) { result[path] = link.FormKey.ToString().ToLowerInvariant(); return; }
    if (value is FormKey or ModKey) { result[path] = value.ToString()!.ToLowerInvariant(); return; }
    if (value is ITranslatedStringGetter text) { result[path] = text.String; return; }
    if (type.IsPrimitive || type.IsEnum || value is string || value is decimal)
    {
        result[path] = Convert.ToString(value, CultureInfo.InvariantCulture);
        return;
    }
    if (value is IDictionary dictionary)
    {
        foreach (DictionaryEntry entry in dictionary) Visit(entry.Value, $"{path}[{entry.Key}]", result, useIndices);
        return;
    }
    if (value is IEnumerable list)
    {
        var entries = list.Cast<object>().ToList();
        if (entries.FirstOrDefault() is QuestFragmentAlias)
            entries = entries.Cast<QuestFragmentAlias>().OrderBy(v => v.Property.Object.FormKey).ThenBy(v => v.Property.Alias).Cast<object>().ToList();
        if (entries.FirstOrDefault() is QuestScriptFragment)
            entries = entries.Cast<QuestScriptFragment>().OrderBy(v => v.Stage).ThenBy(v => v.StageIndex).Cast<object>().ToList();
        if (path.EndsWith(".Properties") || path.EndsWith(".Scripts"))
            entries = entries.OrderBy(v => v.GetType().GetProperty("Name")?.GetValue(v)?.ToString()).ToList();
        result[path + ".Count"] = entries.Count.ToString(CultureInfo.InvariantCulture);
        for (var i = 0; i < entries.Count; i++) Visit(entries[i], $"{path}[{i}]", result, useIndices);
        return;
    }
    result[path + ".$type"] = type.Name;
    foreach (var property in type.GetProperties(BindingFlags.Instance | BindingFlags.Public))
    {
        if (property.GetIndexParameters().Length != 0 || !property.CanRead) continue;
        if (property.Name is "Registration" or "StaticRegistration" or "FormLinks" or "ContainedFormLinks"
            or "TitleString" or "FormVersion" or "QuestFormVersion" or "VersionControl" or "Version2"
            or "ObjectFormat" or "IsCompressed") continue;
        if (value is IConditionDataGetter && property.Name.Contains("Unused", StringComparison.Ordinal)) continue;
        var child = property.GetValue(value);
        if (value is QuestAlias && property.Name == "Name" && child is string alias) child = alias.ToLowerInvariant();
        Visit(child, path + "." + property.Name, result, useIndices);
    }
}
record Target(string Master, uint Id, string EditorId, string Source, string Winner);
record Request(string GameData, string Output, string MannequinSource, string MannequinOriginal,
    string QuestsOriginal, Target[] Targets, string Evidence, string[] LoadOrder);
