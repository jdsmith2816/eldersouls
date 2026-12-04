using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;

// The Statue of Mara's warning for starts whose first respawn point is deferred (#228). Each deferred start's topic info
// stops saying goodbye and continues invisibly into one of two new statue topics, whose single info shows the warning.
static class StatueWarning
{
    const DialogResponses.Flag Goodbye = DialogResponses.Flag.Goodbye;
    const DialogResponses.Flag Continue = DialogResponses.Flag.InvisibleContinue;
    const DialogResponses.Flag LineFlags = DialogResponses.Flag.Goodbye | DialogResponses.Flag.ForceSubtitle | DialogResponses.Flag.NoLipFile;

    static FormKey Key(string identity)
    {
        var parts = identity.Split(':');
        return new(ModKey.FromNameAndExtension(parts[0]), Convert.ToUInt32(parts[1], 16));
    }

    static string Id(FormKey key) => $"{key.ModKey}:{key.ID:X6}";

    public static void Build(string planPath)
    {
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
        var plan = JsonSerializer.Deserialize<StatuePlan>(File.ReadAllText(planPath), options)!;
        var own = ModKey.FromNameAndExtension(Path.GetFileName(plan.Output));
        var providers = plan.Providers.Where(path => ModKey.FromNameAndExtension(Path.GetFileName(path)) != own).ToArray();
        var loadOrder = providers.Select(path => ModKey.FromNameAndExtension(Path.GetFileName(path))).ToList();
        var anchor = loadOrder.IndexOf(ModKey.FromNameAndExtension(plan.After));
        if (anchor < 0)
            throw new InvalidDataException($"{plan.After} is not in the active load order");
        FormKey quest = Key(plan.Quest), speaker = Key(plan.Speaker), branch = Key(plan.Branch);
        var wanted = plan.Warnings.ToDictionary(row => Key(row.Info));
        var owners = wanted.Keys.Select(key => key.ModKey).Append(quest.ModKey).Append(speaker.ModKey).Append(branch.ModKey).ToHashSet();
        var versions = wanted.Keys.ToDictionary(key => key, _ => new List<(int Slot, FormKey Topic, DialogResponses Info)>());
        var topics = new Dictionary<FormKey, List<(int Slot, DialogTopic Topic)>>();
        string? questEdid = null;
        FormKey? voiceType = null;
        var branchSlot = -1;
        for (var slot = 0; slot < providers.Length; slot++)
        {
            using var provider = SkyrimMod.CreateFromBinaryOverlay(providers[slot], SkyrimRelease.SkyrimSE);
            if (!owners.Contains(provider.ModKey) && !provider.ModHeader.MasterReferences.Any(master => owners.Contains(master.Master)))
                continue;
            foreach (var topic in provider.DialogTopics)
            {
                var found = false;
                foreach (var info in topic.Responses.Where(info => wanted.ContainsKey(info.FormKey)))
                {
                    versions[info.FormKey].Add((slot, topic.FormKey, info.DeepCopy()));
                    found = true;
                }
                if (!found)
                    continue;
                var copy = topic.DeepCopy();
                copy.Responses.Clear();
                if (!topics.TryGetValue(topic.FormKey, out var list))
                    topics[topic.FormKey] = list = [];
                list.Add((slot, copy));
            }
            if (provider.Quests.TryGetValue(quest, out var questRecord))
                questEdid = questRecord.EditorID;
            if (provider.TalkingActivators.TryGetValue(speaker, out var statue))
                voiceType = statue.Voice.FormKeyNullable;
            if (provider.DialogBranches.ContainsKey(branch))
                branchSlot = slot;
        }
        if (questEdid is null || questEdid.Length < 10)
            throw new InvalidDataException($"Quest {plan.Quest} is missing or its editor ID is shorter than the 10 characters voice paths take");
        if (voiceType is null)
            throw new InvalidDataException($"Talking activator {plan.Speaker} is missing or has no voice type");
        if (branchSlot < 0)
            throw new InvalidDataException($"Dialogue branch {plan.Branch} is missing");
        var voiceOwner = providers.Single(path => ModKey.FromNameAndExtension(Path.GetFileName(path)) == voiceType.Value.ModKey);
        string voiceEdid;
        using (var source = SkyrimMod.CreateFromBinaryOverlay(voiceOwner, SkyrimRelease.SkyrimSE))
            voiceEdid = source.VoiceTypes[voiceType.Value].EditorID!;

        var mod = new SkyrimMod(own, SkyrimRelease.SkyrimSE);
        mod.ModHeader.Flags |= SkyrimModHeader.HeaderFlag.Small;
        Condition? speakerCondition = null;
        var overridden = new List<object>();
        var newTopics = plan.Topics.ToDictionary(row => row.Kind, row => new FormKey(own, Convert.ToUInt32(row.Topic, 16)));
        foreach (var group in wanted.Keys.GroupBy(key => versions[key].LastOrDefault().Topic))
        {
            var topicKey = group.Key;
            if (topicKey.IsNull)
                throw new InvalidDataException($"No active plugin defines {string.Join(", ", group.Select(Id))}");
            var topic = topics[topicKey].Last(row => row.Slot <= anchor).Topic.DeepCopy();
            if (topic.Quest.FormKey != quest)
                throw new InvalidDataException($"Topic {Id(topicKey)} belongs to {Id(topic.Quest.FormKey)}, not {plan.Quest}");
            foreach (var key in group.OrderBy(key => key.ID))
            {
                var entry = wanted[key];
                var late = versions[key].Where(row => row.Slot > anchor).Select(row => loadOrder[row.Slot].ToString()).ToArray();
                if (late.Length > 0)
                    throw new InvalidDataException($"{string.Join(", ", late)} load after {plan.After} and override {entry.Info}");
                var winner = versions[key][^1];
                var info = winner.Info.DeepCopy();
                var flags = info.Flags?.Flags ?? 0;
                if ((flags & Goodbye) == 0 || (flags & Continue) != 0 || info.LinkTo.Count > 0)
                    throw new InvalidDataException($"{entry.Info} ({entry.Start}) is no longer a goodbye line without links: ENAM 0x{(int)flags:X4}, {info.LinkTo.Count} links");
                speakerCondition ??= info.Conditions.FirstOrDefault(condition =>
                    condition.Data is GetIsIDConditionData data && data.Object.Link.FormKey == speaker)?.DeepCopy();
                info.Flags!.Flags = (flags & ~Goodbye) | Continue;
                info.LinkTo.Add(new FormLink<IDialogTopicGetter>(newTopics[entry.Kind]));
                topic.Responses.Add(info);
                overridden.Add(new { info = entry.Info, start = entry.Start, kind = entry.Kind, topic = Id(topicKey), topic_edid = topic.EditorID,
                    winner = loadOrder[winner.Slot].ToString(), providers = versions[key].Select(row => loadOrder[row.Slot].ToString()).ToArray(),
                    flags_before = $"0x{(int)flags:X4}", flags_after = $"0x{(int)info.Flags.Flags:X4}", link = Id(newTopics[entry.Kind]) });
            }
            mod.DialogTopics.Add(topic);
        }
        if (speakerCondition is null)
            throw new InvalidDataException($"No overridden info carries GetIsID({plan.Speaker}) to copy onto the warning");
        var voiceFiles = new List<object>();
        foreach (var row in plan.Topics)
        {
            if (row.Edid.Length > 15)
                throw new InvalidDataException($"Topic editor ID {row.Edid} is longer than the 15 characters voice paths take");
            var topic = new DialogTopic(newTopics[row.Kind], SkyrimRelease.SkyrimSE) {
                EditorID = row.Edid, Priority = 50, Category = DialogTopic.CategoryEnum.Topic, Subtype = DialogTopic.SubtypeEnum.Custom,
                SubtypeName = new RecordType("CUST"), FormVersion = 44,
            };
            topic.Quest.SetTo(quest);
            topic.Branch.SetTo(branch);
            var info = new DialogResponses(new FormKey(own, Convert.ToUInt32(row.Info, 16)), SkyrimRelease.SkyrimSE) {
                Flags = new DialogResponseFlags { Flags = LineFlags }, FormVersion = 44,
            };
            info.Responses.Add(new DialogResponse { Emotion = Emotion.Neutral, EmotionValue = 50, ResponseNumber = 1, Text = row.Text });
            info.Conditions.Add(speakerCondition.DeepCopy());
            topic.Responses.Add(info);
            mod.DialogTopics.Add(topic);
            voiceFiles.Add(new { kind = row.Kind, info = Id(info.FormKey), text = row.Text,
                path = $"Sound/Voice/{own.FileName}/{voiceEdid}/{questEdid[..10]}_{row.Edid}_{info.FormKey.ID:X8}_1.fuz".ToLowerInvariant() });
        }
        mod.BeginWrite.ToPath(plan.Output).WithNoLoadOrder()
            .WithMastersListContent(MastersListContentOption.Iterate)
            .WithMastersListOrdering(loadOrder)
            .Write();

        using var written = SkyrimMod.CreateFromBinaryOverlay(plan.Output, SkyrimRelease.SkyrimSE);
        if ((written.ModHeader.Flags & SkyrimModHeader.HeaderFlag.Small) == 0)
            throw new InvalidDataException("The statue plugin is not ESL-flagged");
        var writtenInfos = written.DialogTopics.SelectMany(topic => topic.Responses.Select(info => (Topic: topic, Info: info))).ToArray();
        foreach (var (key, entry) in wanted)
        {
            var info = writtenInfos.Single(row => row.Info.FormKey == key).Info;
            if ((info.Flags!.Flags & (Goodbye | Continue)) != Continue || info.LinkTo.Select(link => link.FormKey).SingleOrDefault() != newTopics[entry.Kind])
                throw new InvalidDataException($"Written override {entry.Info} does not continue into its {entry.Kind} warning");
        }
        foreach (var row in plan.Topics)
        {
            var info = writtenInfos.Single(item => item.Topic.FormKey == newTopics[row.Kind]).Info;
            if (info.Responses.Single().Text.String != row.Text || info.Flags!.Flags != LineFlags)
                throw new InvalidDataException($"Written warning {row.Kind} does not match the plan");
        }
        if (writtenInfos.Length != wanted.Count + plan.Topics.Length)
            throw new InvalidDataException("The statue plugin holds infos outside the plan");
        File.WriteAllText(plan.Report, JsonSerializer.Serialize(new {
            masters = written.ModHeader.MasterReferences.Select(master => master.Master.ToString()).ToArray(),
            esl = true, quest = questEdid, voice_type = voiceEdid,
            line_flags = $"0x{(int)LineFlags:X4}",
            topics = plan.Topics.Select(row => new { kind = row.Kind, edid = row.Edid, topic = Id(newTopics[row.Kind]),
                info = Id(new FormKey(own, Convert.ToUInt32(row.Info, 16))), text = row.Text }),
            overrides = overridden, voice_files = voiceFiles,
        }, options));
    }
}

record StatuePlan(string[] Providers, string Output, string Report, string After, string Quest, string Speaker, string Branch,
    StatueTopic[] Topics, StatueEntry[] Warnings);
record StatueTopic(string Kind, string Topic, string Info, string Edid, string Text);
record StatueEntry(string Info, string Start, string Kind);
