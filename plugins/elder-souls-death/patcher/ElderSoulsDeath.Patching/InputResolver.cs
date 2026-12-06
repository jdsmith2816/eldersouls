using System.Text.RegularExpressions;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Archives;

namespace ElderSoulsDeath.Patching;

public sealed record InputLayout(string Source, string DataDirectory, string PluginsFile, string? LoadOrderFile,
    IReadOnlyList<string> Roots, IReadOnlyList<string> IniFiles)
{
    public string? ModListFile { get; init; }
}

public static class InputResolver
{
    private static readonly string[] Implicit = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"];
    public static InputLayout Mo2(string instance, string profile)
    {
        instance = Path.GetFullPath(instance);
        var settings = Ini(Path.Combine(instance, "ModOrganizer.ini"));
        string Resolve(string section, string key, string fallback)
        {
            if (!settings.TryGetValue(section + "/" + key, out var text) || string.IsNullOrEmpty(text)) return Path.Combine(instance, fallback);
            text = Regex.Replace(text, @"\\+", "/").Replace("%BASE_DIR%", instance, StringComparison.OrdinalIgnoreCase);
            if (text.Contains('%')) throw new InvalidDataException($"Unsupported MO2 directory variable in {key}.");
            return Path.GetFullPath(text, instance);
        }
        var directory = Path.Combine(Resolve("Settings", "profiles_directory", "profiles"), profile);
        var modDirectory = Resolve("Settings", "mod_directory", "mods");
        var enabled = Lines(Path.Combine(directory, "modlist.txt")).Where(l => l.StartsWith('+')).Select(l => l[1..]).Reverse();
        var data = Path.Combine(Resolve("General", "gamePath", "Stock Game"), "Data");
        var roots = new List<string> { data };
        foreach (var mod in enabled)
        {
            var root = Path.GetFullPath(mod, modDirectory);
            if (!root.StartsWith(Path.GetFullPath(modDirectory) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) || !Directory.Exists(root))
                throw new InvalidDataException($"Enabled MO2 mod directory is missing or invalid: {mod}");
            roots.Add(root);
        }
        var overwrite = Resolve("Settings", "overwrite_directory", "overwrite");
        if (Directory.Exists(overwrite)) roots.Add(overwrite);
        return new($"MO2 profile {profile}", data, Path.Combine(directory, "plugins.txt"), Path.Combine(directory, "loadorder.txt"), roots,
            new[] { Path.Combine(directory, "Skyrim.ini"), Path.Combine(directory, "SkyrimCustom.ini") }.Where(File.Exists).ToArray()) { ModListFile = Path.Combine(directory, "modlist.txt") };
    }
    public static InputLayout Deployed(string data, string plugins, string? loadOrder = null) =>
        new("Deployed Data", Path.GetFullPath(data), Path.GetFullPath(plugins), loadOrder is null ? null : Path.GetFullPath(loadOrder), [Path.GetFullPath(data)], []);

    public static InputSnapshot Scan(InputLayout layout, IReadOnlyList<string>? effectiveOrder = null, IReadOnlyList<string>? incomplete = null)
    {
        if (!Directory.Exists(layout.DataDirectory)) throw new DirectoryNotFoundException(layout.DataDirectory);
        var inputs = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        inputs["resolver:ordered-roots"] = Identity.Digest(layout.Roots);
        var rootFiles = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var root in layout.Roots)
            foreach (var path in Directory.EnumerateFiles(root)) rootFiles[Path.GetFileName(path)] = path;
        var active = Lines(layout.PluginsFile).Where(l => l.StartsWith('*')).Select(l => l[1..]).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var order = (layout.LoadOrderFile is not null ? Lines(layout.LoadOrderFile) : Lines(layout.PluginsFile).Select(l => l.TrimStart('*')))
            .Where(l => active.Contains(l) || Implicit.Contains(l, StringComparer.OrdinalIgnoreCase)).ToList();
        foreach (var name in Implicit.Reverse()) if (rootFiles.ContainsKey(name) && !order.Contains(name, StringComparer.OrdinalIgnoreCase)) order.Insert(0, name);
        if (active.Except(order, StringComparer.OrdinalIgnoreCase).Any()) throw new InvalidDataException("An enabled plugin is absent from loadorder.txt.");
        if (order.Distinct(StringComparer.OrdinalIgnoreCase).Count() != order.Count) throw new InvalidDataException("Duplicate plugin in selected load order.");
        order.RemoveAll(name => name.Equals("Elder Souls - Death Check.esp", StringComparison.OrdinalIgnoreCase));
        var gaps = new List<string>(incomplete ?? []);
        if (effectiveOrder is not null)
        {
            var excluded = order.Except(effectiveOrder, StringComparer.OrdinalIgnoreCase).ToArray();
            if (excluded.Length != 0) gaps.Add("Synthesis excluded enabled plugins after its group or in its blacklist: " + string.Join(", ", excluded));
            order = effectiveOrder.ToList();
        }
        var plugins = order.Select(name =>
        {
            if (!rootFiles.TryGetValue(name, out var path)) throw new FileNotFoundException($"Enabled plugin is missing: {name}");
            var hash = Identity.FileHash(path); inputs[path] = hash;
            return new PluginInput(name, path, hash);
        }).ToArray();
        foreach (var path in new[] { layout.PluginsFile, layout.LoadOrderFile, layout.ModListFile }.OfType<string>().Concat(layout.IniFiles)) inputs[path] = Identity.FileHash(path);
        var packs = new Dictionary<string, PackInput>(StringComparer.OrdinalIgnoreCase);
        foreach (var root in layout.Roots)
        {
            var directory = Path.Combine(root, "SKSE", "Plugins", "ElderSoulsDeath");
            if (!Directory.Exists(directory)) continue;
            foreach (var path in Directory.EnumerateFiles(directory, "*.json")) packs[Path.GetFileName(path)] = PackReader.Read(path);
        }
        foreach (var pack in packs.Values) inputs[pack.Provider] = pack.Sha256;
        var errors = new List<string>();
        var pexErrors = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var assets = new Dictionary<string, List<AssetInput>>(StringComparer.OrdinalIgnoreCase);
        void Add(string name, string provider, byte[] bytes)
        {
            var hash = Identity.Hash(bytes);
            inputs[provider] = hash;
            if (!assets.TryGetValue(name, out var stack)) assets[name] = stack = [];
            string code;
            try { code = PexEvidence.CodeHash(PexEvidence.Read(bytes)); }
            catch (Exception e) when (e is not OutOfMemoryException) { pexErrors[provider] = $"PEX {provider}: {e.Message}"; code = ""; }
            stack.Add(new(name, provider, hash, code, bytes));
        }
        var archives = new List<string>();
        foreach (var ini in layout.IniFiles)
            foreach (var (key, value) in Ini(ini))
                if (key.StartsWith("Archive/sResourceArchiveList", StringComparison.OrdinalIgnoreCase))
                    foreach (var name in value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
                    {
                        if (rootFiles.TryGetValue(name, out var path)) archives.Add(path);
                    }
        foreach (var plugin in plugins)
        {
            var stem = Path.GetFileNameWithoutExtension(plugin.Name);
            archives.AddRange(rootFiles.Where(p => p.Key.EndsWith(".bsa", StringComparison.OrdinalIgnoreCase) &&
                (Path.GetFileNameWithoutExtension(p.Key).Equals(stem, StringComparison.OrdinalIgnoreCase) || p.Key.StartsWith(stem + " - ", StringComparison.OrdinalIgnoreCase)))
                .OrderBy(p => p.Key, StringComparer.OrdinalIgnoreCase).Select(p => p.Value));
        }
        foreach (var path in archives.Distinct(StringComparer.OrdinalIgnoreCase))
        {
            inputs[path] = Identity.FileHash(path);
            var archive = Archive.CreateReader(GameRelease.SkyrimSE, path);
            try
            {
                foreach (var file in archive.Files)
                {
                    var name = file.Path.Replace('\\', '/');
                    if (name.StartsWith("scripts/", StringComparison.OrdinalIgnoreCase) && name.EndsWith(".pex", StringComparison.OrdinalIgnoreCase)) Add(name, path + "::" + file.Path, file.GetBytes());
                }
            }
            finally { (archive as IDisposable)?.Dispose(); }
        }
        foreach (var root in layout.Roots)
        {
            var directory = Path.Combine(root, "Scripts");
            if (!Directory.Exists(directory)) continue;
            foreach (var path in Directory.EnumerateFiles(directory, "*.pex", SearchOption.AllDirectories))
                Add("Scripts/" + Path.GetRelativePath(directory, path).Replace('\\', '/'), path, File.ReadAllBytes(path));
        }
        foreach (var stack in assets.Values)
            if (pexErrors.TryGetValue(stack[^1].Provider, out var error)) errors.Add(error);
        var records = RecordScanner.Read(plugins);
        var scriptMap = assets.ToDictionary(p => p.Key, p => (IReadOnlyList<AssetInput>)p.Value, StringComparer.OrdinalIgnoreCase);
        var calls = TransitionScanner.Read(records, scriptMap, errors);
        return new() { Source = layout.Source, Plugins = plugins, Packs = packs.OrderBy(p => p.Key, StringComparer.OrdinalIgnoreCase).Select(p => p.Value).ToArray(),
            Records = records, Scripts = scriptMap, Calls = calls, Errors = errors, Incomplete = gaps, Inputs = inputs };
    }
    public static void ValidateVirtualView(InputSnapshot input, string dataDirectory)
    {
        void Compare(string path, string expected)
        {
            if (Identity.FileHash(path) != expected) throw new InvalidDataException($"The explicit MO2 profile and virtual Data select different bytes: {path}");
        }
        foreach (var plugin in input.Plugins) Compare(Path.Combine(dataDirectory, plugin.Name), plugin.Sha256);
        foreach (var pack in input.Packs) Compare(Path.Combine(dataDirectory, "SKSE/Plugins/ElderSoulsDeath", pack.FileName), pack.Sha256);
        var archives = new Dictionary<string, (IArchiveReader Reader, Dictionary<string, IArchiveFile> Files)>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (var stack in input.Scripts.Values)
            {
                var selected = stack[^1];
                var split = selected.Provider.LastIndexOf("::", StringComparison.Ordinal);
                if (split < 0) { Compare(Path.Combine(dataDirectory, selected.Name), selected.Sha256); continue; }
                var path = Path.Combine(dataDirectory, Path.GetFileName(selected.Provider[..split]));
                if (!archives.TryGetValue(path, out var archive))
                {
                    var reader = Archive.CreateReader(GameRelease.SkyrimSE, path);
                    archive = (reader, reader.Files.ToDictionary(f => f.Path.Replace('\\', '/'), StringComparer.OrdinalIgnoreCase));
                    archives.Add(path, archive);
                }
                var member = selected.Provider[(split + 2)..].Replace('\\', '/');
                if (!archive.Files.TryGetValue(member, out var file) || Identity.Hash(file.GetBytes()) != selected.Sha256)
                    throw new InvalidDataException($"The explicit MO2 profile and virtual Data select a different archived script: {path}::{member}");
            }
        }
        finally { foreach (var archive in archives.Values) (archive.Reader as IDisposable)?.Dispose(); }
    }
    private static IEnumerable<string> Lines(string path) => File.ReadAllLines(path).Select(l => l.Trim()).Where(l => l.Length != 0 && !l.StartsWith('#'));
    private static Dictionary<string, string> Ini(string path)
    {
        var result = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var section = "";
        foreach (var raw in File.ReadLines(path))
        {
            var line = raw.Trim();
            if (line.StartsWith('[') && line.EndsWith(']')) { section = line[1..^1]; continue; }
            if (line.StartsWith(';') || line.StartsWith('#')) continue;
            var split = line.IndexOf('=');
            if (split < 1) continue;
            var value = line[(split + 1)..].Trim().Trim('"');
            if (value.StartsWith("@ByteArray(") && value.EndsWith(')')) value = value[11..^1];
            result[section + "/" + line[..split].Trim()] = value;
        }
        return result;
    }
}
