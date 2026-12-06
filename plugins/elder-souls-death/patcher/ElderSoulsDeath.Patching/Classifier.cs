using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using static ElderSoulsDeath.Patching.PackReader;

namespace ElderSoulsDeath.Patching;

public static class Classifier
{
    public static AuditReport Run(InputSnapshot input, Catalog catalog)
    {
        var findings = new List<Finding>();
        var errors = input.Errors.ToList();
        var coverage = new SortedDictionary<string, int>(StringComparer.Ordinal);
        var plugins = input.Plugins.Select(p => p.Name).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var records = input.Records;
        var automaticRows = new JsonArray();
        var reviews = catalog.Approvals.Where(a => a.Applies(input)).Select(a => (Approval: a, Changes: a.Changes(input))).ToArray();
        var validReviews = reviews.Where(r => ReviewApproval.Unchanged(r.Changes)).Select(r => r.Approval).ToArray();
        var approvedFindings = validReviews.SelectMany(a => a.PortableFingerprints.Select(f => (a.Kind, a.Id, Fingerprint: f))).ToHashSet();
        void Count(string name) => coverage[name] = coverage.GetValueOrDefault(name) + 1;
        JsonNode? ReviewEvidence(JsonNode? node, string? origin = null)
        {
            if (node is JsonObject obj)
            {
                var id = obj["Id"]?.GetValue<string>() ?? origin;
                var source = id is null ? null : records.GetValueOrDefault(id)?.ReviewRecord;
                var result = new JsonObject();
                foreach (var (key, value) in obj)
                    result[key] = key switch
                    {
                        "Winner" when id is not null => JsonValue.Create(source?.Winner),
                        "RawSha256" when id is not null => JsonValue.Create(source?.RawSha256),
                        _ => ReviewEvidence(value)
                    };
                return result;
            }
            if (node is JsonArray array) return new JsonArray(array.Select(n => ReviewEvidence(n)).ToArray());
            return node?.DeepClone();
        }
        void Add(string kind, string id, string reason, string action, object evidence)
        {
            var node = JsonSerializer.SerializeToNode(evidence)!;
            var related = records.GetValueOrDefault(id)?.ReviewRecord;
            var digest = Identity.Digest(new { version = "esd-portable-1", kind, id, evidence = ReviewEvidence(node, id), record = related });
            if (approvedFindings.Contains((kind, id, digest))) { Count("explicit_decisions"); return; }
            if (!findings.Any(f => f.Kind == kind && f.Id == id && f.Fingerprint == digest)) findings.Add(new(kind, id, reason, action, node, digest));
        }
        var accepted = new List<PackInput>();
        var keys = new HashSet<string>(StringComparer.Ordinal);
        var indices = new Dictionary<int, string>();
        var ownerSlots = new HashSet<int>();
        foreach (var pack in input.Packs.OrderBy(p => p.FileName.ToLowerInvariant(), StringComparer.Ordinal))
        {
            var missing = Strings(pack.Data["requires"]).Where(p => !plugins.Contains(p)).ToArray();
            if (missing.Length != 0)
            {
                Add("missing_dependencies", Text(pack.Data, "id")!, "The installed pack is skipped because required plugins are not loaded.",
                    "Enable the required plugins or remove this integration pack.", new { pack.FileName, pack.Provider, missing });
                continue;
            }
            var duplicate = Rows(pack.Data["domains"]).Select(d => Text(d, "key")!).GroupBy(k => k).Any(g => g.Count() > 1)
                || Rows(pack.Data["domains"]).Any(d => keys.Contains(Text(d, "key")!));
            if (duplicate)
            {
                errors.Add($"Pack {pack.FileName} repeats a domain key. The native loader rejects the whole later pack.");
                continue;
            }
            foreach (var domain in Rows(pack.Data["domains"]))
            {
                var key = Text(domain, "key")!;
                keys.Add(key);
                var index = domain["index"]!.GetValue<int>();
                if (indices.TryGetValue(index, out var other)) errors.Add($"Domain slot {index} is shared by {other} and {key}.");
                else indices[index] = key;
            }
            foreach (var owner in Rows(pack.Data["recovery_owners"]))
                if (!ownerSlots.Add(owner["index"]!.GetValue<int>())) errors.Add($"Duplicate recovery-owner slot in {pack.FileName}.");
            accepted.Add(pack);
            Count("covered_packs");
        }
        foreach (var pack in catalog.Packs)
        {
            var id = Text(pack.Data, "id")!;
            if (Strings(pack.Data["requires"]).All(plugins.Contains) && !accepted.Any(p => Text(p.Data, "id") == id))
                Add("missing_packs", id, "Loaded plugins have a reviewed integration, but no applicable installed pack.",
                    "Install the released integration pack and its companion scripts and plugins.", new { requires = Strings(pack.Data["requires"]).ToArray() });
        }
        var domains = accepted.SelectMany(p => Rows(p.Data["domains"])).ToArray();
        var gates = accepted.SelectMany(p => Rows(p.Data["gates"])).ToArray();
        var unsafeCells = accepted.SelectMany(p => Strings(p.Data["unsafe_cells"])).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var byForm = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
        foreach (var domain in domains)
            foreach (var form in new[] { "worlds", "cells", "locations" }.SelectMany(f => Strings(domain[f])))
            {
                if (!byForm.TryGetValue(form, out var set)) byForm[form] = set = [];
                set.Add(Text(domain, "key")!);
            }
        HashSet<string> Domains(string? id)
        {
            var result = new HashSet<string>(StringComparer.Ordinal);
            if (id is null) return result;
            var record = records.GetValueOrDefault(id);
            var cell = record?.Cell is string cellId ? records.GetValueOrDefault(cellId) : null;
            foreach (var form in new[] { id, record?.Cell, record?.World, cell?.World })
                if (form is not null && byForm.TryGetValue(form, out var set)) result.UnionWith(set);
            var location = record?.Location ?? cell?.Location;
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            while (location is not null && seen.Add(location))
            {
                if (byForm.TryGetValue(location, out var set)) result.UnionWith(set);
                location = records.GetValueOrDefault(location)?.Parent;
            }
            return result;
        }
        var returnable = ReturnableSpaces(records);
        foreach (var approval in validReviews.Where(a => a.Kind is "realm" or "worlds" or "cells"
                     && a.Policy["classification"]?.GetValue<string>() == "Returnable" && a.Policy["required_domain"] is null))
            returnable.Add(approval.Id);
        var nonplayable = validReviews.Where(a => a.Kind == "realm" && a.Policy["nonplayable_or_test"]?.GetValue<bool>() == true)
            .Select(a => a.Id).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var candidateCells = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        void Candidate(string? id)
        {
            if (id is not null && records.TryGetValue(id, out var cell) && cell.Type == "CELL" && (cell.DataFlags & 1) != 0 && !cell.Deleted
                && !Regex.IsMatch(cell.EditorId ?? "", "debug|test|holding|actorroom|creat.*actor|resource", RegexOptions.IgnoreCase)) candidateCells.Add(id);
        }
        foreach (var cell in records.Values.Where(r => r.Type == "CELL"))
            if (Domains(cell.Id).Count != 0 || catalog.Realms.TryGetValue(cell.Id, out var review) && review["required_domain"] is not null) Candidate(cell.Id);
        var doorsByBase = records.Values.Where(r => r.Base is not null && r.Target is not null && !r.Deleted)
            .GroupBy(r => r.Base!, StringComparer.OrdinalIgnoreCase).ToDictionary(g => g.Key, g => g.ToArray(), StringComparer.OrdinalIgnoreCase);
        foreach (var call in input.Calls)
        {
            if (Regex.IsMatch(call.Method, "^(MoveTo|Game.FastTravel)$", RegexOptions.IgnoreCase)
                && (call.Method.Equals("Game.FastTravel", StringComparison.OrdinalIgnoreCase) || TransitionScanner.IsPlayer(call.Object, records, true)))
            {
                var target = Resolve(call.Arguments.FirstOrDefault() as FormValue, records);
                Candidate(target is null ? null : records.GetValueOrDefault(target)?.Cell);
            }
            if (!Regex.IsMatch(call.Method, "^(Lock|BlockActivation|SetLockLevel|(?:TryTo)?Disable(?:NoWait)?)$", RegexOptions.IgnoreCase)) continue;
            var first = call.Arguments.FirstOrDefault();
            if (Regex.IsMatch(call.Method, "^(Lock|BlockActivation)$", RegexOptions.IgnoreCase) && (first is false || first is int zero && zero == 0)) continue;
            if (call.Method.Equals("SetLockLevel", StringComparison.OrdinalIgnoreCase) && first is int level && level < 255) continue;
            var trigger = Resolve(call.Object as FormValue, records);
            if (trigger is null) continue;
            var placed = records.GetValueOrDefault(trigger);
            var affected = placed?.Target is not null ? new[] { placed } : doorsByBase.GetValueOrDefault(trigger) ?? [];
            foreach (var door in affected)
            {
                Candidate(door.Cell);
                Candidate(door.Target is null ? null : records.GetValueOrDefault(door.Target)?.Cell);
            }
        }
        foreach (var record in records.Values.Where(r => !r.Deleted && (r.Type == "WRLD" && r.Id != "Skyrim.esm:00003C" || r.Type == "CELL" && candidateCells.Contains(r.Id))))
        {
            var matched = Domains(record.Id);
            catalog.Realms.TryGetValue(record.Id, out var review);
            var required = review?["required_domain"]?.GetValue<string>();
            if (required is not null && !keys.Contains(required))
                Add(record.Type == "WRLD" ? "worlds" : "cells", record.Id, "A reviewed guarded realm has no installed domain.",
                    "Install or rebuild the integration that owns this domain.", new { required, record.RawSha256, record.DataFlags });
            else if (matched.Count != 0 || unsafeCells.Contains(record.Id)) Count("realms_policy");
            else if (nonplayable.Contains(record.Id) || Regex.IsMatch(record.EditorId ?? "", "test|holding|fxlight|windhelmpit", RegexOptions.IgnoreCase)) Count("realms_nonplayable");
            else if (returnable.Contains(record.Id)) Count("realms_returnable");
            else if (!Owned(record.Id)) Add(record.Type == "WRLD" ? "worlds" : "cells", record.Id,
                "No installed pack or reviewed ordinary return route covers this realm.", "Review its player entries, return branches, and recovery ownership. Do not install the draft as policy.",
                new { record.EditorId, record.World, record.Location, record.DataFlags, record.RawSha256, return_route = returnable.Contains(record.Id) });
        }
        foreach (var door in records.Values.Where(r => r.Type == "REFR" && !r.Deleted && r.Target is not null))
        {
            if (!records.TryGetValue(door.Target!, out var destination) || destination.Deleted)
            {
                Add("missing_forms", door.Id, "A load door has no live destination in the winning load order.", "Repair the winning door record or its dependencies.", new { door.Target });
                continue;
            }
            var matches = Domains(destination.Id);
            var external = matches.Except(Domains(door.Id)).ToArray();
            var gate = gates.LastOrDefault(g => Text(g, "trigger")!.Equals(door.Id, StringComparison.OrdinalIgnoreCase))
                ?? gates.LastOrDefault(g => Text(g, "trigger")!.Equals(door.Base, StringComparison.OrdinalIgnoreCase));
            var automatic = door.Base is string baseId && records.TryGetValue(baseId, out var baseRecord) && baseRecord.Type == "DOOR" && (baseRecord.DataFlags & 2) != 0;
            var guarded = domains.Any(d => matches.Contains(Text(d, "key")!) && Text(d, "classification") != "Returnable") || gate?["intercept"]?.GetValue<bool>() == true;
            var covered = door.Base is string b && records.GetValueOrDefault(b)?.Type == "DOOR" && (matches.Count != 0 || gate?["intercept"]?.GetValue<bool>() == true);
            if (automatic) Count(covered ? "automatic_doors_covered" : "automatic_doors_uncovered");
            if (automatic) automaticRows.Add(JsonSerializer.SerializeToNode(new
            {
                door = door.Id, plugin = door.Id[..door.Id.LastIndexOf(':')], winner = door.Winner,
                destination = destination.Id, destination_cell = destination.Cell,
                domains = matches.Order(StringComparer.Ordinal).ToArray(), guarded, covered, @base = door.Base,
                fnam = records.GetValueOrDefault(door.Base!)?.DataFlags, initially_disabled = door.InitiallyDisabled,
                scripts = door.Scripts.Select(s => s.Name).ToArray()
            }));
            if (automatic && guarded && !covered)
                Add("automatic_doors", door.Id, "An automatic door enters guarded space but native tracking cannot admit it.", "Review its base, XTEL destination, and interception binding.", new { door, destination, domains = matches });
            if (external.Length != 0) Count("entries_native_domain");
        }
        foreach (var call in input.Calls.Where(c => Regex.IsMatch(c.Method, "^(MoveTo|Game.FastTravel)$", RegexOptions.IgnoreCase)))
        {
            if (!call.Method.Equals("Game.FastTravel", StringComparison.OrdinalIgnoreCase) && !TransitionScanner.IsPlayer(call.Object, records, true)) continue;
            if (Owned(call.Record)) { Count("teleports_death_system"); continue; }
            var target = call.Arguments.FirstOrDefault() as FormValue;
            var identity = Resolve(target, records);
            var destination = identity is null ? null : records.GetValueOrDefault(identity);
            if (destination?.Deleted == true) destination = null;
            if (destination is not null && (Domains(destination.Id).Count != 0 || unsafeCells.Contains(destination.Cell ?? ""))) Count("teleports_policy");
            else if (destination is not null && (returnable.Contains(destination.Cell ?? "")
                     || returnable.Contains(destination.World ?? records.GetValueOrDefault(destination.Cell ?? "")?.World ?? ""))) Count("teleports_returnable");
            else Add("teleports", call.Record.Length == 0 ? "unbound:" + call.Script : call.Record,
                destination is null ? "Possible player teleport has no resolved destination." : "Player teleport has no reviewed destination policy.",
                "Inspect the retained function, player check, caller branches, and target. Static calls do not prove a player-selectable entry.", new { call, destination });
        }
        foreach (var pack in accepted)
            foreach (var script in Rows(pack.Data["scripts"]))
            {
                var path = Text(script, "pex")!;
                var name = Path.GetFileNameWithoutExtension(path);
                var upstream = Text(script, "upstream_pex_sha256")!;
                input.Scripts.TryGetValue(path, out var stack);
                catalog.ScriptPins.TryGetValue(name, out var pin);
                var selected = stack?.LastOrDefault();
                bool Expected(AssetInput a) => pin is not null && (a.Sha256 == pin.OutputSha256 || a.CodeSha256 == pin.OutputCodeSha256);
                var underlying = stack?.LastOrDefault(a => !Expected(a));
                if (underlying is null || underlying.Sha256 != upstream)
                    Add("changed_script_pins", "script:" + name.ToLowerInvariant(), "The upstream provider is missing or differs from the reviewed PEX pin.",
                        "Review the new upstream script and rebuild its integration. An old winning override does not make an updated upstream safe.",
                        new { path, expected = upstream, upstream = underlying is null ? null : new { underlying.Provider, underlying.Sha256 }, selected = selected?.Provider });
                if (selected is null || !Expected(selected))
                    Add("shared_script_conflicts", "script:" + name.ToLowerInvariant(), "The reviewed Death script override is not the selected winner.",
                        "Resolve the script conflict or rebuild a combined integration. Do not blindly overwrite another mod's changes.",
                        new { path, selected = selected is null ? null : new { selected.Provider, selected.Sha256, selected.CodeSha256 }, expected = pin });
                else Count("script_overrides_winning");
            }
        foreach (var owner in accepted.SelectMany(p => Rows(p.Data["recovery_owners"])))
        {
            var quest = Text(owner, "quest")!;
            var alias = owner["alias"]!.GetValue<int>();
            if (!records.TryGetValue(quest, out var record) || !record.Aliases.ContainsKey(alias))
                Add("missing_aliases", quest, "A recovery-owner pack names a missing quest alias ID.", "Repair the integration against the winning quest aliases.", new { quest, alias });
        }
        foreach (var cell in unsafeCells)
            if (records.GetValueOrDefault(cell)?.World is string world)
                Add("guard_cells", cell, "An unsafe cell is an exterior grid cell, not an interior.", "Use a reviewed realm scope instead of denying the whole exterior parent cell.", new { cell, world });
        foreach (var form in accepted.SelectMany(p => Forms(p.Data)).Distinct(StringComparer.OrdinalIgnoreCase))
            if (!records.TryGetValue(form, out var record) || record.Deleted)
                Add("missing_forms", form, "Installed pack refers to an absent or deleted winning form.", "Repair the pack identity or restore its required plugin.", new { form });
        foreach (var bed in records.Values.Where(r => r.Type == "REFR" && !r.Deleted && r.Base is string b && records.GetValueOrDefault(b)?.Type == "FURN" && Regex.IsMatch(records[b].EditorId ?? "", "bed|sleep|coffin|civilwarcot", RegexOptions.IgnoreCase)))
        {
            var cell = bed.Cell is string c ? records.GetValueOrDefault(c) : null;
            var owner = bed.Owner ?? cell?.Owner;
            Count("beds_runtime_ownership_rule");
            if (owner is not null && !records.ContainsKey(owner))
                Add("beds", bed.Id, "The bed's effective owner is absent from winning records.", "Resolve ownership before permitting checkpoints.", new { owner, rank = bed.Owner is null ? cell?.Rank : bed.Rank, ownership_source = bed.Owner is null ? "cell" : "reference" });
        }
        foreach (var group in reviews.Where(r => !ReviewApproval.Unchanged(r.Changes)).GroupBy(r =>
                     (Kind: r.Approval.Kind == "realm" ? records[r.Approval.Id].Type == "WRLD" ? "worlds" : "cells" : r.Approval.Kind, r.Approval.Id)))
        {
            if (group.Key.Kind is "worlds" or "cells") findings.RemoveAll(f => f.Kind == group.Key.Kind && f.Id == group.Key.Id);
            Add(group.Key.Kind, group.Key.Id, "Previously approved evidence changed. This decision is open again.",
                "Review the changed winning records or scripts before approving a new fingerprint.",
                new { reviews = group.Select(r => new { legacy_review_key = r.Approval.LegacyReviewKey, legacy_fingerprint = r.Approval.LegacyFingerprint,
                    classification = Text(r.Approval.Policy, "classification"), changes = r.Changes }).ToArray() });
        }
        return new(input.Source, catalog.Sha256, Identity.Digest(input.Inputs), coverage,
            findings.OrderBy(f => f.Kind, StringComparer.Ordinal).ThenBy(f => f.Id, StringComparer.Ordinal).ThenBy(f => f.Fingerprint, StringComparer.Ordinal).ToArray(),
            errors, input.Incomplete, input.Plugins, input.Packs, input.Inputs)
        {
            Inventory = new JsonObject
            {
                ["review_generated_plugins"] = JsonSerializer.SerializeToNode(ReviewApproval.GeneratedPlugins.Order(StringComparer.Ordinal).ToArray()),
                ["approval_catalog"] = JsonSerializer.SerializeToNode(new { schema = 1, fingerprint_version = "esd-approval-1",
                    sha256 = Identity.Digest(catalog.Approvals), reviews = reviews.Select(r => new { r.Approval.Kind, r.Approval.Id,
                        r.Approval.LegacyReviewKey, r.Approval.LegacyFingerprint, unchanged = ReviewApproval.Unchanged(r.Changes) }).ToArray() }, ReportWriter.JsonOptions),
                ["automatic_doors"] = automaticRows,
                ["script_providers"] = JsonSerializer.SerializeToNode(input.Scripts.OrderBy(p => p.Key, StringComparer.OrdinalIgnoreCase).ToDictionary(p => p.Key,
                    p => p.Value.Select(a => new { a.Provider, a.Sha256, a.CodeSha256 }).ToArray()), ReportWriter.JsonOptions),
                ["record_hashes"] = JsonSerializer.SerializeToNode(records.Values.Where(r => r.Type is "WRLD" or "CELL" or "LCTN" or "QUST" or "FURN" or "FACT" or "NPC_" or "KYWD" or "FLST" or "INFO" or "DIAL" or "STAT" or "ACTI" or "ARTO" or "EFSH" or "RFCT" || r.Target is not null || r.HasVmad)
                    .ToDictionary(r => r.Id, r => new { r.Winner, r.RawSha256,
                        source_winner = r.ReviewRecord?.Winner, source_sha256 = r.ReviewRecord?.RawSha256 }), ReportWriter.JsonOptions)
            }
        };
    }
    private static bool Owned(string id) => id.StartsWith("Elder Souls - Death.esp:", StringComparison.OrdinalIgnoreCase);
    private static string? Resolve(FormValue? form, IReadOnlyDictionary<string, RecordEvidence> records)
    {
        if (form?.Form is not string key) return null;
        return form.Alias < 0 ? key : records.GetValueOrDefault(key)?.Aliases.GetValueOrDefault(form.Alias).ForcedReference;
    }
    private static IEnumerable<string> Forms(JsonNode? node)
    {
        if (node is JsonObject obj) return obj.SelectMany(p => Forms(p.Value));
        if (node is JsonArray array) return array.SelectMany(Forms);
        if (node is JsonValue value && value.TryGetValue<string>(out var text) && Regex.IsMatch(text, @"^.+\.(esm|esp|esl):[0-9a-fA-F]{1,6}$", RegexOptions.IgnoreCase)) return [text];
        return [];
    }
    private static HashSet<string> ReturnableSpaces(IReadOnlyDictionary<string, RecordEvidence> records)
    {
        var reverse = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
        bool Excluded(RecordEvidence r) => r.Deleted || r.InitiallyDisabled || r.EnableParent is not null || r.Locked
            || Regex.IsMatch(r.EditorId ?? "", "debug|test|holding|actorroom|creat.*actor|resource", RegexOptions.IgnoreCase);
        void Edge(string source, string destination)
        {
            if (!reverse.TryGetValue(destination, out var sources)) reverse[destination] = sources = new(StringComparer.OrdinalIgnoreCase);
            sources.Add(source);
        }
        foreach (var cell in records.Values.Where(r => r.Type == "CELL" && r.World is not null && !Excluded(r)))
        { Edge(cell.Id, "WORLD:" + cell.World); Edge("WORLD:" + cell.World, cell.Id); }
        foreach (var door in records.Values.Where(r => r.Target is not null && r.Cell is not null && !Excluded(r)))
            if (records.TryGetValue(door.Target!, out var target) && target.Cell is not null && !Excluded(target)) Edge(door.Cell!, target.Cell);
        var queue = new Queue<string>(new[] { "WORLD:Skyrim.esm:00003C", "WORLD:Dragonborn.esm:000800", "WORLD:Wyrmstooth.esp:000D62", "WORLD:arnima.esm:000D62" });
        var result = queue.ToHashSet(StringComparer.OrdinalIgnoreCase);
        while (queue.TryDequeue(out var node))
            if (reverse.TryGetValue(node, out var sources)) foreach (var source in sources) if (result.Add(source)) queue.Enqueue(source);
        foreach (var world in result.Where(k => k.StartsWith("WORLD:", StringComparison.Ordinal)).ToArray()) result.Add(world[6..]);
        return result;
    }
}
