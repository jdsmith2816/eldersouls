#pragma once

// The save's Papyrus string-collection pass (AE 104882 -> 104248 -> 104292) reads every attached script
// object's variables and follows each object-typed variable's TypeInfo to the type's name. This header
// repeats that walk over raw memory and reports the first slot of each object that the save could not
// follow. It has no game dependency, so tests run it on synthetic structures.

#include <cstddef>
#include <cstdint>

namespace vmwatch
{
	// SkyrimSE.exe 1.6.1170, as the functions named beside each group read them.
	namespace layout
	{
		// BSScript::Internal::VirtualMachine (104882)
		inline constexpr std::size_t kVMAttachedLock = 0x93A0;
		inline constexpr std::size_t kVMAttachedCapacity = 0x93B4;
		inline constexpr std::size_t kVMAttachedEntries = 0x93D0;
		inline constexpr std::size_t kVMCleanupData = 0x93E0;
		inline constexpr std::size_t kVMCleanupSize = 0x93F0;

		// One slot of the attached-script table: handle, script count, one inline script or a pointer to
		// several, and a chain link that is null in an empty slot (104882).
		inline constexpr std::size_t kEntrySize = 0x20;
		inline constexpr std::size_t kEntryHandle = 0x00;
		inline constexpr std::size_t kEntryCount = 0x08;
		inline constexpr std::size_t kEntryScripts = 0x10;
		inline constexpr std::size_t kEntryNext = 0x18;

		// BSScript::Object (104248)
		inline constexpr std::size_t kObjectFlags = 0x00;
		inline constexpr std::size_t kObjectType = 0x08;
		inline constexpr std::size_t kObjectVariables = 0x30;
		inline constexpr std::size_t kVariableSize = 0x10;

		// BSScript::ObjectTypeInfo (104292, 104317)
		inline constexpr std::size_t kTypeName = 0x08;
		inline constexpr std::size_t kTypeParent = 0x10;
		inline constexpr std::size_t kTypeFlags = 0x20;
	}

	enum class Fault : std::uint8_t
	{
		kNone,
		kTypeEnumGap,     // a raw type the save does not follow, but not one the VM stores (6 to 9, or high bits set)
		kTypeNotPointer,  // 0x10 or more, so the save follows it, but it is not a user-space address
		kTypeMisaligned,  // a user-space address that no heap block starts at
		kTypeUnreadable,  // an aligned address the save's read of the type name would fault on
		kValueNotPointer, // a string, object or array variable whose value is not null or a user-space address
		kObjectType,      // the object's own type pointer fails the tests above
		kUnreadable,      // the table entry or the object itself could not be read
	};

	constexpr const char* Name(Fault a_fault) noexcept
	{
		switch (a_fault) {
		case Fault::kNone: return "none";
		case Fault::kTypeEnumGap: return "type-enum-gap";
		case Fault::kTypeNotPointer: return "type-not-pointer";
		case Fault::kTypeMisaligned: return "type-misaligned";
		case Fault::kTypeUnreadable: return "type-unreadable";
		case Fault::kValueNotPointer: return "value-not-pointer";
		case Fault::kObjectType: return "object-type";
		case Fault::kUnreadable: return "unreadable";
		}
		return "?";
	}

	inline constexpr std::uint32_t kHeader = 0xFFFFFFFF;  // Finding::variable when the object header is at fault

	struct Finding
	{
		std::uint64_t  handle;    // the table key: the form, alias or active effect the script is attached to
		std::uintptr_t object;
		std::uint32_t  variable;  // index into the object's variables, or kHeader
		Fault          fault;
		std::uint64_t  type;      // the slot's two words as read
		std::uint64_t  value;

		constexpr bool operator==(const Finding&) const noexcept = default;
	};

	struct Findings
	{
		static constexpr std::uint32_t kCapacity = 32;

		Finding       items[kCapacity];
		std::uint32_t count{ 0 };
		std::uint32_t dropped{ 0 };

		void Add(const Finding& a_finding) noexcept
		{
			if (count < kCapacity) {
				items[count++] = a_finding;
			} else {
				++dropped;
			}
		}
	};

	struct Tally
	{
		std::uint64_t scripts{ 0 };    // every table element, as the save counts them
		std::uint64_t variables{ 0 };
	};

	constexpr bool IsUserAddress(std::uint64_t a_value) noexcept
	{
		return a_value >= 0x10000 && a_value < 0x0000'8000'0000'0000;
	}

	// The raw TypeInfo test of 104292, which compares the low 32 bits: below 0x10 is a raw type the save
	// does not follow; anything else is an ObjectTypeInfo*, with bit 0 marking an array of that type.
	constexpr bool IsFollowed(std::uint64_t a_rawType) noexcept
	{
		return static_cast<std::uint32_t>(a_rawType) >= 0x10;
	}

	constexpr Fault ClassifyType(std::uint64_t a_rawType) noexcept
	{
		if (!IsFollowed(a_rawType)) {
			return a_rawType > 15 || (a_rawType >= 6 && a_rawType <= 9) ? Fault::kTypeEnumGap : Fault::kNone;
		}
		const auto pointer = a_rawType & ~std::uint64_t{ 1 };
		if (!IsUserAddress(pointer)) {
			return Fault::kTypeNotPointer;
		}
		return (pointer & 7) != 0 ? Fault::kTypeMisaligned : Fault::kNone;
	}

	// Strings (2), arrays (10 to 15) and everything the save follows hold a pointer or null in the value word.
	constexpr bool HoldsPointer(std::uint64_t a_rawType) noexcept
	{
		return IsFollowed(a_rawType) || a_rawType == 1 || a_rawType == 2 || (a_rawType >= 10 && a_rawType <= 15);
	}

	namespace detail
	{
		template <class T>
		T Read(std::uintptr_t a_address) noexcept
		{
			return *reinterpret_cast<const T*>(a_address);
		}

		// What the save reads through an ObjectTypeInfo*: the name it adds to the string table (104292,
		// then 104677 copies the string) and the variable count summed up the parent chain (104317).
		// Returns that count, or -1 when a read faults or a link is not a pointer.
		inline std::int32_t InspectType(std::uintptr_t a_type) noexcept
		{
			constexpr int kMaxDepth = 64;
			__try {
				const auto name = Read<std::uint64_t>(a_type + layout::kTypeName);
				if (name != 0) {
					if (!IsUserAddress(name)) {
						return -1;
					}
					(void)*reinterpret_cast<const volatile char*>(name);
				}
				std::int32_t total = 0;
				auto         type = a_type;
				for (int depth = 0; type != 0 && depth < kMaxDepth; ++depth) {
					if (!IsUserAddress(type) || (type & 7) != 0) {
						return -1;
					}
					const auto flags = Read<std::uint32_t>(type + layout::kTypeFlags);
					if ((flags & 3) != 3) {
						break;
					}
					total += (flags >> 8) & 0x3FF;
					type = Read<std::uintptr_t>(type + layout::kTypeParent);
				}
				return total;
			} __except (1) {
				return -1;
			}
		}
	}

	// Remembers each type pointer's inspection for one pass; a pass sees a few thousand distinct types.
	class TypeCache
	{
	public:
		void Clear() noexcept
		{
			for (auto& slot : _slots) {
				slot = {};
			}
		}

		std::int32_t Variables(std::uintptr_t a_type) noexcept
		{
			auto index = (a_type >> 4) * 0x9E3779B97F4A7C15ull >> (64 - kBits);
			for (std::uint32_t probe = 0; probe < kMaxProbe; ++probe, index = (index + 1) & (kSlots - 1)) {
				auto& slot = _slots[index];
				if (slot.type == a_type) {
					return slot.variables;
				}
				if (slot.type == 0) {
					slot = { a_type, detail::InspectType(a_type) };
					return slot.variables;
				}
			}
			return detail::InspectType(a_type);
		}

	private:
		static constexpr std::uint32_t kBits = 13;
		static constexpr std::uint32_t kSlots = 1u << kBits;
		static constexpr std::uint32_t kMaxProbe = 16;

		struct Slot
		{
			std::uintptr_t type{ 0 };
			std::int32_t   variables{ 0 };
		};

		Slot _slots[kSlots]{};
	};

	namespace detail
	{
		// One object as 104248 reads it. Reports its first slot the save could not follow.
		inline void ScanObject(std::uint64_t a_handle, std::uintptr_t a_object, TypeCache& a_types, Tally& a_tally, Findings& a_out) noexcept
		{
			const auto type = Read<std::uint64_t>(a_object + layout::kObjectType);
			const auto flags = Read<std::uint64_t>(a_object + layout::kObjectFlags);
			const auto count = ClassifyType(type) == Fault::kNone && IsFollowed(type) && (type & 1) == 0 ? a_types.Variables(type) : -1;
			if (count < 0) {
				a_out.Add({ a_handle, a_object, kHeader, Fault::kObjectType, type, flags });
				return;
			}
			if ((flags & 1) == 0) {  // not constructed: the save skips its variables
				return;
			}
			a_tally.variables += static_cast<std::uint32_t>(count);
			for (std::uint32_t index = 0; index < static_cast<std::uint32_t>(count); ++index) {
				const auto slot = a_object + layout::kObjectVariables + index * layout::kVariableSize;
				const auto rawType = Read<std::uint64_t>(slot);
				const auto value = Read<std::uint64_t>(slot + 8);
				auto       fault = ClassifyType(rawType);
				if (fault == Fault::kNone && IsFollowed(rawType) && a_types.Variables(rawType & ~std::uint64_t{ 1 }) < 0) {
					fault = Fault::kTypeUnreadable;
				}
				if (fault == Fault::kNone && HoldsPointer(rawType) && value != 0 && !IsUserAddress(value)) {
					fault = Fault::kValueNotPointer;
				}
				if (fault != Fault::kNone) {
					a_out.Add({ a_handle, a_object, index, fault, rawType, value });
					return;
				}
			}
		}

		inline void ScanEntry(std::uintptr_t a_entry, TypeCache& a_types, Tally& a_tally, Findings& a_out) noexcept
		{
			constexpr std::uint32_t kMaxScripts = 0x10000;
			std::uint64_t           handle = 0;
			std::uintptr_t          object = 0;
			__try {
				if (Read<std::uint64_t>(a_entry + layout::kEntryNext) == 0) {
					return;
				}
				handle = Read<std::uint64_t>(a_entry + layout::kEntryHandle);
				const auto count = Read<std::uint32_t>(a_entry + layout::kEntryCount);
				if (count > kMaxScripts) {
					a_out.Add({ handle, a_entry, kHeader, Fault::kUnreadable, count, 0 });
					return;
				}
				const auto scripts = count > 1 ? Read<std::uintptr_t>(a_entry + layout::kEntryScripts) : a_entry + layout::kEntryScripts;
				for (std::uint32_t index = 0; index < count; ++index) {
					++a_tally.scripts;
					object = Read<std::uintptr_t>(scripts + index * sizeof(std::uintptr_t)) & ~std::uintptr_t{ 1 };
					if (object != 0) {
						ScanObject(handle, object, a_types, a_tally, a_out);
					}
				}
			} __except (1) {
				a_out.Add({ handle, object != 0 ? object : a_entry, kHeader, Fault::kUnreadable, 0, 0 });
			}
		}
	}

	// Slots [a_begin, a_end) of the attached-script table. The caller holds the table's lock.
	inline void ScanEntries(std::uintptr_t a_entries, std::uint32_t a_begin, std::uint32_t a_end, TypeCache& a_types, Tally& a_tally, Findings& a_out) noexcept
	{
		for (auto index = a_begin; index < a_end; ++index) {
			detail::ScanEntry(a_entries + index * layout::kEntrySize, a_types, a_tally, a_out);
		}
	}

	// The objects awaiting cleanup, which the save passes to 104248 under the same lock.
	inline void ScanCleanupList(std::uintptr_t a_data, std::uint32_t a_size, TypeCache& a_types, Tally& a_tally, Findings& a_out) noexcept
	{
		std::uintptr_t object = 0;
		__try {
			for (std::uint32_t index = 0; index < a_size; ++index) {
				object = detail::Read<std::uintptr_t>(a_data + index * sizeof(std::uintptr_t));
				if (object != 0) {
					detail::ScanObject(0, object, a_types, a_tally, a_out);
				}
			}
		} __except (1) {
			a_out.Add({ 0, object != 0 ? object : a_data, kHeader, Fault::kUnreadable, 0, 0 });
		}
	}

	inline bool SafeCopy(void* a_to, std::uintptr_t a_from, std::size_t a_size) noexcept
	{
		__try {
			for (std::size_t index = 0; index < a_size; ++index) {
				static_cast<std::uint8_t*>(a_to)[index] = detail::Read<std::uint8_t>(a_from + index);
			}
			return true;
		} __except (1) {
			return false;
		}
	}
}
