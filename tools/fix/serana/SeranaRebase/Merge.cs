using System.Collections;
using System.Reflection;
using Mutagen.Bethesda.Plugins;
using Mutagen.Bethesda.Plugins.Records;
using Mutagen.Bethesda.Skyrim;
using Mutagen.Bethesda.Strings;

/// Field-level three-way merge of Mutagen records: replays the upstream change (base to sda) onto the
/// list's current winner. A field the winner did not change from base takes the upstream value; a field
/// upstream did not change keeps the winner's value; a field both changed is merged recursively (objects
/// by property, keyed lists by key, condition lists as a multiset) or logged as a conflict.
sealed class Merger
{
    public readonly List<string> Log = new();
    public readonly List<string> Conflicts = new();

    static readonly HashSet<string> Skip = new()
    {
        "FormKey", "VersionControl", "Version2", "FormVersion", "IsCompressed", "IsDeleted",
        "SkyrimMajorRecordFlags", "Timestamp", "Unknown", "StaticRegistration",
    };

    public object? Value(string path, object? b, object? a, object? w)
    {
        if (Eq(a, b)) return w;
        if (Eq(w, b)) { Log.Add($"{path}: took 4.4.1 value"); return a; }
        if (Eq(w, a)) return w;
        if (a is null || b is null || w is null || a.GetType() != w.GetType() || b.GetType() != w.GetType())
        {
            Conflicts.Add($"{path}: base={Show(b)} sda={Show(a)} winner={Show(w)}");
            return w;
        }
        if (w is IList wl) return List(path, (IList)b, (IList)a, wl);
        if (IsComposite(w.GetType())) { Object(path, b, a, w); return w; }
        Conflicts.Add($"{path}: base={Show(b)} sda={Show(a)} winner={Show(w)}");
        return w;
    }

    public void Object(string path, object b, object a, object w)
    {
        foreach (var p in w.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (Skip.Contains(p.Name) || p.GetIndexParameters().Length > 0 || p.GetMethod is null) continue;
            var (bv, av, wv) = (p.GetValue(b), p.GetValue(a), p.GetValue(w));
            var merged = Value($"{path}.{p.Name}", bv, av, wv);
            if (ReferenceEquals(merged, wv)) continue;
            if (wv is IList target && merged is IList source)
            {
                var items = source.Cast<object?>().Select(Clone).ToList();
                target.Clear();
                foreach (var item in items) target.Add(item);
            }
            else if (p.SetMethod is not null) p.SetValue(w, Clone(merged));
            else Conflicts.Add($"{path}.{p.Name}: read-only property changed");
        }
    }

    object List(string path, IList b, IList a, IList w)
    {
        var elem = w.GetType().GetGenericArguments().FirstOrDefault();
        if (elem is not null && typeof(Condition).IsAssignableFrom(elem)) return Conditions(path, b, a, w);
        var key = KeyOf(elem);
        if (key is null)
        {
            Conflicts.Add($"{path}: unkeyed list changed by both (kept winner)");
            return w;
        }
        Dictionary<object, object> Map(IList l) => l.Cast<object>().GroupBy(key).ToDictionary(g => g.Key, g => g.First());
        var (bm, am, wm) = (Map(b), Map(a), Map(w));
        var result = new List<object>();
        foreach (var item in w.Cast<object>())
        {
            var k = key(item);
            if (am.TryGetValue(k, out var av) && bm.TryGetValue(k, out var bv)) result.Add(Value($"{path}[{k}]", bv, av, item)!);
            else if (bm.TryGetValue(k, out var removed))
            {
                if (Eq(item, removed)) Log.Add($"{path}[{k}]: removed as in 4.4.1");
                else { Conflicts.Add($"{path}[{k}]: removed by 4.4.1 but changed by winner (kept)"); result.Add(item); }
            }
            else
            {
                if (am.TryGetValue(k, out var added) && !Eq(item, added)) Conflicts.Add($"{path}[{k}]: added differently by both (kept winner)");
                result.Add(item);
            }
        }
        var order = a.Cast<object>().ToList();
        for (var i = 0; i < order.Count; i++)
        {
            var k = key(order[i]);
            if (bm.ContainsKey(k) || wm.ContainsKey(k)) continue;
            var at = 0;
            for (var j = i - 1; j >= 0; j--)
            {
                var idx = result.FindIndex(x => key(x).Equals(key(order[j])));
                if (idx >= 0) { at = idx + 1; break; }
            }
            result.Insert(at, order[i]);
            Log.Add($"{path}[{k}]: added from 4.4.1");
        }
        return ToTyped(w, result);
    }

    object Conditions(string path, IList b, IList a, IList w)
    {
        var result = w.Cast<Condition>().ToList();
        var bl = b.Cast<Condition>().ToList();
        var al = a.Cast<Condition>().ToList();
        foreach (var r in Except(bl, al))
        {
            var idx = result.FindIndex(x => Eq(x, r));
            if (idx < 0) continue;
            result.RemoveAt(idx);
            Log.Add($"{path}: removed {Walk.Describe(r)}");
        }
        var inserted = 0;
        foreach (var add in Except(al, bl))
        {
            if (result.Any(x => Eq(x, add))) continue;
            var i = al.FindIndex(x => ReferenceEquals(x, add));
            var inOrGroup = add.Flags.HasFlag(Condition.Flag.OR) || (i > 0 && al[i - 1].Flags.HasFlag(Condition.Flag.OR));
            if (inOrGroup) { Conflicts.Add($"{path}: 4.4.1 adds OR-grouped {Walk.Describe(add)}"); continue; }
            // A leading AND condition cannot join an OR group, so it keeps its meaning at the front.
            result.Insert(inserted++, add);
            Log.Add($"{path}: added {Walk.Describe(add)}");
        }
        return ToTyped(w, result.Cast<object>().ToList());
    }

    static List<Condition> Except(List<Condition> from, List<Condition> minus)
    {
        var pool = minus.ToList();
        var outList = new List<Condition>();
        foreach (var c in from)
        {
            var idx = pool.FindIndex(x => Eq(x, c));
            if (idx >= 0) pool.RemoveAt(idx); else outList.Add(c);
        }
        return outList;
    }

    static object ToTyped(IList like, List<object> items)
    {
        var list = (IList)System.Activator.CreateInstance(typeof(List<>).MakeGenericType(like.GetType().GetGenericArguments()[0]))!;
        foreach (var i in items) list.Add(i);
        return list;
    }

    static Func<object, object>? KeyOf(Type? t)
    {
        if (t is null) return null;
        if (typeof(ScriptEntry).IsAssignableFrom(t)) return x => ((ScriptEntry)x).Name.ToLowerInvariant();
        if (typeof(ScriptProperty).IsAssignableFrom(t)) return x => ((ScriptProperty)x).Name.ToLowerInvariant();
        if (t == typeof(QuestScriptFragment)) return x => (((QuestScriptFragment)x).Stage, ((QuestScriptFragment)x).StageIndex);
        if (t == typeof(QuestFragmentAlias)) return x => ((QuestFragmentAlias)x).Property.Alias;
        if (t == typeof(QuestAlias)) return x => ((QuestAlias)x).ID;
        if (t == typeof(QuestStage)) return x => ((QuestStage)x).Index;
        if (t == typeof(QuestObjective)) return x => ((QuestObjective)x).Index;
        if (t == typeof(DialogResponse)) return x => ((DialogResponse)x).ResponseNumber;
        return null;
    }

    static bool IsComposite(Type t) =>
        t.IsClass && t != typeof(string) && (t.Namespace ?? "").StartsWith("Mutagen.Bethesda")
        && !typeof(IFormLinkGetter).IsAssignableFrom(t) && !t.Name.StartsWith("FormLinkOrIndex")
        && !typeof(ITranslatedStringGetter).IsAssignableFrom(t);

    public static bool Eq(object? x, object? y)
    {
        if (x is null || y is null) return x is null && y is null;
        if (x is ITranslatedStringGetter tx && y is ITranslatedStringGetter ty) return tx.String == ty.String;
        if (x is IEnumerable<byte> bx && y is IEnumerable<byte> by) return bx.SequenceEqual(by);
        if (x is IList lx && y is IList ly)
        {
            if (lx.Count != ly.Count) return false;
            for (var i = 0; i < lx.Count; i++) if (!Eq(lx[i], ly[i])) return false;
            return true;
        }
        return x.Equals(y);
    }

    static object? Clone(object? v) => v switch
    {
        null => null,
        IMajorRecord => v,
        _ when IsComposite(v.GetType()) => DeepCopy(v),
        _ => v,
    };

    static object DeepCopy(object v)
    {
        var m = v.GetType().GetMethod("DeepCopy", Type.EmptyTypes)
            ?? v.GetType().GetInterfaces().SelectMany(i => i.GetMethods()).FirstOrDefault(x => x.Name == "DeepCopy" && x.GetParameters().Length == 0);
        return m is null ? v : m.Invoke(v, null)!;
    }

    public static string Show(object? v) => v switch
    {
        null => "null",
        IFormLinkGetter l => l.FormKeyNullable?.ToString() ?? "Null",
        ITranslatedStringGetter s => $"\"{s.String}\"",
        IEnumerable<byte> bytes => Convert.ToHexString(bytes.ToArray()),
        Condition c => Walk.Describe(c),
        IList l => $"[{string.Join("; ", l.Cast<object>().Select(Show))}]",
        _ => v.ToString() ?? "",
    };
}
