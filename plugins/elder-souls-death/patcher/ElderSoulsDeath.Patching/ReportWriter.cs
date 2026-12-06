using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace ElderSoulsDeath.Patching;

public static class ReportWriter
{
    public static JsonSerializerOptions JsonOptions { get; } = new()
    {
        WriteIndented = true, PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
    };
    public static void Publish(AuditReport report, string outputRoot, string? pluginOutput = null)
    {
        outputRoot = Path.GetFullPath(outputRoot);
        var manifestPath = Path.Combine(outputRoot, "Reports", "ESD", "manifest.json");
        var owned = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (File.Exists(manifestPath))
        {
            var manifest = JsonNode.Parse(File.ReadAllText(manifestPath))!.AsObject();
            if (manifest["owner"]?.GetValue<string>() != "ElderSoulsDeath.Checker") throw new IOException("Output manifest belongs to another tool.");
            foreach (var pair in manifest["files"]!.AsObject())
            {
                var path = ResolveOutput(outputRoot, pair.Key);
                var hash = pair.Value!.GetValue<string>();
                if (File.Exists(path) && Identity.FileHash(path) != hash) throw new IOException($"Previously generated output was edited: {pair.Key}");
                owned[pair.Key] = hash;
            }
        }
        var files = new SortedDictionary<string, string>(StringComparer.Ordinal)
        {
            ["Reports/ESD/report.json"] = JsonSerializer.Serialize(report, JsonOptions) + "\n",
            ["Reports/ESD/report.md"] = Markdown(report, outputRoot, pluginOutput)
        };
        if (report.ExitCode != 2)
            foreach (var finding in report.Findings.Where(f => f.Kind is "worlds" or "cells" or "teleports" or "automatic_doors"))
                files[$"Review/ESD/stubs/{finding.Kind}-{Identity.Digest(new { finding.Id, finding.Fingerprint })[..16]}.json"] =
                    JsonSerializer.Serialize(new
                    {
                        draft_schema = 1, draft = true, runtime_policy = false, candidate = finding.Id,
                        finding.Kind, finding.Fingerprint, finding.Reason, finding.Action, finding.Evidence,
                        policy = (string?)null,
                        uncertainty = "Static evidence only. Reachability, safe cancellation, recovery ownership, and policy require review. This document is not a runtime pack."
                    }, JsonOptions) + "\n";
        foreach (var relative in files.Keys)
        {
            var path = ResolveOutput(outputRoot, relative);
            if (File.Exists(path) && !owned.ContainsKey(relative)) throw new IOException($"Refusing to replace unowned output: {relative}");
        }
        var staging = Path.Combine(outputRoot, ".esd-report-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(staging);
        try
        {
            var hashes = new SortedDictionary<string, string>(StringComparer.Ordinal);
            foreach (var (relative, text) in files)
            {
                var path = ResolveOutput(staging, relative);
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                File.WriteAllText(path, text, new UTF8Encoding(false));
                hashes[relative] = Identity.FileHash(path);
            }
            var manifest = JsonSerializer.Serialize(new { owner = "ElderSoulsDeath.Checker", schema = 1,
                report.InputSha256, report.CatalogSha256, report.ExitCode, plugin_output = pluginOutput, files = hashes }, JsonOptions) + "\n";
            foreach (var relative in files.Keys)
            {
                var destination = ResolveOutput(outputRoot, relative);
                Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
                File.Move(ResolveOutput(staging, relative), destination, overwrite: true);
            }
            foreach (var relative in owned.Keys.Except(files.Keys, StringComparer.OrdinalIgnoreCase)) File.Delete(ResolveOutput(outputRoot, relative));
            Directory.CreateDirectory(Path.GetDirectoryName(manifestPath)!);
            File.WriteAllText(manifestPath, manifest, new UTF8Encoding(false));
        }
        finally { Directory.Delete(staging, recursive: true); }
    }
    private static string ResolveOutput(string root, string relative)
    {
        var path = Path.GetFullPath(relative, root);
        if (Path.IsPathRooted(relative) || !path.StartsWith(root.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)
            || !(relative.StartsWith("Reports/ESD/", StringComparison.Ordinal) || relative.StartsWith("Review/ESD/stubs/", StringComparison.Ordinal)))
            throw new InvalidDataException($"Invalid owned output path: {relative}");
        return path;
    }
    public static string Markdown(AuditReport report, string outputRoot, string? pluginOutput)
    {
        static string Escape(string text) => text.Replace("|", "\\|").Replace("\r", "").Replace("\n", " ");
        var lines = new List<string> { "# Elder Souls Death integration check", "", $"Input: {report.Source}.", "",
            $"Result: {report.Findings.Count} decisions; {report.Errors.Count} scan errors; {report.Incomplete.Count} incomplete-input notices. Exit code {report.ExitCode}.", "",
            report.Scope, "", $"Reports: `{outputRoot}`.", "", $"Plugin output: `{pluginOutput ?? "none; standalone read-only scan"}`.", "",
            "This checker never installs policy, changes scripts, or edits records. Drafts under Review/ESD/stubs are not runtime packs.", "",
            $"Input fingerprint: `{report.InputSha256}`. Catalog: `{report.CatalogSha256}`. Finding fingerprint version: `{report.FingerprintVersion}`.", "",
            "Portable fingerprints do not reuse approvals from the Python audit. Keep the Python audit until finding, provider, and legacy review-fingerprint parity is approved.", "" };
        if (report.Errors.Count != 0 || report.Incomplete.Count != 0)
        { lines.Add("## Scan failures and incomplete input"); lines.Add(""); lines.AddRange(report.Errors.Concat(report.Incomplete).Select(e => "- " + Escape(e))); lines.Add(""); }
        lines.AddRange(["## Coverage", "", "| Rule | Count |", "|---|---:|"]);
        lines.AddRange(report.Coverage.Select(p => $"| {p.Key} | {p.Value} |"));
        foreach (var group in report.Findings.GroupBy(f => f.Kind))
        {
            lines.AddRange(["", "## " + group.Key.Replace('_', ' '), ""]);
            foreach (var finding in group)
            {
                lines.AddRange([$"### {Escape(finding.Id)}", "", finding.Reason, "", finding.Action, "", $"Fingerprint: `{finding.Fingerprint}`.", "", "```json", finding.Evidence.ToJsonString(JsonOptions), "```", ""]);
            }
        }
        return string.Join('\n', lines) + "\n";
    }
}
