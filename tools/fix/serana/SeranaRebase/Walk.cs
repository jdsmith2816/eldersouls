using System.Collections;
using Mutagen.Bethesda.Skyrim;

static class Walk
{
    public static List<Condition> Conditions(object root)
    {
        var found = new List<Condition>();
        Visit(root, new HashSet<object>(ReferenceEqualityComparer.Instance), o => { if (o is Condition c) found.Add(c); return o is not Condition; });
        return found;
    }

    /// Clears condition parameter slots the game ignores; editors leave stale values there.
    public static void Normalize(object root) =>
        Visit(root, new HashSet<object>(ReferenceEqualityComparer.Instance), o =>
        {
            // Papyrus binds properties and fragments by name, so their stored order carries no meaning.
            if (o is ScriptEntry se) Util.Set(se.Properties, se.Properties.OrderBy(x => x.Name, StringComparer.OrdinalIgnoreCase).ToList());
            if (o is QuestAdapter qa)
            {
                Util.Set(qa.Fragments, qa.Fragments.OrderBy(f => f.Stage).ThenBy(f => f.StageIndex).ToList());
                Util.Set(qa.Aliases, qa.Aliases.OrderBy(x => x.Property.Alias).ToList());
            }
            if (o is ConditionData d)
                foreach (var p in d.GetType().GetProperties())
                    if (p.Name.Contains("Unused") && p.SetMethod is not null)
                        p.SetValue(d, p.PropertyType.IsValueType ? System.Activator.CreateInstance(p.PropertyType) : null);
            return true;
        });

    static void Visit(object o, HashSet<object> seen, Func<object, bool> f)
    {
        if (o is null || o is string || o.GetType().IsPrimitive || o.GetType().IsEnum || !seen.Add(o)) return;
        if (!f(o)) return;
        if (o is IEnumerable e) { foreach (var x in e) if (x != null) Visit(x, seen, f); return; }
        if (!(o.GetType().Namespace ?? "").StartsWith("Mutagen")) return;
        foreach (var p in o.GetType().GetProperties())
        {
            if (p.GetIndexParameters().Length > 0 || p.PropertyType.IsValueType || p.PropertyType == typeof(string)) continue;
            object? v; try { v = p.GetValue(o); } catch { continue; }
            if (v != null) Visit(v, seen, f);
        }
    }

    public static string Value(object? v) => v switch
    {
        null => "null",
        Mutagen.Bethesda.Plugins.IFormLinkGetter l => l.FormKeyNullable?.ToString() ?? "Null",
        _ when v.GetType().Name.StartsWith("FormLinkOrIndex") => FormLinkOrIndex(v),
        _ => v.ToString() ?? "",
    };

    static string FormLinkOrIndex(object v)
    {
        var t = v.GetType();
        if ((bool?)t.GetProperty("UsesAliases")?.GetValue(v) == true) return "alias#" + t.GetProperty("Index")?.GetValue(v);
        return (t.GetProperty("Link")?.GetValue(v) as Mutagen.Bethesda.Plugins.IFormLinkGetter)?.FormKeyNullable?.ToString() ?? "Null";
    }

    public static string Describe(Condition c)
    {
        var d = c.Data;
        var skip = new HashSet<string> { "RunOnType", "Reference", "RunOnTypeIndex", "UseAliases", "UsePackageData", "Function", "StaticRegistration" };
        var args = d.GetType().GetProperties()
            .Where(p => p.DeclaringType != typeof(ConditionData) && !skip.Contains(p.Name) && !p.Name.Contains("Unused") && p.GetIndexParameters().Length == 0)
            .Select(p => $"{p.Name}={Value(p.GetValue(d))}");
        var cmp = c is ConditionFloat f ? f.ComparisonValue.ToString() : c is ConditionGlobal g ? g.ComparisonValue.FormKey.ToString() : "?";
        var on = d.RunOnType == Condition.RunOnType.Subject ? "" : $" on={d.RunOnType} ref={Value(d.Reference)}";
        var or = c.Flags.HasFlag(Condition.Flag.OR) ? " OR" : "";
        return $"{d.GetType().Name.Replace("ConditionData", "")}({string.Join(", ", args)}) {c.CompareOperator} {cmp}{or}{on}";
    }
}
