using System.Collections.Frozen;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace ElderSoulsDeath.Patching;

public sealed record ReviewRecordPin(string? Winner, string? Sha256);
public sealed record ReviewScriptPin(string Sha256, string? CodeSha256);
public sealed record ReviewApproval(string Kind, string Id, string LegacyReviewKey, string LegacyFingerprint,
    JsonObject Policy, IReadOnlyDictionary<string, ReviewRecordPin> Records,
    IReadOnlyDictionary<string, ReviewScriptPin> Scripts, IReadOnlyList<string> PortableFingerprints)
{
    public string? ReopenedFingerprint { get; init; }
    public static readonly FrozenSet<string> GeneratedPlugins = new[] { "DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp" }
        .ToFrozenSet(StringComparer.OrdinalIgnoreCase);
    public static IReadOnlyList<ReviewApproval> Parse(JsonObject document)
    {
        if (document["schema"]?.GetValue<int>() != 1 || document["fingerprint_version"]?.GetValue<string>() != "esd-approval-1")
            throw new InvalidDataException("Unsupported approval catalog schema or fingerprint version.");
        var rows = document["approvals"]?.Deserialize<ReviewApproval[]>(ReportWriter.JsonOptions)
            ?? throw new InvalidDataException("Approval catalog requires approvals.");
        foreach (var row in rows)
        {
            if (string.IsNullOrWhiteSpace(row.Kind) || string.IsNullOrWhiteSpace(row.LegacyReviewKey)
                || row.Policy is null || row.Records is null || row.Scripts is null || row.PortableFingerprints is null)
                throw new InvalidDataException("Incomplete review approval.");
            if (!row.Id.StartsWith("unbound:", StringComparison.Ordinal)) Identity.Parse(row.Id);
            Hash(row.LegacyFingerprint);
            foreach (var fingerprint in row.PortableFingerprints) Hash(fingerprint);
            if (row.ReopenedFingerprint is not null) Hash(row.ReopenedFingerprint);
            foreach (var (id, pin) in row.Records)
            {
                if (!id.StartsWith("unbound:", StringComparison.Ordinal)) Identity.Parse(id);
                if ((pin.Winner is null) != (pin.Sha256 is null)) throw new InvalidDataException("Incomplete record pin.");
                if (pin.Winner is not null && GeneratedPlugins.Contains(pin.Winner))
                    throw new InvalidDataException("Approval pins must name the source beneath generated LOD.");
                if (pin.Sha256 is not null) Hash(pin.Sha256);
            }
            if (!row.Records.ContainsKey(row.Id)) throw new InvalidDataException("Review approval has no origin pin.");
            foreach (var pin in row.Scripts.Values)
            {
                Hash(pin.Sha256);
                if (pin.CodeSha256 is not null) Hash(pin.CodeSha256);
            }
        }
        return rows;
    }

    public bool Applies(InputSnapshot input) => input.Records.ContainsKey(Id)
        || Id.StartsWith("unbound:", StringComparison.Ordinal) && Scripts.Keys.Any(input.Scripts.ContainsKey);

    public JsonObject Changes(InputSnapshot input)
    {
        var records = new JsonObject();
        foreach (var (id, expected) in Records)
        {
            var actual = input.Records.GetValueOrDefault(id)?.ReviewRecord;
            if (!string.Equals(actual?.Winner, expected.Winner, StringComparison.OrdinalIgnoreCase) || actual?.RawSha256 != expected.Sha256)
                records[id] = JsonSerializer.SerializeToNode(new { expected, actual = new { winner = actual?.Winner, sha256 = actual?.RawSha256 } });
        }
        var scripts = new JsonObject();
        foreach (var (path, expected) in Scripts)
        {
            var actual = input.Scripts.GetValueOrDefault(path)?.LastOrDefault();
            if (actual is null || (actual.Sha256 != expected.Sha256 && (expected.CodeSha256 is null || actual.CodeSha256 != expected.CodeSha256)))
                scripts[path] = JsonSerializer.SerializeToNode(new { expected, actual = actual is null ? null : new { actual.Sha256, actual.CodeSha256 } });
        }
        return new() { ["records"] = records, ["scripts"] = scripts, ["reopened_fingerprint"] = ReopenedFingerprint };
    }

    public static bool Unchanged(JsonObject changes) => changes["records"]!.AsObject().Count == 0
        && changes["scripts"]!.AsObject().Count == 0 && changes["reopened_fingerprint"] is null;

    private static void Hash(string value)
    {
        if (value is null || !Regex.IsMatch(value, "^[0-9a-f]{64}$", RegexOptions.CultureInvariant))
            throw new InvalidDataException("Approval fingerprints require lowercase SHA-256.");
    }
}
