using System.Text.Json.Nodes;
using ElderSoulsDeath.Patching;
using Xunit;

namespace ElderSoulsDeath.Tests;

public sealed class ApprovalTests
{
    private const string Hash = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private const string Changed = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    private static readonly RecordEvidence World = new("Example.esp:000100", "WRLD", "Realm", "Example.esp", 0) { RawSha256 = Hash };
    private static InputSnapshot Snapshot(params RecordEvidence[] records) => new()
    {
        Source = "fixture", Plugins = [], Packs = [], Records = records.ToDictionary(r => r.Id, StringComparer.OrdinalIgnoreCase),
        Scripts = new Dictionary<string, IReadOnlyList<AssetInput>>(StringComparer.OrdinalIgnoreCase)
    };
    private static Catalog Catalog(params ReviewApproval[] approvals) => new()
    {
        Packs = [], Realms = new Dictionary<string, JsonObject>(), ScriptPins = new Dictionary<string, ScriptPin>(), Approvals = approvals
    };
    private static ReviewApproval Approval(string kind = "worlds", string? fingerprint = null, string classification = "Reviewed static candidate") => new(
        kind, World.Id, "worlds:" + World.Id + ":" + Hash, Hash, new() { ["classification"] = classification },
        new Dictionary<string, ReviewRecordPin> { [World.Id] = new(World.Winner, Hash) },
        new Dictionary<string, ReviewScriptPin>(), fingerprint is null ? [] : [fingerprint]);

    [Fact] public void ExactFindingAndRecordApprovalCoversUnchangedEvidence()
    {
        var input = Snapshot(World);
        var finding = Assert.Single(Classifier.Run(input, Catalog()).Findings);
        var report = Classifier.Run(input, Catalog(Approval(fingerprint: finding.Fingerprint)));
        Assert.Equal(0, report.ExitCode);
        Assert.Equal(1, report.Coverage["explicit_decisions"]);
    }

    [Fact] public void SameIdentityWithoutMatchingFindingFingerprintDoesNotApprove()
    {
        var report = Classifier.Run(Snapshot(World), Catalog(Approval(fingerprint: Changed)));
        Assert.Single(report.Findings);
        Assert.Equal(1, report.ExitCode);
    }

    [Theory]
    [InlineData("Example.esp", Changed)]
    [InlineData("Patch.esp", Hash)]
    public void ChangedOriginHashOrWinningPluginReopensReview(string winner, string hash)
    {
        var report = Classifier.Run(Snapshot(World with { Winner = winner, RawSha256 = hash }), Catalog(Approval()));
        var finding = Assert.Single(report.Findings);
        Assert.Contains("open again", finding.Reason);
        Assert.NotNull(finding.Evidence["reviews"]?[0]?["changes"]?["records"]?[World.Id]);
    }

    [Theory]
    [InlineData("Occlusion.esp")]
    [InlineData("DynDOLOD.esp")]
    [InlineData("DynDOLOD.esm")]
    public void GeneratedWorldOverridePreservesPinnedApprovalAndFingerprint(string generated)
    {
        var finding = Assert.Single(Classifier.Run(Snapshot(World), Catalog()).Findings);
        var overridden = World with { Winner = generated, RawSha256 = Changed, SourceRecord = World };
        var report = Classifier.Run(Snapshot(overridden), Catalog(Approval(fingerprint: finding.Fingerprint)));
        Assert.Equal(0, report.ExitCode);
        Assert.Equal(generated, report.Inventory["record_hashes"]![World.Id]!["winner"]!.GetValue<string>());
        Assert.Equal(World.Winner, report.Inventory["record_hashes"]![World.Id]!["source_winner"]!.GetValue<string>());
    }

    [Theory]
    [InlineData("Occlusion.esp", false)]
    [InlineData("DynDOLOD.esp", false)]
    [InlineData("Occlusion.esp", true)]
    [InlineData("DynDOLOD.esp", true)]
    public void RelatedSourcePinStillDetectsChangesBeneathGeneratedOverride(string generated, bool changed)
    {
        var source = new RecordEvidence("Example.esp:000200", "REFR", "Return", "Example.esp", 0) { RawSha256 = changed ? Changed : Hash };
        var generatedRecord = source with { Winner = generated, RawSha256 = Changed, SourceRecord = source };
        var approval = Approval(classification: "Returnable") with { Records = new Dictionary<string, ReviewRecordPin>
            { [World.Id] = new(World.Winner, Hash), [source.Id] = new(source.Winner, Hash) } };
        var report = Classifier.Run(Snapshot(World, generatedRecord), Catalog(approval));
        Assert.Equal(changed ? 1 : 0, report.ExitCode);
        if (changed) Assert.NotNull(Assert.Single(report.Findings).Evidence["reviews"]?[0]?["changes"]?["records"]?[source.Id]);
    }

    [Fact] public void GeneratedOnlyRecordCannotSatisfySourcePin()
    {
        var generated = World with { Winner = "DynDOLOD.esp", RawSha256 = Hash };
        Assert.Equal(1, Classifier.Run(Snapshot(generated), Catalog(Approval(classification: "Returnable"))).ExitCode);
    }

    [Fact] public void GeneratedDestinationStillUsesItsActualRuntimeWorld()
    {
        var target = new RecordEvidence("Example.esp:000200", "REFR", "Arrival", "Example.esp", 0)
            { World = World.Id, RawSha256 = Hash };
        var call = new CallEvidence("Teleport", "Example.esp:000300", "", "OnActivate", 0, "MoveTo",
            new FormValue("Skyrim.esm:000014"), [new FormValue(target.Id)], Hash);
        AuditReport Run(RecordEvidence destination)
        {
            var original = Snapshot(World, destination);
            return Classifier.Run(new InputSnapshot { Source = original.Source, Plugins = [], Packs = [],
                Records = original.Records, Scripts = original.Scripts, Calls = [call] }, Catalog());
        }
        var baseline = Assert.Single(Run(target).Findings, f => f.Kind == "teleports");
        var generated = target with { Winner = "DynDOLOD.esp", RawSha256 = Changed, SourceRecord = target };
        Assert.Equal(baseline.Fingerprint, Assert.Single(Run(generated).Findings, f => f.Kind == "teleports").Fingerprint);
        var moved = Assert.Single(Run(generated with { World = "Other.esp:000100" }).Findings, f => f.Kind == "teleports");
        Assert.NotEqual(baseline.Fingerprint, moved.Fingerprint);
        Assert.Equal("Other.esp:000100", moved.Evidence["destination"]!["World"]!.GetValue<string>());
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void ChangedOrMissingRelatedRecordReopensEvenWithoutNewDiscovery(bool present)
    {
        var related = new RecordEvidence("Example.esp:000200", "REFR", "Return", "Example.esp", 0) { RawSha256 = Changed };
        var approval = Approval("gates") with { Records = new Dictionary<string, ReviewRecordPin>
            { [World.Id] = new(World.Winner, Hash), [related.Id] = new(related.Winner, Hash) } };
        var report = Classifier.Run(present ? Snapshot(World, related) : Snapshot(World), Catalog(approval));
        Assert.Contains(report.Findings, f => f.Kind == "gates" && f.Id == World.Id && f.Evidence["reviews"]?[0]?["changes"]?["records"]?[related.Id] is not null);
    }

    [Fact] public void RemovedOriginDoesNotInventARealmFinding()
    {
        Assert.Empty(Classifier.Run(Snapshot(), Catalog(Approval())).Findings);
    }

    [Fact] public void UnverifiedLegacyFingerprintCannotBecomeAnApproval()
    {
        var finding = Assert.Single(Classifier.Run(Snapshot(World), Catalog()).Findings);
        var approval = Approval(fingerprint: finding.Fingerprint) with { ReopenedFingerprint = Changed };
        var reopened = Assert.Single(Classifier.Run(Snapshot(World), Catalog(approval)).Findings);
        Assert.NotNull(reopened.Evidence["reviews"]?[0]?["changes"]?["reopened_fingerprint"]);
    }

    [Fact] public void UpdatedScriptHiddenByUnchangedRecordReopensReview()
    {
        var input = Snapshot(World);
        input = new InputSnapshot { Source = input.Source, Plugins = input.Plugins, Packs = input.Packs, Records = input.Records,
            Scripts = new Dictionary<string, IReadOnlyList<AssetInput>> { ["Scripts/Teleport.pex"] = [new("Teleport", "fixture", Changed, Changed, [])] } };
        var approval = Approval() with { Scripts = new Dictionary<string, ReviewScriptPin> { ["Scripts/Teleport.pex"] = new(Hash, null) } };
        Assert.Contains(Classifier.Run(input, Catalog(approval)).Findings, f => f.Evidence["reviews"]?[0]?["changes"]?["scripts"]?["Scripts/Teleport.pex"] is not null);
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void TeleportsInheritOnlyUnchangedApprovedWorldReturns(bool changed)
    {
        var world = World with { RawSha256 = changed ? Changed : Hash };
        var cell = new RecordEvidence("Example.esp:000200", "CELL", "Exterior", "Example.esp", 0) { World = world.Id };
        var target = new RecordEvidence("Example.esp:000300", "REFR", "Arrival", "Example.esp", 0) { Cell = cell.Id };
        var original = Snapshot(world, cell, target);
        var input = new InputSnapshot { Source = original.Source, Plugins = [], Packs = [], Records = original.Records, Scripts = original.Scripts,
            Calls = [new("Teleport", "Example.esp:000400", "", "OnActivate", 0, "MoveTo", new FormValue("Skyrim.esm:000014"), [new FormValue(target.Id)], Hash)] };
        var report = Classifier.Run(input, Catalog(Approval(classification: "Returnable")));
        Assert.Equal(changed, report.Findings.Any(f => f.Kind == "teleports"));
        if (!changed) Assert.Equal(0, report.ExitCode);
    }

    [Fact] public void BuiltInMigrationIsVersionedAndPinsEveryOrigin()
    {
        var approvals = ElderSoulsDeath.Patching.Catalog.BuiltIn().Approvals;
        Assert.NotEmpty(approvals);
        Assert.All(approvals, a => Assert.True(a.Records.ContainsKey(a.Id)));
        Assert.DoesNotContain(approvals.SelectMany(a => a.Records.Values), pin => pin.Winner is not null && ReviewApproval.GeneratedPlugins.Contains(pin.Winner));
        Assert.Contains(approvals, a => a.Id == "Dawnguard.esm:000BB5" && a.Policy["classification"]?.GetValue<string>() == "Returnable");
    }

    [Theory]
    [InlineData("DynDOLOD.esm")]
    [InlineData("DynDOLOD.esp")]
    [InlineData("Occlusion.esp")]
    public void GeneratedProviderCannotBeAddedAsASourceApprovalPin(string generated)
    {
        var approval = Approval() with { Records = new Dictionary<string, ReviewRecordPin> { [World.Id] = new(generated, Hash) } };
        var document = new JsonObject { ["schema"] = 1, ["fingerprint_version"] = "esd-approval-1",
            ["approvals"] = System.Text.Json.JsonSerializer.SerializeToNode(new[] { approval }, ReportWriter.JsonOptions) };
        Assert.Throws<InvalidDataException>(() => ReviewApproval.Parse(document));
    }

    [Fact] public void UnknownApprovalVersionFailsClosed()
    {
        Assert.Throws<InvalidDataException>(() => ReviewApproval.Parse(new() { ["schema"] = 1, ["fingerprint_version"] = "future", ["approvals"] = new JsonArray() }));
    }
}
