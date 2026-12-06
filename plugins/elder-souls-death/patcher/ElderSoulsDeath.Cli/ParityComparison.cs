using System.Text.Json;
using System.Text.Json.Nodes;
using ElderSoulsDeath.Patching;

namespace ElderSoulsDeath.Cli;

internal static class ParityComparison
{
    private sealed record Row(string Category, string Identity, bool Matches, string Cause);
    public static int Run(string[] args)
    {
        var options = new Dictionary<string, string>(StringComparer.Ordinal);
        for (var i = 0; i < args.Length; i += 2)
            if (i + 1 == args.Length || !options.TryAdd(args[i], args[i + 1])) throw new ArgumentException("Comparison options require unique name/value pairs.");
        string Required(string name) => options.GetValueOrDefault(name) ?? throw new ArgumentException($"Comparison requires {name}.");
        var legacy = Path.GetFullPath(Required("--python"));
        var output = Path.GetFullPath(Required("--out"));
        JsonNode Read(string name) => JsonNode.Parse(File.ReadAllText(Path.Combine(legacy, name)))!;
        var audit = Read("audit.json");
        var cache = Read("scan-cache.json");
        var doors = Read("automatic-report.json");
        var providers = Read("script-provider-inventory.json").AsObject();
        var summaries = Read("script-summary.json").AsArray().ToDictionary(n => n!["name"]!.GetValue<string>(), StringComparer.OrdinalIgnoreCase);
        var decisions = Read("audit_decisions.json").AsObject();
        var report = JsonNode.Parse(File.ReadAllText(Required("--report")))!;
        var inventory = report["inventory"] ?? throw new InvalidDataException("C# report has no evidence inventory. Rerun the checker.");
        var rows = new List<Row>();
        void Add(string category, string id, bool matches, string cause) => rows.Add(new(category, id, matches, matches ? "Identical compared fields." : cause));
        var oldPlugins = cache["plugins"]!.AsArray();
        var newPlugins = report["plugins"]!.AsArray();
        var oldOrder = oldPlugins.Select(p => p!["name"]!.GetValue<string>()).ToArray();
        var newOrder = newPlugins.Select(p => p!["name"]!.GetValue<string>()).ToArray();
        Add("plugin_order", "active plugins", oldOrder.SequenceEqual(newOrder, StringComparer.OrdinalIgnoreCase), "The front ends selected different active plugin orders.");
        var byPlugin = newPlugins.ToDictionary(p => p!["name"]!.GetValue<string>(), StringComparer.OrdinalIgnoreCase);
        foreach (var plugin in oldPlugins)
        {
            var name = plugin!["name"]!.GetValue<string>();
            Add("plugin_bytes", name, byPlugin.TryGetValue(name, out var current) && JsonNode.DeepEquals(plugin["sha256"], current!["sha256"]), "Selected plugin bytes differ or the C# snapshot lacks this plugin.");
        }
        var newPacks = report["packs"]!.AsArray().ToDictionary(p => p!["file_name"]!.GetValue<string>(), StringComparer.OrdinalIgnoreCase);
        foreach (var pack in doors["packs"]!.AsArray())
        {
            var name = Path.GetFileName(pack!["path"]!.GetValue<string>());
            Add("pack_bytes", name, newPacks.TryGetValue(name, out var current) && JsonNode.DeepEquals(pack["sha256"], current!["sha256"]), "Installed winning pack bytes differ or are absent.");
        }
        var newProviders = inventory["script_providers"]!.AsObject().ToDictionary(p => p.Key.Replace('\\', '/'), p => p.Value!.AsArray(), StringComparer.OrdinalIgnoreCase);
        static string Normalize(string text) => text.Replace('\\', '/').ToLowerInvariant();
        foreach (var pair in providers)
        {
            var name = pair.Key.Replace('\\', '/');
            if (!newProviders.TryGetValue(name, out var stack)) { Add("script_provider", name, false, "No C# provider selected this asset."); continue; }
            var old = pair.Value!;
            var path = old["path"]!.GetValue<string>() + (old["member"] is JsonValue member ? "::" + member.GetValue<string>() : "");
            var current = stack.Last()!;
            Add("script_provider", name, Normalize(current["provider"]!.GetValue<string>()).EndsWith(Normalize(path), StringComparison.Ordinal), "Provider paths differ. Inspect archive applicability, loose precedence, and MO2 roots.");
            var script = Path.GetFileNameWithoutExtension(name);
            if (summaries.TryGetValue(script, out var scriptSummary))
                Add("selected_script_bytes", script, JsonNode.DeepEquals(scriptSummary!["sha256"], current["sha256"]), "Selected script bytes differ from the frozen Python summary.");
        }
        foreach (var name in newProviders.Keys.Except(providers.Select(p => p.Key.Replace('\\', '/')), StringComparer.OrdinalIgnoreCase))
            Add("script_provider", name, false, "C# includes an additional provider. Inspect profile INI archive lists and applicability.");
        var newHashes = inventory["record_hashes"]!.AsObject().ToDictionary(p => p.Key, p => p.Value, StringComparer.OrdinalIgnoreCase);
        var oldRecords = cache["records"]!.AsObject().Concat(cache["attachments"]!.AsObject()).Concat(Read("references.json").AsObject())
            .Where(p => p.Value?["record_sha256"] is not null).GroupBy(p => p.Key).Select(g => g.First());
        foreach (var pair in oldRecords)
        {
            var current = newHashes.GetValueOrDefault(pair.Key);
            Add("raw_record_bytes", pair.Key, current is not null && JsonNode.DeepEquals(pair.Value!["record_sha256"], current["raw_sha256"]), "Original selected-record hash differs or the C# evidence lacks this record. No reserialized bytes are compared.");
        }
        var newDoors = inventory["automatic_doors"]!.AsArray().ToDictionary(n => n!["door"]!.GetValue<string>(), StringComparer.OrdinalIgnoreCase);
        foreach (var old in doors["rows"]!.AsArray())
        {
            var id = old!["door"]!.GetValue<string>();
            newDoors.TryGetValue(id, out var current);
            var fields = new[] { "destination", "destination_cell", "guarded", "covered", "base", "fnam", "initially_disabled" };
            var changed = fields.Where(f => !JsonNode.DeepEquals(old[f], current?[f])).ToArray();
            var oldDomains = old["domains"]!.AsArray().Select(d => d!["key"]!.GetValue<string>()).Order(StringComparer.Ordinal);
            var currentDomains = current?["domains"]?.AsArray().Select(d => d!.GetValue<string>()).Order(StringComparer.Ordinal) ?? Enumerable.Empty<string>();
            var sameDomains = oldDomains.SequenceEqual(currentDomains, StringComparer.Ordinal);
            Add("automatic_door", id, current is not null && changed.Length == 0 && sameDomains,
                "Changed fields: " + string.Join(", ", changed) + (sameDomains ? "" : "; domain membership differs") + ". Compare winning parent context and native tracking eligibility.");
        }
        var oldDoorIds = doors["rows"]!.AsArray().Select(d => d!["door"]!.GetValue<string>()).ToHashSet(StringComparer.OrdinalIgnoreCase);
        foreach (var id in newDoors.Keys.Except(oldDoorIds, StringComparer.OrdinalIgnoreCase))
            Add("automatic_door_inventory", id, false, "C# inventories every winning automatic XTEL door; the Python automatic-door command reads its supplied candidate inventory.");
        var oldFindings = audit["unclassified"]!.AsObject().SelectMany(p => p.Value!.AsArray().Select(f => (Kind: p.Key, Finding: f!))).ToArray();
        var newFindings = report["findings"]!.AsArray();
        var catalog = Catalog.BuiltIn();
        var migration = inventory["approval_catalog"];
        var migrationMatches = migration?["fingerprint_version"]?.GetValue<string>() == "esd-approval-1"
            && migration["sha256"]?.GetValue<string>() == Identity.Digest(catalog.Approvals)
            && report["catalog_sha256"]?.GetValue<string>() == catalog.Sha256
            && catalog.Approvals.All(a => a.Kind == "realm"
                ? catalog.Realms.TryGetValue(a.Id, out var realm) && JsonNode.DeepEquals(a.Policy, realm)
                : decisions.TryGetPropertyValue(a.LegacyReviewKey, out var decision) && JsonNode.DeepEquals(decision, a.Policy)
                    && decision?["fingerprint"]?.GetValue<string>() == a.LegacyFingerprint);
        foreach (var finding in newFindings)
        {
            var kind = finding!["kind"]!.GetValue<string>();
            var id = finding["id"]!.GetValue<string>();
            var exact = oldFindings.Any(f => f.Kind == kind && JsonNode.DeepEquals(f.Finding["id"], finding["id"]) && JsonNode.DeepEquals(f.Finding["fingerprint"], finding["fingerprint"]));
            var sameOrigin = oldFindings.Where(f => f.Kind == kind && JsonNode.DeepEquals(f.Finding["id"], finding["id"])).ToArray();
            var lineage = finding["evidence"]?["reviews"] as JsonArray;
            var migrated = migrationMatches && sameOrigin.Length != 0 && lineage is { Count: > 0 }
                && lineage.All(r => decisions.ContainsKey(r!["legacy_review_key"]!.GetValue<string>())
                    && r["legacy_review_key"]!.GetValue<string>().StartsWith(kind + ":" + id + ":", StringComparison.Ordinal))
                && sameOrigin.Length == newFindings.Count(f => f!["kind"]!.GetValue<string>() == kind && JsonNode.DeepEquals(f["id"], finding["id"]));
            Add("finding_" + kind, id + ":" + finding["fingerprint"]!.GetValue<string>(), exact || migrated,
                "The open origin, decision count, or reviewed fingerprint migration differs. Compare the retained evidence; identity alone is not approval.");
        }
        foreach (var old in oldFindings)
            if (!newFindings.Any(f => f!["kind"]!.GetValue<string>() == old.Kind && JsonNode.DeepEquals(f["id"], old.Finding["id"])))
                Add("missing_finding_" + old.Kind, old.Finding["id"]!.GetValue<string>(), false, "The C# first-rule checker does not report this legacy finding. This is not full unit 11 parity.");
        Add("approval_migration", "esd-approval-1", migrationMatches,
            "The report does not use the checked-in migration of the supplied Python approvals and reviewed baselines.");
        var findingParity = rows.Where(r => r.Category.StartsWith("finding_", StringComparison.Ordinal) || r.Category.StartsWith("missing_finding_", StringComparison.Ordinal)).All(r => r.Matches)
            && oldFindings.Length == newFindings.Count && report["errors"]!.AsArray().Count == 0 && report["incomplete"]!.AsArray().Count == 0;
        var sorted = rows.OrderBy(r => r.Category, StringComparer.Ordinal).ThenBy(r => r.Identity, StringComparer.Ordinal).ToArray();
        var summary = sorted.GroupBy(r => r.Category).ToDictionary(g => g.Key, g => new { compared = g.Count(), matches = g.Count(r => r.Matches), differences = g.Count(r => !r.Matches) });
        Directory.CreateDirectory(output);
        File.WriteAllText(Path.Combine(output, "parity.json"), JsonSerializer.Serialize(new { schema = 2, complete_parity = false, finding_parity = findingParity,
            python_open_decisions = oldFindings.Length, portable_open_decisions = newFindings.Count,
            fingerprint_migration = "esd-approval-1; fingerprints remain versioned, not byte-identical", summary, rows = sorted }, ReportWriter.JsonOptions) + "\n");
        var lines = new List<string> { "# Elder Souls Death checker comparison", "",
            $"Finding parity on the compared snapshot: {findingParity}. Python has {oldFindings.Length} open decisions; the checker has {newFindings.Count}.",
            "The explicit esd-approval-1 migration preserves reviewed policy and reopens changed evidence. It does not claim byte-identical legacy fingerprints.",
            "Full unit 11 coverage and Synthesis execution remain separate acceptance boundaries. Do not retire the Python audits.", "",
            "| Category | Compared | Matches | Differences |", "|---|---:|---:|---:|" };
        lines.AddRange(summary.Select(p => $"| {p.Key} | {p.Value.compared} | {p.Value.matches} | {p.Value.differences} |"));
        lines.AddRange(["", "## Every difference", "", "| Category | Origin or artifact | Cause |", "|---|---|---|"]);
        lines.AddRange(sorted.Where(r => !r.Matches).Select(r => $"| {r.Category} | {r.Identity.Replace("|", "\\|")} | {r.Cause.Replace("|", "\\|")} |"));
        File.WriteAllText(Path.Combine(output, "parity.md"), string.Join('\n', lines) + "\n");
        Console.WriteLine(Path.Combine(output, "parity.md"));
        return !findingParity || sorted.Any(r => !r.Matches && r.Category != "automatic_door_inventory") ? 1 : 0;
    }
}
