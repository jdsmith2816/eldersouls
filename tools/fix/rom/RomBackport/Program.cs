using System.Text.Json;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Binary.Parameters;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;
using Noggog.StructuredStrings;

var json = new JsonSerializerOptions { PropertyNameCaseInsensitive = true, WriteIndented = true };
var plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(args[0]), json)!;
var mods = new Dictionary<string, SkyrimMod>(StringComparer.OrdinalIgnoreCase);
var audit = new List<object>();
FormKey Core(uint id) => new(ModKey.FromNameAndExtension("Reliquary of Myth.esp"), id);
foreach (var entry in plan.Plugins)
{
    var mod = SkyrimMod.CreateFromBinary(entry.Input, SkyrimRelease.SkyrimSE);
    var old = SkyrimMod.CreateFromBinary(entry.Original, SkyrimRelease.SkyrimSE);
    var fresh = SkyrimMod.CreateFromBinary(entry.Latest, SkyrimRelease.SkyrimSE);
    var oldRecords = old.EnumerateMajorRecords().ToDictionary(r => r.FormKey);
    var freshRecords = fresh.EnumerateMajorRecords().ToDictionary(r => r.FormKey);
    if (entry.Kind == "artifact")
    {
        foreach (var record in mod.EnumerateMajorRecords())
        {
            if (!oldRecords.TryGetValue(record.FormKey, out var previous) ||
                !freshRecords.TryGetValue(record.FormKey, out var current)) continue;
            if (current is IHaveVirtualMachineAdapter src)
                record.GetType().GetProperty("VirtualMachineAdapter")!.SetValue(record, src.VirtualMachineAdapter?.DeepCopy());
            if (record is Quest q && current is Quest nq)
                q.VirtualMachineAdapter = nq.VirtualMachineAdapter?.DeepCopy();
            var scripts = Scripts(record).ToArray();
            foreach (var script in scripts)
            {
                var oldScript = Scripts(previous).FirstOrDefault(s => s.Name.Equals(script.Name, StringComparison.OrdinalIgnoreCase));
                if (oldScript == null) continue;
                if (script.Name.Equals("ROM_DPM_MessageIfPlayerEnd_Script", StringComparison.OrdinalIgnoreCase))
                {
                    script.Properties.Clear();
                    script.Properties.AddRange(oldScript.Properties.Select(p => p.DeepCopy()));
                    continue;
                }
                for (var i = 0; i < script.Properties.Count; i++)
                {
                    var prop = script.Properties[i];
                    var oldProp = oldScript.Properties.FirstOrDefault(p => p.Name.Equals(prop.Name, StringComparison.OrdinalIgnoreCase));
                    if (oldProp != null && oldProp.GetType() == prop.GetType() &&
                        prop is ScriptFloatProperty or ScriptIntProperty or ScriptBoolProperty or ScriptStringProperty)
                        script.Properties[i] = oldProp.DeepCopy();
                }
            }
        }
        if (mod.ModKey.Name == "Reliquary of Myth")
        {
            ReplaceScript(mod.MagicEffects[Core(0x0ACAE9)], old.MagicEffects[Core(0x0ACAE9)], "ROM_DA03_RuefulAxe_Script", "ESClassic_RuefulAxe");
            ReplaceScript(mod.MagicEffects[Core(0x497636)], old.MagicEffects[Core(0x497636)], "ROM_DA03_Bloodfrenzy_Script", "ESClassic_BloodFrenzy");
            ReplaceScript(mod.MagicEffects[Core(0x0B1BF3)], old.MagicEffects[Core(0x0B1BF3)], "ROM_DA03_CharmEffect_Script", "ESClassic_Charm");
            foreach (var id in new uint[] { 0x45591D, 0x45591E })
                ReplaceScript(mod.MagicEffects[Core(id)], old.MagicEffects[Core(id)], "ROM_DLC1_EssenceProc_Script", "ESClassic_Harkon");
            ReplaceScript(mod.MagicEffects[new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x91AE5)],
                old.MagicEffects[new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x91AE5)],
                "ROM_DA07_MehrunesRazor_Script", "ESClassic_Razor");
            var deceit = mod.MagicEffects[Core(0x07F1C3)].VirtualMachineAdapter!;
            deceit.Scripts.RemoveAll(s => s.Name.Equals("ROM_DA08_SilenceLevelBoost_Script", StringComparison.OrdinalIgnoreCase));
            var disabled = new GlobalFloat(Core(0xE00000), SkyrimRelease.SkyrimSE)
            {
                EditorID = "ESClassic_WhitePhialExpansionDisabled", Data = 0
            };
            mod.Globals.Add(disabled);
            ((IMod)mod).NextFormID = Math.Max(((IMod)mod).NextFormID, 0xE00001);
            foreach (var record in mod.EnumerateMajorRecords())
                foreach (var script in Scripts(record))
                    foreach (var prop in script.Properties.OfType<ScriptObjectProperty>())
                        if (script.Name.StartsWith("MS12", StringComparison.OrdinalIgnoreCase) &&
                            prop.Name.Equals("ROM_PapyrusExtenderToggle_Global", StringComparison.OrdinalIgnoreCase))
                            prop.Object.SetTo(disabled.FormKey);
            // The old shield only gave its rune ability to the player.
            var shield = mod.Armors[new FormKey(ModKey.FromNameAndExtension("Dawnguard.esm"), 0x11BAF)];
            foreach (var prop in Scripts(shield).SelectMany(s => s.Properties).OfType<ScriptBoolProperty>())
                if (prop.Name.Equals("ROM_OnlyPlayer", StringComparison.OrdinalIgnoreCase)) prop.Data = true;
            // The later guarantee of a random chaos-enchanted weapon is not a bug fix.
            mod.Quests[Core(0xD09622)].Flags &= ~Quest.Flag.StartGameEnabled;
            foreach (var id in new uint[] { 0x21E638, 0x232A44 })
                mod.MagicEffects[Core(id)].SkillUsageMultiplier = fresh.MagicEffects[Core(id)].SkillUsageMultiplier;
            var dragonbane = new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0xFF9F7);
            mod.MagicEffects[dragonbane].SecondActorValueWeight = fresh.MagicEffects[dragonbane].SecondActorValueWeight;
            foreach (var id in new uint[] { 0x4D4269, 0x0E4647 })
                mod.Perks.Set(fresh.Perks[Core(id)].DeepCopy());
            mod.Npcs.Set(fresh.Npcs[Core(0x2C07A1)].DeepCopy());
            mod.MagicEffects[Core(0x49C73A)].VirtualMachineAdapter = old.MagicEffects[Core(0x49C73A)].VirtualMachineAdapter?.DeepCopy();
            foreach (var script in Scripts(mod.MagicEffects[Core(0x2BB692)]))
                script.Properties.RemoveAll(p => p.Name == "ROM_WeightDelta");
            var retributionKey = new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0xFEE36);
            var burn = mod.Spells[retributionKey].Effects[2];
            burn.Conditions.Clear();
            burn.Conditions.AddRange(fresh.Spells[retributionKey].Effects[2].Conditions.Select(c => c.DeepCopy()));
            foreach (var effect in mod.MagicEffects)
            {
                if (!fresh.MagicEffects.TryGetValue(effect.FormKey, out var freshEffect)) continue;
                var ward = new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x1EA69);
                if (freshEffect.Keywords?.Any(k => k.FormKey == ward) == true)
                    effect.Keywords = new(freshEffect.Keywords!);
            }
        }
    }
    mods.Add(mod.ModKey.ToString(), mod);
}
var crf = new Dictionary<FormKey, FormKey>
{
    [new FormKey(ModKey.FromNameAndExtension("Update.esm"), 0x01A409)] =
        new FormKey(ModKey.FromNameAndExtension("Update.esm"), 0x931001),
    [Core(0x27E96E)] = Core(0xC1147E),
    [Core(0x334F53)] = Core(0xC1147E)
};
foreach (var entry in plan.Plugins.Where(p => p.Kind == "artifact"))
    mods[Path.GetFileName(entry.Input)].RemapLinks(crf);
var core = mods["Reliquary of Myth.esp"];
var general = mods["Elder Souls - General Patch.esp"];
var hammerKey = new FormKey(ModKey.FromNameAndExtension("Dawnguard.esm"), 0x11BAD);
var hammer = general.Weapons[hammerKey];
var equip = core.Weapons[hammerKey].VirtualMachineAdapter!.Scripts.Single(s => s.Name == "ROM_AddSpellOnEquip_Script");
hammer.VirtualMachineAdapter ??= new VirtualMachineAdapter();
hammer.VirtualMachineAdapter.Scripts.RemoveAll(s => s.Name == equip.Name);
hammer.VirtualMachineAdapter.Scripts.Add(equip.DeepCopy());
var synthesis = mods["Synthesis.esp"];
var raceKey = Core(0x2D9CC8);
var race = synthesis.Races[raceKey];
var angular = race.AngularAccelerationRate;
var strikes = race.Attacks!.Where(a => a.AttackEvent != null).ToDictionary(a => a.AttackEvent!, a => a.AttackData!.StrikeAngle);
var updatedRace = core.Races[raceKey].DeepCopy();
updatedRace.AngularAccelerationRate = angular;
foreach (var attack in updatedRace.Attacks!)
    if (attack.AttackEvent != null && strikes.TryGetValue(attack.AttackEvent, out var angle)) attack.AttackData!.StrikeAngle = angle;
synthesis.Races.Set(updatedRace);

var priestKey = FormKey.Factory("10FC12:Skyrim.esm");
var spectral = mods["RoM - Dragon Priest Masks Pack.esp"].MagicEffects[priestKey];
using (var isc = SkyrimMod.CreateFromBinaryOverlay(
    plan.Providers.Single(p => Path.GetFileName(p).Equals("Immersive Sounds - Compendium.esp", StringComparison.OrdinalIgnoreCase)),
    SkyrimRelease.SkyrimSE))
{
    var priest = isc.MagicEffects[priestKey].DeepCopy();
    priest.EditorID = spectral.EditorID;
    priest.Description = spectral.Description?.DeepCopy();
    priest.HitEffectArt.SetTo(spectral.HitEffectArt.FormKey);
    priest.Keywords = spectral.Keywords is null ? null : new(spectral.Keywords);
    general.MagicEffects.Set(priest);
}

var dawnbreakerKeys = new uint[] { 0xFEE35, 0xFEE37, 0xFEE39, 0xFEFBC }
    .Select(id => new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), id)).ToHashSet();
foreach (var key in dawnbreakerKeys)
{
    var effect = core.MagicEffects[key].DeepCopy();
    var identity = new GetIsIDConditionData();
    identity.Object.Link.SetTo(FormKey.Factory("002B6C:Dawnguard.esm"));
    effect.Conditions.Insert(0, new ConditionFloat
    {
        CompareOperator = CompareOperator.EqualTo,
        ComparisonValue = 0,
        Flags = 0,
        Data = identity
    });
    general.MagicEffects.Set(effect);
}

var allKeys = new HashSet<FormKey>();
// These engine-created forms have no serialized records in Skyrim.esm.
allKeys.Add(new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x14));
allKeys.Add(new FormKey(ModKey.FromNameAndExtension("Skyrim.esm"), 0x28));
foreach (var provider in plan.Providers)
{
    if (mods.ContainsKey(Path.GetFileName(provider))) continue;
    using var providerMod = SkyrimMod.CreateFromBinaryOverlay(provider, SkyrimRelease.SkyrimSE);
    foreach (var record in providerMod.EnumerateMajorRecords()) allKeys.Add(record.FormKey);
}
foreach (var mod in mods.Values)
    foreach (var record in mod.EnumerateMajorRecords()) allKeys.Add(record.FormKey);
var references = new List<object>();
var missing = new List<object>();
foreach (var entry in plan.Plugins)
{
    var mod = mods[Path.GetFileName(entry.Input)];
    foreach (var master in mod.ModHeader.MasterReferences)
        if (!plan.Providers.Any(p => Path.GetFileName(p).Equals(master.Master.ToString(), StringComparison.OrdinalIgnoreCase)) &&
            !mods.ContainsKey(master.Master.ToString()))
            throw new InvalidDataException($"Missing master {master.Master} for {mod.ModKey}");
    var original = SkyrimMod.CreateFromBinary(entry.Original, SkyrimRelease.SkyrimSE);
    var before = original.EnumerateMajorRecords().ToDictionary(r => r.FormKey);
    var changed = new List<object>();
    foreach (var record in mod.EnumerateMajorRecords())
    {
        var owned = entry.Kind == "artifact" || (entry.Kind == "general" && (record.FormKey == hammerKey || record.FormKey == priestKey || dawnbreakerKeys.Contains(record.FormKey))) ||
            (entry.Kind == "synthesis" && record.FormKey == raceKey);
        if (!owned)
        {
            if (!before.TryGetValue(record.FormKey, out var prev) || (!record.Equals(prev) && Printed(record) != Printed(prev)))
                throw new InvalidDataException($"Changed unowned record {mod.ModKey} {record.FormKey}");
            continue;
        }
        foreach (var link in record.EnumerateFormLinks())
            if (!link.FormKey.IsNull && !allKeys.Contains(link.FormKey))
                missing.Add(new { plugin = mod.ModKey.ToString(), record = record.FormKey.ToString(), target = link.FormKey.ToString(), type = link.Type.Name });
        references.Add(new { plugin = mod.ModKey.ToString(), record = record.FormKey.ToString(), record.EditorID,
            scripts = Scripts(record).Select(s => new { s.Name, properties = s.Properties.Select(p => new { p.Name, type = p.GetType().Name,
                links = p.EnumerateFormLinks().Select(l => l.FormKey.ToString()).ToArray() }).ToArray() }).ToArray() });
        if (!before.TryGetValue(record.FormKey, out var prior) || (!record.Equals(prior) && Printed(record) != Printed(prior)))
        {
            changed.Add(new { key = record.FormKey.ToString(), record.EditorID, type = record.GetType().Name });
            var dest = Path.Combine(plan.Evidence, mod.ModKey.Name, record.FormKey.ID.ToString("X6"));
            Directory.CreateDirectory(dest);
            Dump(record, Path.Combine(dest, "classic.txt"));
            if (prior != null) Dump(prior, Path.Combine(dest, "baseline.txt"));
        }
    }
    Directory.CreateDirectory(Path.GetDirectoryName(entry.Output)!);
    mod.BeginWrite.ToPath(entry.Output).WithNoLoadOrder()
        .WithMastersListContent(MastersListContentOption.NoCheck)
        .WithMastersListOrdering(entry.Kind == "artifact"
            ? plan.Providers.Select(p => ModKey.FromNameAndExtension(Path.GetFileName(p)))
            : original.ModHeader.MasterReferences.Select(master => master.Master))
        .Write();
    var written = SkyrimMod.CreateFromBinary(entry.Output, SkyrimRelease.SkyrimSE);
    var expected = mod.EnumerateMajorRecords().ToDictionary(r => r.FormKey);
    foreach (var record in written.EnumerateMajorRecords())
        if (!expected.Remove(record.FormKey, out var r) || (!r.Equals(record) && Printed(r) != Printed(record)))
        {
            if (r != null) Dump(r, Path.Combine(plan.Evidence, "roundtrip-expected.txt"));
            Dump(record, Path.Combine(plan.Evidence, "roundtrip-actual.txt"));
            throw new InvalidDataException($"Round-trip changed {mod.ModKey} {record.FormKey}");
        }
    if (expected.Count != 0) throw new InvalidDataException($"Round-trip removed records from {mod.ModKey}");
    var present = written.EnumerateMajorRecords().Select(r => r.FormKey).ToHashSet();
    audit.Add(new { plugin = mod.ModKey.ToString(), changed,
        removed = before.Values.Where(r => !present.Contains(r.FormKey)).Select(r => new { key = r.FormKey.ToString(), r.EditorID, type = r.GetType().Name }).ToArray(),
        records = present.Count, masters = written.ModHeader.MasterReferences.Select(m => m.Master.ToString()).ToArray() });
}
File.WriteAllText(Path.Combine(plan.Evidence, "records.json"), JsonSerializer.Serialize(audit, json));
File.WriteAllText(Path.Combine(plan.Evidence, "bindings.json"), JsonSerializer.Serialize(references, json));
File.WriteAllText(Path.Combine(plan.Evidence, "unresolved.json"), JsonSerializer.Serialize(missing, json));
Console.WriteLine($"Wrote {mods.Count} plugins; unresolved links: {missing.Count}");
if (missing.Count > 0) Environment.ExitCode = 1;

static IEnumerable<ScriptEntry> Scripts(IMajorRecord record)
{
    if (record is IHaveVirtualMachineAdapter { VirtualMachineAdapter: { } vm })
        foreach (var script in vm.Scripts) yield return script;
    if (record is Quest { VirtualMachineAdapter: { } qa })
    {
        foreach (var script in qa.Scripts) yield return script;
        foreach (var alias in qa.Aliases)
            foreach (var script in alias.Scripts) yield return script;
    }
}
static void ReplaceScript(MagicEffect record, MagicEffect original, string source, string name)
{
    var script = original.VirtualMachineAdapter!.Scripts.Single(s => s.Name.Equals(source, StringComparison.OrdinalIgnoreCase)).DeepCopy();
    script.Name = name;
    record.VirtualMachineAdapter ??= new VirtualMachineAdapter();
    record.VirtualMachineAdapter.Scripts.RemoveAll(s => s.Name.Equals(source, StringComparison.OrdinalIgnoreCase));
    record.VirtualMachineAdapter.Scripts.Add(script);
}
static void Dump(IMajorRecordGetter record, string path)
{
    File.WriteAllText(path, Printed(record));
}
static string Printed(IMajorRecordGetter record)
{
    if (record is Package package)
    {
        var sorted = package.Data.OrderBy(p => p.Key).ToArray();
        package.Data.Clear();
        foreach (var item in sorted) package.Data.Add(item.Key, item.Value);
    }
    var sb = new StructuredStringBuilder();
    ((IPrintable)record).Print(sb, null);
    return sb.ToString();
}
record Plugin(string Kind, string Input, string Original, string Latest, string Output);
record Plan(Plugin[] Plugins, string[] Providers, string Evidence);
