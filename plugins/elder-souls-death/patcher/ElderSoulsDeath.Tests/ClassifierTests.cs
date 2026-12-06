using System.Text;
using System.Text.Json.Nodes;
using ElderSoulsDeath.Patching;
using Xunit;

namespace ElderSoulsDeath.Tests;

public sealed class ClassifierTests
{
    private static readonly Catalog EmptyCatalog = new() { Packs = [], Realms = new Dictionary<string, JsonObject>(), ScriptPins = new Dictionary<string, ScriptPin>() };
    private static PackInput Pack(string id = "example", string requires = "[]", string domains = "[]", string scripts = "[]") =>
        PackReader.Parse(id + ".json", id, Encoding.UTF8.GetBytes($$"""{"schema":1,"id":"{{id}}","requires":{{requires}},"domains":{{domains}},"gates":[],"flag_allowlist":[],"scripts":{{scripts}}} """));
    private static InputSnapshot Snapshot(IEnumerable<RecordEvidence>? records = null, IReadOnlyList<PackInput>? packs = null,
        IReadOnlyList<CallEvidence>? calls = null, IReadOnlyDictionary<string, IReadOnlyList<AssetInput>>? scripts = null, IReadOnlyList<string>? errors = null,
        IReadOnlyList<string>? incomplete = null, IReadOnlyList<PluginInput>? plugins = null) => new()
        { Source = "fixture", Plugins = plugins ?? [], Packs = packs ?? [], Records = (records ?? []).ToDictionary(r => r.Id, StringComparer.OrdinalIgnoreCase), Calls = calls ?? [],
            Scripts = scripts ?? new Dictionary<string, IReadOnlyList<AssetInput>>(StringComparer.OrdinalIgnoreCase), Errors = errors ?? [], Incomplete = incomplete ?? [] };
    private const string Domain = """[{"key":"scene","index":0,"priority":10,"classification":"Locked","quest_owned":false,"owner_quest":null,"owner_alias":-1,"allow_after_release":false,"windows":[],"worlds":["Example.esp:000100"],"cells":[],"locations":[]}]""";
    private const string UpstreamHash = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static RecordEvidence Record(string id, string type = "WRLD") => new(id, type, "Example", "Example.esp", 0);
    [Fact] public void EmptyScanIsClean() => Assert.Equal(0, Classifier.Run(Snapshot(), EmptyCatalog).ExitCode);
    [Fact] public void MissingDependencySkipsWholePack()
    {
        var result = Classifier.Run(Snapshot(packs: [Pack(requires: "[\"Missing.esp\"]", domains: Domain)]), EmptyCatalog);
        Assert.Equal(1, result.ExitCode);
        Assert.Single(result.Findings, f => f.Kind == "missing_dependencies");
        Assert.False(result.Coverage.ContainsKey("covered_packs"));
    }
    [Fact] public void MissingApplicablePackIsReported()
    {
        var catalog = new Catalog { Packs = [Pack()], Realms = EmptyCatalog.Realms, ScriptPins = EmptyCatalog.ScriptPins };
        Assert.Contains(Classifier.Run(Snapshot(), catalog).Findings, f => f.Kind == "missing_packs");
    }
    [Fact] public void UncoveredWorldNeedsReview() => Assert.Contains(Classifier.Run(Snapshot([Record("Example.esp:000100")]), EmptyCatalog).Findings, f => f.Kind == "worlds");
    [Fact] public void InstalledDomainCoversWorld()
    {
        var result = Classifier.Run(Snapshot([Record("Example.esp:000100")], [Pack(domains: Domain)]), EmptyCatalog);
        Assert.Equal(0, result.ExitCode);
        Assert.Equal(1, result.Coverage["realms_policy"]);
    }
    [Fact] public void DeletedWinnerIsNotDiscoveredAsRealm()
    {
        var result = Classifier.Run(Snapshot([Record("Example.esp:000100") with { Flags = 0x20 }]), EmptyCatalog);
        Assert.Empty(result.Findings);
    }
    [Fact] public void DuplicateDomainRejectsLaterPack()
    {
        var result = Classifier.Run(Snapshot([Record("Example.esp:000100")], [Pack(domains: Domain), Pack("second", domains: Domain)]), EmptyCatalog);
        Assert.Equal(2, result.ExitCode);
        Assert.Single(result.Errors);
    }
    [Fact] public void DuplicateIndexCannotBePublishedClean()
    {
        var result = Classifier.Run(Snapshot([Record("Example.esp:000100")], [Pack(domains: Domain), Pack("second", domains: Domain.Replace("scene", "different"))]), EmptyCatalog);
        Assert.Equal(2, result.ExitCode);
        Assert.Contains(result.Errors, e => e.Contains("slot"));
    }
    [Fact] public void ParserErrorIsExitTwo() => Assert.Equal(2, Classifier.Run(Snapshot(errors: ["Malformed PEX"]), EmptyCatalog).ExitCode);
    [Fact] public void LaterThanGroupPluginIsExitTwo() => Assert.Equal(2, Classifier.Run(Snapshot(incomplete: ["Later.esp"]), EmptyCatalog).ExitCode);
    [Fact] public void PlayerTeleportWithDynamicDestinationNeedsReview()
    {
        var call = new CallEvidence("Teleport", "Example.esp:000200", "", "OnActivate", 3, "MoveTo", new FormValue("Skyrim.esm:000014"), ["DynamicTarget"], "pin");
        Assert.Contains(Classifier.Run(Snapshot(calls: [call]), EmptyCatalog).Findings, f => f.Kind == "teleports");
    }
    [Fact] public void NpcTeleportDoesNotBecomePlayerEntry()
    {
        var call = new CallEvidence("Teleport", "Example.esp:000200", "", "OnActivate", 3, "MoveTo", new FormValue("Example.esp:000300"), ["DynamicTarget"], "pin");
        Assert.Empty(Classifier.Run(Snapshot(calls: [call]), EmptyCatalog).Findings);
    }
    [Fact] public void PlayerNamedContainersAreNotPlayerAliases()
    {
        var quest = Record("Example.esp:000100", "QUST") with { Aliases = new Dictionary<int, (string?, string?)> { [7] = ("PlayerGearContainer", null), [11] = ("Player", null) } };
        var records = new Dictionary<string, RecordEvidence> { [quest.Id] = quest };
        Assert.False(TransitionScanner.IsPlayer(new FormValue(quest.Id, 7), records));
        Assert.True(TransitionScanner.IsPlayer(new FormValue(quest.Id, 11), records));
    }
    [Fact] public void ChangedHiddenUpstreamIsNotAcceptedUnderOldOverride()
    {
        var pin = new ScriptPin("Teleport", UpstreamHash, "built", "compiled-code");
        var catalog = new Catalog { Packs = [], Realms = EmptyCatalog.Realms, ScriptPins = new Dictionary<string, ScriptPin>(StringComparer.OrdinalIgnoreCase) { [pin.Name] = pin } };
        var scripts = new Dictionary<string, IReadOnlyList<AssetInput>>(StringComparer.OrdinalIgnoreCase)
            { ["Scripts/Teleport.pex"] = [new("Teleport", "updated mod", "changed", "changed-code", []), new("Teleport", "Death integration", "rebuilt", "compiled-code", [])] };
        var result = Classifier.Run(Snapshot(packs: [Pack(scripts: $$"""[{"pex":"Scripts/Teleport.pex","upstream_pex_sha256":"{{UpstreamHash}}"}]""")], scripts: scripts), catalog);
        Assert.Contains(result.Findings, f => f.Kind == "changed_script_pins");
        Assert.DoesNotContain(result.Findings, f => f.Kind == "shared_script_conflicts");
    }
    [Fact] public void AnotherSharedScriptWinnerIsAConflict()
    {
        var pin = new ScriptPin("Shared", UpstreamHash, "built", "compiled-code");
        var catalog = new Catalog { Packs = [], Realms = EmptyCatalog.Realms, ScriptPins = new Dictionary<string, ScriptPin>(StringComparer.OrdinalIgnoreCase) { [pin.Name] = pin } };
        var scripts = new Dictionary<string, IReadOnlyList<AssetInput>>(StringComparer.OrdinalIgnoreCase)
            { ["Scripts/Shared.pex"] = [new("Shared", "original", UpstreamHash, "original-code", []), new("Shared", "Death", "built", "compiled-code", []), new("Shared", "other patch", "conflict", "conflict-code", [])] };
        Assert.Contains(Classifier.Run(Snapshot(packs: [Pack(scripts: $$"""[{"pex":"Scripts/Shared.pex","upstream_pex_sha256":"{{UpstreamHash}}"}]""")], scripts: scripts), catalog).Findings,
            f => f.Kind == "shared_script_conflicts");
    }
    [Fact] public void LightFormUsesFileLocalIdentity()
    {
        var key = Identity.Parse("Example.esl:000ABC");
        Assert.Equal("Example.esl:000ABC", Identity.Of(key));
        Assert.Throws<InvalidDataException>(() => Identity.Parse("Example.esl:FE000ABC"));
    }
    [Fact] public void MissingRecoveryAliasUsesActualIdNotListPosition()
    {
        var pack = Pack(); pack.Data["recovery_owners"] = JsonNode.Parse("""[{"key":"owner","index":0,"quest":"Example.esp:000200","alias":0}]""");
        var quest = Record("Example.esp:000200", "QUST") with { Aliases = new Dictionary<int, (string?, string?)> { [7] = ("Player", null) } };
        Assert.Contains(Classifier.Run(Snapshot([quest], [pack]), EmptyCatalog).Findings, f => f.Kind == "missing_aliases");
    }
    [Fact] public void ReportDraftsStayOutsideRuntimeDirectory()
    {
        var root = Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString("N"));
        try
        {
            var report = Classifier.Run(Snapshot([Record("Example.esp:000100")]), EmptyCatalog);
            ReportWriter.Publish(report, root);
            Assert.True(File.Exists(Path.Combine(root, "Reports/ESD/report.json")));
            var draft = Assert.Single(Directory.GetFiles(Path.Combine(root, "Review/ESD/stubs")));
            Assert.True(JsonNode.Parse(File.ReadAllText(draft))!["draft"]!.GetValue<bool>());
            Assert.False(Directory.Exists(Path.Combine(root, "SKSE")));
            ReportWriter.Publish(report, root);
            File.AppendAllText(draft, "edited");
            Assert.Throws<IOException>(() => ReportWriter.Publish(report, root));
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, recursive: true); }
    }
    [Fact] public void MissingNativeDomainFieldFailsValidation()
    {
        var pack = Pack(domains: Domain);
        pack.Data["domains"]!.AsArray()[0]!.AsObject().Remove("priority");
        Assert.Throws<InvalidDataException>(() => PackReader.Validate(pack.Data));
    }
    [Fact] public void OldReviewDoesNotCreateAnInteriorCandidate()
    {
        var cell = Record("Example.esp:000100", "CELL") with { DataFlags = 1 };
        var catalog = new Catalog { Packs = [], ScriptPins = EmptyCatalog.ScriptPins,
            Realms = new Dictionary<string, JsonObject> { [cell.Id] = new() { ["classification"] = "Conditional" } } };
        Assert.Empty(Classifier.Run(Snapshot([cell]), catalog).Findings);
    }
    [Fact] public void PlayerMoveDiscoversAnUnreviewedInterior()
    {
        var cell = Record("Example.esp:000100", "CELL") with { DataFlags = 1 };
        var target = Record("Example.esp:000200", "REFR") with { Cell = cell.Id };
        var call = new CallEvidence("Teleport", "Example.esp:000300", "", "OnActivate", 0, "MoveTo",
            new FormValue("Skyrim.esm:000014"), [new FormValue(target.Id)], "pin");
        Assert.Contains(Classifier.Run(Snapshot([cell, target], calls: [call]), EmptyCatalog).Findings, f => f.Kind == "cells" && f.Id == cell.Id);
    }
    [Fact] public void UnpinnedReviewedReturnableWorldDoesNotCoverItsTeleportDestination()
    {
        var world = Record("Example.esp:000100");
        var target = Record("Example.esp:000200", "REFR") with { World = world.Id };
        var catalog = new Catalog { Packs = [], ScriptPins = EmptyCatalog.ScriptPins,
            Realms = new Dictionary<string, JsonObject> { [world.Id] = new() { ["classification"] = "Returnable" } } };
        var call = new CallEvidence("Teleport", "Example.esp:000300", "", "OnActivate", 0, "MoveTo",
            new FormValue("Skyrim.esm:000014"), [new FormValue(target.Id)], "pin");
        Assert.Contains(Classifier.Run(Snapshot([world, target], calls: [call]), catalog).Findings, f => f.Kind == "teleports");
    }
    [Fact] public void CatalogContainsShippedPacksAndPins()
    {
        var catalog = Catalog.BuiltIn();
        Assert.Contains(catalog.Packs, p => p.FileName == "vigilant.json");
        Assert.Contains(catalog.ScriptPins.Keys, p => p.Equals("defaultsetStageTrigSCRIPT", StringComparison.OrdinalIgnoreCase));
    }
}
