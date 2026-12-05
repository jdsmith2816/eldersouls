using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;
using Noggog.StructuredStrings;

// dump <outdir> <label=plugin>... [-- keys...]   one normalized text file per record and plugin
// rebase <plan.json> <report.json>               rebuild the General Patch's Serana records on SDA 4.4.1
switch (args[0])
{
    case "dump": Dump.Run(args); break;
    case "rebase": Rebase.Run(args[1], args[2]); break;
    default: throw new ArgumentException($"Unknown verb {args[0]}");
}

record PlanRecord(string Key, string Type, string Winner, bool WinnerIsGp, string? Base);
record PlanTopic(string Winner);
record PlanDa10(string Key, string Script, List<string> Declared, string Base);
record PlanPatch(string Input, string Output);
record Plan(PlanPatch GeneralPatch, string Sda441, string Sde, string StringsFolder, List<PlanRecord> Records, Dictionary<string, PlanTopic> Topics, PlanDa10 Da10, List<string> LoadOrder);

static class Plugins
{
    static readonly Dictionary<string, ISkyrimModDisposableGetter> Cache = new(StringComparer.OrdinalIgnoreCase);
    static readonly Dictionary<string, Dictionary<FormKey, (IDialogTopicGetter Topic, IDialogResponsesGetter Info)>> Infos = new(StringComparer.OrdinalIgnoreCase);

    public static string? StringsFolder;

    public static ISkyrimModDisposableGetter Get(string path)
    {
        if (!Cache.TryGetValue(path, out var mod))
        {
            var builder = SkyrimMod.Create(SkyrimRelease.SkyrimSE).FromPath(path);
            Cache[path] = mod = StringsFolder is null ? builder.Construct() : builder.WithStringsFolder(StringsFolder).Construct();
        }
        return mod;
    }

    public static (IDialogTopicGetter Topic, IDialogResponsesGetter Info)? Info(string path, FormKey key)
    {
        if (!Infos.TryGetValue(path, out var map))
        {
            map = new();
            foreach (var topic in Get(path).DialogTopics)
                foreach (var info in topic.Responses) map[info.FormKey] = (topic, info);
            Infos[path] = map;
        }
        return map.TryGetValue(key, out var hit) ? hit : null;
    }

    public static IMajorRecordGetter? Record(string path, FormKey key, string type) => type switch
    {
        "INFO" => Info(path, key)?.Info,
        "DIAL" => Get(path).DialogTopics.TryGetValue(key, out var t) ? t : null,
        "QUST" => Get(path).Quests.TryGetValue(key, out var q) ? q : null,
        _ => Get(path).EnumerateMajorRecords().FirstOrDefault(r => r.FormKey == key),
    };

    public static MajorRecord Copy(IMajorRecordGetter r)
    {
        var copy = (MajorRecord)r.DeepCopy();
        if (copy is DialogTopic t) t.Responses.Clear();
        Walk.Normalize(copy);
        return copy;
    }
}

static class Rebase
{
    static readonly HashSet<FormKey> Grown = new();

    public static void Run(string planPath, string reportPath)
    {
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
        var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(planPath), options)!;
        Plugins.StringsFolder = plan.StringsFolder;
        var gp = SkyrimMod.CreateFromBinary(plan.GeneralPatch.Input, SkyrimRelease.SkyrimSE);
        var report = new List<object>();
        var owned = new HashSet<FormKey>();
        var mergedTopics = new Dictionary<FormKey, DialogTopic>();

        // Topics before infos, so an added info finds its merged parent.
        foreach (var rec in plan.Records.OrderBy(r => r.Type == "DIAL" ? 0 : 1))
        {
            var key = FormKey.Factory(rec.Key);
            owned.Add(key);
            var winner = Plugins.Record(rec.Winner, key, rec.Type) ?? throw new InvalidDataException($"{rec.Key} missing from winner");
            var sda = Plugins.Record(plan.Sda441, key, rec.Type) ?? throw new InvalidDataException($"{rec.Key} missing from 4.4.1");
            var baseRec = rec.Base is null ? null : Plugins.Record(rec.Base, key, rec.Type);
            var w = Plugins.Copy(winner);
            var a = Plugins.Copy(sda);
            var b = baseRec is null ? null : Plugins.Copy(baseRec);
            var merger = new Merger();
            if (b is null) merger.Conflicts.Add("no pre-4.4.1 base record");
            else merger.Object(rec.Key, b, a, w);
            if (rec.Key is "00321D:Dawnguard.esm")
            {
                var deleted = Plugins.Info(plan.Sde, key)!.Value.Info;
                if (!deleted.IsDeleted) throw new InvalidDataException("SDE courtyard deletion input changed");
                w = Plugins.Copy(deleted);
                merger.Log.Add("IsDeleted: preserve SDE's 1.5.3 courtyard deletion");
            }
            else if (rec.Key is "004B13:Dawnguard.esm" or "004B32:Dawnguard.esm")
            {
                var source = (DialogResponses)Plugins.Copy(Plugins.Info(plan.Sde, key)!.Value.Info);
                var limit = source.Conditions.Single(c => Walk.Describe(c) == "GetStage(Quest=005044:Dawnguard.esm) LessThan 200");
                var info = (DialogResponses)w;
                if (!info.Conditions.Any(c => Merger.Eq(c, limit)))
                {
                    info.Conditions.Insert(0, limit.DeepCopy());
                    merger.Log.Add("Conditions: preserve SDE's DLC1VQ03Hunter <200 AND gate");
                }
            }
            var changed = !Merger.Eq(w, Plugins.Copy(winner));
            if (w is DialogTopic topic) mergedTopics[key] = topic;
            string action = "unchanged";
            if (changed)
            {
                try { Place(gp, w, rec, plan, mergedTopics); }
                catch (InvalidDataException e) { throw new InvalidDataException($"{e.Message}; merge log: {string.Join(" | ", merger.Log.Concat(merger.Conflicts))}"); }
                action = rec.WinnerIsGp ? "replaced" : "added";
            }
            report.Add(new
            {
                key = rec.Key, type = rec.Type, editorId = winner.EditorID, winner = Path.GetFileName(rec.Winner),
                @base = rec.Base is null ? null : Path.GetFileName(rec.Base), action,
                log = merger.Log, conflicts = merger.Conflicts,
                links = changed ? w.EnumerateFormLinks().Select(l => l.FormKey.ToString()).Distinct().Order().ToList() : [],
                scripts = changed ? Scripts(w) : [],
                baseScripts = changed && baseRec is not null ? Scripts(baseRec) : [],
            });
        }

        report.Add(Da10(gp, plan.Da10, owned));
        report.Add(Friendship(gp, plan.Sda441, owned));
        report.Add(StartingDrain(gp, plan.Sda441, owned));
        // Masters: keep the input list and add any newly referenced plugin in load-order position.
        var needed = gp.EnumerateMajorRecords().Where(r => owned.Contains(r.FormKey) || IsParentTopic(r, owned, gp))
            .SelectMany(r => r.EnumerateFormLinks().Select(l => l.FormKey.ModKey).Append(r.FormKey.ModKey)).Where(m => m != gp.ModKey && !m.IsNull).ToHashSet();
        var masters = gp.ModHeader.MasterReferences.Select(m => m.Master).ToList();
        var order = plan.LoadOrder.Select(n => ModKey.FromNameAndExtension(n)).ToList();
        foreach (var m in needed.Where(m => !masters.Contains(m)))
        {
            var idx = order.IndexOf(m);
            if (idx < 0) throw new InvalidDataException($"New master {m} is not in the load order");
            var at = masters.FindIndex(x => order.IndexOf(x) > idx);
            masters.Insert(at < 0 ? masters.Count : at, m);
            Console.WriteLine($"Added master {m}");
        }
        gp.ModHeader.MasterReferences.Clear();
        gp.ModHeader.MasterReferences.AddRange(masters.Select(m => new MasterReference { Master = m }));
        Directory.CreateDirectory(Path.GetDirectoryName(plan.GeneralPatch.Output)!);
        gp.BeginWrite.ToPath(plan.GeneralPatch.Output)
            .WithNoLoadOrder()
            .WithMastersListContent(MastersListContentOption.NoCheck)
            .WithMastersListOrdering(masters)
            .Write();
        // Topics this repair created or added infos to carry a new info count (TIFC), so their rewritten bytes stay.
        var parents = Grown.Select(k => k.ToString()).Order().ToList();
        File.WriteAllText(reportPath, JsonSerializer.Serialize(new { records = report, owned = owned.Select(k => k.ToString()).Order(), parentTopics = parents, masters = masters.Select(m => m.ToString()) }, options));
        Console.WriteLine($"Wrote {plan.GeneralPatch.Output}");
    }

    static bool IsParentTopic(IMajorRecordGetter r, HashSet<FormKey> owned, SkyrimMod gp) =>
        r is IDialogTopicGetter t && t.Responses.Any(i => owned.Contains(i.FormKey));

    static void Place(SkyrimMod gp, MajorRecord rec, PlanRecord plan, Plan p, Dictionary<FormKey, DialogTopic> merged)
    {
        switch (rec)
        {
            case DialogTopic topic:
                if (gp.DialogTopics.TryGetValue(topic.FormKey, out var existing))
                {
                    var infos = existing.Responses.ToList();
                    gp.DialogTopics.Remove(topic.FormKey);
                    Util.Set(topic.Responses, infos);
                }
                gp.DialogTopics.Add(topic);
                break;
            case DialogResponses info:
                var parent = Plugins.Info(plan.Winner, info.FormKey)!.Value.Topic;
                if (!gp.DialogTopics.TryGetValue(parent.FormKey, out var gpTopic))
                {
                    if (merged.TryGetValue(parent.FormKey, out var mt)) gpTopic = (DialogTopic)mt.DeepCopy();
                    else
                    {
                        var src = p.Topics.TryGetValue(parent.FormKey.ToString(), out var t) ? t.Winner : plan.Winner;
                        var winnerTopic = Plugins.Record(src, parent.FormKey, "DIAL") ?? parent;
                        gpTopic = (DialogTopic)winnerTopic.DeepCopy();
                    }
                    gpTopic.Responses.Clear();
                    gp.DialogTopics.Add(gpTopic);
                }
                var idx = gpTopic.Responses.FindIndex(x => x.FormKey == info.FormKey);
                if (idx >= 0) gpTopic.Responses[idx] = info;
                else { gpTopic.Responses.Add(info); Grown.Add(gpTopic.FormKey); }
                break;
            case Quest quest:
                gp.Quests.Set(quest);
                break;
            default:
                throw new InvalidDataException($"No placement rule for {rec.GetType().Name} {rec.FormKey}");
        }
    }

    static object Da10(SkyrimMod gp, PlanDa10 plan, HashSet<FormKey> owned)
    {
        var key = FormKey.Factory(plan.Key);
        owned.Add(key);
        var quest = gp.Quests[key];
        var declared = plan.Declared.Select(d => d.ToLowerInvariant()).ToHashSet();
        var script = quest.VirtualMachineAdapter!.Scripts.Single(s => s.Name.Equals(plan.Script, StringComparison.OrdinalIgnoreCase));
        var removed = script.Properties.Where(p => !declared.Contains(p.Name.ToLowerInvariant())).Select(p => p.Name).ToList();
        script.Properties.RemoveAll(p => !declared.Contains(p.Name.ToLowerInvariant()));
        return new
        {
            key = plan.Key, type = "QUST", editorId = quest.EditorID, action = removed.Count > 0 ? "replaced" : "unchanged",
            log = removed.Select(n => $"{plan.Script}: removed property {n}, which the winning script does not declare").ToList(),
            conflicts = new List<string>(),
            links = quest.EnumerateFormLinks().Select(l => l.FormKey.ToString()).Distinct().Order().ToList(),
            scripts = Scripts(quest),
            baseScripts = Scripts(Plugins.Record(plan.Base, key, "QUST")!),
        };
    }

    static object Friendship(SkyrimMod gp, string sdaPath, HashSet<FormKey> owned)
    {
        var sda = Plugins.Get(sdaPath);
        var key = new FormKey(sda.ModKey, 0x74A855);
        var perk = new FormKey(sda.ModKey, 0x74A854);
        var upstream = sda.MagicEffects[key];
        if (upstream.PerkToApply.FormKey != new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x10D969))
            throw new InvalidDataException("SDA friendship perk input changed");
        if (!sda.Perks.ContainsKey(perk))
            throw new InvalidDataException("SDA friendship +3% perk is missing");
        var bond = upstream.DeepCopy();
        bond.PerkToApply.SetTo(perk);
        var changed = !gp.MagicEffects.TryGetValue(key, out var existing) || !Merger.Eq(bond, existing);
        gp.MagicEffects.Set(bond);
        owned.Add(key);
        return new
        {
            key = key.ToString(), type = "MGEF", editorId = bond.EditorID,
            action = changed ? "replaced" : "unchanged",
            log = new[] { "DATA.PerkToApply: use SDA's advertised +3% perk" },
            conflicts = Array.Empty<string>(),
            links = bond.EnumerateFormLinks().Select(l => l.FormKey.ToString()).Distinct().Order().ToList(),
            scripts = Scripts(bond), baseScripts = Scripts(upstream),
        };
    }

    static object StartingDrain(SkyrimMod gp, string sdaPath, HashSet<FormKey> owned)
    {
        var key = FormKey.Factory("002B6E:Dawnguard.esm");
        var spell = FormKey.Factory("011F32:Dawnguard.esm");
        var upstream = Plugins.Get(sdaPath).Quests[key];
        var exists = gp.Quests.TryGetValue(key, out var existing);
        var quest = exists ? existing! : upstream.DeepCopy();
        var alias = quest.Aliases.Single(a => a.ID == 3);
        var changed = !alias.Spells.Any(s => s.FormKey == spell);
        if (changed) alias.Spells.Add(new FormLink<ISpellGetter>(spell));
        gp.Quests.Set(quest);
        owned.Add(key);
        return new
        {
            key = key.ToString(), type = "QUST", editorId = quest.EditorID,
            action = changed ? exists ? "replaced" : "added" : "unchanged",
            log = new[] { "Alias 3.Spells: restore USSEP's starting DLC1SeranaDrain02" },
            conflicts = Array.Empty<string>(),
            links = quest.EnumerateFormLinks().Select(l => l.FormKey.ToString()).Distinct().Order().ToList(),
            scripts = Scripts(quest), baseScripts = Scripts(upstream),
        };
    }

    static List<object> Scripts(IMajorRecordGetter r)
    {
        var list = new List<object>();
        void Add(string owner, IEnumerable<IScriptEntryGetter> scripts)
        {
            foreach (var s in scripts)
                list.Add(new { owner, name = s.Name, properties = s.Properties.Select(p => new { p.Name, kind = p.GetType().Name, value = PropValue(p) }).ToList() });
        }
        switch (r)
        {
            case IQuestGetter { VirtualMachineAdapter: { } qa }:
                Add("quest", qa.Scripts);
                foreach (var al in qa.Aliases) Add($"alias {al.Property.Alias}", al.Scripts);
                if (qa.Fragments.Count > 0) list.Add(new { owner = "fragments", name = qa.FileName, fragments = qa.Fragments.Select(f => f.FragmentName).ToList() });
                break;
            case IDialogResponsesGetter { VirtualMachineAdapter: { } ia }:
                Add("info", ia.Scripts);
                if (ia.ScriptFragments is { } sf)
                    list.Add(new { owner = "fragments", name = sf.FileName, fragments = new[] { sf.OnBegin?.FragmentName, sf.OnEnd?.FragmentName }.Where(x => x != null).ToList() });
                break;
            case IHaveVirtualMachineAdapterGetter { VirtualMachineAdapter: { } vm }:
                Add("record", vm.Scripts);
                break;
        }
        return list;
    }

    static string PropValue(IScriptPropertyGetter p) => p switch
    {
        IScriptObjectPropertyGetter o => $"{o.Object.FormKey} alias={o.Alias}",
        _ => Merger.Show(p),
    };

}

static class Dump
{
    public static void Run(string[] args)
    {
        var sep = Array.IndexOf(args, "--");
        var plugins = args[2..(sep < 0 ? args.Length : sep)].Select(a => a.Split('=', 2)).ToArray();
        var keys = (sep < 0 ? [] : args[(sep + 1)..]).Select(k => FormKey.Factory(k)).ToHashSet();
        foreach (var p in plugins)
        {
            using var mod = SkyrimMod.CreateFromBinaryOverlay(p[1], SkyrimRelease.SkyrimSE);
            foreach (var r in mod.EnumerateMajorRecords())
            {
                if (keys.Count > 0 && !keys.Contains(r.FormKey)) continue;
                var dir = Path.Combine(args[1], $"{r.FormKey.ModKey.Name}_{r.FormKey.ID:X6}_{r.EditorID}".Replace(' ', '_'));
                Directory.CreateDirectory(dir);
                File.WriteAllText(Path.Combine(dir, p[0] + ".txt"), Text(r));
            }
        }
    }

    public static string Text(IMajorRecordGetter r)
    {
        var copy = (MajorRecord)r.DeepCopy();
        if (copy is IHaveVirtualMachineAdapter { VirtualMachineAdapter: { } vm })
            foreach (var s in vm.Scripts) Sort(s.Properties);
        if (copy is DialogTopic topic) topic.Responses.Clear();
        if (copy is Quest { VirtualMachineAdapter: { } qa })
        {
            var frags = qa.Fragments.OrderBy(f => f.Stage).ThenBy(f => f.StageIndex).ToList();
            Util.Set(qa.Fragments, frags);
            foreach (var al in qa.Aliases) foreach (var s in al.Scripts) Sort(s.Properties);
            Util.Set(qa.Aliases, qa.Aliases.OrderBy(a => a.Property.Alias).ToList());
        }
        var sb = new StructuredStringBuilder();
        ((IPrintable)copy).Print(sb, null);
        sb.AppendLine("CONDITIONS");
        foreach (var c in Walk.Conditions(copy)) sb.AppendLine("  " + Walk.Describe(c));
        sb.AppendLine("LINKS");
        foreach (var l in copy.EnumerateFormLinks().Select(l => $"{l.Type.Name} {l.FormKey}").Order()) sb.AppendLine("  " + l);
        return sb.ToString();
    }

    static void Sort(Noggog.ExtendedList<ScriptProperty> props) =>
        Util.Set(props, props.OrderBy(x => x.Name, StringComparer.OrdinalIgnoreCase).ToList());
}

static class Util
{
    public static void Set<T>(IList<T> list, IEnumerable<T> items)
    {
        var copy = items.ToList();
        list.Clear();
        foreach (var i in copy) list.Add(i);
    }
}
