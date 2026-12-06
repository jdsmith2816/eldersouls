using System.Text;
using System.Text.Json.Nodes;
using Mutagen.Bethesda;
using Mutagen.Bethesda.Pex;

namespace ElderSoulsDeath.Patching;

public static class PexEvidence
{
    private static readonly string[] Ops = "nop iadd fadd isub fsub imul fmul idiv fdiv imod not ineg fneg assign cast cmp_eq cmp_lt cmp_lte cmp_gt cmp_gte jmp jmpt jmpf callmethod callparent callstatic return strcat propget propset array_create array_length array_getelement array_setelement array_findelement array_rfindelement".Split(' ');
    public static PexFile Read(byte[] bytes)
    {
        using var stream = new MemoryStream(bytes, writable: false);
        return PexFile.CreateFromStream(stream, GameCategory.Skyrim);
    }
    public static object? Value(PexObjectVariableData value) => (int)value.VariableType switch
    {
        0 => null, 1 or 2 => value.StringValue, 3 => value.IntValue, 4 => (double?)value.FloatValue,
        5 => value.BoolValue, _ => throw new InvalidDataException($"Unsupported Skyrim PEX value type {value.VariableType}")
    };
    private static JsonObject Argument(PexObjectVariableData? value)
    {
        if (value is null) throw new InvalidDataException("Missing PEX argument value.");
        return new() { ["kind"] = (int)value.VariableType, ["value"] = JsonSerializerNode(Value(value)) };
    }
    private static JsonNode? JsonSerializerNode(object? value) => value switch
    {
        null => null, string s => JsonValue.Create(s), int i => JsonValue.Create(i),
        double d => JsonValue.Create(d), bool b => JsonValue.Create(b),
        _ => throw new InvalidDataException("Unexpected PEX argument value.")
    };
    public static string CodeHash(PexFile file) => Identity.Hash(Encoding.UTF8.GetBytes(LegacyJson(CodeModel(file))));
    public static JsonObject CodeModel(PexFile file)
    {
        JsonArray Named<T>(IEnumerable<T> values, Func<T, string?> name, Func<T, JsonNode> convert) =>
            new(values.OrderBy(v => (name(v) ?? throw new InvalidDataException("Missing PEX member name.")).ToLowerInvariant(), StringComparer.Ordinal).Select(convert).ToArray());
        JsonObject Function(PexObjectFunction function, string? name = null)
        {
            var row = new JsonObject
            {
                ["returns"] = function.ReturnTypeName, ["doc"] = function.DocString,
                ["user_flags"] = function.RawUserFlags, ["flags"] = (int)function.Flags,
                ["params"] = new JsonArray(function.Parameters.Select(v => (JsonNode)new JsonArray(v.Name, v.TypeName)).ToArray()),
                ["locals"] = new JsonArray(function.Locals.Select(v => (JsonNode)new JsonArray(v.Name, v.TypeName)).ToArray()),
                ["instructions"] = new JsonArray(function.Instructions.Select(i => (JsonNode)new JsonObject
                {
                    ["op"] = Ops[(int)i.OpCode], ["args"] = new JsonArray(i.Arguments.Select(a => (JsonNode)Argument(a)).ToArray())
                }).ToArray())
            };
            if (name is not null) row["name"] = name;
            return row;
        }
        var flags = new JsonObject();
        for (var i = 0; i < file.UserFlags.Length; i++) if (file.UserFlags[i] is string flag) flags[flag] = i;
        var objects = new JsonArray(file.Objects.Select(o => (JsonNode)new JsonObject
        {
            ["name"] = o.Name, ["parent"] = o.ParentClassName, ["doc"] = o.DocString,
            ["user_flags"] = o.RawUserFlags, ["auto_state"] = o.AutoStateName,
            ["variables"] = Named(o.Variables, v => v.Name, v => new JsonObject
                { ["name"] = v.Name, ["type"] = v.TypeName, ["flags"] = v.RawUserFlags, ["value"] = Argument(v.VariableData) }),
            ["properties"] = Named(o.Properties, p => p.Name, p =>
            {
                var row = new JsonObject { ["name"] = p.Name, ["type"] = p.TypeName, ["doc"] = p.DocString,
                    ["user_flags"] = p.RawUserFlags, ["flags"] = (int)p.Flags };
                if (((int)p.Flags & 4) != 0) row["auto_var"] = p.AutoVarName;
                else
                {
                    if (p.ReadHandler is not null) row["get"] = Function(p.ReadHandler);
                    if (p.WriteHandler is not null) row["set"] = Function(p.WriteHandler);
                }
                return row;
            }),
            ["states"] = Named(o.States, s => s.Name, s => new JsonObject { ["name"] = s.Name,
                ["functions"] = Named(s.Functions, f => f.FunctionName, f => Function(f.Function, f.FunctionName)) })
        }).ToArray());
        return new JsonObject { ["flags"] = flags, ["objects"] = objects };
    }
    public static string LegacyJson(JsonNode? node)
    {
        static string Quoted(string text)
        {
            var result = new StringBuilder("\"");
            foreach (var ch in text)
                result.Append(ch switch
                {
                    '"' => "\\\"", '\\' => "\\\\", '\b' => "\\b", '\f' => "\\f", '\n' => "\\n", '\r' => "\\r", '\t' => "\\t",
                    < ' ' or > '~' => "\\u" + ((int)ch).ToString("x4"), _ => ch.ToString()
                });
            return result.Append('"').ToString();
        }
        if (node is null) return "null";
        if (node is JsonObject obj) return "{" + string.Join(", ", obj.OrderBy(p => p.Key, StringComparer.Ordinal).Select(p => Quoted(p.Key) + ": " + LegacyJson(p.Value))) + "}";
        if (node is JsonArray array) return "[" + string.Join(", ", array.Select(LegacyJson)) + "]";
        var value = (JsonValue)node;
        if (value.TryGetValue<string>(out var text)) return Quoted(text);
        if (value.TryGetValue<double>(out var number))
        {
            var formatted = number.ToString("R", System.Globalization.CultureInfo.InvariantCulture).ToLowerInvariant();
            return formatted.Contains('.') || formatted.Contains('e') ? formatted : formatted + ".0";
        }
        return value.ToJsonString();
    }
    internal static string Operation(PexObjectFunctionInstruction instruction) => Ops[(int)instruction.OpCode];
}
