using System.Reflection;
using System.Text.Json.Nodes;

namespace ElderSoulsDeath.Patching;

public sealed class Catalog
{
    public required IReadOnlyList<PackInput> Packs { get; init; }
    public required IReadOnlyDictionary<string, JsonObject> Realms { get; init; }
    public required IReadOnlyDictionary<string, ScriptPin> ScriptPins { get; init; }
    public string Sha256 => Identity.Digest(new { Packs = Packs.Select(p => p.Data), Realms, ScriptPins });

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
        foreach (var node in Rows(data["domains"]))
        {
            if (string.IsNullOrWhiteSpace(Text(node, "key")) || node["index"]!.GetValue<int>() < 0)
                throw new InvalidDataException("Domain needs a key and nonnegative index.");
            if (Text(node, "classification") is not ("Returnable" or "Locked" or "Conditional"))
                throw new InvalidDataException("Unknown domain classification.");
            foreach (var field in new[] { "worlds", "locations", "cells", "windows" })
                if (node[field] is not JsonArray) throw new InvalidDataException($"Domain requires array {field}.");
            foreach (var form in new[] { "worlds", "locations", "cells" }.SelectMany(f => Strings(node[f]))) Identity.Parse(form);
        }
        foreach (var gate in Rows(data["gates"]))
        {
            Identity.Parse(Text(gate, "trigger")!);
            Identity.Parse(Text(gate, "destination")!);
            _ = gate["intercept"]!.GetValue<bool>();
        }
    }
    internal static IEnumerable<JsonObject> Rows(JsonNode? node) => node is JsonArray a ? a.Select(n => n!.AsObject()) : [];
    internal static IEnumerable<string> Strings(JsonNode? node) => node is JsonArray a ? a.Select(n => n!.GetValue<string>()) : [];
    internal static string? Text(JsonObject node, string key) => node[key]?.GetValue<string>();
}
