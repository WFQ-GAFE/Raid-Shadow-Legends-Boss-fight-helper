#pragma once

// Included after managed_items and dictionary_slots. Only the current account's
// bracket is relevant. Never substitute the global leaderboard or a sample bracket.
namespace tournament {
inline void* field(const ManagedRuntime& model, void* object, const char* name) {
    return object && model.has_field(object, name) ? model.get<void*>(object, name) : nullptr;
}

inline std::string kind_name(const ManagedRuntime& model, int kind) {
    auto* klass = static_cast<Il2CppClass*>(model.klass("SharedModel.Meta.GlobalEvents.Entities", "TournamentKindId"));
    return enum_member_name(klass, kind);
}

inline std::string prize(const ManagedRuntime& model, void* value) {
    if (!value) return "[]";
    std::ostringstream out;
    out << '[';
    bool first = true;
    auto item = [&](const char* category, int id, double quantity, const std::string& label = "") {
        if (!(quantity > 0 && quantity < 1e16)) return;
        out << (first ? "" : ",") << "{\"category\":\"" << category << "\",\"id\":" << id
            << ",\"quantity\":" << std::setprecision(15) << quantity
            << ",\"label\":\"" << json_escape(label) << "\"}";
        first = false;
    };
    void* resources = field(model, value, "Resources");
    for (const auto& [id, slot] : dictionary_slots(model, field(model, resources, "RawValues"), 128)) {
        double amount = 0;
        std::memcpy(&amount, slot, sizeof(amount));
        item("resource", id, amount, enum_member_name(g_resource_type_id_class, id));
    }
    for (const auto& [name, category] : {std::pair{"BlackMarketItems", "item"}, std::pair{"HeroParts", "fragments"},
                                        std::pair{"HeroPartsChest", "fragmentChest"}}) {
        for (const auto& [id, slot] : dictionary_slots(model, field(model, value, name), 128)) {
            int amount = 0;
            std::memcpy(&amount, slot, sizeof(amount));
            std::string label;
            if (std::strcmp(name, "BlackMarketItems") == 0) {
                auto* klass = static_cast<Il2CppClass*>(model.klass("SharedModel.Meta.BlackMarket", "BlackMarketItemId"));
                label = enum_member_name(klass, id);
            }
            item(category, id, amount, label);
        }
    }
    for (void* hero : managed_items(model, field(model, value, "Heroes"), 32))
        if (hero) item("hero", model.get<int>(hero, "HeroTypeId"), model.get<int>(hero, "Count"));
    for (const char* name : {"Artifacts", "HeroSouls", "Effects", "Relics", "RelicStones", "HeroSkins",
                             "Avatars", "Frames", "Badges", "Backgrounds", "RandomRelicStonesPrizes", "RelicStonesBoxes"}) {
        // List<T> can also contain value types. Read only its count.
        void* list = field(model, value, name);
        if (list && model.has_field(list, "_size")) item(name, 0, model.get<int>(list, "_size"));
    }
    bool present = false;
    int drops = 0;
    if (read_nullable_int_field(value, "ArtifactDropCount", present, drops) && present)
        item("artifactDrops", 0, drops);
    out << ']';
    return out.str();
}

inline std::string rewards(const ManagedRuntime& model, void* reward, void* solo_state = nullptr) {
    std::ostringstream out;
    const auto taken = solo_state ? read_int_list(field(model, solo_state, "GlobalEventTakenRewardIds")) : IntListItems{};
    out << "{\"milestones\":[";
    bool first = true;
    for (void* row : managed_items(model, field(model, reward, "ProgressionReward"), 256)) {
        if (!row) continue;
        const bool claimed = model.get<bool>(row, "Taken") || (taken.valid &&
            std::find(taken.values.begin(), taken.values.begin() + taken.count, model.get<int>(row, "Id"))
            != taken.values.begin() + taken.count);
        out << (first ? "" : ",") << "{\"points\":" << model.get<int>(row, "Points")
            << ",\"taken\":" << (claimed ? "true" : "false")
            << ",\"items\":" << prize(model, field(model, row, "Prize")) << '}';
        first = false;
    }
    out << "],\"positions\":[";
    if (solo_state) return out.str() + "]}";
    auto standard = managed_items(model, field(model, reward, "PositionRewards"), 256);
    auto special = managed_items(model, field(model, reward, "PositionSpecialRewards"), 256);
    for (std::size_t i = 0; i < (std::max)(standard.size(), special.size()); ++i) {
        out << (i ? "," : "") << "{\"rank\":" << i + 1;
        if (i < standard.size() && standard[i]) out << ",\"items\":" << prize(model, standard[i]);
        if (i < special.size() && special[i])
            out << ",\"required\":" << model.get<int>(special[i], "RequiredPoints")
                << ",\"special\":" << prize(model, field(model, special[i], "Reward"));
        out << '}';
    }
    out << "]}";
    return out.str();
}

// A solo event has no leaderboard. Its per-account total can also be present
// when the event has no ByPoints objective (for example a currency event).
inline std::string solo_json(const ManagedRuntime& model, void* state, void* info,
                             const std::unordered_map<int, int>& by_state) {
    void* condition = nullptr;
    for (void* completion : managed_items(model, field(model, state, "Completions"), 50)) {
        condition = field(model, completion, "BySoloEvent");
        if (condition) break;
    }
    const int quest = model.get<int>(state, "QuestId");
    auto found = by_state.find(quest);
    bool present = false;
    int points = 0;
    read_nullable_int_field(state, "TotalPoints", present, points);
    if (!present && found != by_state.end()) {
        points = found->second;
        present = true;
    } else if (!present) {
        if (auto* counter = field(model, condition, "ByPoints")) {
            points = model.get<int>(counter, "CountCollected");
            present = true;
        } else if (auto* progress = field(model, condition, "EventsProgress")) {
            const auto entries = managed_items(model, progress, 4096);
            std::int64_t sum = 0;
            for (void* entry : entries)
                if (entry) sum += model.get<int>(entry, "Points");
            if (!entries.empty() && entries.size() < 4096 && sum >= 0 && sum <= INT_MAX) {
                points = static_cast<int>(sum);
                present = true;
            }
        }
    }
    std::ostringstream out;
    out << "{\"solo\":true";
    if (present && points >= 0) out << ",\"points\":" << points;
    try {
        void* reward = field(model, info, "Reward");
        int index = 0;
        bool has_index = false;
        if (condition && read_nullable_int_field(condition, "BracketIndex", has_index, index) && has_index && index >= 0) {
            const auto brackets = managed_items(model, field(model, info, "Brackets"), 256);
            if (static_cast<std::size_t>(index) < brackets.size() &&
                field(model, brackets[index], "ProgressionReward")) reward = brackets[index];
        }
        if (reward) {
            const auto details = rewards(model, reward, state);
            out << ",\"rewards\":" << details;
        }
    } catch (const std::exception&) {
        out << ",\"rewardsUnavailable\":true";
    }
    out << '}';
    return out.str();
}

inline std::string rating_json(const ManagedRuntime& model, void* rating) {
    std::ostringstream out;
    out << "{\"points\":" << model.get<std::int64_t>(rating, "Points");
    if (model.has_field(rating, "Position")) {
        const auto raw = model.get<std::array<unsigned char, 16>>(rating, "Position");
        std::int64_t rank = 0;
        std::memcpy(&rank, raw.data() + 8, sizeof(rank));
        if (raw[0] && rank > 0) out << ",\"rank\":" << rank;
    }
    if (model.has_field(rating, "TournamentKindId"))
        out << ",\"kind\":\"" << json_escape(kind_name(model, model.get<int>(rating, "TournamentKindId"))) << '"';
    if (void* reward = field(model, rating, "Reward")) {
        try {
            const auto details = rewards(model, reward);
            out << ",\"rewards\":" << details;
        } catch (const std::exception&) {
            out << ",\"rewardsUnavailable\":true";
        }
    }
    out << '}';
    return out.str();
}
} // namespace tournament
