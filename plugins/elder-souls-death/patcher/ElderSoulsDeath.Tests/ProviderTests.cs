using System.Buffers.Binary;
using System.Text;
using ElderSoulsDeath.Patching;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Skyrim;
using Xunit;

namespace ElderSoulsDeath.Tests;

public sealed class ProviderTests : IDisposable
{
    private readonly string root = Path.Combine(Path.GetTempPath(), "esd-fixture-" + Guid.NewGuid().ToString("N"));
    public ProviderTests() => Directory.CreateDirectory(root);
    public void Dispose() => Directory.Delete(root, recursive: true);
    private string FileAt(string relative, byte[] bytes)
    {
        var path = Path.GetFullPath(Path.Combine(root, relative));
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllBytes(path, bytes);
        return path;
    }
    private void EmptyMaster()
    {
        Directory.CreateDirectory(Path.Combine(root, "Game/Data"));
        var mod = new SkyrimMod(ModKey.FromNameAndExtension("Skyrim.esm"), SkyrimRelease.SkyrimSE);
        mod.WriteToBinary(Path.Combine(root, "Game/Data/Skyrim.esm"));
    }
    [Fact] public void Mo2PriorityAndOverwriteSelectLooseWinnersWithoutLaunching()
    {
        EmptyMaster();
        FileAt("ModOrganizer.ini", Encoding.UTF8.GetBytes("[General]\ngamePath=Game\n[Settings]\nmod_directory=custom-mods\nprofiles_directory=custom-profiles\noverwrite_directory=output\n"));
        FileAt("custom-profiles/Test/modlist.txt", Encoding.UTF8.GetBytes("+High\n+Low\n"));
        FileAt("custom-profiles/Test/plugins.txt", Encoding.UTF8.GetBytes("*Skyrim.esm\n"));
        FileAt("custom-profiles/Test/loadorder.txt", Encoding.UTF8.GetBytes("Skyrim.esm\n"));
        FileAt("custom-mods/Low/Scripts/Trigger.pex", [0, 1, 2]);
        FileAt("custom-mods/High/Scripts/Trigger.pex", Pex(2));
        FileAt("custom-mods/High/Scripts/Hidden.pex.mohidden", [1, 2]);
        var winning = FileAt("output/Scripts/Trigger.pex", Pex(3));
        var input = InputResolver.Scan(InputResolver.Mo2(root, "Test"));
        Assert.Equal(winning, input.Scripts["Scripts/Trigger.pex"][^1].Provider);
        Assert.Equal(3, input.Scripts["Scripts/Trigger.pex"].Count);
        Assert.False(input.Scripts.ContainsKey("Scripts/Hidden.pex"));
        Assert.Empty(input.Errors);
        File.WriteAllText(Path.Combine(root, "custom-profiles/Test/modlist.txt"), "+Low\n+High\n");
        var reordered = InputResolver.Scan(InputResolver.Mo2(root, "Test"));
        var catalog = new Catalog { Packs = [], Realms = new Dictionary<string, System.Text.Json.Nodes.JsonObject>(), ScriptPins = new Dictionary<string, ScriptPin>() };
        Assert.NotEqual(Classifier.Run(input, catalog).InputSha256, Classifier.Run(reordered, catalog).InputSha256);
    }
    [Fact] public void MalformedWinningPexIsScanFailure()
    {
        EmptyMaster();
        var plugins = FileAt("plugins.txt", Encoding.UTF8.GetBytes("*Skyrim.esm\n"));
        FileAt("Game/Data/Scripts/Broken.pex", [0, 1, 2]);
        var input = InputResolver.Scan(InputResolver.Deployed(Path.Combine(root, "Game/Data"), plugins));
        Assert.NotEmpty(input.Errors);
        Assert.Equal(2, Classifier.Run(input, new Catalog { Packs = [], Realms = new Dictionary<string, System.Text.Json.Nodes.JsonObject>(), ScriptPins = new Dictionary<string, ScriptPin>() }).ExitCode);
    }
    [Fact] public void MissingEnabledPluginFailsRatherThanGuessing()
    {
        EmptyMaster();
        var plugins = FileAt("plugins.txt", Encoding.UTF8.GetBytes("*Missing.esp\n"));
        Assert.Throws<FileNotFoundException>(() => InputResolver.Scan(InputResolver.Deployed(Path.Combine(root, "Game/Data"), plugins)));
    }
    [Fact] public void PexRecompilationKeepsLegacyCodeIdentity()
    {
        var first = PexEvidence.CodeHash(PexEvidence.Read(Pex(1)));
        var second = PexEvidence.CodeHash(PexEvidence.Read(Pex(2, reverse: true)));
        Assert.Equal("833a271ca207059566bc1e7e3f3347eb481545b296a7ed30e5f6c775b16c3783", first);
        Assert.Equal(first, second);
        Assert.NotEqual(Identity.Hash(Pex(1)), Identity.Hash(Pex(2, reverse: true)));
    }
    [Fact] public void ChangedPexVariableReopensCodeIdentity()
    {
        Assert.NotEqual(PexEvidence.CodeHash(PexEvidence.Read(Pex(1))), PexEvidence.CodeHash(PexEvidence.Read(Pex(1, changed: true))));
    }
    [Fact] public void MalformedPackFailsAtBoundary()
    {
        Assert.Throws<InvalidDataException>(() => PackReader.Parse("bad.json", "fixture", Encoding.UTF8.GetBytes("{\"schema\":2}")));
    }
    [Fact] public void SpecializedQuestVmadRetainsItsBinding()
    {
        var path = Path.Combine(root, "Example.esp");
        var mod = new SkyrimMod(ModKey.FromNameAndExtension("Example.esp"), SkyrimRelease.SkyrimSE);
        var quest = mod.Quests.AddNew();
        quest.VirtualMachineAdapter = new QuestAdapter();
        quest.VirtualMachineAdapter.Scripts.Add(new ScriptEntry { Name = "QuestScript" });
        mod.WriteToBinary(path);
        var records = RecordScanner.Read([new("Example.esp", path, Identity.FileHash(path))]);
        var binding = Assert.Single(records[Identity.Of(quest.FormKey)!].Scripts);
        Assert.Equal("QuestScript", binding.Name);
        Assert.Equal(Identity.Of(quest.FormKey), binding.Record);
    }
    [Fact] public void ScannerRetainsSourceBeneathMultipleGeneratedOverrides()
    {
        var source = new SkyrimMod(ModKey.FromNameAndExtension("Example.esp"), SkyrimRelease.SkyrimSE);
        var world = source.Worldspaces.AddNew();
        world.EditorID = "ReviewedRealm";
        var plugins = new List<PluginInput>();
        foreach (var name in new[] { "Example.esp", "DynDOLOD.esp", "Occlusion.esp" })
        {
            var mod = name == "Example.esp" ? source : new SkyrimMod(ModKey.FromNameAndExtension(name), SkyrimRelease.SkyrimSE);
            if (mod != source) mod.Worldspaces.Add(new Worldspace(world.FormKey, SkyrimRelease.SkyrimSE) { EditorID = name[..^4] });
            var path = Path.Combine(root, name);
            mod.WriteToBinary(path);
            plugins.Add(new(name, path, Identity.FileHash(path)));
        }
        var records = RecordScanner.Read(plugins);
        var winner = records[Identity.Of(world.FormKey)!];
        Assert.Equal("Occlusion.esp", winner.Winner);
        Assert.Equal("Example.esp", winner.ReviewRecord!.Winner);
        Assert.Equal("ReviewedRealm", winner.ReviewRecord.EditorId);
        Assert.NotEqual(winner.RawSha256, winner.ReviewRecord.RawSha256);
    }
    [Fact] public void ExplicitProfileMustMatchVirtualWinnerBytes()
    {
        var bytes = new byte[] { 1, 2, 3 };
        var path = FileAt("virtual/Scripts/Shared.pex", bytes);
        var input = new InputSnapshot
        {
            Source = "fixture", Plugins = [], Packs = [], Records = new Dictionary<string, RecordEvidence>(),
            Scripts = new Dictionary<string, IReadOnlyList<AssetInput>>
                { ["Scripts/Shared.pex"] = [new("Scripts/Shared.pex", "physical/Scripts/Shared.pex", Identity.Hash(bytes), "", bytes)] }
        };
        InputResolver.ValidateVirtualView(input, Path.Combine(root, "virtual"));
        File.WriteAllBytes(path, [4, 5, 6]);
        Assert.Throws<InvalidDataException>(() => InputResolver.ValidateVirtualView(input, Path.Combine(root, "virtual")));
    }
    private static byte[] Pex(ulong time, bool reverse = false, bool changed = false)
    {
        var strings = new List<string>();
        var body = new List<byte>();
        void Number(List<byte> into, ulong value, int size)
        {
            for (var shift = (size - 1) * 8; shift >= 0; shift -= 8) into.Add((byte)(value >> shift));
        }
        void Reference(List<byte> into, string text)
        {
            var index = strings.IndexOf(text);
            if (index < 0) { index = strings.Count; strings.Add(text); }
            Number(into, (ulong)index, 2);
        }
        void Text(List<byte> into, string text)
        {
            var bytes = Encoding.ASCII.GetBytes(text);
            Number(into, (ulong)bytes.Length, 2); into.AddRange(bytes);
        }
        Reference(body, "ObjectReference"); Reference(body, ""); Number(body, 0, 4); Reference(body, ""); Number(body, 2, 2);
        var variables = new[] { ("::a_var", changed ? "Cell" : "Actor"), ("::b_var", "Cell") };
        foreach (var (name, type) in reverse ? variables.Reverse() : variables)
        { Reference(body, name); Reference(body, type); Number(body, 0, 4); body.Add(0); }
        Number(body, 0, 2); Number(body, 0, 2);
        var objectName = new List<byte>(); Reference(objectName, "Trigger");
        var result = new List<byte>(); Number(result, 0xFA57C0DE, 4); result.AddRange([3, 2]); Number(result, 1, 2); Number(result, time, 8);
        Text(result, "Trigger.psc"); Text(result, "user"); Text(result, "host");
        Number(result, (ulong)strings.Count, 2); foreach (var text in strings) Text(result, text);
        result.Add(0); Number(result, 0, 2); Number(result, 1, 2); result.AddRange(objectName); Number(result, (ulong)body.Count + 4, 4); result.AddRange(body);
        return result.ToArray();
    }
}
