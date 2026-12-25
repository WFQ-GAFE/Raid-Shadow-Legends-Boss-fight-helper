#pragma once

#include "managed_runtime.hpp"

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <map>
#include <sstream>
#include <string>
#include <thread>
#include <unordered_set>
#include <vector>

#pragma comment(lib, "winmm.lib")
extern "C" __declspec(dllimport) unsigned int __stdcall timeBeginPeriod(unsigned int period);
extern "C" __declspec(dllimport) unsigned int __stdcall timeEndPeriod(unsigned int period);

// A developer diagnostic, off unless RSL_PROFILE=1: where the original engine
// spends its time while it applies commands. A second thread stops the battle
// thread about a thousand times a second and notes the method it is in and the
// methods whose return addresses are on its stack. The report gains "profile":
// self time by method, and time by method counted once per sample wherever it is
// on the stack. Methods are named from the runtime's own metadata; code without
// a method (the collector, allocation, shared generic code) is "[runtime]".
class ApplyProfiler {
public:
    static bool wanted() {
        char value[4]{};
        return GetEnvironmentVariableA("RSL_PROFILE", value, sizeof(value)) == 1 && value[0] == '1';
    }

    explicit ApplyProfiler(const ManagedRuntime& model) : model_(model) {
        base_ = reinterpret_cast<std::uintptr_t>(model.library);
        const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base_);
        const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base_ + dos->e_lfanew);
        end_ = base_ + nt->OptionalHeader.SizeOfImage;
        collect_methods();
        DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &battle_thread_, 0, FALSE,
                        DUPLICATE_SAME_ACCESS);
        sampler_ = std::thread([this] { run(); });
    }
    ~ApplyProfiler() { stop(); }
    ApplyProfiler(const ApplyProfiler&) = delete;
    ApplyProfiler& operator=(const ApplyProfiler&) = delete;

    // Around ApplyCommand: only that time is sampled.
    void enter() { applying_.store(true, std::memory_order_release); }
    void leave() { applying_.store(false, std::memory_order_release); }

    std::string json() {
        stop();
        std::map<std::uint32_t, std::uint32_t> self, inclusive;
        std::uint32_t outside = 0;
        for (const Sample& sample : samples_) {
            if (sample.frames.empty()) continue;
            const std::uint32_t leaf = sample.frames.front();
            if (leaf == kOutside) ++outside;
            ++self[leaf];
            std::unordered_set<std::uint32_t> seen;
            for (std::uint32_t frame : sample.frames)
                if (frame != kOutside && seen.insert(frame).second) ++inclusive[frame];
        }
        auto top = [&](const std::map<std::uint32_t, std::uint32_t>& counts, std::size_t limit) {
            std::vector<std::pair<std::uint32_t, std::uint32_t>> rows(counts.begin(), counts.end());
            std::sort(rows.begin(), rows.end(), [](const auto& a, const auto& b) { return a.second > b.second; });
            if (rows.size() > limit) rows.resize(limit);
            std::ostringstream out;
            out << '[';
            for (std::size_t i = 0; i < rows.size(); ++i)
                out << (i ? "," : "") << "[\"" << name(rows[i].first) << "\"," << rows[i].second << ']';
            out << ']';
            return out.str();
        };
        std::ostringstream out;
        out << "{\"samples\":" << samples_.size() << ",\"methods\":" << methods_.size()
            << ",\"outsideEngine\":" << outside << ",\"self\":" << top(self, 70)
            << ",\"inclusive\":" << top(inclusive, 140) << '}';
        return out.str();
    }

private:
    struct Method { std::uintptr_t start; std::string name; };
    struct Sample { std::vector<std::uint32_t> frames; };
    static constexpr std::uint32_t kOutside = 0xFFFFFFFFu;  // code in another module
    static constexpr std::uint32_t kRuntime = 0xFFFFFFFEu;  // engine code without a method
    static constexpr std::size_t kStackBytes = 24 * 1024;

    void collect_methods() {
        void* domain = model_.api<void* (*)()>("il2cpp_domain_get")();
        std::size_t count = 0;
        auto assemblies = model_.api<void** (*)(void*, std::size_t*)>("il2cpp_domain_get_assemblies")(domain, &count);
        auto image_of = model_.api<void* (*)(void*)>("il2cpp_assembly_get_image");
        auto class_count = model_.api<std::size_t (*)(void*)>("il2cpp_image_get_class_count");
        auto class_at = model_.api<void* (*)(void*, std::size_t)>("il2cpp_image_get_class");
        auto methods_of = model_.api<void* (*)(void*, void**)>("il2cpp_class_get_methods");
        auto method_name = model_.api<const char* (*)(void*)>("il2cpp_method_get_name");
        auto class_name = model_.api<const char* (*)(void*)>("il2cpp_class_get_name");
        for (std::size_t a = 0; a < count; ++a) {
            void* image = image_of(assemblies[a]);
            const std::size_t classes = image ? class_count(image) : 0;
            for (std::size_t c = 0; c < classes; ++c) {
                void* klass = class_at(image, c);
                if (!klass) continue;
                const char* owner = class_name(klass);
                void* iterator = nullptr;
                while (void* method = methods_of(klass, &iterator)) {
                    // MethodInfo begins with the method's code pointer.
                    const auto start = *reinterpret_cast<std::uintptr_t*>(method);
                    if (start < base_ || start >= end_) continue;
                    const char* label = method_name(method);
                    methods_.push_back({start, std::string(owner ? owner : "?") + "." + (label ? label : "?")});
                }
            }
        }
        std::sort(methods_.begin(), methods_.end(), [](const Method& a, const Method& b) { return a.start < b.start; });
    }

    std::uint32_t lookup(std::uintptr_t address) const {
        if (address < base_ || address >= end_) return kOutside;
        auto after = std::upper_bound(methods_.begin(), methods_.end(), address,
                                      [](std::uintptr_t value, const Method& method) { return value < method.start; });
        if (after == methods_.begin()) return kRuntime;
        const auto index = static_cast<std::uint32_t>(std::distance(methods_.begin(), after) - 1);
        // Far past the method's start: code of something without a method.
        return address - methods_[index].start > 0x8000 ? kRuntime : index;
    }

    std::string name(std::uint32_t frame) const {
        if (frame == kOutside) return "[other module]";
        if (frame == kRuntime) return "[runtime]";
        std::string text = methods_[frame].name;
        for (char& c : text)
            if (c == '"' || c == '\\' || static_cast<unsigned char>(c) < 32) c = '_';
        return text;
    }

    void run() {
        timeBeginPeriod(1);
        std::vector<std::uintptr_t> stack(kStackBytes / sizeof(std::uintptr_t));
        while (!stopping_.load(std::memory_order_acquire)) {
            Sleep(1);
            if (!applying_.load(std::memory_order_acquire)) continue;
            if (SuspendThread(battle_thread_) == static_cast<DWORD>(-1)) continue;
            CONTEXT context{};
            context.ContextFlags = CONTEXT_CONTROL;
            std::size_t words = 0;
            const bool read = applying_.load(std::memory_order_acquire) && GetThreadContext(battle_thread_, &context);
            if (read) {
                MEMORY_BASIC_INFORMATION region{};
                if (VirtualQuery(reinterpret_cast<void*>(context.Rsp), &region, sizeof(region)) &&
                    region.State == MEM_COMMIT) {
                    const auto top = reinterpret_cast<std::uintptr_t>(region.BaseAddress) + region.RegionSize;
                    const std::size_t bytes = std::min<std::size_t>(kStackBytes, top - context.Rsp);
                    words = bytes / sizeof(std::uintptr_t);
                    std::memcpy(stack.data(), reinterpret_cast<void*>(context.Rsp), words * sizeof(std::uintptr_t));
                }
            }
            ResumeThread(battle_thread_);
            if (!read) continue;
            Sample sample;
            sample.frames.push_back(lookup(context.Rip));
            for (std::size_t i = 0; i < words; ++i) {
                const std::uint32_t frame = lookup(stack[i]);
                if (frame != kOutside && frame != kRuntime) sample.frames.push_back(frame);
            }
            samples_.push_back(std::move(sample));
        }
        timeEndPeriod(1);
    }

    void stop() {
        if (!sampler_.joinable()) return;
        stopping_.store(true, std::memory_order_release);
        sampler_.join();
        if (battle_thread_) CloseHandle(battle_thread_);
        battle_thread_ = nullptr;
    }

    const ManagedRuntime& model_;
    std::uintptr_t base_{}, end_{};
    std::vector<Method> methods_;
    std::vector<Sample> samples_;
    HANDLE battle_thread_{};
    std::thread sampler_;
    std::atomic<bool> applying_{false};
    std::atomic<bool> stopping_{false};
};
