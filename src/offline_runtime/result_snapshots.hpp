#pragma once

#include "managed_runtime.hpp"

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

// The original engine attaches a copy of the whole battle state (every hero's
// stats, effects and skills) to each result it produces, for the game's battle
// view, which replays results. A simulated battle has no view: the copies were
// about a third of the time spent applying commands and nearly all of the
// memory a battle allocated.
//
// The copy is made by BattleState.TakeSnapshot, called from exactly five
// places that only store what it returns: the ProcessorResult constructor that
// takes the state, and FromApplySkill, FromRoundStarted, FromRoundFinished and
// FromSkipTurn. Each of those calls is replaced, in this worker's private image
// of the engine, by code that yields null. The snapshots the rules themselves
// calculate with (EffectContext.Fill) are untouched.
//
// Should any engine code ever read a result's snapshot, it meets a null
// reference and the battle fails instead of going on with other numbers; the
// caller then repeats the battle with RSL_RESULT_SNAPSHOTS=1, which keeps the
// engine as it is. Nothing is changed unless all five calls are found exactly
// as expected (a game update may move them).
struct ResultSnapshots {
    // "skipped", or why the engine was left as it is.
    static std::string apply(const ManagedRuntime& model) {
        char value[4]{};
        if (GetEnvironmentVariableA("RSL_RESULT_SNAPSHOTS", value, sizeof(value)) == 1 && value[0] == '1')
            return "kept:requested";
        try {
            void* state_class = model.klass("SharedModel.Battle.Core.State", "BattleState");
            // TakeSnapshot(bool forCalculations, bool onlyActualHeroes) since game 12.00; one
            // parameter before.
            void* take_method = nullptr;
            try {
                take_method = model.method(state_class, "TakeSnapshot", 2);
            } catch (const std::exception&) {
                take_method = model.method(state_class, "TakeSnapshot", 1);
            }
            const auto take = code_of(take_method);
            void* result_class = model.klass("SharedModel.Battle.Core.Result", "ProcessorResult");
            std::vector<std::uintptr_t> functions = {
                code_of(state_constructor(model, result_class)),
                code_of(model.method(result_class, "FromApplySkill", 3)),
                code_of(model.method(result_class, "FromRoundStarted", 1)),
                code_of(model.method(result_class, "FromRoundFinished", 1)),
                code_of(model.method(result_class, "FromSkipTurn", 2)),
            };
            std::vector<unsigned char*> sites;
            for (std::size_t index = 0; index < functions.size(); ++index) {
                std::string why;
                unsigned char* site = single_call(functions[index], take, why);
                if (!site) return "kept:call_not_found:" + std::to_string(index) + ":" + why;
                sites.push_back(site);
            }
            // xor eax, eax; nop dword ptr [rax]: the call's five bytes, returning null.
            static const unsigned char replacement[5] = {0x31, 0xC0, 0x0F, 0x1F, 0x00};
            for (unsigned char* site : sites) {
                DWORD previous = 0;
                if (!VirtualProtect(site, sizeof(replacement), PAGE_EXECUTE_READWRITE, &previous))
                    return "kept:image_not_writable";
                std::memcpy(site, replacement, sizeof(replacement));
                VirtualProtect(site, sizeof(replacement), previous, &previous);
                FlushInstructionCache(GetCurrentProcess(), site, sizeof(replacement));
            }
            return "skipped";
        } catch (const std::exception&) {
            return "kept:method_not_found";
        }
    }

private:
    // MethodInfo begins with the method's code pointer.
    static std::uintptr_t code_of(void* method) { return *reinterpret_cast<std::uintptr_t*>(method); }

    // ProcessorResult(BattleState, ResultType, List<ActionResult>, SkillInfo): the constructor
    // whose first parameter is the state (another one with four parameters takes the turn).
    static void* state_constructor(const ManagedRuntime& model, void* result_class) {
        void* iterator = nullptr;
        auto next = model.api<void* (*)(void*, void**)>("il2cpp_class_get_methods");
        while (void* candidate = next(result_class, &iterator)) {
            const char* name = model.api<const char* (*)(void*)>("il2cpp_method_get_name")(candidate);
            if (!name || std::strcmp(name, ".ctor") != 0 ||
                model.api<unsigned (*)(void*)>("il2cpp_method_get_param_count")(candidate) != 4) continue;
            void* first = model.api<void* (*)(void*, unsigned)>("il2cpp_method_get_param")(candidate, 0);
            char* type = model.api<char* (*)(void*)>("il2cpp_type_get_name")(first);
            const bool state = type && std::strcmp(type, "SharedModel.Battle.Core.State.BattleState") == 0;
            model.api<void (*)(void*)>("il2cpp_free")(type);
            if (state) return candidate;
        }
        throw std::runtime_error("ProcessorResult state constructor not found");
    }

    // The compiler may describe one function in several pieces, each chained to the first.
    static const RUNTIME_FUNCTION* first_piece(DWORD64 image, const RUNTIME_FUNCTION* entry) {
        for (int depth = 0; depth < 8; ++depth) {
            const auto* info = reinterpret_cast<const unsigned char*>(image + entry->UnwindData);
            if (!((info[0] >> 3) & UNW_FLAG_CHAININFO)) return entry;
            const unsigned codes = (info[2] + 1u) & ~1u;
            entry = reinterpret_cast<const RUNTIME_FUNCTION*>(info + 4 + codes * 2);
        }
        return entry;
    }

    // The one direct call to `target` inside the function at `function`; null unless exactly one.
    static unsigned char* single_call(std::uintptr_t function, std::uintptr_t target, std::string& why) {
        DWORD64 image = 0;
        const RUNTIME_FUNCTION* entry = RtlLookupFunctionEntry(function, &image, nullptr);
        if (!entry || image + entry->BeginAddress != function) {
            why = "no_function_entry";
            return nullptr;
        }
        const DWORD first = entry->BeginAddress;
        unsigned char* found = nullptr;
        int calls = 0;
        std::size_t scanned = 0;
        for (int piece = 0; piece < 64 && entry; ++piece) {
            auto* begin = reinterpret_cast<unsigned char*>(image + entry->BeginAddress);
            auto* end = reinterpret_cast<unsigned char*>(image + entry->EndAddress);
            scanned += static_cast<std::size_t>(end - begin);
            for (unsigned char* at = begin; at + 5 <= end; ++at) {
                if (*at != 0xE8) continue;
                std::int32_t relative = 0;
                std::memcpy(&relative, at + 1, sizeof(relative));
                if (reinterpret_cast<std::uintptr_t>(at) + 5 + relative != target) continue;
                ++calls;
                found = at;
            }
            // The next piece follows at once, or after a few bytes of padding.
            const RUNTIME_FUNCTION* next = nullptr;
            DWORD64 next_image = 0;
            for (int padding = 0; padding < 16 && !next; ++padding)
                next = RtlLookupFunctionEntry(reinterpret_cast<DWORD64>(end) + padding, &next_image, nullptr);
            entry = next && next_image == image && next->BeginAddress >= first &&
                    first_piece(image, next)->BeginAddress == first ? next : nullptr;
        }
        if (calls != 1) {
            why = std::to_string(calls) + "_calls_in_" + std::to_string(scanned) + "_bytes";
            return nullptr;
        }
        return found;
    }
};
