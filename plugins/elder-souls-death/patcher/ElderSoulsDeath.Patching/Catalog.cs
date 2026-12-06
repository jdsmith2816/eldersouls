using System.Reflection;
using System.Text.Json.Nodes;

namespace ElderSoulsDeath.Patching;

public sealed class Catalog
{
    public required IReadOnlyList<PackInput> Packs { get; init; }
    public required IReadOnlyDictionary<string, JsonObject> Realms { get; init; }
    public required IReadOnlyDictionary<string, ScriptPin> ScriptPins { get; init; }
    public IReadOnlyList<ReviewApproval> Approvals { get; init; } = [];
    public string Sha256 => Identity.Digest(new { Packs = Packs.Select(p => p.Data), Realms, ScriptPins, Approvals });

    public static Catalog BuiltIn()
    {
        var assembly = typeof(Catalog).Assembly;
        var resources = assembly.GetManifestResourceNames();
        JsonObject Read(string name)
        {
            using var stream = assembly.GetManifestResourceStream(name)!;
            using var reader = new StreamReader(stream);
            return JsonNode.Parse(reader.ReadToEnd())!.AsObject();
        }
        var packs = resources.Where(n => n.Contains(".Packs.", StringComparison.Ordinal)).Order(StringComparer.Ordinal)
            .Select(n => new PackInput(n[(n.LastIndexOf(".Packs.", StringComparison.Ordinal) + 7)..], "reviewed catalog", "", Read(n))).ToArray();
        var reviewed = Read(resources.Single(n => n.EndsWith(".reviewed_realms.json", StringComparison.Ordinal)));
        var pins = Read(resources.Single(n => n.EndsWith(".script-pins.json", StringComparison.Ordinal)));
        return new Catalog
        {
            Packs = packs,
            Realms = reviewed["realms"]!.AsObject().ToDictionary(p => p.Key, p => p.Value!.AsObject(), StringComparer.OrdinalIgnoreCase),
            Approvals = ReviewApproval.Parse(Read(resources.Single(n => n.EndsWith(".approvals.json", StringComparison.Ordinal)))),
            ScriptPins = pins["scripts"]!.AsArray().Select(n => n!.AsObject()).Select(n => new ScriptPin(
                n["name"]!.GetValue<string>(), n["upstream_sha256"]!.GetValue<string>(),
                n["output_sha256"]!.GetValue<string>(), n["output_code_sha256"]!.GetValue<string>()))
                .ToDictionary(p => p.Name, StringComparer.OrdinalIgnoreCase)
        };
    }
}

public static class PackReader
{
    public static PackInput Read(string path) => Parse(Path.GetFileName(path), path, File.ReadAllBytes(path));
    public static PackInput Parse(string fileName, string provider, byte[] bytes)
    {
        var text = System.Text.Encoding.UTF8.GetString(bytes).TrimStart('\uFEFF');
        var data = JsonNode.Parse(text)?.AsObject() ?? throw new InvalidDataException($"Empty pack {provider}");
        Validate(data);
        return new(fileName, provider, Identity.Hash(bytes), data);
    }
    public static void Validate(JsonObject data)
    {
        if (data["schema"]?.GetValue<int>() != 1 || string.IsNullOrWhiteSpace(data["id"]?.GetValue<string>()))
            throw new InvalidDataException("Pack requires schema 1 and a nonempty id.");
        foreach (var field in new[] { "requires", "domains", "gates", "flag_allowlist" })
            if (data[field] is not JsonArray) throw new InvalidDataException($"Pack requires array {field}.");
        foreach (var name in Strings(data["requires"])) _ = Mutagen.Bethesda.Plugins.ModKey.FromNameAndExtension(name);
        foreach (var field in new[] { "start_gates", "stage_confirms", "recovery_owners", "unsafe_cells", "ignored_targets", "scripts" })
            if (data.ContainsKey(field) && data[field] is not JsonArray) throw new InvalidDataException($"Pack field {field} must be an array.");
        foreach (var form in new[] { "flag_allowlist", "unsafe_cells", "ignored_targets" }.SelectMany(f => Strings(data[f]))) Identity.Parse(form);
        foreach (var node in Rows(data["domains"]))
        {
            if (string.IsNullOrWhiteSpace(Text(node, "key")) || node["index"]!.GetValue<int>() < 0)
                throw new InvalidDataException("Domain needs a key and nonnegative index.");
            if (Text(node, "classification") is not ("Returnable" or "Locked" or "Conditional"))
                throw new InvalidDataException("Unknown domain classification.");
            foreach (var field in new[] { "worlds", "locations", "cells", "windows" })
                if (node[field] is not JsonArray) throw new InvalidDataException($"Domain requires array {field}.");
            foreach (var form in new[] { "worlds", "locations", "cells" }.SelectMany(f => Strings(node[f]))) Identity.Parse(form);
            _ = Required<int>(node, "priority");
            var questOwned = Required<bool>(node, "quest_owned");
            _ = Required<int>(node, "owner_alias");
            var release = Required<bool>(node, "allow_after_release");
            OptionalForm(node, "owner_quest", allowNull: true);
            if (questOwned && node["owner_quest"] is null) throw new InvalidDataException("Quest-owned domain requires owner_quest.");
            foreach (var window in Rows(node["windows"]))
            {
                _ = Required<bool>(window, "require_running");
                _ = Required<bool>(window, "residence_release");
                Stages(window["start_stages"]);
                Stages(window["ends"]);
                foreach (var field in new[] { "quest", "end_quest", "door" }) OptionalForm(window, field, allowNull: true);
            }
            if (release && !Rows(node["windows"]).Any(w => w["ends"]!.AsArray().Count != 0))
                throw new InvalidDataException("Release requires an end stage.");
        }
        foreach (var gate in Rows(data["gates"]))
        {
            Identity.Parse(Required<string>(gate, "trigger"));
            Identity.Parse(Required<string>(gate, "destination"));
            if (Required<string>(gate, "kind") is not ("door" or "portal" or "book" or "precursor")) throw new InvalidDataException("Invalid gate kind.");
            _ = Required<bool>(gate, "prospective");
            _ = Required<int>(gate, "first_stage");
            _ = Required<int>(gate, "end_stage");
            _ = Required<bool>(gate, "intercept");
            OptionalForm(gate, "quest");
        }
        foreach (var start in Rows(data["start_gates"]))
        {
            Identity.Parse(Required<string>(start, "quest"));
            var until = start.ContainsKey("until_completed") && Required<bool>(start, "until_completed");
            var endUntil = start.ContainsKey("end_until_completed") && Required<bool>(start, "end_until_completed");
            if (start.ContainsKey("start_stages")) Stages(start["start_stages"]);
            OptionalForm(start, "end_quest");
            if (endUntil && start["end_quest"] is null) throw new InvalidDataException("Start gate end predicate requires end_quest.");
            if (!until && !endUntil && !(start["start_stages"] is JsonArray stages && stages.Count != 0)) throw new InvalidDataException("Start gate requires a predicate.");
        }
        foreach (var confirm in Rows(data["stage_confirms"]))
        {
            Identity.Parse(Required<string>(confirm, "quest"));
            Identity.Parse(Required<string>(confirm, "destination"));
            var stage = Required<int>(confirm, "stage");
            if (stage is < 0 or > 65535) throw new InvalidDataException("Stage confirm is outside the quest-stage range.");
            OptionalForm(confirm, "trigger");
        }
        foreach (var owner in Rows(data["recovery_owners"]))
        {
            _ = Required<string>(owner, "key");
            if (Required<int>(owner, "index") < 0) throw new InvalidDataException("Recovery-owner index must be nonnegative.");
            _ = Required<int>(owner, "alias");
            Identity.Parse(Required<string>(owner, "quest"));
        }
        foreach (var script in Rows(data["scripts"]))
        {
            _ = Required<string>(script, "pex");
            if (!System.Text.RegularExpressions.Regex.IsMatch(Required<string>(script, "upstream_pex_sha256"), "^[0-9a-fA-F]{64}$"))
                throw new InvalidDataException("Invalid upstream script SHA-256.");
        }
    }
    private static T Required<T>(JsonObject row, string field) => row[field] is JsonValue value && value.TryGetValue<T>(out var result)
        ? result : throw new InvalidDataException($"Pack field {field} requires {typeof(T).Name}.");
    private static void OptionalForm(JsonObject row, string field, bool allowNull = false)
    {
        if (!row.ContainsKey(field) || allowNull && row[field] is null) return;
        Identity.Parse(Required<string>(row, field));
    }
    private static void Stages(JsonNode? node)
    {
        if (node is not JsonArray stages) throw new InvalidDataException("Quest stages require an array.");
        foreach (var stage in stages)
            if (stage is not JsonValue value || !value.TryGetValue<int>(out var number) || number is < 0 or > 65535)
                throw new InvalidDataException("Invalid quest stage.");
    }
    internal static IEnumerable<JsonObject> Rows(JsonNode? node) => node is JsonArray a ? a.Select(n => n!.AsObject()) : [];
    internal static IEnumerable<string> Strings(JsonNode? node) => node is JsonArray a ? a.Select(n => n!.GetValue<string>()) : [];
    internal static string? Text(JsonObject node, string key) => node[key]?.GetValue<string>();
}
