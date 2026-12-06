#pragma once

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

// Realm packs are Data/SKSE/Plugins/ElderSoulsDeath/*.json, loaded in file-name order.
// A pack whose requires are not loaded is skipped. A later pack that repeats a domain key is rejected.
// Accepted domain forms are ordered by descending priority, then slot, then worlds, locations, cells.
namespace PackLoader
{
	enum class FormKind : std::uint8_t { Cell, World, Location };

	struct FormRef
	{
		std::string plugin;
		std::uint32_t local{};
	};

	struct DomainForm
	{
		std::int32_t domain{};
		FormKind kind{};
		FormRef form;
	};

	struct Gate
	{
		FormRef trigger;
		FormRef destination;
		bool prospective{};
		FormRef quest;
		std::int32_t firstStage{};
		std::int32_t endStage{};
		bool intercept{ true };
		std::uint8_t shader{};
	};

	struct StageConfirm
	{
		FormRef trigger;
		FormRef quest;
		std::int32_t stage{};
		FormRef destination;
	};

	struct StartGate
	{
		FormRef quest;
		bool untilCompleted{};
		std::vector<std::int32_t> startStages;
		FormRef endQuest;
		bool endUntilCompleted{};
	};

	enum class Classification : std::uint8_t { Returnable, Locked, Conditional };

	struct WindowSpec
	{
		FormRef quest;
		bool requireRunning{};
		std::vector<std::int32_t> startStages;
		FormRef endQuest;
		std::vector<std::int32_t> ends;
		bool residenceRelease{};
		FormRef door;
	};

	struct DomainPolicy
	{
		std::string key;
		std::int32_t index{};
		Classification classification{ Classification::Locked };
		bool questOwned{};
		FormRef ownerQuest;
		std::int32_t ownerAlias{ -1 };
		bool allowAfterRelease{};
		std::vector<WindowSpec> windows;
	};

	struct RecoveryOwner
	{
		std::string key;
		std::int32_t index{};
		FormRef quest;
		std::int32_t alias{ -1 };
	};

	struct Notice
	{
		bool error{};
		std::string text;
	};

	struct Tables
	{
		std::vector<DomainForm> forms;
		std::vector<std::string> keys;
		std::vector<FormRef> allowlist;
		std::vector<Gate> gates;
		std::vector<StartGate> startGates;
		std::vector<StageConfirm> stageConfirms;
		std::vector<DomainPolicy> policies;
		std::vector<RecoveryOwner> owners;
		std::vector<FormRef> unsafeCells;
		std::vector<FormRef> ignoredTargets;
		std::vector<Notice> notices;
	};

	namespace detail
	{
		struct Json
		{
			enum class Type { Null, Bool, Number, String, Array, Object };
			Type type{ Type::Null };
			bool boolean{};
			std::int64_t number{};
			std::string text;
			std::vector<Json> array;
			std::vector<std::pair<std::string, Json>> object;

			const Json* find(std::string_view key) const
			{
				if (type != Type::Object) return nullptr;
				for (const auto& [name, value] : object) {
					if (name == key) return &value;
				}
				return nullptr;
			}
		};

		class Parser
		{
		public:
			explicit Parser(std::string_view text) : text(text) {}

			bool parse(Json& out, std::string& error)
			{
				skip();
				if (!value(out, error) || !skip() && pos != text.size()) {
					if (error.empty()) error = "Invalid JSON";
					return false;
				}
				skip();
				if (pos != text.size()) {
					error = "Trailing JSON";
					return false;
				}
				return true;
			}

		private:
			std::string_view text;
			std::size_t pos{};

			bool skip()
			{
				while (pos < text.size() && (text[pos] == ' ' || text[pos] == '\t' || text[pos] == '\n' || text[pos] == '\r')) ++pos;
				return pos < text.size();
			}

			bool value(Json& out, std::string& error)
			{
				if (!skip()) {
					error = "Unexpected end of JSON";
					return false;
				}
				const auto mark = text[pos];
				if (mark == '{') return object(out, error);
				if (mark == '[') return array(out, error);
				if (mark == '"') return string(out.text, error) && (out.type = Json::Type::String, true);
				if (mark == 't' || mark == 'f') return boolean(out, error);
				if (mark == 'n') return literal("null") && (out.type = Json::Type::Null, true);
				if (mark == '-' || (mark >= '0' && mark <= '9')) return number(out, error);
				error = "Invalid JSON value";
				return false;
			}

			bool literal(std::string_view word)
			{
				if (text.substr(pos, word.size()) != word) return false;
				pos += word.size();
				return true;
			}

			bool boolean(Json& out, std::string& error)
			{
				if (literal("true")) out.boolean = true;
				else if (literal("false")) out.boolean = false;
				else {
					error = "Invalid JSON boolean";
					return false;
				}
				out.type = Json::Type::Bool;
				return true;
			}

			bool number(Json& out, std::string& error)
			{
				const auto start = pos;
				if (text[pos] == '-') ++pos;
				if (pos >= text.size() || text[pos] < '0' || text[pos] > '9') {
					error = "Invalid JSON number";
					return false;
				}
				while (pos < text.size() && text[pos] >= '0' && text[pos] <= '9') ++pos;
				try {
					out.number = std::stoll(std::string(text.substr(start, pos - start)));
				} catch (const std::exception&) {
					error = "JSON number is out of range";
					return false;
				}
				out.type = Json::Type::Number;
				return true;
			}

			bool string(std::string& out, std::string& error)
			{
				if (text[pos] != '"') return false;
				++pos;
				out.clear();
				while (pos < text.size()) {
					const auto mark = text[pos++];
					if (mark == '"') return true;
					if (mark != '\\') {
						out.push_back(mark);
						continue;
					}
					if (pos >= text.size()) break;
					const auto escaped = text[pos++];
					switch (escaped) {
					case '"':
					case '\\':
					case '/': out.push_back(escaped); break;
					case 'b': out.push_back('\b'); break;
					case 'f': out.push_back('\f'); break;
					case 'n': out.push_back('\n'); break;
					case 'r': out.push_back('\r'); break;
					case 't': out.push_back('\t'); break;
					case 'u': {
						if (pos + 4 > text.size()) {
							error = "Short Unicode escape";
							return false;
						}
						int code = 0;
						for (int i = 0; i < 4; ++i) {
							const auto digit = text[pos++];
							code <<= 4;
							if (digit >= '0' && digit <= '9') code += digit - '0';
							else if (digit >= 'a' && digit <= 'f') code += digit - 'a' + 10;
							else if (digit >= 'A' && digit <= 'F') code += digit - 'A' + 10;
							else {
								error = "Invalid Unicode escape";
								return false;
							}
						}
						if (code < 0x80) out.push_back(static_cast<char>(code));
						else {
							error = "Non-ASCII Unicode escape";
							return false;
						}
						break;
					}
					default:
						error = "Invalid string escape";
						return false;
					}
				}
				error = "Unclosed string";
				return false;
			}

			bool array(Json& out, std::string& error)
			{
				++pos;
				out.type = Json::Type::Array;
				if (skip() && text[pos] == ']') {
					++pos;
					return true;
				}
				while (pos < text.size()) {
					Json item;
					if (!value(item, error)) return false;
					out.array.push_back(std::move(item));
					if (!skip()) break;
					if (text[pos] == ']') {
						++pos;
						return true;
					}
					if (text[pos] != ',') {
						error = "Expected comma in array";
						return false;
					}
					++pos;
				}
				error = error.empty() ? "Unclosed array" : error;
				return false;
			}

			bool object(Json& out, std::string& error)
			{
				++pos;
				out.type = Json::Type::Object;
				if (skip() && text[pos] == '}') {
					++pos;
					return true;
				}
				while (pos < text.size()) {
					if (!skip() || text[pos] != '"') {
						error = "Expected object key";
						return false;
					}
					std::string key;
					if (!string(key, error) || !skip() || text[pos] != ':') {
						if (error.empty()) error = "Expected colon";
						return false;
					}
					++pos;
					Json item;
					if (!value(item, error)) return false;
					out.object.emplace_back(std::move(key), std::move(item));
					if (!skip()) break;
					if (text[pos] == '}') {
						++pos;
						return true;
					}
					if (text[pos] != ',') {
						error = "Expected comma in object";
						return false;
					}
					++pos;
				}
				error = error.empty() ? "Unclosed object" : error;
				return false;
			}
		};

		inline const Json* require(const Json& object, std::string_view key, Json::Type type, std::string& error)
		{
			const auto* value = object.find(key);
			if (!value || value->type != type) {
				error = "Missing or wrong-type field " + std::string(key);
				return nullptr;
			}
			return value;
		}

		inline bool formRef(const std::string& text, FormRef& out)
		{
			const auto split = text.rfind(':');
			if (split == std::string::npos || split == 0 || split + 1 >= text.size()) return false;
			std::uint32_t local = 0;
			const auto* begin = text.data() + split + 1;
			const auto* end = text.data() + text.size();
			const auto parsed = std::from_chars(begin, end, local, 16);
			if (parsed.ec != std::errc{} || parsed.ptr != end || local > 0xFFFFFF) return false;
			out.plugin = text.substr(0, split);
			out.local = local;
			return !out.plugin.empty();
		}

		inline bool formList(const Json& array, std::vector<FormRef>& out, std::string& error)
		{
			for (const auto& item : array.array) {
				FormRef form;
				if (item.type != Json::Type::String || !formRef(item.text, form)) {
					error = "Invalid form reference";
					return false;
				}
				out.push_back(std::move(form));
			}
			return true;
		}

		inline bool optionalForm(const Json& object, std::string_view key, FormRef& out, std::string& error)
		{
			const auto* value = object.find(key);
			if (!value) {
				error = "Missing field " + std::string(key);
				return false;
			}
			if (value->type == Json::Type::Null) return true;
			if (value->type != Json::Type::String || !formRef(value->text, out)) {
				error = "Invalid form reference";
				return false;
			}
			return true;
		}

		inline bool stageList(const Json& array, std::vector<std::int32_t>& out, std::string& error)
		{
			if (array.type != Json::Type::Array) {
				error = "Expected stage array";
				return false;
			}
			for (const auto& item : array.array) {
				if (item.type != Json::Type::Number || item.number < 0 || item.number > 0xFFFF) {
					error = "Invalid stage";
					return false;
				}
				out.push_back(static_cast<std::int32_t>(item.number));
			}
			return true;
		}

		inline bool classificationOf(const std::string& text, Classification& out)
		{
			if (text == "Returnable") out = Classification::Returnable;
			else if (text == "Locked") out = Classification::Locked;
			else if (text == "Conditional") out = Classification::Conditional;
			else return false;
			return true;
		}


		struct Domain
		{
			std::string key;
			std::int32_t index{};
			std::int32_t priority{};
			Classification classification{ Classification::Locked };
			bool questOwned{};
			FormRef ownerQuest;
			std::int32_t ownerAlias{ -1 };
			bool allowAfterRelease{};
			std::vector<WindowSpec> windows;
			std::vector<FormRef> worlds;
			std::vector<FormRef> locations;
			std::vector<FormRef> cells;
		};

		struct Pack
		{
			std::string id;
			std::vector<std::string> required;
			std::vector<Domain> domains;
			std::vector<Gate> gates;
			std::vector<StartGate> startGates;
			std::vector<StageConfirm> stageConfirms;
			std::vector<RecoveryOwner> owners;
			std::vector<FormRef> unsafeCells;
			std::vector<FormRef> ignoredTargets;
			std::vector<FormRef> allowlist;
		};

		inline bool parsePack(const Json& root, Pack& pack, std::string& error)
		{
			const auto* schema = require(root, "schema", Json::Type::Number, error);
			const auto* id = schema ? require(root, "id", Json::Type::String, error) : nullptr;
			const auto* required = id ? require(root, "requires", Json::Type::Array, error) : nullptr;
			const auto* domains = required ? require(root, "domains", Json::Type::Array, error) : nullptr;
			const auto* gates = domains ? require(root, "gates", Json::Type::Array, error) : nullptr;
			const auto* allow = gates ? require(root, "flag_allowlist", Json::Type::Array, error) : nullptr;
			if (!allow || schema->number != 1) {
				if (error.empty()) error = "Unsupported pack schema";
				return false;
			}
			pack.id = id->text;
			for (const auto& item : required->array) {
				if (item.type != Json::Type::String) {
					error = "Invalid requires entry";
					return false;
				}
				pack.required.push_back(item.text);
			}
			for (const auto& item : domains->array) {
				if (item.type != Json::Type::Object) {
					error = "Invalid domain";
					return false;
				}
				const auto* key = require(item, "key", Json::Type::String, error);
				const auto* index = key ? require(item, "index", Json::Type::Number, error) : nullptr;
				const auto* priority = index ? require(item, "priority", Json::Type::Number, error) : nullptr;
				const auto* worlds = priority ? require(item, "worlds", Json::Type::Array, error) : nullptr;
				const auto* locations = worlds ? require(item, "locations", Json::Type::Array, error) : nullptr;
				const auto* cells = locations ? require(item, "cells", Json::Type::Array, error) : nullptr;
				if (!cells) return false;
				Domain domain;
				domain.key = key->text;
				domain.index = static_cast<std::int32_t>(index->number);
				domain.priority = static_cast<std::int32_t>(priority->number);
				const auto* classification = require(item, "classification", Json::Type::String, error);
				const auto* questOwned = classification ? require(item, "quest_owned", Json::Type::Bool, error) : nullptr;
				const auto* ownerAlias = questOwned ? require(item, "owner_alias", Json::Type::Number, error) : nullptr;
				const auto* allowRelease = ownerAlias ? require(item, "allow_after_release", Json::Type::Bool, error) : nullptr;
				const auto* windows = allowRelease ? require(item, "windows", Json::Type::Array, error) : nullptr;
				if (!windows || !classificationOf(classification->text, domain.classification)) {
					if (error.empty()) error = "Invalid domain classification";
					return false;
				}
				domain.questOwned = questOwned->boolean;
				domain.ownerAlias = static_cast<std::int32_t>(ownerAlias->number);
				domain.allowAfterRelease = allowRelease->boolean;
				if (!optionalForm(item, "owner_quest", domain.ownerQuest, error)) return false;
				if (domain.questOwned && domain.ownerQuest.plugin.empty()) {
					error = "Quest-owned domain has no owner quest";
					return false;
				}
				bool anyEnds = false;
				for (const auto& windowItem : windows->array) {
					if (windowItem.type != Json::Type::Object) {
						error = "Invalid window";
						return false;
					}
					const auto* requireRunning = require(windowItem, "require_running", Json::Type::Bool, error);
					const auto* residence = requireRunning ? require(windowItem, "residence_release", Json::Type::Bool, error) : nullptr;
					const auto* starts = residence ? windowItem.find("start_stages") : nullptr;
					const auto* ends = starts ? windowItem.find("ends") : nullptr;
					if (!ends || starts->type != Json::Type::Array || ends->type != Json::Type::Array) {
						if (error.empty()) error = "Invalid window stages";
						return false;
					}
					WindowSpec window;
					window.requireRunning = requireRunning->boolean;
					window.residenceRelease = residence->boolean;
					if (!optionalForm(windowItem, "quest", window.quest, error) ||
						!optionalForm(windowItem, "end_quest", window.endQuest, error) ||
						!optionalForm(windowItem, "door", window.door, error) ||
						!stageList(*starts, window.startStages, error) || !stageList(*ends, window.ends, error)) return false;
					if (!window.ends.empty()) anyEnds = true;
					domain.windows.push_back(std::move(window));
				}
				if (domain.allowAfterRelease && !anyEnds) {
					error = "Release without an end stage";
					return false;
				}
				if (!formList(*worlds, domain.worlds, error) || !formList(*locations, domain.locations, error) ||
					!formList(*cells, domain.cells, error)) return false;
				pack.domains.push_back(std::move(domain));
			}
			for (const auto& item : gates->array) {
				if (item.type != Json::Type::Object) {
					error = "Invalid gate";
					return false;
				}
				const auto* trigger = require(item, "trigger", Json::Type::String, error);
				const auto* destination = trigger ? require(item, "destination", Json::Type::String, error) : nullptr;
				const auto* kind = destination ? require(item, "kind", Json::Type::String, error) : nullptr;
				const auto* prospective = kind ? require(item, "prospective", Json::Type::Bool, error) : nullptr;
				const auto* first = prospective ? require(item, "first_stage", Json::Type::Number, error) : nullptr;
				const auto* end = first ? require(item, "end_stage", Json::Type::Number, error) : nullptr;
				const auto* intercept = end ? require(item, "intercept", Json::Type::Bool, error) : nullptr;
				if (!intercept) return false;
				Gate gate;
				if (!formRef(trigger->text, gate.trigger) || !formRef(destination->text, gate.destination)) {
					error = "Invalid gate form";
					return false;
				}
				if (const auto* quest = item.find("quest")) {
					if (quest->type != Json::Type::String || !formRef(quest->text, gate.quest)) {
						error = "Invalid gate quest";
						return false;
					}
				}
				if (kind->text == "door") gate.shader = 0;
				else if (kind->text == "portal") gate.shader = 1;
				else if (kind->text == "book") gate.shader = 2;
				else if (kind->text == "precursor") gate.shader = 3;
				else {
					error = "Invalid gate kind";
					return false;
				}
				gate.prospective = prospective->boolean;
				gate.firstStage = static_cast<std::int32_t>(first->number);
				gate.endStage = static_cast<std::int32_t>(end->number);
				gate.intercept = intercept->boolean;
				pack.gates.push_back(std::move(gate));
			}
			if (const auto* starts = root.find("start_gates")) {
				if (starts->type != Json::Type::Array) {
					error = "Invalid start_gates";
					return false;
				}
				for (const auto& item : starts->array) {
					if (item.type != Json::Type::Object) {
						error = "Invalid start gate";
						return false;
					}
					const auto* quest = require(item, "quest", Json::Type::String, error);
					if (!quest) return false;
					StartGate gate;
					if (!formRef(quest->text, gate.quest)) {
						error = "Invalid start gate quest";
						return false;
					}
					if (const auto* until = item.find("until_completed")) {
						if (until->type != Json::Type::Bool) {
							error = "Invalid start gate until_completed";
							return false;
						}
						gate.untilCompleted = until->boolean;
					}
					if (const auto* stages = item.find("start_stages")) {
						if (stages->type != Json::Type::Array) {
							error = "Invalid start gate stages";
							return false;
						}
						for (const auto& stage : stages->array) {
							if (stage.type != Json::Type::Number || stage.number < 0 || stage.number > 0xFFFF) {
								error = "Invalid start gate stage";
								return false;
							}
							gate.startStages.push_back(static_cast<std::int32_t>(stage.number));
						}
					}
					if (const auto* end = item.find("end_quest")) {
						if (end->type != Json::Type::String || !formRef(end->text, gate.endQuest)) {
							error = "Invalid start gate end quest";
							return false;
						}
					}
					if (const auto* endUntil = item.find("end_until_completed")) {
						if (endUntil->type != Json::Type::Bool) {
							error = "Invalid start gate end_until_completed";
							return false;
						}
						gate.endUntilCompleted = endUntil->boolean;
					}
					if (gate.endUntilCompleted && gate.endQuest.plugin.empty()) {
						error = "Start gate end_until_completed needs end_quest";
						return false;
					}
					if (!gate.untilCompleted && gate.startStages.empty() && !gate.endUntilCompleted) {
						error = "Start gate has no predicate";
						return false;
					}
					pack.startGates.push_back(std::move(gate));
				}
			}
			if (const auto* confirms = root.find("stage_confirms")) {
				if (confirms->type != Json::Type::Array) {
					error = "Invalid stage_confirms";
					return false;
				}
				for (const auto& item : confirms->array) {
					const auto* quest = require(item, "quest", Json::Type::String, error);
					const auto* stage = quest ? require(item, "stage", Json::Type::Number, error) : nullptr;
					const auto* destination = stage ? require(item, "destination", Json::Type::String, error) : nullptr;
					if (!destination) return false;
					StageConfirm row;
					if (stage->number < 0 || stage->number > 0xFFFF ||
						!formRef(quest->text, row.quest) || !formRef(destination->text, row.destination)) {
						error = "Invalid stage confirm";
						return false;
					}
					row.stage = static_cast<std::int32_t>(stage->number);
					if (const auto* trigger = item.find("trigger")) {
						if (trigger->type != Json::Type::String || !formRef(trigger->text, row.trigger)) {
							error = "Invalid stage confirm trigger";
							return false;
						}
					}
					pack.stageConfirms.push_back(std::move(row));
				}
			}
			if (const auto* owners = root.find("recovery_owners")) {
				if (owners->type != Json::Type::Array) {
					error = "Invalid recovery_owners";
					return false;
				}
				for (const auto& item : owners->array) {
					if (item.type != Json::Type::Object) {
						error = "Invalid recovery owner";
						return false;
					}
					const auto* ownerKey = require(item, "key", Json::Type::String, error);
					const auto* ownerIndex = ownerKey ? require(item, "index", Json::Type::Number, error) : nullptr;
					const auto* alias = ownerIndex ? require(item, "alias", Json::Type::Number, error) : nullptr;
					const auto* quest = alias ? require(item, "quest", Json::Type::String, error) : nullptr;
					if (!quest) return false;
					RecoveryOwner owner;
					owner.key = ownerKey->text;
					owner.index = static_cast<std::int32_t>(ownerIndex->number);
					owner.alias = static_cast<std::int32_t>(alias->number);
					if (owner.index < 0 || !formRef(quest->text, owner.quest)) {
						error = "Invalid recovery owner";
						return false;
					}
					pack.owners.push_back(std::move(owner));
				}
			}
			if (const auto* unsafe = root.find("unsafe_cells")) {
				if (unsafe->type != Json::Type::Array || !formList(*unsafe, pack.unsafeCells, error)) {
					if (error.empty()) error = "Invalid unsafe_cells";
					return false;
				}
			}
			if (const auto* ignored = root.find("ignored_targets")) {
				if (ignored->type != Json::Type::Array || !formList(*ignored, pack.ignoredTargets, error)) {
					if (error.empty()) error = "Invalid ignored_targets";
					return false;
				}
			}
			return formList(*allow, pack.allowlist, error);
		}
	}

	inline Tables Load(const std::filesystem::path& directory, const std::function<bool(const std::string&)>& pluginLoaded)
	{
		Tables tables;
		std::vector<std::filesystem::path> files;
		std::error_code failure;
		for (const auto& entry : std::filesystem::directory_iterator(directory, failure)) {
			if (entry.path().extension() == ".json") files.push_back(entry.path());
		}
		if (failure) {
			tables.notices.push_back({ true, "Cannot read realm packs from " + directory.string() });
			return tables;
		}
		std::ranges::sort(files);
		std::vector<detail::Domain> domains;
		std::vector<std::string> seen;
		for (const auto& path : files) {
			std::ifstream stream(path);
			std::stringstream buffer;
			buffer << stream.rdbuf();
			const auto body = buffer.str();
			detail::Json root;
			std::string error;
			detail::Parser parser(body);
			detail::Pack pack;
			if (!stream || !parser.parse(root, error) || !detail::parsePack(root, pack, error)) {
				tables.notices.push_back({ true, path.filename().string() + ": " + (error.empty() ? "Cannot read pack" : error) });
				continue;
			}
			if (std::ranges::any_of(pack.required, [&](const std::string& plugin) { return !pluginLoaded(plugin); })) {
				tables.notices.push_back({ false, "Skipped realm pack " + pack.id + ": a required plugin is not loaded" });
				continue;
			}
			if (std::ranges::any_of(pack.domains, [&](const detail::Domain& domain) {
				return std::ranges::find(seen, domain.key) != seen.end();
			})) {
				tables.notices.push_back({ true, "Rejected realm pack " + pack.id + ": it repeats a domain key" });
				continue;
			}
			for (const auto& domain : pack.domains) seen.push_back(domain.key);
			domains.insert(domains.end(), pack.domains.begin(), pack.domains.end());
			tables.gates.insert(tables.gates.end(), pack.gates.begin(), pack.gates.end());
			tables.startGates.insert(tables.startGates.end(), pack.startGates.begin(), pack.startGates.end());
			tables.stageConfirms.insert(tables.stageConfirms.end(), pack.stageConfirms.begin(), pack.stageConfirms.end());
			tables.unsafeCells.insert(tables.unsafeCells.end(), pack.unsafeCells.begin(), pack.unsafeCells.end());
			tables.ignoredTargets.insert(tables.ignoredTargets.end(), pack.ignoredTargets.begin(), pack.ignoredTargets.end());
			tables.allowlist.insert(tables.allowlist.end(), pack.allowlist.begin(), pack.allowlist.end());
			for (const auto& owner : pack.owners) {
				if (static_cast<std::size_t>(owner.index) >= tables.owners.size()) tables.owners.resize(static_cast<std::size_t>(owner.index) + 1);
				if (!tables.owners[static_cast<std::size_t>(owner.index)].key.empty()) {
					tables.notices.push_back({ true, "Rejected recovery owner " + owner.key + ": slot already filled" });
					continue;
				}
				tables.owners[static_cast<std::size_t>(owner.index)] = owner;
			}
		}
		std::ranges::sort(domains, [](const detail::Domain& left, const detail::Domain& right) {
			if (left.priority != right.priority) return left.priority > right.priority;
			return left.index < right.index;
		});
		std::int32_t width = 0;
		for (const auto& domain : domains) width = std::max(width, domain.index + 1);
		tables.keys.assign(static_cast<std::size_t>(width), {});
		const auto append = [&](std::int32_t domain, FormKind kind, const std::vector<FormRef>& forms) {
			for (const auto& form : forms) tables.forms.push_back({ domain, kind, form });
		};
		tables.policies.assign(tables.keys.size(), {});
		for (const auto& domain : domains) {
			if (domain.index >= 0) tables.keys[static_cast<std::size_t>(domain.index)] = domain.key;
			if (domain.index >= 0) {
				auto& policy = tables.policies[static_cast<std::size_t>(domain.index)];
				policy.key = domain.key;
				policy.index = domain.index;
				policy.classification = domain.classification;
				policy.questOwned = domain.questOwned;
				policy.ownerQuest = domain.ownerQuest;
				policy.ownerAlias = domain.ownerAlias;
				policy.allowAfterRelease = domain.allowAfterRelease;
				policy.windows = domain.windows;
			}
			append(domain.index, FormKind::World, domain.worlds);
			append(domain.index, FormKind::Location, domain.locations);
			append(domain.index, FormKind::Cell, domain.cells);
		}
		return tables;
	}
}
