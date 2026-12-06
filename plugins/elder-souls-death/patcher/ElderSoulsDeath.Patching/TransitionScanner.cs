using System.Text.RegularExpressions;
using Mutagen.Bethesda.Pex;

namespace ElderSoulsDeath.Patching;

public static class TransitionScanner
{
    private static readonly Regex Relevant = new("MoveTo|fasttravel|controls|essential|deferredkill|resurrect|Lock|BlockActivation|SetGhost|SetInvulnerable|SetNoBleedoutRecovery|SetNoDeath|SetActorOwner|SetFactionOwner|RentRoom|ClearRoom|PurchaseHouse|SetFactionRank|AddToFaction|SetStage|(?:TryTo)?(?:Enable|Disable)(?:NoWait)?$|^Start$|^Stop$", RegexOptions.IgnoreCase);
    public static IReadOnlyList<CallEvidence> Read(IReadOnlyDictionary<string, RecordEvidence> records,
        IReadOnlyDictionary<string, IReadOnlyList<AssetInput>> assets, List<string> errors)
    {
        var bindings = records.Values.Where(r => !r.Deleted).SelectMany(r => r.Scripts)
            .GroupBy(b => b.Name, StringComparer.OrdinalIgnoreCase).ToDictionary(g => g.Key, g => g.ToArray(), StringComparer.OrdinalIgnoreCase);
        var result = new List<CallEvidence>();
        foreach (var stack in assets.Values)
        {
            var asset = stack[^1];
            if (asset.CodeSha256.Length == 0) continue;
            try
            {
                var file = PexEvidence.Read(asset.Bytes);
                foreach (var obj in file.Objects)
                {
                    var scriptName = obj.Name ?? throw new InvalidDataException("Missing PEX object name.");
                    var attached = bindings.GetValueOrDefault(scriptName) ?? [new ScriptBinding(scriptName, "", -1, new Dictionary<string, object?>())];
                    foreach (var binding in attached)
                        foreach (var state in obj.States)
                            foreach (var named in state.Functions)
                            {
                                var environment = new Dictionary<string, object?>(StringComparer.OrdinalIgnoreCase)
                                    { ["self"] = new FormValue(binding.Record, binding.Alias) };
                                foreach (var (name, value) in binding.Properties) environment["::" + name + "_var"] = value;
                                object? Resolve(PexObjectVariableData argument)
                                {
                                    var value = PexEvidence.Value(argument);
                                    return (int)argument.VariableType == 1 && value is string variable && environment.TryGetValue(variable, out var found) ? found : value;
                                }
                                var index = 0;
                                foreach (var instruction in named.Function.Instructions)
                                {
                                    var args = instruction.Arguments;
                                    var op = PexEvidence.Operation(instruction);
                                    string Name(int n) => PexEvidence.Value(args[n]) as string ?? "";
                                    switch (op)
                                    {
                                        case "assign": case "cast": environment[Name(0)] = Resolve(args[1]); break;
                                        case "propget":
                                            var owner = Resolve(args[1]);
                                            var properties = owner is FormValue form && form.Form is string key && records.TryGetValue(key, out var record)
                                                ? record.Scripts.SelectMany(s => s.Properties).GroupBy(p => p.Key, StringComparer.OrdinalIgnoreCase).ToDictionary(g => g.Key, g => g.Last().Value, StringComparer.OrdinalIgnoreCase)
                                                : binding.Properties;
                                            environment[Name(2)] = properties.TryGetValue(Name(0), out var property) ? property : Describe(owner) + "." + Name(0);
                                            break;
                                        case "callmethod": case "callstatic":
                                            var method = op == "callstatic" ? Name(0) + "." + Name(1) : Name(0);
                                            var target = op == "callmethod" ? Resolve(args[1]) : null;
                                            var parameters = args.Skip(4).Select(Resolve).ToArray();
                                            var expression = (target is null ? "" : Describe(target) + ".") + method + "(" + string.Join(", ", parameters.Select(Describe)) + ")";
                                            environment[Name(2)] = target is FormValue && Regex.IsMatch(method, "^Get(Ref|ActorRef|Reference|ActorReference)$", RegexOptions.IgnoreCase) ? target : expression;
                                            if (target is FormValue { Form: string reference } && records.TryGetValue(reference, out var placed)
                                                && method.Equals("GetLinkedRef", StringComparison.OrdinalIgnoreCase) && placed.LinkedReferences.Count == 1)
                                                environment[Name(2)] = new FormValue(placed.LinkedReferences[0]);
                                            if (method.Equals("GetOwningQuest", StringComparison.OrdinalIgnoreCase) && records.TryGetValue(binding.Record, out var quest) && quest.Type == "QUST")
                                                environment[Name(2)] = new FormValue(binding.Record);
                                            if (Relevant.IsMatch(method)) result.Add(new(scriptName, binding.Record, state.Name ?? throw new InvalidDataException("Missing PEX state name."), named.FunctionName ?? throw new InvalidDataException("Missing PEX function name."),
                                                index, method, target, parameters, asset.Sha256) { Stage = binding.Stages.TryGetValue(named.FunctionName!, out var stage) ? stage : null });
                                            break;
                                    }
                                    index++;
                                }
                            }
                }
            }
            catch (Exception e) when (e is not OutOfMemoryException) { errors.Add($"Transition scan {asset.Provider}: {e.Message}"); }
        }
        return result;
    }
    internal static string Describe(object? value) => value switch
    {
        null => "None", FormValue form => form.Form + (form.Alias >= 0 ? $".alias({form.Alias})" : ""),
        _ => Convert.ToString(value, System.Globalization.CultureInfo.InvariantCulture) ?? "None"
    };
    public static bool IsPlayer(object? value, IReadOnlyDictionary<string, RecordEvidence> records, bool activationArguments = false)
    {
        if (value is FormValue form)
        {
            if (form.Alias < 0) return string.Equals(form.Form, "Skyrim.esm:000014", StringComparison.OrdinalIgnoreCase);
            if (form.Form is null || !records.TryGetValue(form.Form, out var quest) || !quest.Aliases.TryGetValue(form.Alias, out var alias)) return false;
            return alias.ForcedReference is string reference ? reference.Equals("Skyrim.esm:000014", StringComparison.OrdinalIgnoreCase)
                : Regex.IsMatch(alias.Name ?? "", "^(?:alias_)?player(?:ref|reference|alias|essential)?$", RegexOptions.IgnoreCase);
        }
        var text = Describe(value);
        return Regex.IsMatch(text, @"\bgetplayer\(|playerref|Skyrim\.esm:000014|alias\((?:player|playerref)\)", RegexOptions.IgnoreCase)
            || activationArguments && Regex.IsMatch(text, @"\bakActionRef\b|\bakTriggerRef\b|\bWhodid\b", RegexOptions.IgnoreCase);
    }
}
