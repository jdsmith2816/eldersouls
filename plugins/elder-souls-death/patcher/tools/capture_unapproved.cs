#:property PublishAot=false
#:project ../ElderSoulsDeath.Patching/ElderSoulsDeath.Patching.csproj

using ElderSoulsDeath.Patching;

if (args.Length != 3)
    throw new ArgumentException("Usage: capture_unapproved.cs <MO2 instance> <profile> <output directory>");
var input = InputResolver.Scan(InputResolver.Mo2(args[0], args[1]));
var catalog = Catalog.BuiltIn();
var unapproved = new Catalog { Packs = catalog.Packs, Realms = catalog.Realms, ScriptPins = catalog.ScriptPins };
var report = Classifier.Run(input, unapproved);
var hashes = report.Inventory["record_hashes"]!.AsObject();
foreach (var id in catalog.Approvals.SelectMany(a => a.Records.Keys).Distinct(StringComparer.OrdinalIgnoreCase))
    if (input.Records.TryGetValue(id, out var record))
        hashes[id] = System.Text.Json.JsonSerializer.SerializeToNode(new { record.Winner, record.RawSha256,
            source_winner = record.ReviewRecord?.Winner, source_sha256 = record.ReviewRecord?.RawSha256 }, ReportWriter.JsonOptions);
ReportWriter.Publish(report, args[2]);
Console.WriteLine($"Unapproved evidence: {report.Findings.Count} findings, {report.Errors.Count} errors, {report.Incomplete.Count} incomplete inputs.");
return report.Errors.Count != 0 || report.Incomplete.Count != 0 ? 2 : 0;
