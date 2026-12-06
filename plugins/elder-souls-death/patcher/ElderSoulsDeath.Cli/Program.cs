using System.Text.Json;
using ElderSoulsDeath.Patching;

if (args is [] or ["--help"] or ["-h"])
{
    Console.WriteLine("""
        Elder Souls Death integration checker

        esd-check --mo2 <instance> --profile <profile> --out <directory> [--json]
        esd-check --data <Data directory> --plugins <plugins.txt> [--loadorder <loadorder.txt>] --out <directory> [--json]

        Reads the selected load order, winning packs, loose scripts, and applicable BSAs.
        Writes Reports/ESD/report.md, report.json, manifest.json, and inert Review/ESD/stubs.
        Does not change mods, profiles, scripts, or plugins.
        Exit codes: 0 clean; 1 decisions remain; 2 scan or input failure.
        This first-rule checker does not yet replace the full Python unit 11 audit.
        """);
    return 0;
}
var options = new Dictionary<string, string>(StringComparer.Ordinal);
var json = false;
try
{
    if (args[0] == "compare") return ElderSoulsDeath.Cli.ParityComparison.Run(args[1..]);
    var allowed = new HashSet<string>(["--mo2", "--profile", "--data", "--plugins", "--loadorder", "--out"], StringComparer.Ordinal);
    for (var index = 0; index < args.Length; index++)
    {
        if (args[index] == "--json") { json = true; continue; }
        if (!allowed.Contains(args[index]) || index + 1 >= args.Length || !options.TryAdd(args[index], args[index + 1]))
            throw new ArgumentException($"Unknown, duplicate, or incomplete option: {args[index]}");
        index++;
    }
    string Required(string name) => options.TryGetValue(name, out var value) ? value : throw new ArgumentException($"Required option: {name}");
    var output = Required("--out");
    InputLayout layout;
    if (options.ContainsKey("--mo2"))
    {
        if (options.ContainsKey("--data") || options.ContainsKey("--plugins") || options.ContainsKey("--loadorder")) throw new ArgumentException("Choose MO2 or deployed Data input, not both.");
        layout = InputResolver.Mo2(Required("--mo2"), Required("--profile"));
    }
    else
    {
        if (options.ContainsKey("--profile")) throw new ArgumentException("--profile requires --mo2.");
        layout = InputResolver.Deployed(Required("--data"), Required("--plugins"), options.GetValueOrDefault("--loadorder"));
    }
    var input = InputResolver.Scan(layout);
    var report = Classifier.Run(input, Catalog.BuiltIn());
    ReportWriter.Publish(report, output);
    if (json) Console.WriteLine(JsonSerializer.Serialize(report, ReportWriter.JsonOptions));
    else
    {
        Console.WriteLine($"ESD check: {report.Findings.Count} decisions, {report.Errors.Count} scan errors, {report.Incomplete.Count} incomplete-input notices.");
        foreach (var group in report.Findings.GroupBy(f => f.Kind)) Console.WriteLine($"{group.Key}: {group.Count()}");
        foreach (var error in report.Errors.Concat(report.Incomplete)) Console.Error.WriteLine(error);
        Console.WriteLine(Path.GetFullPath(Path.Combine(output, "Reports/ESD/report.md")));
    }
    return report.ExitCode;
}
catch (Exception error) when (error is not OutOfMemoryException)
{
    Console.Error.WriteLine("ESD scan failed: " + error.Message);
    return 2;
}
