#pragma once

#include "managed_runtime.hpp"

#include <cstdint>
#include <cstdlib>
#include <string>

// The engine's collector stops the battle and marks the whole heap, the game's
// static data included (over a million objects). Left alone it runs every few
// dozen commands, because a battle allocates about 2 MB per command. While a
// battle is simulated the collector is held and run here instead, each time the
// battle has allocated another budget. Memory stays bounded by the live battle
// plus the budget, far below the worker's limit.
// RSL_GC_BUDGET_MB overrides the budget for tests; 0 leaves the collector alone.
struct GcPacing {
    static constexpr std::int64_t kDefaultBudgetMb = 256;
    const ManagedRuntime& model;
    std::int64_t budget;
    std::int64_t settled{};
    int collections{};
    explicit GcPacing(const ManagedRuntime& runtime) : model(runtime), budget(kDefaultBudgetMb * 1024 * 1024) {
        char value[16]{};
        const DWORD length = GetEnvironmentVariableA("RSL_GC_BUDGET_MB", value, sizeof(value));
        if (length > 0 && length < sizeof(value)) {
            const long megabytes = std::strtol(value, nullptr, 10);
            if (megabytes >= 0 && megabytes <= 1024) budget = static_cast<std::int64_t>(megabytes) * 1024 * 1024;
        }
        if (!budget) return;
        model.api<void (*)()>("il2cpp_gc_disable")();
        settled = used();
    }
    GcPacing(const GcPacing&) = delete;
    GcPacing& operator=(const GcPacing&) = delete;
    ~GcPacing() {
        if (!budget) return;
        try {
            model.api<void (*)()>("il2cpp_gc_enable")();
        } catch (...) {
        }
    }
    std::int64_t used() const { return model.api<std::int64_t (*)()>("il2cpp_gc_get_used_size")(); }
    std::int64_t heap() const { return model.api<std::int64_t (*)()>("il2cpp_gc_get_heap_size")(); }
    // Between two commands, when nothing of the finished one is rooted any more.
    bool after_command() {
        if (!budget || used() - settled < budget) return false;
        model.api<void (*)()>("il2cpp_gc_enable")();
        model.api<void (*)(int)>("il2cpp_gc_collect")(0);
        model.api<void (*)()>("il2cpp_gc_disable")();
        settled = used();
        ++collections;
        return true;
    }
    std::string json() const {
        return "{\"budgetMb\":" + std::to_string(budget / (1024 * 1024)) +
               ",\"collections\":" + std::to_string(collections) +
               ",\"heapMb\":" + std::to_string(heap() / (1024 * 1024)) + "}";
    }
};
