#pragma once

#include <windows.h>
#include <cstdint>
#include <cstdio>
#include <string>

// Where an offline battle spends its time, reported with the result
// ("phaseMs"): the decision state, waiting for the policy, building the
// player's or the enemy's command, applying it, trying a move on a copy,
// the paced collections (gc_pacing.hpp), and everything else.
struct PhaseTiming {
    enum Phase { kOther, kDecisionState, kPolicyWait, kPlayerCommand, kEnemyAi, kApply, kLookahead, kCollect,
                 kCount };
    std::uint64_t spent[kCount]{};
    std::uint64_t last = now();
    static std::uint64_t now() {
        LARGE_INTEGER counter{};
        QueryPerformanceCounter(&counter);
        return static_cast<std::uint64_t>(counter.QuadPart);
    }
    void lap(Phase phase) {
        const std::uint64_t current = now();
        spent[phase] += current - last;
        last = current;
    }
    std::string json() const {
        LARGE_INTEGER frequency{};
        QueryPerformanceFrequency(&frequency);
        static const char* names[kCount] = {"other", "decisionState", "policyWait", "playerCommand", "enemyAi", "apply",
                                            "lookahead", "collect"};
        std::string result = "{";
        for (int phase = 0; phase < kCount; ++phase) {
            char value[48];
            std::snprintf(value, sizeof(value), "%s\"%s\":%.1f", phase ? "," : "", names[phase],
                          static_cast<double>(spent[phase]) * 1000.0 / static_cast<double>(frequency.QuadPart));
            result += value;
        }
        return result + "}";
    }
};

#include <windows.h>

#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

// Line channel between the isolated worker and the external policy process.
// The handles are anonymous-pipe ends inherited from the launcher; the worker
// never opens files, pipes or processes by name.
struct PolicyReply {
    bool command{};
    // Simulation only: the policy has no action for this window, so the
    // original engine AI plays it (reported as such, never silently).
    bool automatic{};
    // Not an answer yet: the policy asks what happens if the active hero takes
    // this action (a copy of the battle plays on; see chimera_forecast.hpp).
    // It answers the same request after the "probe_result" line.
    bool probe{};
    std::uint64_t sequence{};
    int actor_id{};
    int skill_type_id{};
    int target_id{};
    std::string reason;
};

class PolicyChannel {
public:
    PolicyChannel(HANDLE input, HANDLE output) : input_(input), output_(output) {
        if (!input_ || input_ == INVALID_HANDLE_VALUE || !output_ || output_ == INVALID_HANDLE_VALUE)
            throw std::runtime_error("Policy channel handles are unavailable");
    }

    void send(const std::string& line) {
        if (line.find('\n') != std::string::npos) throw std::runtime_error("Policy request contains a newline");
        write(line + "\n");
    }

    // A worker started ahead of its battle (--await-input) waits here, its runtime and
    // static data loaded, until the policy process has written the battle's input:
    // "input" runs it, "cancel" (or a closed channel) ends the worker.
    bool await_input() {
        const auto line = read_line();
        if (line == "input") return true;
        if (line == "cancel") return false;
        throw std::runtime_error("Awaited input signal is not recognized");
    }

    PolicyReply receive(std::uint64_t expected_sequence) {
        const auto line = read_line();
        std::vector<std::string> fields;
        std::size_t start = 0;
        while (true) {
            const auto end = line.find('\t', start);
            fields.push_back(line.substr(start, end == std::string::npos ? std::string::npos : end - start));
            if (end == std::string::npos) break;
            start = end + 1;
        }
        PolicyReply reply{};
        if (fields.size() == 3 && fields[0] == "stop") {
            reply.sequence = number(fields[1]);
            reply.reason = fields[2].substr(0, 128);
            for (char& c : reply.reason)
                if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == ':')) c = '_';
        } else if (fields.size() == 3 && fields[0] == "auto") {
            reply.automatic = true;
            reply.sequence = number(fields[1]);
            reply.reason = fields[2].substr(0, 128);
            for (char& c : reply.reason)
                if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == ':')) c = '_';
        } else if (fields.size() == 5 && (fields[0] == "command" || fields[0] == "probe")) {
            reply.command = fields[0] == "command";
            reply.probe = fields[0] == "probe";
            reply.sequence = number(fields[1]);
            reply.actor_id = static_cast<int>(number(fields[2]));
            reply.skill_type_id = static_cast<int>(number(fields[3]));
            reply.target_id = static_cast<int>(number(fields[4]));
            if (reply.skill_type_id <= 0) throw std::runtime_error("Policy reply has no skill type");
        } else {
            throw std::runtime_error("Policy reply is not a recognized line");
        }
        if (reply.sequence != expected_sequence) throw std::runtime_error("Policy reply sequence mismatch");
        return reply;
    }

private:
    HANDLE input_;
    HANDLE output_;
    std::string buffer_;

    static std::uint64_t number(const std::string& value) {
        if (value.empty() || value.size() > 12) throw std::runtime_error("Policy reply number is invalid");
        std::uint64_t result = 0;
        for (const char c : value) {
            if (c < '0' || c > '9') throw std::runtime_error("Policy reply number is invalid");
            result = result * 10 + static_cast<std::uint64_t>(c - '0');
        }
        if (result > 0x7fffffffULL) throw std::runtime_error("Policy reply number exceeds bound");
        return result;
    }

    void write(const std::string& data) {
        std::size_t offset = 0;
        while (offset < data.size()) {
            DWORD written = 0;
            const DWORD chunk = static_cast<DWORD>((std::min)(data.size() - offset, std::size_t(1) << 20));
            if (!WriteFile(output_, data.data() + offset, chunk, &written, nullptr) || !written)
                throw std::runtime_error("Policy channel write failed");
            offset += written;
        }
    }

    std::string read_line() {
        constexpr std::size_t max_line = 4096;
        while (true) {
            const auto end = buffer_.find('\n');
            if (end != std::string::npos) {
                std::string line = buffer_.substr(0, end);
                buffer_.erase(0, end + 1);
                if (!line.empty() && line.back() == '\r') line.pop_back();
                return line;
            }
            if (buffer_.size() > max_line) throw std::runtime_error("Policy reply exceeds line bound");
            char chunk[512];
            DWORD read = 0;
            if (!ReadFile(input_, chunk, sizeof(chunk), &read, nullptr) || !read)
                throw std::runtime_error("Policy channel closed");
            buffer_.append(chunk, read);
        }
    }
};
