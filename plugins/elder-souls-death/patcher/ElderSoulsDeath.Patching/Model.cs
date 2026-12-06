using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.Json.Serialization;
using Mutagen.Bethesda.Plugins;

namespace ElderSoulsDeath.Patching;

public sealed record PluginInput(string Name, string Path, string Sha256);
public sealed record AssetInput(string Name, string Provider, string Sha256, string CodeSha256, byte[] Bytes);
public sealed record ScriptBinding(string Name, string Record, int Alias, IReadOnlyDictionary<string, object?> Properties)
{
    public IReadOnlyDictionary<string, int> Stages { get; init; } = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
}
public sealed record ScriptPin(string Name, string UpstreamSha256, string OutputSha256, string OutputCodeSha256);
public sealed record PackInput(string FileName, string Provider, string Sha256, JsonObject Data);
public sealed record CallEvidence(string Script, string Record, string State, string Function, int Instruction,
    string Method, object? Object, IReadOnlyList<object?> Arguments, string Sha256)
{
    public int? Stage { get; init; }
}
public sealed record FormValue(string? Form, int Alias = -1);

public sealed record RecordEvidence(string Id, string Type, string? EditorId, string Winner, uint Flags)
{
    public string? Cell { get; init; }
    public string? World { get; init; }
    public string? Location { get; init; }
    public string? Parent { get; init; }
    public string? Base { get; init; }
    public string? Target { get; init; }
    public string? Owner { get; init; }
    public int? Rank { get; init; }
    public string? EnableParent { get; init; }
    public bool Locked { get; init; }
    public uint DataFlags { get; init; }
    public string? RawSha256 { get; init; }
    public IReadOnlyList<string> Keywords { get; init; } = [];
    public IReadOnlyList<string> LinkedReferences { get; init; } = [];
    public IReadOnlyDictionary<int, (string? Name, string? ForcedReference)> Aliases { get; init; } = new Dictionary<int, (string?, string?)>();
    public IReadOnlyList<ScriptBinding> Scripts { get; init; } = [];
    [JsonIgnore] public RecordEvidence? SourceRecord { get; init; }
    [JsonIgnore] public RecordEvidence? ReviewRecord => ReviewApproval.GeneratedPlugins.Contains(Winner) ? SourceRecord : this;
    public bool HasVmad { get; init; }
    public bool Deleted => (Flags & 0x20) != 0;
    public bool InitiallyDisabled => (Flags & 0x800) != 0;
}

public sealed class InputSnapshot
{
    public required string Source { get; init; }
    public required IReadOnlyList<PluginInput> Plugins { get; init; }
    public required IReadOnlyList<PackInput> Packs { get; init; }
    public required IReadOnlyDictionary<string, RecordEvidence> Records { get; init; }
    public required IReadOnlyDictionary<string, IReadOnlyList<AssetInput>> Scripts { get; init; }
    public IReadOnlyList<CallEvidence> Calls { get; init; } = [];
    public IReadOnlyList<string> Errors { get; init; } = [];
    public IReadOnlyList<string> Incomplete { get; init; } = [];
    public IReadOnlyDictionary<string, string> Inputs { get; init; } = new Dictionary<string, string>();
}

public sealed record Finding(string Kind, string Id, string Reason, string Action, JsonNode Evidence, string Fingerprint);
public sealed record AuditReport(string Source, string CatalogSha256, string InputSha256,
    IReadOnlyDictionary<string, int> Coverage, IReadOnlyList<Finding> Findings,
    IReadOnlyList<string> Errors, IReadOnlyList<string> Incomplete, IReadOnlyList<PluginInput> Plugins,
    IReadOnlyList<PackInput> Packs, IReadOnlyDictionary<string, string> Inputs)
{
    public int SchemaVersion => 1;
    public string FingerprintVersion => "esd-portable-1";
    public int ExitCode => Errors.Count != 0 || Incomplete.Count != 0 ? 2 : Findings.Count != 0 ? 1 : 0;
    public JsonObject Inventory { get; init; } = new();
    public string Scope => "Static winning-record and script evidence. A possible operation is not proof of runtime reachability.";
}

public static class Identity
{
    public static string? Of(FormKey key) => key.IsNull ? null : $"{key.ModKey}:{key.ID:X6}";
    public static FormKey Parse(string text)
    {
        var split = text.LastIndexOf(':');
        if (split < 1 || !uint.TryParse(text.AsSpan(split + 1), System.Globalization.NumberStyles.HexNumber,
                System.Globalization.CultureInfo.InvariantCulture, out var id) || id > 0xFFFFFF)
            throw new InvalidDataException($"Invalid plugin/local identity: {text}");
        return new FormKey(ModKey.FromNameAndExtension(text.AsSpan(0, split)), id);
    }
    public static string Hash(ReadOnlySpan<byte> bytes) => Convert.ToHexStringLower(SHA256.HashData(bytes));
    public static string FileHash(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexStringLower(SHA256.HashData(stream));
    }
    public static string Digest(object value) => Hash(Encoding.UTF8.GetBytes(Canonical(JsonSerializer.SerializeToNode(value)!)));
    public static string Canonical(JsonNode node) => node switch
    {
        JsonObject obj => "{" + string.Join(",", obj.OrderBy(p => p.Key, StringComparer.Ordinal)
            .Select(p => JsonSerializer.Serialize(p.Key) + ":" + (p.Value is null ? "null" : Canonical(p.Value)))) + "}",
        JsonArray array => "[" + string.Join(",", array.Select(v => v is null ? "null" : Canonical(v))) + "]",
        _ => node.ToJsonString()
    };
}
