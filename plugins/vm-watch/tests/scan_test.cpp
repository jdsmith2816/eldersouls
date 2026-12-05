// Offline tests for Scan.h on synthetic structures laid out as SkyrimSE.exe 1.6.1170 lays them out.
// usage: vm-watch-test [--bench [objects]]

#include "Dump.h"
#include "Scan.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <memory>
#include <random>
#include <vector>

using namespace vmwatch;

namespace
{
	int g_failures = 0;

#define CHECK(condition) \
	do { \
		if (!(condition)) { \
			std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition); \
			++g_failures; \
		} \
	} while (false)

	constexpr std::uint64_t kCrashValue = 0x3EB11CDC3F46EE02;  // the TypeInfo the 14:57:38 save read

	struct Type
	{
		std::uint64_t refCount{ 1 };
		const char*   name{ "Script" };
		Type*         parent{ nullptr };
		std::uint64_t doc{ 0 };
		std::uint32_t flags{ 3 };
		std::uint32_t pad[13]{};

		Type(std::uint32_t a_variables, Type* a_parent = nullptr, bool a_linked = true) :
			parent(a_parent), flags((a_linked ? 3u : 1u) | 0x14u | a_variables << 8)
		{}
	};
	static_assert(offsetof(Type, name) == layout::kTypeName);
	static_assert(offsetof(Type, parent) == layout::kTypeParent);
	static_assert(offsetof(Type, flags) == layout::kTypeFlags);

	struct Variable
	{
		std::uint64_t type{ 0 };
		std::uint64_t value{ 0 };
	};
	static_assert(sizeof(Variable) == layout::kVariableSize);

	// A BSScript::Object header followed by its variables.
	struct Object
	{
		std::uint64_t flags{ 1 };
		Type*         type{ nullptr };
		const char*   state{ nullptr };
		std::uint64_t lock{ 0 };
		std::uint64_t handle{ 0 };
		std::uint64_t refCount{ 0 };
		Variable      variables[8]{};
	};
	static_assert(offsetof(Object, type) == layout::kObjectType);
	static_assert(offsetof(Object, variables) == layout::kObjectVariables);

	struct Entry
	{
		std::uint64_t handle{ 0 };
		std::uint32_t count{ 0 };
		std::uint32_t pad{ 0 };
		std::uint64_t scripts{ 0 };
		std::uint64_t next{ 0 };

		Entry() = default;
		Entry(std::uint64_t a_handle, std::uint32_t a_count, std::uint64_t a_scripts, std::uint64_t a_next) :
			handle(a_handle), count(a_count), scripts(a_scripts), next(a_next)
		{}
	};
	static_assert(sizeof(Entry) == layout::kEntrySize);
	static_assert(offsetof(Entry, count) == layout::kEntryCount);
	static_assert(offsetof(Entry, scripts) == layout::kEntryScripts);
	static_assert(offsetof(Entry, next) == layout::kEntryNext);

	std::uint64_t Address(const void* a_pointer) { return reinterpret_cast<std::uint64_t>(a_pointer); }

	// A healthy object: every raw type the VM stores, with a parent type that contributes two variables.
	struct Healthy
	{
		Type   base{ 2 };
		Type   derived{ 6, &base };
		Type   other{ 0 };
		Object object;
		char   text[8]{ "state" };

		Healthy()
		{
			object.type = &derived;
			object.variables[0] = { 0, 0xDEADBEEFDEADBEEF };     // None: the value word is not read
			object.variables[1] = { 3, 0xFFFFFFFFFFFFFFFF };     // Int
			object.variables[2] = { 4, 0x3EB11CDC3F46EE02 };     // Float
			object.variables[3] = { 5, 1 };                      // Bool
			object.variables[4] = { 2, Address(text) };          // String
			object.variables[5] = { Address(&other), 0 };        // object, None
			object.variables[6] = { Address(&other) | 1, Address(this) };  // array of objects
			object.variables[7] = { 13, 0 };                     // Int[]
		}
	};

	struct Scan
	{
		std::unique_ptr<TypeCache> types{ std::make_unique<TypeCache>() };
		Tally                      tally;
		Findings                   out;
	};

	Scan ScanOne(Object& a_object, std::uint64_t a_handle = 0x0001'0000'000C'97D2)
	{
		Entry entry{ a_handle, 1, Address(&a_object), 1 };
		Scan  scan;
		ScanEntries(Address(&entry), 0, 1, *scan.types, scan.tally, scan.out);
		return scan;
	}

	void ExpectFault(Object& a_object, std::uint32_t a_variable, Fault a_fault, int a_line)
	{
		const auto scan = ScanOne(a_object);
		const bool ok = scan.out.count == 1 && scan.out.items[0].variable == a_variable && scan.out.items[0].fault == a_fault &&
		                scan.out.items[0].object == Address(&a_object) && scan.out.items[0].handle == 0x0001'0000'000C'97D2;
		if (!ok) {
			std::printf("FAIL line %d: expected %s at variable %u, got %u finding(s), first %s at %u\n", a_line, Name(a_fault), a_variable,
				scan.out.count, scan.out.count ? Name(scan.out.items[0].fault) : "-", scan.out.count ? scan.out.items[0].variable : 0);
			++g_failures;
		}
	}

	void TestClassify()
	{
		for (std::uint64_t raw : { 0, 1, 2, 3, 4, 5, 10, 11, 12, 13, 14, 15 }) {
			CHECK(ClassifyType(raw) == Fault::kNone);
		}
		for (std::uint64_t raw : { 6, 7, 8, 9 }) {
			CHECK(ClassifyType(raw) == Fault::kTypeEnumGap);
		}
		CHECK(ClassifyType(kCrashValue) == Fault::kTypeNotPointer);
		CHECK(ClassifyType(0x10) == Fault::kTypeNotPointer);
		CHECK(ClassifyType(0xFFFF) == Fault::kTypeNotPointer);
		CHECK(ClassifyType(0x0000'8000'0000'0010) == Fault::kTypeNotPointer);
		CHECK(ClassifyType(0xFFFF'8000'0000'0010) == Fault::kTypeNotPointer);
		// 104292 compares the low 32 bits, so the save does not follow these; no VM write produces them either.
		CHECK(!IsFollowed(0x3F80'0000'0000'0003) && ClassifyType(0x3F80'0000'0000'0003) == Fault::kTypeEnumGap);
		CHECK(!IsFollowed(0x0000'8000'0000'0000) && ClassifyType(0x0000'8000'0000'0000) == Fault::kTypeEnumGap);
		CHECK(ClassifyType(0x0000'0271'F283'3080) == Fault::kNone);
		CHECK(ClassifyType(0x0000'0271'F283'3081) == Fault::kNone);  // array of that type
		CHECK(ClassifyType(0x0000'0271'F283'3082) == Fault::kTypeMisaligned);
		CHECK(ClassifyType(0x0000'0271'F283'3084) == Fault::kTypeMisaligned);
		// Two floats in [2^-126, 2) never form a user-space address: the high word's exponent bits are set.
		for (float high : { 1.2e-38f, 0.001f, 0.3459f, 0.7771f, 1.0f, 1.99f }) {
			std::uint32_t bits;
			std::memcpy(&bits, &high, sizeof(bits));
			CHECK(ClassifyType(std::uint64_t{ bits } << 32 | 0x3F46EE00) == Fault::kTypeNotPointer);
		}
	}

	void TestHealthy()
	{
		Healthy healthy;
		const auto scan = ScanOne(healthy.object);
		CHECK(scan.out.count == 0);
		CHECK(scan.tally.scripts == 1);
		CHECK(scan.tally.variables == 8);
	}

	void TestFaults()
	{
		{
			Healthy h;  // the crash: two floats over a variable's TypeInfo
			h.object.variables[5].type = kCrashValue;
			ExpectFault(h.object, 5, Fault::kTypeNotPointer, __LINE__);
			const auto scan = ScanOne(h.object);
			CHECK(scan.out.items[0].type == kCrashValue && scan.out.items[0].value == 0);
		}
		{
			Healthy h;  // a slot in the parent type's range
			h.object.variables[0].type = kCrashValue;
			ExpectFault(h.object, 0, Fault::kTypeNotPointer, __LINE__);
		}
		{
			Healthy h;
			h.object.variables[3].type = 7;
			ExpectFault(h.object, 3, Fault::kTypeEnumGap, __LINE__);
		}
		{
			Healthy h;
			h.object.variables[5].type = Address(&h.other) + 4;
			ExpectFault(h.object, 5, Fault::kTypeMisaligned, __LINE__);
		}
		{
			Healthy h;  // an aligned user-space address with nothing behind it
			const auto reserved = VirtualAlloc(nullptr, 0x10000, MEM_RESERVE, PAGE_NOACCESS);
			h.object.variables[6].type = Address(reserved) | 1;
			ExpectFault(h.object, 6, Fault::kTypeUnreadable, __LINE__);
			VirtualFree(reserved, 0, MEM_RELEASE);
		}
		{
			Healthy h;  // a readable block whose name word is not a pointer
			Type broken{ 0 };
			broken.name = reinterpret_cast<const char*>(kCrashValue);
			h.object.variables[5].type = Address(&broken);
			ExpectFault(h.object, 5, Fault::kTypeUnreadable, __LINE__);
		}
		{
			Healthy h;  // two floats over a string's value
			h.object.variables[4].value = kCrashValue;
			ExpectFault(h.object, 4, Fault::kValueNotPointer, __LINE__);
		}
		{
			Healthy h;
			h.object.variables[5].value = kCrashValue;
			ExpectFault(h.object, 5, Fault::kValueNotPointer, __LINE__);
		}
		{
			Healthy h;  // only the first bad slot of an object is reported
			h.object.variables[2].type = kCrashValue;
			h.object.variables[6].type = kCrashValue;
			ExpectFault(h.object, 2, Fault::kTypeNotPointer, __LINE__);
		}
		{
			Healthy h;  // the object's own type
			h.object.type = reinterpret_cast<Type*>(kCrashValue);
			ExpectFault(h.object, kHeader, Fault::kObjectType, __LINE__);
		}
	}

	void TestSaveSkips()
	{
		{
			Healthy h;  // 104248 reads variables only when the constructed bit is set
			h.object.flags = 0;
			h.object.variables[5].type = kCrashValue;
			const auto scan = ScanOne(h.object);
			CHECK(scan.out.count == 0 && scan.tally.variables == 0 && scan.tally.scripts == 1);
		}
		{
			Healthy h;  // 104317 stops at a type that is not linked, so slots past its parents are not read
			Type unlinked{ 6, &h.base, false };
			h.object.type = &unlinked;
			h.object.variables[1].type = kCrashValue;
			const auto scan = ScanOne(h.object);
			CHECK(scan.out.count == 0 && scan.tally.variables == 0);
		}
		{
			Healthy h;  // a slot past the type's variable count belongs to something else
			Type shorter{ 2, &h.base };
			h.object.type = &shorter;
			h.object.variables[4].type = kCrashValue;
			const auto scan = ScanOne(h.object);
			CHECK(scan.out.count == 0 && scan.tally.variables == 4);
		}
	}

	void TestTable()
	{
		Healthy a, b, c, d;
		b.object.variables[5].type = kCrashValue;
		d.object.variables[1].type = 9;
		std::uint64_t several[3]{ Address(&a.object), 0, Address(&b.object) | 1 };  // bit 0 is a flag the save masks off
		Entry         table[8]{};
		table[1] = { 0x11, 1, Address(&c.object), 1 };
		table[2] = { 0x22, 3, Address(several), Address(&table[1]) };
		table[4] = { 0x44, 1, Address(&d.object), 0 };  // a null link marks an empty slot, whatever else it holds
		table[6] = { 0x66, 0, 0, 1 };

		Scan whole;
		ScanEntries(Address(table), 0, 8, *whole.types, whole.tally, whole.out);
		CHECK(whole.tally.scripts == 4);  // the null element counts, as it does in the save's script count
		CHECK(whole.tally.variables == 24);
		CHECK(whole.out.count == 1);
		CHECK(whole.out.items[0] == (Finding{ 0x22, Address(&b.object), 5, Fault::kTypeNotPointer, kCrashValue, 0 }));

		Scan sliced;  // the plugin walks the table in slices; the result must not depend on where they fall
		for (std::uint32_t begin = 0; begin < 8; begin += 3) {
			ScanEntries(Address(table), begin, std::min(begin + 3, 8u), *sliced.types, sliced.tally, sliced.out);
		}
		CHECK(sliced.tally.scripts == whole.tally.scripts && sliced.tally.variables == whole.tally.variables);
		CHECK(sliced.out.count == 1 && sliced.out.items[0] == whole.out.items[0]);

		table[4].next = 1;
		Scan filled;
		ScanEntries(Address(table), 0, 8, *filled.types, filled.tally, filled.out);
		CHECK(filled.out.count == 2 && filled.out.items[1].handle == 0x44 && filled.out.items[1].fault == Fault::kTypeEnumGap);
	}

	void TestUnreadable()
	{
		const auto reserved = Address(VirtualAlloc(nullptr, 0x10000, MEM_RESERVE, PAGE_NOACCESS));
		Healthy     h;
		Entry       table[3]{};
		table[0] = { 0x11, 1, reserved, 1 };      // the object is gone
		table[1] = { 0x22, 2, reserved, 1 };      // the script array is gone
		table[2] = { 0x33, 1, Address(&h.object), 1 };
		Scan scan;
		ScanEntries(Address(table), 0, 3, *scan.types, scan.tally, scan.out);
		CHECK(scan.out.count == 2);
		CHECK(scan.out.items[0] == (Finding{ 0x11, reserved, kHeader, Fault::kUnreadable, 0, 0 }));
		CHECK(scan.out.items[1].handle == 0x22 && scan.out.items[1].fault == Fault::kUnreadable);
		CHECK(scan.tally.variables == 8);  // the walk continues past both

		table[1] = { 0x22, 0x7FFFFFFF, reserved, 1 };  // an impossible script count is reported, not walked
		Scan count;
		ScanEntries(Address(table), 1, 2, *count.types, count.tally, count.out);
		CHECK(count.out.count == 1 && count.out.items[0].fault == Fault::kUnreadable && count.tally.scripts == 0);

		std::uint8_t copy[16];
		CHECK(!SafeCopy(copy, reserved, sizeof(copy)));
		CHECK(SafeCopy(copy, Address(&h.object), sizeof(copy)) && std::memcmp(copy, &h.object, sizeof(copy)) == 0);
		VirtualFree(reinterpret_cast<void*>(reserved), 0, MEM_RELEASE);
	}

	void TestCleanupList()
	{
		Healthy a, b;
		b.object.variables[7].type = kCrashValue;
		std::uint64_t list[3]{ Address(&a.object), 0, Address(&b.object) };
		Scan          scan;
		ScanCleanupList(Address(list), 3, *scan.types, scan.tally, scan.out);
		CHECK(scan.out.count == 1);
		CHECK(scan.out.items[0] == (Finding{ 0, Address(&b.object), 7, Fault::kTypeNotPointer, kCrashValue, 0 }));
		CHECK(scan.tally.variables == 16);
	}

	void TestManyTypes()
	{
		// More distinct types than the cache holds: every object must still get its own type's count.
		constexpr std::size_t         kTypes = 20000;
		std::vector<Type>             types;
		std::vector<Object>           objects(kTypes);
		std::vector<Entry>            table(kTypes);
		types.reserve(kTypes);
		for (std::size_t index = 0; index < kTypes; ++index) {
			types.emplace_back(static_cast<std::uint32_t>(index % 8));
			objects[index].type = &types[index];
			objects[index].variables[7].type = kCrashValue;  // past every type's count, so never read
			table[index] = { index, 1, Address(&objects[index]), 1 };
		}
		Scan scan;
		ScanEntries(Address(table.data()), 0, static_cast<std::uint32_t>(kTypes), *scan.types, scan.tally, scan.out);
		CHECK(scan.out.count == 0);
		CHECK(scan.tally.variables == kTypes / 8 * 28);
		CHECK(scan.tally.scripts == kTypes);
	}

	void TestFindingsOverflow()
	{
		std::vector<Healthy> healthy(Findings::kCapacity + 5);
		std::vector<Entry>   table(healthy.size());
		for (std::size_t index = 0; index < healthy.size(); ++index) {
			healthy[index].object.variables[1].type = kCrashValue;
			table[index] = { index, 1, Address(&healthy[index].object), 1 };
		}
		Scan scan;
		ScanEntries(Address(table.data()), 0, static_cast<std::uint32_t>(table.size()), *scan.types, scan.tally, scan.out);
		CHECK(scan.out.count == Findings::kCapacity && scan.out.dropped == 5);
	}

	// The small dump is a minidump that holds the memory around the object it is taken for.
	void TestDump()
	{
		std::vector<std::uint64_t> block(0x2000, 0x5A5A'1170'C0DE'F00D);
		block[0x1000] = kCrashValue ^ 0x1111'1111'1111'1111;
		wchar_t directory[MAX_PATH];
		GetTempPathW(MAX_PATH, directory);
		const auto path = std::filesystem::path(directory) / "vm-watch-test.dmp";
		const auto result = WriteProcessDump(path, Address(&block[0x1000]), 0x1000);
		CHECK(result.ok && result.bytes > 0x2000);
		std::ifstream     stream(path, std::ios::binary);
		const std::string bytes{ std::istreambuf_iterator<char>(stream), std::istreambuf_iterator<char>() };
		stream.close();
		CHECK(bytes.size() == result.bytes && bytes.starts_with("MDMP"));
		const std::string_view planted(reinterpret_cast<const char*>(&block[0x0FFF]), 3 * sizeof(std::uint64_t));
		CHECK(bytes.find(planted) != std::string::npos);
		std::printf("dump: %llu bytes in %.0f ms\n", static_cast<unsigned long long>(result.bytes), result.milliseconds);
		std::filesystem::remove(path);

		CHECK(!WriteProcessDump(std::filesystem::path(directory) / "no-such-folder" / "x.dmp", 0, 0x1000).ok);
	}

	// Objects scattered over the heap, so each header is a cache miss as it is in the game.
	void Bench(std::size_t a_objects)
	{
		constexpr std::size_t                kTypes = 3000;
		constexpr std::uint32_t              kSlice = 256;
		std::vector<Type>                    types;
		std::vector<std::unique_ptr<Object>> objects;
		std::vector<std::unique_ptr<char[]>> spacers;
		std::mt19937_64                      random{ 1170 };
		types.reserve(kTypes);
		for (std::size_t index = 0; index < kTypes; ++index) {
			types.emplace_back(8u);
		}
		for (std::size_t index = 0; index < a_objects; ++index) {
			spacers.push_back(std::make_unique<char[]>(64 + random() % 512));
			auto object = std::make_unique<Object>();
			object->type = &types[random() % kTypes];
			for (auto& variable : object->variables) {
				variable = { Address(&types[random() % kTypes]), 0 };
			}
			objects.push_back(std::move(object));
		}
		std::shuffle(objects.begin(), objects.end(), random);
		std::uint32_t capacity = 1;
		while (capacity < a_objects * 2) {
			capacity *= 2;
		}
		std::vector<Entry> table(capacity);
		for (std::size_t index = 0; index < a_objects; ++index) {
			auto slot = random() % capacity;
			while (table[slot].next != 0) {
				slot = (slot + 1) % capacity;
			}
			table[slot] = { index, 1, Address(objects[index].get()), 1 };
		}

		auto types_cache = std::make_unique<TypeCache>();
		using Clock = std::chrono::steady_clock;
		for (int run = 0; run < 7; ++run) {
			Tally    tally;
			Findings out;
			double   longest = 0;
			types_cache->Clear();
			const auto start = Clock::now();
			for (std::uint32_t begin = 0; begin < capacity; begin += kSlice) {
				const auto slice = Clock::now();
				ScanEntries(Address(table.data()), begin, std::min(begin + kSlice, capacity), *types_cache, tally, out);
				longest = std::max(longest, std::chrono::duration<double, std::micro>(Clock::now() - slice).count());
			}
			const auto total = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
			std::printf("bench run %d: %zu objects, %llu variables, %u findings, pass %.2f ms (%.0f ns/object), longest %u-slot slice %.0f us\n", run,
				a_objects, static_cast<unsigned long long>(tally.variables), out.count, total, total * 1e6 / a_objects, kSlice, longest);
		}
	}
}

int main(int a_argc, char** a_argv)
{
	std::setvbuf(stdout, nullptr, _IONBF, 0);  // a crash in a test must not swallow the failures printed before it
	if (a_argc > 1 && std::strcmp(a_argv[1], "--bench") == 0) {
		Bench(a_argc > 2 ? std::strtoull(a_argv[2], nullptr, 10) : 150000);
		return 0;
	}
	TestClassify();
	TestHealthy();
	TestFaults();
	TestSaveSkips();
	TestTable();
	TestUnreadable();
	TestCleanupList();
	TestManyTypes();
	TestFindingsOverflow();
	TestDump();
	std::printf(g_failures == 0 ? "vm-watch scan tests passed\n" : "%d failure(s)\n", g_failures);
	return g_failures == 0 ? 0 : 1;
}
