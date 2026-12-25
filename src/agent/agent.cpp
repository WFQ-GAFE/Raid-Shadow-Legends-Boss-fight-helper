#include "il2cpp_api.hpp"
#include "shared_json_payload.hpp"
#include "result_confirmation.hpp"
#include "event_history.hpp"
#include "battle_random_observation.hpp"
#include "managed_capture_roots.hpp"
#include "../offline_runtime/managed_runtime.hpp"

#include <Windows.h>
#include <MinHook.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <climits>
#include <cstddef>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <iomanip>
#include <map>
#include <sstream>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

constexpr UINT_PTR kDecisionCaptureTimerId = 0x5243;
constexpr UINT_PTR kSelectionCaptureTimerId = 0x5244;
constexpr UINT_PTR kAccountRefreshTimerId = 0x5245;
constexpr UINT kSelectionCaptureIntervalMs = 500;
constexpr UINT kAccountRefreshIntervalMs = 1000;

struct ClassLocation {
    Il2CppClass* klass{};
    std::string image;
    std::string name_space;
};

struct MethodLocation {
    const MethodInfo* method{};
    std::uint32_t parameter_count{};
    std::string declaring_class;
};

using InstanceVoidMethod = void(__fastcall*)(void*, const MethodInfo*);
using InstanceIntVoidMethod = void(__fastcall*)(void*, std::int32_t, const MethodInfo*);
using InstancePointerVoidMethod = void(__fastcall*)(void*, void*, const MethodInfo*);
using InstanceTwoIntVoidMethod =
    void(__fastcall*)(void*, std::int32_t, std::int32_t, const MethodInfo*);
using InstancePointerReturnPointerMethod =
    void*(__fastcall*)(void*, void*, const MethodInfo*);
using InstanceIntGetter = std::int32_t(__fastcall*)(void*, const MethodInfo*);
using InstanceBoolGetter = bool(__fastcall*)(void*, const MethodInfo*);
using InstanceInt64Getter = std::int64_t(__fastcall*)(void*, const MethodInfo*);
using InstanceInt64IntVoidMethod = void(__fastcall*)(
    void*, std::int64_t, std::int32_t, const MethodInfo*);

constexpr std::uint32_t kCommandMagic = 0x5243484D;  // RCHM
constexpr std::uint32_t kCommandVersion = 4;
constexpr std::uint32_t kCommandFlagExecute = 1;

constexpr std::uint32_t kSharedStateMagic = 0x52434950;  // RCIP
constexpr std::uint32_t kSharedStateVersion = 7;
constexpr std::uint64_t kAgentBuildId = 2026122301ULL;
constexpr LONG kAgentStateInitializing = 1;
constexpr LONG kAgentStateReady = 2;
constexpr LONG kAgentStateFailed = 3;
constexpr LONG kAgentStateShuttingDown = 4;

template <std::size_t Capacity>
struct alignas(8) SharedJsonSlot {
    volatile LONG64 sequence{};
    std::uint32_t length{};
    std::uint32_t reserved{};
    char data[Capacity]{};
};

using AccountJsonSlot = SharedJsonSlot<4096>;
using DecisionJsonSlot = SharedJsonSlot<262144>;
using AckJsonSlot = SharedJsonSlot<4096>;
using LifecycleJsonSlot = SharedJsonSlot<16384>;
using BattleLedgerJsonSlot = SharedJsonSlot<65536>;
using RotationCatalogJsonSlot = SharedJsonSlot<262144>;
using DiagnosticJsonSlot = SharedJsonSlot<8192>;
using ReplayInputJsonSlot = SharedJsonSlot<2097152>;
using TeamPreviewJsonSlot = SharedJsonSlot<524288>;
using AccountBonusesJsonSlot = SharedJsonSlot<65536>;
using TeamDataJsonSlot = SharedJsonSlot<524288>;

struct alignas(8) AgentSharedState {
    std::uint32_t magic{};
    std::uint32_t shared_state_version{};
    std::uint32_t struct_size{};
    std::uint32_t pid{};
    std::uint64_t build_id{};
    std::uint64_t instance_id{};
    std::uint32_t command_version{};
    volatile LONG ready_state{};
    volatile LONG hooks_ready{};
    std::uint32_t reserved{};
    AccountJsonSlot account{};
    DecisionJsonSlot decision{};
    AckJsonSlot acknowledgement{};
    LifecycleJsonSlot lifecycle{};
    BattleLedgerJsonSlot battle_ledger{};
    RotationCatalogJsonSlot rotation_catalog{};
    DiagnosticJsonSlot diagnostic{};
    ReplayInputJsonSlot replay_input{};
    TeamPreviewJsonSlot team_preview{};
    AccountBonusesJsonSlot account_bonuses{};
    TeamDataJsonSlot team_data{};
};

static_assert(offsetof(AgentSharedState, account) == 48);
static_assert(sizeof(AccountJsonSlot) == 4112);
static_assert(sizeof(DecisionJsonSlot) == 262160);
static_assert(sizeof(AckJsonSlot) == 4112);
static_assert(sizeof(LifecycleJsonSlot) == 16400);
static_assert(sizeof(BattleLedgerJsonSlot) == 65552);
static_assert(sizeof(RotationCatalogJsonSlot) == 262160);
static_assert(sizeof(DiagnosticJsonSlot) == 8208);
static_assert(sizeof(ReplayInputJsonSlot) == 2097168);
static_assert(sizeof(TeamPreviewJsonSlot) == 524304);
static_assert(sizeof(AccountBonusesJsonSlot) == 65552);
static_assert(sizeof(TeamDataJsonSlot) == 524304);
static_assert(sizeof(AgentSharedState) == 3834080);

constexpr std::uint32_t kControlMagic = 0x5243544C;  // RCTL
constexpr std::uint32_t kControlVersion = 1;
constexpr std::uint32_t kControlBeginTakeover = 1;
constexpr std::uint32_t kControlEndTakeover = 2;
constexpr std::uint32_t kControlFlagExpectedUser = 1U;
constexpr std::uint32_t kControlFlagBossModeExplicit = 2U;
constexpr std::uint32_t kControlFlagBossModeHydra = 4U;

constexpr LONG kTakeoverBossModeUnknown = 0;
constexpr LONG kTakeoverBossModeChimera = 1;
constexpr LONG kTakeoverBossModeHydra = 2;

struct TakeoverControlRequest {
    std::uint32_t magic{};
    std::uint32_t version{};
    std::uint64_t session_id{};
    std::uint32_t action{};
    std::uint32_t flags{};
    std::uint32_t nonce{};
    std::uint32_t reserved{};
};

static_assert(sizeof(TakeoverControlRequest) == 32);

constexpr std::uint32_t kLifecycleCommandMagic = 0x52434C43;  // RCLC
constexpr std::uint32_t kLifecycleCommandVersion = 2;
constexpr std::uint32_t kLifecycleStartBattle = 1;
constexpr std::uint32_t kLifecycleFreeRegroup = 2;
constexpr std::uint32_t kLifecyclePrepareFreeRegroup = 3;
constexpr std::uint32_t kLifecycleRefreshTeamSelection = 4;
constexpr std::uint32_t kLifecycleSelectHeroes = 5;
constexpr std::uint32_t kLifecycleRestartHydraResult = 6;
constexpr std::uint32_t kLifecycleRestartChimeraResult = 7;

struct LifecycleCommandRequest {
    std::uint32_t magic{};
    std::uint32_t version{};
    std::uint64_t session_id{};
    std::uint64_t context{};
    std::uint32_t action{};
    std::uint32_t flags{};
    std::uint32_t nonce{};
    std::uint32_t reserved{};
    std::array<std::int32_t, 5> hero_ids{};
    std::uint32_t hero_count{};
};

static_assert(sizeof(LifecycleCommandRequest) == 64);

struct QueueCommandRequest {
    std::uint32_t magic{};
    std::uint32_t version{};
    std::uint64_t session_id{};
    std::uint64_t context{};
    std::uint64_t generator{};
    std::uint64_t mode{};
    std::uint64_t skill_data{};
    std::int32_t target_id{};
    std::int32_t skill_id{};
    std::int32_t verified_skill_type_id{};
    std::int32_t expected_area_id{INT_MIN};
    std::int32_t expected_region_id{INT_MIN};
    std::int32_t expected_round{INT_MIN};
    std::int32_t expected_turn{INT_MIN};
    std::int32_t expected_player_turn_count{INT_MIN};
    std::int32_t expected_active_hero_id{INT_MIN};
    std::int32_t expected_active_hero_turn_count{INT_MIN};
    std::int32_t expected_active_hero_form_index{INT_MIN};
    std::uint32_t flags{};
    std::uint32_t nonce{};
};

static_assert(sizeof(QueueCommandRequest) == 104);

Il2CppApi g_api{};

// Detours running on any thread, and agent window procedure frames on the game
// thread: the agent frees its code only when both are back to zero (see
// RaidChimeraAgentUnload).
std::atomic<long> g_hook_calls{};
std::atomic<long> g_window_proc_depth{};
struct HookCallScope {
    HookCallScope() { g_hook_calls.fetch_add(1, std::memory_order_acq_rel); }
    ~HookCallScope() { g_hook_calls.fetch_sub(1, std::memory_order_acq_rel); }
    HookCallScope(const HookCallScope&) = delete;
    HookCallScope& operator=(const HookCallScope&) = delete;
};

std::uintptr_t capture_root_new(void* object) {
    __try {
        return g_api.gchandle_new ? g_api.gchandle_new(object, false) : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

void* capture_root_target(std::uintptr_t handle) {
    __try {
        return g_api.gchandle_get_target ? g_api.gchandle_get_target(handle) : nullptr;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return nullptr;
    }
}

void capture_root_free(std::uintptr_t handle) {
    __try {
        if (g_api.gchandle_free) g_api.gchandle_free(handle);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
    }
}

raid::capture::RootApi capture_root_api() {
    return g_api.gchandle_new && g_api.gchandle_get_target && g_api.gchandle_free
        ? raid::capture::RootApi{capture_root_new, capture_root_target, capture_root_free}
        : raid::capture::RootApi{};
}

bool retain_capture_object(void* object) {
    return raid::capture::ScopedManagedRoots::keep_current(object);
}
std::atomic<void*> g_battle_context{};
std::atomic<void*> g_command_generator{};
std::atomic<void*> g_battle_processor{};
std::atomic<bool> g_hooks_installed{};
InstanceVoidMethod g_original_on_enabled{};
InstanceVoidMethod g_original_on_disabled{};
InstanceVoidMethod g_original_request_command{};
InstanceIntVoidMethod g_original_select_skill{};
InstanceIntVoidMethod g_original_select_target{};
InstancePointerVoidMethod g_original_mode_select_skill{};
InstancePointerVoidMethod g_original_push_active_skill_data{};
InstanceVoidMethod g_original_battle_hud_pause_click{};
InstanceIntVoidMethod g_original_context_select_target{};
InstanceTwoIntVoidMethod g_original_create_manual_command{};
InstancePointerReturnPointerMethod g_original_get_acceptable_targets{};
const MethodInfo* g_create_manual_method{};
const MethodInfo* g_area_type_method{};
const MethodInfo* g_region_type_method{};
const MethodInfo* g_chimera_enabled_method{};
const MethodInfo* g_enemy_boss_current_method{};
const MethodInfo* g_acceptable_targets_method{};
InstanceIntGetter g_get_area_type{};
InstanceIntGetter g_get_region_type{};
InstanceBoolGetter g_get_chimera_enabled{};
InstanceBoolGetter g_get_enemy_boss_current{};
std::atomic<void*> g_localizer{};
FieldInfo* g_localizer_static_field{};
const MethodInfo* g_localize_method{};
std::atomic<void*> g_static_data{};
std::array<std::string, 7> g_chimera_catalog_by_difficulty{};
std::string g_chimera_rotation_identity_json{};
std::string g_chimera_rotation_fingerprint{};
SRWLOCK g_chimera_catalog_lock = SRWLOCK_INIT;
const MethodInfo* g_shared_model_utc_now_method{};
const MethodInfo* g_chimera_settings_method{};
const MethodInfo* g_chimera_prize_offset_method{};
const MethodInfo* g_chimera_dynamic_data_method{};
Il2CppClass* g_alliance_chimera_difficulty_class{};
Il2CppClass* g_effect_kind_id_class{};
Il2CppClass* g_chimera_form_class{};
Il2CppClass* g_chimera_challenge_part_class{};
Il2CppClass* g_chimera_challenge_difficulty_class{};
Il2CppClass* g_status_effect_type_id_class{};
Il2CppClass* g_flexible_reward_type_class{};
Il2CppClass* g_resource_type_id_class{};
std::atomic<void*> g_battle_mode{};
std::atomic<void*> g_battle_hud_context{};
std::atomic<void*> g_selection_context{};
std::atomic<void*> g_result_context{};
std::array<void*, 32> g_active_skill_data{};
std::size_t g_active_skill_data_count{};
std::atomic<std::int32_t> g_skill_catalog_active_hero_id{INT_MIN};
std::atomic<std::int32_t> g_skill_catalog_active_hero_type_id{INT_MIN};
std::atomic<std::int32_t> g_skill_catalog_active_hero_turn_count{INT_MIN};
std::atomic<std::int32_t> g_skill_catalog_active_hero_form_index{INT_MIN};
std::atomic<std::int32_t> g_skill_catalog_active_hero_skills_update_counter{
    INT_MIN};
std::atomic<std::int64_t> g_last_chimera_damage{};
std::atomic<std::int64_t> g_last_chimera_competition_points{};
SRWLOCK g_active_skill_lock = SRWLOCK_INIT;
std::atomic<std::uint64_t> g_state_sequence{};

struct HydraDamageObservation {
    void* hero{};
    std::int64_t raw_damage{};
};

// Hydra creates a new battle actor whenever a head respawns.  These maps must
// grow with the battle rather than silently stop at an arbitrary number of
// historical heads; otherwise long battles lose both target and damage data.
std::unordered_map<std::int32_t, HydraDamageObservation>
    g_hydra_damage_observations{};
double g_hydra_accumulated_damage{};
std::unordered_map<std::int32_t, std::int64_t>
    g_hydra_ui_damage_observations{};
std::int64_t g_hydra_ui_total_damage{};
bool g_hydra_ui_damage_valid{};
void* g_hydra_damage_battle_context{};
SRWLOCK g_hydra_damage_lock = SRWLOCK_INIT;

void reset_hydra_damage_tracker(void* battle_context = nullptr) {
    AcquireSRWLockExclusive(&g_hydra_damage_lock);
    g_hydra_damage_observations.clear();
    g_hydra_accumulated_damage = 0;
    g_hydra_ui_damage_observations.clear();
    g_hydra_ui_total_damage = 0;
    g_hydra_ui_damage_valid = false;
    g_hydra_damage_battle_context = battle_context;
    ReleaseSRWLockExclusive(&g_hydra_damage_lock);
}

void observe_hydra_ui_damage(std::int32_t head_id, std::int64_t damage) {
    if (head_id < 0 || damage < 0) {
        return;
    }
    AcquireSRWLockExclusive(&g_hydra_damage_lock);
    try {
        std::int64_t& observed_damage =
            g_hydra_ui_damage_observations[head_id];
        if (damage > observed_damage) {
            const std::int64_t delta = damage - observed_damage;
            if (g_hydra_ui_total_damage <= LLONG_MAX - delta) {
                g_hydra_ui_total_damage += delta;
            }
            observed_damage = damage;
        }
        g_hydra_ui_damage_valid = true;
    } catch (...) {
        // Keep the previous valid total if allocation ever fails in-process.
    }
    ReleaseSRWLockExclusive(&g_hydra_damage_lock);
}

bool read_hydra_ui_damage(std::int64_t* total, std::size_t* head_count) {
    if (!total || !head_count) {
        return false;
    }
    AcquireSRWLockShared(&g_hydra_damage_lock);
    const bool valid = g_hydra_ui_damage_valid;
    *total = g_hydra_ui_total_damage;
    *head_count = valid ? g_hydra_ui_damage_observations.size() : 0;
    ReleaseSRWLockShared(&g_hydra_damage_lock);
    return valid;
}

// raw_damage counts in units of `unit` (1: whole HP; 2^32: Fixed raw).
double observe_hydra_damage(void* battle_context, std::int32_t actor_id,
                            void* hero, std::int64_t raw_damage, double unit) {
    if (!battle_context || !hero || actor_id < 0 || raw_damage < 0) {
        return -1.0;
    }
    AcquireSRWLockExclusive(&g_hydra_damage_lock);
    if (g_hydra_damage_battle_context != battle_context) {
        g_hydra_damage_observations.clear();
        g_hydra_accumulated_damage = 0;
        g_hydra_damage_battle_context = battle_context;
    }

    try {
        HydraDamageObservation& observation =
            g_hydra_damage_observations[actor_id];
        if (observation.hero != hero) {
            observation.hero = hero;
            observation.raw_damage = 0;
        }
        const std::int64_t delta = raw_damage >= observation.raw_damage
            ? raw_damage - observation.raw_damage
            : raw_damage;
        if (delta > 0) {
            g_hydra_accumulated_damage += static_cast<double>(delta) / unit;
        }
        observation.raw_damage = raw_damage;
    } catch (...) {
        // Return the accumulated value collected so far if allocation fails.
    }
    const double total = g_hydra_accumulated_damage;
    ReleaseSRWLockExclusive(&g_hydra_damage_lock);
    return total;
}

HWND g_game_window{};
WNDPROC g_original_window_proc{};
UINT g_command_message{};
DWORD g_window_thread_id{};
std::atomic<bool> g_window_dispatch_installed{};
std::atomic<bool> g_command_pending{};
QueueCommandRequest g_pending_command{};
SRWLOCK g_command_lock = SRWLOCK_INIT;

// Read-only account bonus request from the tool: the current account's academy,
// building and area bonuses for up to eight of its heroes, answered on the game
// thread into the account_bonuses slot (see capture_account_bonuses).
constexpr std::uint32_t kBonusRequestMagic = 0x52434252;  // RCBR
constexpr std::uint32_t kBonusRequestVersion = 2;
constexpr std::size_t kBonusRequestHeroes = 8;
// BonusRequest.kind (low byte), plus the boss of a team request.
constexpr std::uint32_t kRequestBonusesByHero = 0;      // account bonuses, ids are hero ids
constexpr std::uint32_t kRequestBonusesByType = 1;      // account bonuses, ids are hero type ids
constexpr std::uint32_t kRequestTeamData = 2;           // team data of these hero ids (team_data slot)
constexpr std::uint32_t kRequestRoster = 3;             // the account's champion list (team_data slot)
constexpr std::uint32_t kRequestSkillTypes = 4;         // static skills by skill type id (team_data slot)
constexpr std::uint32_t kRequestQuests = 5;             // the account's periodic and advanced quests (team_data slot)
constexpr std::uint32_t kRequestClaimQuests = 6;        // claim every ready quest reward, as "claim all" (team_data slot)
constexpr std::uint32_t kRequestPveStages = 7;          // campaign and dungeon stage records (team_data slot)
constexpr std::uint32_t kRequestPveOpen = 8;            // open a passed stage's team selection (team_data slot)
constexpr std::uint32_t kRequestPveStart = 9;           // start it N times with the dialog's team (team_data slot)
constexpr std::uint32_t kRequestArenaState = 10;        // an arena's opponent list, tokens, refresh (team_data slot)
constexpr std::uint32_t kRequestArenaOpen = 11;         // open an arena opponent's team selection (team_data slot)
constexpr std::uint32_t kRequestArenaStart = 12;        // start that arena battle with the dialog's team (team_data slot)
constexpr std::uint32_t kRequestArenaRefresh = 13;      // an arena's free opponent refresh (team_data slot)
constexpr std::uint32_t kRequestArenaUi = 14;           // a step on the arena screens: result continue, list (team_data slot)
constexpr std::uint32_t kRequestUiState = 15;           // which screens show, for moving through them (team_data slot)
constexpr std::uint32_t kRequestUiPress = 16;           // one button on a screen, as a click (team_data slot)
constexpr std::uint32_t kRequestUiProbe = 17;           // what a screen offers: commands, values, children (team_data slot)
constexpr std::uint32_t kRequestUiPoke = 18;            // one command found by a probe, as a click (team_data slot)
constexpr std::uint32_t kRequestUiSet = 19;             // a checkbox found by a probe, ticked or unticked (team_data slot)
constexpr std::uint32_t kRequestGlobalEvents = 20;      // solo events and tournaments with their dates (team_data slot)
constexpr std::uint32_t kRequestNetState = 21;          // the server command queue: current and pending commands (team_data slot)
constexpr std::uint32_t kRequestNetRetry = 22;          // resend a failed battle finish command, as the error box's retry (team_data slot)
constexpr std::size_t kMaxRosterHeroes = 20000;
constexpr std::uint32_t kRequestHydra = 0x100;
struct BonusRequest {
    std::uint32_t magic;
    std::uint32_t version;
    std::uint64_t nonce;
    std::uint32_t count;
    std::int32_t hero_ids[kBonusRequestHeroes];
    std::uint32_t kind;
};
static_assert(sizeof(BonusRequest) == 56);
std::atomic<bool> g_bonus_pending{};
std::atomic<bool> g_bonus_processing{};
BonusRequest g_pending_bonus{};
SRWLOCK g_bonus_lock = SRWLOCK_INIT;
void capture_account_bonuses(const BonusRequest& request);
void capture_team_data(const BonusRequest& request);
void capture_roster(const BonusRequest& request);
void capture_skill_types(const BonusRequest& request);
void capture_quests(const BonusRequest& request);
void claim_quests(const BonusRequest& request);
void capture_pve_stages(const BonusRequest& request);
void open_pve_selection(const BonusRequest& request);
void start_pve_battle(const BonusRequest& request);
void capture_arena_state(const BonusRequest& request);
void open_arena_selection(const BonusRequest& request);
void start_arena_battle(const BonusRequest& request);
void refresh_arena_opponents(const BonusRequest& request);
void arena_ui_step(const BonusRequest& request);
void capture_ui_state(const BonusRequest& request);
void press_ui(const BonusRequest& request);
void probe_ui(const BonusRequest& request, int mode);
void capture_global_events(const BonusRequest& request);
void capture_net_state(const BonusRequest& request);
std::vector<void*> probe_view_contexts(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots);
std::string battle_activity_json_safe();
std::atomic<bool> g_lifecycle_command_pending{};
LifecycleCommandRequest g_pending_lifecycle_command{};
SRWLOCK g_lifecycle_command_lock = SRWLOCK_INIT;
HANDLE g_shared_state_mapping{};
AgentSharedState* g_shared_state{};
std::atomic<std::uint64_t> g_takeover_session{};
std::atomic<std::uint64_t> g_takeover_user_id{};
std::atomic<LONG> g_takeover_state{};
std::atomic<LONG> g_takeover_boss_mode{};
std::atomic<std::uint64_t> g_takeover_sequence{};
SRWLOCK g_takeover_lock = SRWLOCK_INIT;
std::atomic<LONG> g_internal_action_depth{};
std::atomic<void*> g_app_model_instance{};
const MethodInfo* g_app_model_instance_method{};
const MethodInfo* g_app_model_static_data_method{};
const MethodInfo* g_app_model_read_user_method{};
const MethodInfo* g_user_read_guard_dispose_method{};

bool validate_takeover_account();
bool object_has_class_name(void* object, const char* expected);
void* refresh_app_model_instance();
void log_account_identity(void* app_model_instance);

constexpr LONG kScreenUnknown = 0;
constexpr LONG kScreenTeamSelection = 1;
constexpr LONG kScreenBattle = 2;
constexpr LONG kScreenResult = 3;

struct SelectionSnapshot {
    bool valid{};
    bool filled{};
    bool auto_battle{};
    bool quick_battle{};
    bool hydra{};
    std::int32_t area_id{INT_MIN};
    std::int32_t stage_id{INT_MIN};
    std::array<std::int32_t, 6> hero_ids{};
    std::array<std::int32_t, 6> hero_type_ids{};
    std::size_t hero_count{};
};

SelectionSnapshot g_selection_snapshot{};
SelectionSnapshot g_last_started_selection{};
SRWLOCK g_ui_state_lock = SRWLOCK_INIT;
std::atomic<LONG> g_screen_state{kScreenUnknown};
ResultConfirmation g_result_confirmation{};
SRWLOCK g_result_confirmation_lock = SRWLOCK_INIT;
std::array<InstanceVoidMethod, 4> g_original_result_ui{};
std::array<std::atomic<bool>, 2> g_result_ui_ready{};
EventHistory g_lifecycle_history; // protected by g_takeover_lock
std::string g_terminal_battle_json = "{}"; // protected by g_result_confirmation_lock
std::atomic<std::uint64_t> g_ignored_result_generation{};

ResultConfirmation result_confirmation_snapshot() {
    AcquireSRWLockShared(&g_result_confirmation_lock);
    const auto snapshot = g_result_confirmation;
    ReleaseSRWLockShared(&g_result_confirmation_lock);
    return snapshot;
}

void begin_result_battle_generation() {
    AcquireSRWLockExclusive(&g_result_confirmation_lock);
    g_result_confirmation.begin_battle();
    g_terminal_battle_json = "{}";
    ReleaseSRWLockExclusive(&g_result_confirmation_lock);
}

void refresh_result_battle_completion();
bool confirmed_result_for_restart(void* context) {
    refresh_result_battle_completion();
    return result_confirmation_snapshot().permits_restart(
        reinterpret_cast<std::uintptr_t>(context));
}
std::atomic<void*> g_selection_user{};

InstanceVoidMethod g_original_selection_on_enabled{};
InstanceVoidMethod g_original_selection_on_disabled{};
InstancePointerVoidMethod g_original_selection_refresh{};
InstanceVoidMethod g_original_selection_start_battle_click{};
InstanceVoidMethod g_original_hydra_selection_on_enabled{};
InstanceVoidMethod g_original_hydra_selection_on_disabled{};
InstancePointerVoidMethod g_original_hydra_selection_refresh{};
InstanceVoidMethod g_original_hydra_selection_start_battle_click{};
InstanceVoidMethod g_original_pve_selection_on_enabled{};
// GC handle of the newest plain campaign/dungeon team selection, and how many have opened.
std::atomic<std::uintptr_t> g_pve_selection_root{};
std::atomic<std::uint64_t> g_pve_selection_generation{};
constexpr int kArenaClassic = 1;  // arena requests' ids[0]: Classic Arena
constexpr int kArenaTag = 2;      // Tag Team Arena
// The team selection base class's OnEnabled (Classic Arena has none of its own)
// and Tag Team Arena's own; the newest arena team selection and its arena.
InstanceVoidMethod g_original_selection_base_on_enabled{};
InstanceVoidMethod g_original_arena3x3_selection_on_enabled{};
std::atomic<std::uintptr_t> g_arena_selection_root{};
std::atomic<std::uint64_t> g_arena_selection_generation{};
std::atomic<int> g_arena_selection_mode{};
// The arena screens the daily run steps through like a player: the newest enabled
// instance of each (kept alive by a GC handle) and when it was enabled.
enum UiScreen : int {
    kUiArenaList = 0, kUiTagList, kUiArenaResult, kUiTagResult, kUiTagReward, kUiVillage, kUiBattleMenu,
    kUiArenaMap, kUiDungeonMap, kUiDungeonStages, kUiCampaignMap, kUiCampaignHud, kUiCampaignStages,
    kUiCampaignResult, kUiDungeonResult, kUiAscendResult, kUiPveSelection, kUiDungeonHud, kUiTagDialog,
    kUiArenaHud, kUiVillageMain, kUiPortal, kUiMarket, kUiMessageBox, kUiSummonResult, kUiFwMap, kUiFwHud,
    kUiFwStages, kUiFwResult, kUiFwSelection, kUiShop, kUiTavern, kUiHeroInfo, kUiVaultConfirm, kUiBuySlots,
    kUiMixer, kUiArtifactUpgrade, kUiForge, kUiForgeCraft, kUiPrizeInfo, kUiTowerMap, kUiTowerHud,
    kUiTowerSelection, kUiTowerResult, kUiAutoBattle, kUiBackgroundStatus, kUiAutoBattleRewards,
    kUiBackgroundRewards, kUiScreens};
constexpr const char* kUiScreenClasses[kUiScreens] = {
    "ArenaDialogContext", "Arena3x3BattleTabContext", "BattleFinishArenaDialogContext",
    "BattleFinishArena3x3DialogContext", "BattleFinishArena3x3RewardDialogContext", "VillageHUDContext",
    "BattleModeSelectionDialogContext", "ArenaMapContext", "DungeonsMapContext", "DungeonsDialogContext",
    "MapContext", "MapHUDContext", "StorylineRegionDialogContext", "BattleFinishStorylineDialogContext",
    "BattleFinishDungeonDialogContext", "BattleFinishDoubleAscendDungeonDialogContext",
    "HeroesSelectionPveDialogContext", "DungeonsMapHUDContext", "Arena3x3DialogContext", "ArenaHUDContext",
    "VillageContext", "PortalDialogContext", "MarketContext", "MessageBoxContext", "PortalHeroInfoDialogContext",
    "FractionWarsMapContext", "FractionWarsHUDContext", "FractionWarsDialogContext",
    "BattleFinishFractionWarsDialogContext", "HeroesSelectionFractionWarsDialogContext",
    // The market is a tab of the shop dialog: the dialog has the back button.
    "ShopAggregatorDialogContext", "HeroesDevelopmentDialogContext",
    // A market champion's page (its Get button), the game's notice on summoning to the Vault, and
    // its offer of champion slots for a full roster (closed, never bought).
    "HeroTypeInfoOverlayContext", "SummonToBathhouseConfirmOverlayContext", "BuyInventoryHeroesSlotsOverlayContext",
    // The potion mixer (also the oil and extract mixers of artifacts: its RequestSource tells).
    "OrbsMixerOverlayContext",
    // An artifact's or accessory's Power Up screen (its upgrade button, one attempt a click).
    "ArtifactUpgradeOverlayContext",
    // The forge, and its Craft button (one piece a click; its OnEnabled is the craft buttons' shared
    // one: only this class's instances are kept).
    "ForgeDialogContext", "ForgeSingleCraftButtonContext",
    // An item's info overlay: the forge shows the piece it crafted in it (closed with its back button).
    "PrizeInfoOverlayContext",
    // The Doom Tower: its map (floors, boss floors, secret rooms), HUD (difficulty, keys), team
    // selection and result.
    "DoomTowerMapContext", "DoomTowerHUDContext", "HeroesSelectionDoomTowerDialogContext",
    "BattleFinishDoomTowerDialogContext",
    // The game's multi-battle window (count, Super Raid, background battles), the background
    // battles' status, and the rewards after a multi-battle (in front / in the background).
    "AutoBattleSettingsOverlayContext", "BackgroundBattleStatusOverlayContext", "AutoBattleRewardListOverlayContext",
    "BackgroundBattleRewardListOverlayContext"};
std::atomic<std::uintptr_t> g_ui_roots[kUiScreens]{};
std::atomic<std::uint64_t> g_ui_enabled_at[kUiScreens]{};
InstanceVoidMethod g_original_ui_on_enabled[kUiScreens]{};
void note_ui_screen(void* self);
int ui_kind_of(void* self);
bool press_command(const ManagedRuntime& model, void* context, const char* name);
bool property_bool(const ManagedRuntime& model, void* owner, const char* field);
InstanceInt64Getter g_original_result_total_damage{};
InstanceInt64Getter g_original_hydra_result_total_damage{};
InstanceInt64IntVoidMethod g_original_hydra_damage_counter_change{};
std::atomic<bool> g_hydra_damage_counter_hook_installed{};
const MethodInfo* g_selection_filled_method{};
const MethodInfo* g_selection_heroes_method{};
const MethodInfo* g_selection_hero_method{};
const MethodInfo* g_selection_area_method{};
const MethodInfo* g_selection_stage_method{};
const MethodInfo* g_selection_start_battle_click_method{};
const MethodInfo* g_selection_hero_picked_method{};
const MethodInfo* g_auto_battle_selected_method{};
const MethodInfo* g_quick_battle_active_method{};
const MethodInfo* g_result_completed_challenges_method{};
const MethodInfo* g_hydra_selection_filled_method{};
const MethodInfo* g_hydra_selection_heroes_method{};
const MethodInfo* g_hydra_selection_hero_method{};
const MethodInfo* g_hydra_selection_area_method{};
const MethodInfo* g_hydra_selection_stage_method{};
const MethodInfo* g_hydra_quick_battle_active_method{};
const MethodInfo* g_hydra_selection_start_battle_click_method{};
const MethodInfo* g_execute_cancel_chimera_method{};
const MethodInfo* g_cancel_chimera_method{};
const MethodInfo* g_execute_cancel_hydra_method{};
const MethodInfo* g_cancel_hydra_method{};
const MethodInfo* g_hydra_total_damage_method{};
// RAID 11.90 returns the whole HP a head lost (Int64); earlier versions returned
// the Fixed (Q32.32) total.
bool g_hydra_total_damage_whole{};
const MethodInfo* g_hydra_result_restart_pressed_method{};
const MethodInfo* g_chimera_result_restart_pressed_method{};
std::array<std::int32_t, 256> g_last_completed_challenge_ids{};
std::size_t g_last_completed_challenge_count{};
SRWLOCK g_completed_challenges_lock = SRWLOCK_INIT;

struct ExecutedTurnToken {
    std::uint64_t mode{};
    std::int32_t round{};
    std::int32_t turn{};
    std::int32_t player_turn_count{};
    std::int32_t active_hero_id{};
    std::int32_t active_hero_turn_count{};
    std::int32_t active_hero_form_index{};
};

ExecutedTurnToken g_executed_turn{};
bool g_executed_turn_valid{};
SRWLOCK g_executed_turn_lock = SRWLOCK_INIT;

std::string json_escape(const std::string& value);
void diagnostic(const std::string& message);
std::string layout_json();
void capture_decision_state(void* generator);
void capture_selection_state(void* self, const char* reason,
                             void* selection_user = nullptr,
                             bool publish_unchanged = true);
void append_static_hero_catalog(
    std::ostringstream& output,
    const std::array<std::int32_t, 6>& hero_ids,
    std::size_t hero_count);
void append_static_hydra_head_catalog(std::ostringstream& output);
bool refresh_chimera_rotation_catalog(bool force);

template <std::size_t Capacity>
void publish_shared_json(SharedJsonSlot<Capacity>& slot,
                         const std::string& payload) {
    static_assert(Capacity >= 4096);
    const std::string overflow = payload.size() >= Capacity
        ? shared_json_overflow(payload.size(), Capacity) : std::string{};
    const std::string& complete = overflow.empty() ? payload : overflow;
    const std::size_t copy_length = complete.size();
    InterlockedIncrement64(&slot.sequence);
    MemoryBarrier();
    std::memcpy(slot.data, complete.data(), copy_length);
    slot.data[copy_length] = '\0';
    slot.length = static_cast<std::uint32_t>(copy_length);
    slot.reserved = static_cast<std::uint32_t>((std::min)(payload.size(), static_cast<std::size_t>(UINT_MAX)));
    MemoryBarrier();
    InterlockedIncrement64(&slot.sequence);
}

bool initialize_shared_state() {
    std::wostringstream name;
    name << L"Local\\RaidChimeraAgentState-" << GetCurrentProcessId();
    g_shared_state_mapping = CreateFileMappingW(
        INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0,
        static_cast<DWORD>(sizeof(AgentSharedState)), name.str().c_str());
    if (!g_shared_state_mapping) {
        return false;
    }
    g_shared_state = static_cast<AgentSharedState*>(MapViewOfFile(
        g_shared_state_mapping, FILE_MAP_ALL_ACCESS, 0, 0,
        sizeof(AgentSharedState)));
    if (!g_shared_state) {
        CloseHandle(g_shared_state_mapping);
        g_shared_state_mapping = nullptr;
        return false;
    }
    ZeroMemory(g_shared_state, sizeof(AgentSharedState));
    g_shared_state->magic = kSharedStateMagic;
    g_shared_state->shared_state_version = kSharedStateVersion;
    g_shared_state->struct_size = sizeof(AgentSharedState);
    g_shared_state->pid = GetCurrentProcessId();
    g_shared_state->build_id = kAgentBuildId;
    g_shared_state->instance_id =
        (static_cast<std::uint64_t>(GetTickCount64()) << 16) ^
        reinterpret_cast<std::uintptr_t>(g_shared_state);
    g_shared_state->command_version = kCommandVersion;
    InterlockedExchange(&g_shared_state->ready_state,
                        kAgentStateInitializing);
    return true;
}

void set_agent_state(LONG state, bool hooks_ready = false) {
    if (!g_shared_state) {
        return;
    }
    InterlockedExchange(&g_shared_state->hooks_ready, hooks_ready ? 1 : 0);
    InterlockedExchange(&g_shared_state->ready_state, state);
}

void publish_ack(const QueueCommandRequest& request, const char* status,
                 const char* reason = nullptr) {
    if (!g_shared_state) {
        return;
    }
    std::ostringstream output;
    output << "{\"type\":\"command_ack\",\"sessionId\":"
           << request.session_id << ",\"nonce\":" << request.nonce
           << ",\"status\":\"" << status << "\"";
    if (reason && *reason) {
        output << ",\"reason\":\"" << json_escape(reason) << "\"";
    }
    output << ",\"observedAtTick\":" << GetTickCount64() << '}';
    publish_shared_json(g_shared_state->acknowledgement, output.str());
}

const char* takeover_state_name(LONG state) {
    switch (state) {
    case 1:
        return "active";
    case 2:
        return "interrupted";
    default:
        return "idle";
    }
}

const char* screen_state_name(LONG state) {
    switch (state) {
    case kScreenTeamSelection:
        return "team_selection";
    case kScreenBattle:
        return "battle";
    case kScreenResult:
        return "result";
    default:
        return "unknown";
    }
}

void publish_takeover_state_locked(const char* reason,
                                   const char* input_source = nullptr) {
    if (!g_shared_state) {
        return;
    }
    const std::uint64_t sequence =
        g_takeover_sequence.fetch_add(1, std::memory_order_acq_rel) + 1;
    const LONG state = g_takeover_state.load(std::memory_order_acquire);
    const auto confirmation = result_confirmation_snapshot();
    std::ostringstream event;
    event << "\"reason\":\"" << json_escape(reason ? reason : "")
          << "\",\"screen\":\"" << screen_state_name(g_screen_state.load())
          << "\",\"takeoverState\":\"" << takeover_state_name(state)
          << "\",\"battleGeneration\":" << confirmation.generation
          << ",\"battleVerified\":" << (confirmation.battle_verified ? "true" : "false")
          << ",\"battleFinished\":" << (confirmation.battle_finished ? "true" : "false")
          << ",\"finishedReadStatus\":" << confirmation.finished_read_status
          << ",\"uiEpoch\":" << confirmation.ui_epoch
          << ",\"resultGenerationRetired\":" << (confirmation.generation_retired ? "true" : "false")
          << ",\"dialogOpen\":" << (confirmation.dialog ? "true" : "false")
          << ",\"openedAtTick\":" << confirmation.opened_tick;
    g_lifecycle_history.append_state(event.str(), GetTickCount64());
    std::ostringstream output;
    output << "{\"type\":\"lifecycle_state\",\"sequence\":" << sequence
           << ",\"pid\":" << GetCurrentProcessId()
           << ",\"takeoverState\":\"" << takeover_state_name(state)
           << "\",\"sessionId\":"
           << g_takeover_session.load(std::memory_order_acquire)
           << ",\"reason\":\"" << json_escape(reason ? reason : "")
           << "\",\"screen\":\""
           << screen_state_name(g_screen_state.load(std::memory_order_acquire))
           << "\",\"observedAtTick\":" << GetTickCount64()
           << ",\"battleGeneration\":" << result_confirmation_snapshot().generation
           << ",\"resultConfirmationAvailable\":"
           << (g_result_ui_ready[g_takeover_boss_mode.load() == kTakeoverBossModeHydra ? 1 : 0].load() ? "true" : "false");
    if (g_screen_state.load(std::memory_order_acquire) ==
        kScreenTeamSelection) {
        SelectionSnapshot selection{};
        AcquireSRWLockShared(&g_ui_state_lock);
        selection = g_selection_snapshot;
        ReleaseSRWLockShared(&g_ui_state_lock);
        output << ",\"selection\":{\"valid\":"
               << (selection.valid ? "true" : "false")
               << ",\"filled\":" << (selection.filled ? "true" : "false")
               << ",\"autoBattle\":"
               << (selection.auto_battle ? "true" : "false")
               << ",\"quickBattle\":"
               << (selection.quick_battle ? "true" : "false")
               << ",\"bossMode\":\""
               << (selection.hydra ? "hydra" : "chimera") << "\""
               << ",\"areaTypeId\":" << selection.area_id
               << ",\"stageId\":" << selection.stage_id
               << ",\"context\":"
               << reinterpret_cast<std::uintptr_t>(
                      g_selection_context.load(std::memory_order_acquire))
               << ",\"heroIds\":[";
        for (std::size_t index = 0; index < selection.hero_count; ++index) {
            if (index) {
                output << ',';
            }
            output << selection.hero_ids[index];
        }
        output << "],\"heroTypeIds\":[";
        for (std::size_t index = 0; index < selection.hero_count; ++index) {
            if (index) {
                output << ',';
            }
            output << selection.hero_type_ids[index];
        }
        output << "],\"canStart\":"
               << (selection.valid &&
                           g_selection_context.load(std::memory_order_acquire) &&
                           !selection.quick_battle
                       ? "true"
                       : "false")
               << '}';
    }
    else if (g_screen_state.load(std::memory_order_acquire) == kScreenBattle) {
        SelectionSnapshot started_selection{};
        AcquireSRWLockShared(&g_ui_state_lock);
        started_selection = g_last_started_selection;
        ReleaseSRWLockShared(&g_ui_state_lock);
        const LONG takeover_boss_mode =
            g_takeover_boss_mode.load(std::memory_order_acquire);
        const bool battle_is_hydra = started_selection.valid
            ? started_selection.hydra
            : takeover_boss_mode == kTakeoverBossModeHydra;
        output << ",\"battle\":{\"context\":"
               << reinterpret_cast<std::uintptr_t>(
                      g_battle_context.load(std::memory_order_acquire))
               << ",\"bossMode\":\""
               << (battle_is_hydra ? "hydra" : "chimera")
               << "\"";
        if (started_selection.valid && started_selection.stage_id > 0) {
            output << ",\"stageId\":" << started_selection.stage_id
                   << ",\"heroIds\":[";
            for (std::size_t index = 0;
                 index < started_selection.hero_count; ++index) {
                if (index) {
                    output << ',';
                }
                output << started_selection.hero_ids[index];
            }
            output << "],\"heroTypeIds\":[";
            for (std::size_t index = 0;
                 index < started_selection.hero_count; ++index) {
                if (index) {
                    output << ',';
                }
                output << started_selection.hero_type_ids[index];
            }
            output << ']';
        }
        output << '}';
    }
    else if (g_screen_state.load(std::memory_order_acquire) == kScreenResult) {
        void* result_context =
            g_result_context.load(std::memory_order_acquire);
        const bool result_is_hydra = result_context &&
            object_has_class_name(
                result_context, "BattleFinishAllianceHydraDialogContext");
        output << ",\"result\":{\"context\":"
               << reinterpret_cast<std::uintptr_t>(result_context)
               << ",\"bossMode\":\""
               << (result_is_hydra ? "hydra" : "chimera") << "\"";
        const auto confirmation = result_confirmation_snapshot();
        output << ",\"confirmed\":"
               << (confirmation.permits_restart(reinterpret_cast<std::uintptr_t>(result_context)) ? "true" : "false")
               << ",\"battleGeneration\":" << confirmation.generation
               << ",\"openedAtTick\":" << confirmation.opened_tick
               << ",\"battleFinished\":" << (confirmation.battle_finished ? "true" : "false")
               << ",\"finishedReadStatus\":" << confirmation.finished_read_status
               << ",\"source\":\"dialog_enabled_and_battle_finished\"}";
    }
    if (input_source && *input_source) {
        output << ",\"inputSource\":\"" << json_escape(input_source)
               << "\"";
    }
    output << ",\"layout\":" << layout_json();
    output << ",\"agentInstanceId\":" << g_shared_state->instance_id
           << ",\"events\":" << g_lifecycle_history.json() << '}';
    publish_shared_json(g_shared_state->lifecycle, output.str());
}

void begin_takeover(std::uint64_t session_id, std::uint64_t user_id,
                    LONG boss_mode) {
    AcquireSRWLockExclusive(&g_takeover_lock);
    g_command_pending.store(false, std::memory_order_release);
    g_lifecycle_command_pending.store(false, std::memory_order_release);
    g_takeover_session.store(session_id, std::memory_order_release);
    g_takeover_user_id.store(user_id, std::memory_order_release);
    g_takeover_boss_mode.store(boss_mode, std::memory_order_release);
    g_takeover_state.store(1, std::memory_order_release);
    publish_takeover_state_locked("controller_armed");
    ReleaseSRWLockExclusive(&g_takeover_lock);
}

void end_takeover(std::uint64_t session_id, const char* reason) {
    AcquireSRWLockExclusive(&g_takeover_lock);
    const std::uint64_t active_session =
        g_takeover_session.load(std::memory_order_acquire);
    if (!session_id || active_session == session_id) {
        g_command_pending.store(false, std::memory_order_release);
        g_lifecycle_command_pending.store(false, std::memory_order_release);
        g_takeover_state.store(0, std::memory_order_release);
        g_takeover_session.store(0, std::memory_order_release);
        g_takeover_user_id.store(0, std::memory_order_release);
        g_takeover_boss_mode.store(kTakeoverBossModeUnknown,
                                   std::memory_order_release);
        publish_takeover_state_locked(reason ? reason : "controller_disarmed");
    }
    ReleaseSRWLockExclusive(&g_takeover_lock);
}

void interrupt_takeover(const char* reason, const char* input_source) {
    AcquireSRWLockExclusive(&g_takeover_lock);
    if (g_takeover_state.load(std::memory_order_acquire) == 1) {
        g_command_pending.store(false, std::memory_order_release);
        g_lifecycle_command_pending.store(false, std::memory_order_release);
        g_takeover_state.store(2, std::memory_order_release);
        publish_takeover_state_locked(reason, input_source);
        diagnostic(std::string("takeover_interrupted reason=") + reason +
                   " source=" + (input_source ? input_source : "unknown"));
    }
    ReleaseSRWLockExclusive(&g_takeover_lock);
}

void publish_lifecycle(const char* reason) {
    AcquireSRWLockExclusive(&g_takeover_lock);
    publish_takeover_state_locked(reason ? reason : "state_changed");
    ReleaseSRWLockExclusive(&g_takeover_lock);
}

void publish_lifecycle_ack(const LifecycleCommandRequest& request,
                           const char* status, const char* reason = nullptr) {
    if (!g_shared_state) {
        return;
    }
    std::ostringstream output;
    output << "{\"type\":\"lifecycle_ack\",\"sessionId\":"
           << request.session_id << ",\"nonce\":" << request.nonce
           << ",\"action\":" << request.action << ",\"status\":\""
           << status << "\"";
    if (reason && *reason) {
        output << ",\"reason\":\"" << json_escape(reason) << "\"";
    }
    output << ",\"observedAtTick\":" << GetTickCount64() << '}';
    publish_shared_json(g_shared_state->acknowledgement, output.str());
}

void diagnostic(const std::string& message) {
    OutputDebugStringA((message + "\n").c_str());
    if (g_shared_state) {
        publish_shared_json(g_shared_state->diagnostic, message);
    }
}

template <typename T>
bool safe_read(void* object, std::size_t offset, T& value) {
    if (!object) {
        return false;
    }
    __try {
        value = *reinterpret_cast<T*>(static_cast<unsigned char*>(object) + offset);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool safe_static_field_value(FieldInfo* field, void*& value) {
    if (!field || !g_api.field_static_get_value) {
        return false;
    }
    __try {
        g_api.field_static_get_value(field, &value);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        value = nullptr;
        return false;
    }
}

void* refresh_localizer_instance() {
    void* value = nullptr;
    if (!g_localizer_static_field || !safe_static_field_value(g_localizer_static_field, value) ||
        !value || !retain_capture_object(value)) {
        g_localizer.store(nullptr, std::memory_order_release);
        return nullptr;
    }
    g_localizer.store(value, std::memory_order_release);
    return value;
}

bool safe_static_field_int32(FieldInfo* field, std::int32_t& value) {
    if (!field || !g_api.field_static_get_value) {
        return false;
    }
    __try {
        g_api.field_static_get_value(field, &value);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        value = 0;
        return false;
    }
}

std::string enum_member_name(Il2CppClass* klass, std::int32_t wanted) {
    if (!klass || !g_api.class_get_fields || !g_api.field_get_name ||
        !g_api.field_get_flags) {
        return {};
    }
    constexpr std::uint32_t kFieldAttributeLiteral = 0x0040;
    void* iterator = nullptr;
    while (FieldInfo* field = g_api.class_get_fields(klass, &iterator)) {
        const std::uint32_t flags = g_api.field_get_flags(field);
        if (!(flags & kFieldAttributeLiteral)) {
            continue;
        }
        std::int32_t value = 0;
        const char* name = g_api.field_get_name(field);
        if (name && safe_static_field_int32(field, value) && value == wanted) {
            return name;
        }
    }
    return {};
}

std::string enum_catalog_json(Il2CppClass* klass) {
    std::ostringstream output;
    output << '[';
    if (!klass || !g_api.class_get_fields || !g_api.field_get_name ||
        !g_api.field_get_flags) {
        output << ']';
        return output.str();
    }
    constexpr std::uint32_t kFieldAttributeLiteral = 0x0040;
    bool first = true;
    void* iterator = nullptr;
    while (FieldInfo* field = g_api.class_get_fields(klass, &iterator)) {
        const std::uint32_t flags = g_api.field_get_flags(field);
        if (!(flags & kFieldAttributeLiteral)) {
            continue;
        }
        std::int32_t value = 0;
        const char* name = g_api.field_get_name(field);
        if (!name || !*name || !safe_static_field_int32(field, value) ||
            value <= 0) {
            continue;
        }
        if (!first) {
            output << ',';
        }
        first = false;
        output << "{\"id\":" << value << ",\"name\":\""
               << json_escape(name) << "\"}";
    }
    output << ']';
    return output.str();
}

bool safe_il2cpp_string_view(Il2CppString* value, const wchar_t** characters,
                             std::int32_t* length) {
    if (!value || !g_api.string_length || !g_api.string_chars) {
        return false;
    }
    __try {
        *length = g_api.string_length(value);
        *characters = g_api.string_chars(value);
        return *length >= 0 && *length <= 16384 && *characters;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

std::string il2cpp_string_utf8(void* value) {
    const wchar_t* characters = nullptr;
    std::int32_t length = 0;
    if (!safe_il2cpp_string_view(reinterpret_cast<Il2CppString*>(value),
                                 &characters, &length) || !length) {
        return {};
    }
    const int utf8_length = WideCharToMultiByte(
        CP_UTF8, 0, characters, length, nullptr, 0, nullptr, nullptr);
    if (utf8_length <= 0) {
        return {};
    }
    std::string result(static_cast<std::size_t>(utf8_length), '\0');
    WideCharToMultiByte(CP_UTF8, 0, characters, length, result.data(),
                        utf8_length, nullptr, nullptr);
    return result;
}

bool find_field_offset(Il2CppClass* klass, const char* primary,
                       const char* fallback, std::size_t& offset) {
    if (!primary || !g_api.class_get_fields || !g_api.field_get_name ||
        !g_api.field_get_offset || !g_api.class_get_parent) return false;
    // A readable object header can still contain a recycled, invalid class
    // pointer. The metadata API calls must be inside the same SEH boundary.
    __try {
        for (int depth = 0; klass && depth < 8; ++depth) {
            void* iterator = nullptr;
            while (FieldInfo* field = g_api.class_get_fields(klass, &iterator)) {
                const char* name = g_api.field_get_name(field);
                if (name && (std::strcmp(name, primary) == 0 ||
                             (fallback && std::strcmp(name, fallback) == 0))) {
                    offset = g_api.field_get_offset(field);
                    return true;
                }
            }
            klass = g_api.class_get_parent(klass);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
    return false;
}

// The game fields this agent reads straight from memory, at a fixed place in
// their object. A game update can move a field (it did: the battle view's Mode
// and its validation fields moved while the numbers here stayed), and a read at
// the old place silently returns something else. At start-up each field is
// therefore looked up by name on its class: its place is corrected when it
// moved, and a field that is gone makes the layout unusable, which the
// controller refuses to take over with. `offset` starts as the place the field
// had when this was written, so observation still works before the check ran.
enum LayoutKey {
    kModeProcessor, kModeGenerator, kModeActors, kModeBosses,
    kGeneratorModeType, kGeneratorHudState, kGeneratorTurnAction, kGeneratorWaiting,
    kGeneratorUserId, kGeneratorSelectedSkill,
    kSkillId, kSkillLevel, kSkillCooldown, kSkillPassive, kSkillSelected, kSkillTypeId,
    kSkillHeroTypeId, kSkillName, kSkillDescription, kSkillIcon, kSkillDefaultCooldown,
    kSkillTargets, kSkillBlocked,
    kContextMode, kCheckboxSelected,
    kLayoutCount
};

struct LayoutField {
    const char* owner;      // the class the field is looked up on, its parents included
    const char* name;
    const char* alternate;  // another spelling of the same field, or null
    std::size_t offset;     // where the agent reads it
    std::size_t expected;   // where it was when this was written
    int state;              // 0 not checked, 1 where expected, 2 moved, 3 not found
};

LayoutField g_layout[kLayoutCount] = {
    {"ClientBattleMode", "Processor", nullptr, 16, 16, 0},
    {"ClientBattleMode", "_generator", nullptr, 104, 104, 0},
    {"ClientBattleMode", "_actorsUI", nullptr, 112, 112, 0},
    {"ClientBattleMode", "_bossesUI", nullptr, 128, 128, 0},
    {"ClientCommandGenerator", "<ModeType>k__BackingField", "ModeType", 24, 24, 0},
    {"ClientCommandGenerator", "<HudState>k__BackingField", "HudState", 32, 32, 0},
    {"ClientCommandGenerator", "TurnActionGenerator", nullptr, 40, 40, 0},
    {"ClientCommandGenerator", "IsWaitingForManualCommand", nullptr, 56, 56, 0},
    {"ClientCommandGenerator", "_userId", nullptr, 64, 64, 0},
    {"ClientCommandGenerator", "_selectedSkillId", nullptr, 80, 80, 0},
    {"SkillData", "Id", nullptr, 16, 16, 0},
    {"SkillData", "Level", nullptr, 20, 20, 0},
    {"SkillData", "Cooldown", nullptr, 24, 24, 0},
    {"SkillData", "IsPassive", nullptr, 28, 28, 0},
    {"SkillData", "IsSelected", nullptr, 29, 29, 0},
    {"SkillData", "TypeId", nullptr, 32, 32, 0},
    {"SkillData", "HeroTypeId", nullptr, 36, 36, 0},
    {"SkillData", "Name", nullptr, 40, 40, 0},
    {"SkillData", "Description", nullptr, 48, 48, 0},
    {"SkillData", "Icon", nullptr, 56, 56, 0},
    {"SkillData", "DefaultCooldown", nullptr, 64, 64, 0},
    {"SkillData", "Targets", nullptr, 68, 68, 0},
    {"SkillData", "IsBlockedSkill", nullptr, 76, 76, 0},
    // Written at 176; game 11.90 has it at 200.
    {"ClientBattleViewContext", "Mode", nullptr, 176, 176, 0},
    {"AutoBattleCheckboxContext", "_selected", nullptr, 80, 80, 0},
};

inline std::size_t layout(LayoutKey key) { return g_layout[key].offset; }

std::atomic<bool> g_layout_ok{false};
std::atomic<bool> g_layout_checked{false};

// Looks every field up on its class. `classes` pairs each owner name with the
// class found for it (null when the game no longer has it).
bool resolve_layout(const std::pair<const char*, Il2CppClass*>* classes, std::size_t class_count) {
    bool ok = true;
    for (LayoutField& field : g_layout) {
        Il2CppClass* klass = nullptr;
        for (std::size_t index = 0; index < class_count; ++index) {
            if (std::strcmp(classes[index].first, field.owner) == 0) klass = classes[index].second;
        }
        std::size_t found = 0;
        if (klass && find_field_offset(klass, field.name, field.alternate, found) && found >= 16) {
            field.state = found == field.expected ? 1 : 2;
            field.offset = found;
        } else {
            field.state = 3;
            ok = false;
        }
    }
    g_layout_ok.store(ok, std::memory_order_release);
    g_layout_checked.store(true, std::memory_order_release);
    return ok;
}

// {"checked":true,"ok":false,"moved":["ClientBattleViewContext.Mode 176>200"],"missing":["SkillData.Icon"]}
std::string layout_json() {
    std::ostringstream output;
    output << "{\"checked\":" << (g_layout_checked.load(std::memory_order_acquire) ? "true" : "false")
           << ",\"ok\":" << (g_layout_ok.load(std::memory_order_acquire) ? "true" : "false");
    for (int state : {2, 3}) {
        output << (state == 2 ? ",\"moved\":[" : ",\"missing\":[");
        bool first = true;
        for (const LayoutField& field : g_layout) {
            if (field.state != state) continue;
            output << (first ? "" : ",") << '"' << field.owner << '.' << field.name;
            if (state == 2) output << ' ' << field.expected << '>' << field.offset;
            output << '"';
            first = false;
        }
        output << ']';
    }
    output << '}';
    return output.str();
}

const MethodInfo* safe_class_method(Il2CppClass* klass, const char* name, int arguments) {
    if (!klass || !name || !g_api.class_get_method_from_name) return nullptr;
    __try {
        return g_api.class_get_method_from_name(klass, name, arguments);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return nullptr;
    }
}

template <typename T>
bool safe_read_field(void* object, const char* primary, const char* fallback,
                     T& value) {
    Il2CppClass* klass = nullptr;
    std::size_t offset = 0;
    return safe_read(object, 0, klass) && klass &&
           find_field_offset(klass, primary, fallback, offset) &&
           safe_read(object, offset, value);
}

bool safe_invoke_localize(void* localizer, const MethodInfo* method,
                          void* key, std::int32_t priority, void** result) {
    if (!localizer || !method || !key || !result) {
        return false;
    }
    __try {
        void* parameters[2] = {key, &priority};
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, localizer, parameters, &exception);
        if (exception || !*result || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

struct ResolvedText {
    std::string key;
    std::string default_value;
    std::string display;
};

ResolvedText resolve_shared_text(void* shared_text_key) {
    ResolvedText resolved{};
    Il2CppClass* klass = nullptr;
    if (!safe_read(shared_text_key, 0, klass) || !klass) {
        return resolved;
    }
    std::size_t key_offset = 0;
    std::size_t default_offset = 0;
    void* key = nullptr;
    void* default_value = nullptr;
    if (!find_field_offset(klass, "Key", nullptr, key_offset) ||
        !find_field_offset(klass, "DefaultValue", nullptr, default_offset) ||
        !safe_read(shared_text_key, key_offset, key)) {
        return resolved;
    }
    safe_read(shared_text_key, default_offset, default_value);
    resolved.key = il2cpp_string_utf8(key);
    resolved.default_value = il2cpp_string_utf8(default_value);

    void* localizer = refresh_localizer_instance();
    for (std::int32_t priority = 0;
         localizer && g_localize_method && priority < 2; ++priority) {
        void* result = nullptr;
        if (!safe_invoke_localize(localizer, g_localize_method, key, priority,
                                  &result)) {
            continue;
        }
        const std::string candidate = il2cpp_string_utf8(result);
        if (!candidate.empty() && candidate != resolved.key) {
            resolved.display = candidate;
            break;
        }
    }
    if (resolved.display.empty()) {
        resolved.display = !resolved.default_value.empty()
            ? resolved.default_value
            : resolved.key;
    }
    return resolved;
}

bool safe_class_value_size(Il2CppClass* klass, std::int32_t* size) {
    __try {
        std::uint32_t alignment = 0;
        *size = g_api.class_value_size(klass, &alignment);
        return *size > 0 && *size <= 256;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

struct IntDictionaryKeys {
    std::vector<std::int32_t> values{};
    std::size_t count{};
    std::int32_t reported_count{};
    std::int32_t stage{};
    std::int32_t entry_size{};
    std::size_t entries_offset{};
    std::size_t count_offset{};
    std::size_t array_length{};
    std::size_t key_offset{};
    std::size_t hash_offset{};
    bool valid{};
};

IntDictionaryKeys read_int_dictionary_keys(void* dictionary) {
    IntDictionaryKeys snapshot{};
    Il2CppClass* dictionary_class = nullptr;
    if (!safe_read(dictionary, 0, dictionary_class) || !dictionary_class) {
        snapshot.stage = 1;
        return snapshot;
    }

    std::size_t entries_offset = 0;
    std::size_t count_offset = 0;
    if (!find_field_offset(dictionary_class, "_entries", "entries",
                           entries_offset) ||
        !find_field_offset(dictionary_class, "_count", "count", count_offset)) {
        snapshot.stage = 2;
        return snapshot;
    }
    snapshot.entries_offset = entries_offset;
    snapshot.count_offset = count_offset;

    void* entries = nullptr;
    if (!safe_read(dictionary, entries_offset, entries) || !entries ||
        !safe_read(dictionary, count_offset, snapshot.reported_count) ||
        snapshot.reported_count < 0 || snapshot.reported_count > 4096) {
        snapshot.stage = 3;
        return snapshot;
    }

    Il2CppClass* array_class = nullptr;
    std::size_t array_length = 0;
    if (!safe_read(entries, 0, array_class) || !array_class ||
        !safe_read(entries, 24, array_length) || array_length > 4096) {
        snapshot.stage = 4;
        return snapshot;
    }
    snapshot.array_length = array_length;
    Il2CppClass* entry_class = g_api.class_get_element_class(array_class);
    std::int32_t entry_size = 0;
    std::size_t key_offset = 0;
    std::size_t hash_offset = 0;
    if (!entry_class || !safe_class_value_size(entry_class, &entry_size) ||
        !find_field_offset(entry_class, "key", nullptr, key_offset)) {
        snapshot.stage = 5;
        return snapshot;
    }
    snapshot.entry_size = entry_size;
    snapshot.key_offset = key_offset;
    const bool has_hash =
        find_field_offset(entry_class, "hashCode", "_hashCode", hash_offset);
    constexpr std::size_t kValueTypeObjectHeader = 16;
    if (key_offset >= kValueTypeObjectHeader) {
        key_offset -= kValueTypeObjectHeader;
    }
    if (has_hash && hash_offset >= kValueTypeObjectHeader) {
        hash_offset -= kValueTypeObjectHeader;
    }
    snapshot.key_offset = key_offset;
    snapshot.hash_offset = hash_offset;
    if (key_offset + sizeof(std::int32_t) >
            static_cast<std::size_t>(entry_size) ||
        (has_hash && hash_offset + sizeof(std::int32_t) >
                         static_cast<std::size_t>(entry_size))) {
        snapshot.stage = 6;
        return snapshot;
    }

    const std::size_t used = (std::min)(
        static_cast<std::size_t>(snapshot.reported_count), array_length);
    try {
        snapshot.values.reserve(used);
    } catch (...) {
        snapshot.stage = 7;
        return snapshot;
    }
    auto* vector = static_cast<unsigned char*>(entries) + 32;
    for (std::size_t index = 0; index < used; ++index) {
        void* entry = vector + index * static_cast<std::size_t>(entry_size);
        std::int32_t hash_code = 0;
        std::int32_t key = 0;
        if ((has_hash && (!safe_read(entry, hash_offset, hash_code) ||
                          hash_code < 0)) ||
            !safe_read(entry, key_offset, key) || key < 0) {
            continue;
        }
        try {
            snapshot.values.push_back(key);
        } catch (...) {
            snapshot.stage = 7;
            return snapshot;
        }
    }
    snapshot.count = snapshot.values.size();
    snapshot.valid = true;
    snapshot.stage = 7;
    return snapshot;
}

struct IntObjectDictionaryItems {
    std::vector<std::int32_t> keys{};
    std::vector<void*> objects{};
    std::size_t count{};
    bool valid{};
};

IntObjectDictionaryItems read_int_object_dictionary(void* dictionary, std::size_t max_entries = 4096) {
    IntObjectDictionaryItems snapshot{};
    Il2CppClass* dictionary_class = nullptr;
    if (!safe_read(dictionary, 0, dictionary_class) || !dictionary_class) {
        return snapshot;
    }
    std::size_t entries_offset = 0;
    std::size_t count_offset = 0;
    if (!find_field_offset(dictionary_class, "_entries", "entries",
                           entries_offset) ||
        !find_field_offset(dictionary_class, "_count", "count", count_offset)) {
        return snapshot;
    }
    void* entries = nullptr;
    std::int32_t reported_count = 0;
    if (!safe_read(dictionary, entries_offset, entries) || !entries ||
        !safe_read(dictionary, count_offset, reported_count) ||
        reported_count < 0 || static_cast<std::size_t>(reported_count) > max_entries) {
        return snapshot;
    }
    Il2CppClass* array_class = nullptr;
    std::size_t array_length = 0;
    if (!safe_read(entries, 0, array_class) || !array_class ||
        !safe_read(entries, 24, array_length) || array_length > max_entries) {
        return snapshot;
    }
    Il2CppClass* entry_class = g_api.class_get_element_class(array_class);
    std::int32_t entry_size = 0;
    std::size_t key_offset = 0;
    std::size_t value_offset = 0;
    std::size_t hash_offset = 0;
    if (!entry_class || !safe_class_value_size(entry_class, &entry_size) ||
        !find_field_offset(entry_class, "key", nullptr, key_offset) ||
        !find_field_offset(entry_class, "value", nullptr, value_offset)) {
        return snapshot;
    }
    const bool has_hash =
        find_field_offset(entry_class, "hashCode", "_hashCode", hash_offset);
    constexpr std::size_t kValueTypeObjectHeader = 16;
    if (key_offset >= kValueTypeObjectHeader) {
        key_offset -= kValueTypeObjectHeader;
    }
    if (value_offset >= kValueTypeObjectHeader) {
        value_offset -= kValueTypeObjectHeader;
    }
    if (has_hash && hash_offset >= kValueTypeObjectHeader) {
        hash_offset -= kValueTypeObjectHeader;
    }
    if (key_offset + sizeof(std::int32_t) >
            static_cast<std::size_t>(entry_size) ||
        value_offset + sizeof(void*) > static_cast<std::size_t>(entry_size) ||
        (has_hash && hash_offset + sizeof(std::int32_t) >
                         static_cast<std::size_t>(entry_size))) {
        return snapshot;
    }

    const std::size_t used = (std::min)(
        static_cast<std::size_t>(reported_count), array_length);
    try {
        snapshot.keys.reserve(used);
        snapshot.objects.reserve(used);
    } catch (...) {
        return snapshot;
    }
    auto* vector = static_cast<unsigned char*>(entries) + 32;
    for (std::size_t index = 0; index < used; ++index) {
        void* entry = vector + index * static_cast<std::size_t>(entry_size);
        std::int32_t hash_code = 0;
        std::int32_t key = 0;
        void* value = nullptr;
        if ((has_hash && (!safe_read(entry, hash_offset, hash_code) ||
                          hash_code < 0)) ||
            !safe_read(entry, key_offset, key) || key < 0 ||
            !safe_read(entry, value_offset, value) || !value) {
            continue;
        }
        try {
            snapshot.keys.push_back(key);
            snapshot.objects.push_back(value);
        } catch (...) {
            snapshot.keys.clear();
            snapshot.objects.clear();
            return snapshot;
        }
    }
    snapshot.count = snapshot.keys.size();
    snapshot.valid = true;
    return snapshot;
}

struct IntIntDictionaryItems {
    std::array<std::int32_t, 64> keys{};
    std::array<std::int32_t, 64> values{};
    std::size_t count{};
    bool valid{};
};

IntIntDictionaryItems read_int_int_dictionary(void* dictionary) {
    IntIntDictionaryItems snapshot{};
    Il2CppClass* dictionary_class = nullptr;
    if (!safe_read(dictionary, 0, dictionary_class) || !dictionary_class) {
        return snapshot;
    }
    std::size_t entries_offset = 0;
    std::size_t count_offset = 0;
    if (!find_field_offset(dictionary_class, "_entries", "entries",
                           entries_offset) ||
        !find_field_offset(dictionary_class, "_count", "count",
                           count_offset)) {
        return snapshot;
    }
    void* entries = nullptr;
    std::int32_t reported_count = 0;
    if (!safe_read(dictionary, entries_offset, entries) || !entries ||
        !safe_read(dictionary, count_offset, reported_count) ||
        reported_count < 0 || reported_count > 4096) {
        return snapshot;
    }
    Il2CppClass* array_class = nullptr;
    std::size_t array_length = 0;
    if (!safe_read(entries, 0, array_class) || !array_class ||
        !safe_read(entries, 24, array_length) || array_length > 4096) {
        return snapshot;
    }
    Il2CppClass* entry_class = g_api.class_get_element_class(array_class);
    std::int32_t entry_size = 0;
    std::size_t key_offset = 0;
    std::size_t value_offset = 0;
    std::size_t hash_offset = 0;
    if (!entry_class || !safe_class_value_size(entry_class, &entry_size) ||
        !find_field_offset(entry_class, "key", nullptr, key_offset) ||
        !find_field_offset(entry_class, "value", nullptr, value_offset)) {
        return snapshot;
    }
    const bool has_hash =
        find_field_offset(entry_class, "hashCode", "_hashCode", hash_offset);
    constexpr std::size_t kValueTypeObjectHeader = 16;
    if (key_offset >= kValueTypeObjectHeader) {
        key_offset -= kValueTypeObjectHeader;
    }
    if (value_offset >= kValueTypeObjectHeader) {
        value_offset -= kValueTypeObjectHeader;
    }
    if (has_hash && hash_offset >= kValueTypeObjectHeader) {
        hash_offset -= kValueTypeObjectHeader;
    }
    if (key_offset + sizeof(std::int32_t) >
            static_cast<std::size_t>(entry_size) ||
        value_offset + sizeof(std::int32_t) >
            static_cast<std::size_t>(entry_size) ||
        (has_hash && hash_offset + sizeof(std::int32_t) >
                         static_cast<std::size_t>(entry_size))) {
        return snapshot;
    }
    const std::size_t used = (std::min)(
        static_cast<std::size_t>(reported_count), array_length);
    auto* vector = static_cast<unsigned char*>(entries) + 32;
    for (std::size_t index = 0;
         index < used && snapshot.count < snapshot.keys.size(); ++index) {
        void* entry = vector + index * static_cast<std::size_t>(entry_size);
        std::int32_t hash_code = 0;
        std::int32_t key = 0;
        std::int32_t value = 0;
        if ((has_hash && (!safe_read(entry, hash_offset, hash_code) ||
                          hash_code < 0)) ||
            !safe_read(entry, key_offset, key) || key < 0 ||
            !safe_read(entry, value_offset, value)) {
            continue;
        }
        snapshot.keys[snapshot.count] = key;
        snapshot.values[snapshot.count] = value;
        ++snapshot.count;
    }
    snapshot.valid = true;
    return snapshot;
}

struct ObjectListItems {
    std::array<void*, 128> objects{};
    std::size_t count{};
    bool valid{};
};

ObjectListItems read_object_dictionary_values(void* dictionary) {
    ObjectListItems snapshot{};
    Il2CppClass* dictionary_class = nullptr;
    if (!safe_read(dictionary, 0, dictionary_class) || !dictionary_class) {
        return snapshot;
    }
    std::size_t entries_offset = 0;
    std::size_t count_offset = 0;
    if (!find_field_offset(dictionary_class, "_entries", "entries",
                           entries_offset) ||
        !find_field_offset(dictionary_class, "_count", "count",
                           count_offset)) {
        return snapshot;
    }
    void* entries = nullptr;
    std::int32_t reported_count = 0;
    if (!safe_read(dictionary, entries_offset, entries) || !entries ||
        !safe_read(dictionary, count_offset, reported_count) ||
        reported_count < 0 || reported_count > 4096) {
        return snapshot;
    }
    Il2CppClass* array_class = nullptr;
    std::size_t array_length = 0;
    if (!safe_read(entries, 0, array_class) || !array_class ||
        !safe_read(entries, 24, array_length) || array_length > 4096) {
        return snapshot;
    }
    Il2CppClass* entry_class = g_api.class_get_element_class(array_class);
    std::int32_t entry_size = 0;
    std::size_t value_offset = 0;
    std::size_t hash_offset = 0;
    if (!entry_class || !safe_class_value_size(entry_class, &entry_size) ||
        !find_field_offset(entry_class, "value", nullptr, value_offset)) {
        return snapshot;
    }
    const bool has_hash =
        find_field_offset(entry_class, "hashCode", "_hashCode", hash_offset);
    constexpr std::size_t kValueTypeObjectHeader = 16;
    if (value_offset >= kValueTypeObjectHeader) {
        value_offset -= kValueTypeObjectHeader;
    }
    if (has_hash && hash_offset >= kValueTypeObjectHeader) {
        hash_offset -= kValueTypeObjectHeader;
    }
    if (value_offset + sizeof(void*) > static_cast<std::size_t>(entry_size) ||
        (has_hash && hash_offset + sizeof(std::int32_t) >
                         static_cast<std::size_t>(entry_size))) {
        return snapshot;
    }
    const std::size_t used = (std::min)(
        static_cast<std::size_t>(reported_count), array_length);
    auto* vector = static_cast<unsigned char*>(entries) + 32;
    for (std::size_t index = 0;
         index < used && snapshot.count < snapshot.objects.size(); ++index) {
        void* entry = vector + index * static_cast<std::size_t>(entry_size);
        std::int32_t hash_code = 0;
        void* value = nullptr;
        if ((has_hash && (!safe_read(entry, hash_offset, hash_code) ||
                          hash_code < 0)) ||
            !safe_read(entry, value_offset, value) || !value) {
            continue;
        }
        snapshot.objects[snapshot.count++] = value;
    }
    snapshot.valid = true;
    return snapshot;
}

struct IntListItems {
    std::array<std::int32_t, 128> values{};
    std::size_t count{};
    bool valid{};
};

IntListItems read_int_list(void* list) {
    IntListItems snapshot{};
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0;
    std::size_t size_offset = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    std::size_t array_length = 0;
    if (!safe_read(list, 0, list_class) || !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(list, items_offset, items) || !items ||
        !safe_read(list, size_offset, size) || size < 0 || size > 4096 ||
        !safe_read(items, 24, array_length) || array_length > 4096) {
        return snapshot;
    }
    const std::size_t used = (std::min)(
        static_cast<std::size_t>(size), array_length);
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0;
         index < used && snapshot.count < snapshot.values.size(); ++index) {
        std::int32_t value = 0;
        if (safe_read(vector, index * sizeof(std::int32_t), value)) {
            snapshot.values[snapshot.count++] = value;
        }
    }
    snapshot.valid = true;
    return snapshot;
}

ObjectListItems read_object_list(void* list) {
    ObjectListItems snapshot{};
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0;
    std::size_t size_offset = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    std::size_t array_length = 0;
    if (!safe_read(list, 0, list_class) || !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(list, items_offset, items) || !items ||
        !safe_read(list, size_offset, size) || size < 0 || size > 4096 ||
        !safe_read(items, 24, array_length) || array_length > 4096) {
        return snapshot;
    }
    const std::size_t used = (std::min)(
        static_cast<std::size_t>(size), array_length);
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0;
         index < used && snapshot.count < snapshot.objects.size(); ++index) {
        void* object = nullptr;
        if (safe_read(vector, index * sizeof(void*), object) && object) {
            snapshot.objects[snapshot.count++] = object;
        }
    }
    snapshot.valid = true;
    return snapshot;
}

void remember_skill_data_locked(void* skill_data) {
    if (!skill_data) {
        return;
    }
    std::int32_t incoming_skill_id = -1;
    std::int32_t incoming_hero_type_id = 0;
    const bool incoming_key_valid =
        safe_read(skill_data, layout(kSkillId), incoming_skill_id) &&
        safe_read(skill_data, layout(kSkillHeroTypeId), incoming_hero_type_id) &&
        incoming_skill_id >= 0 && incoming_hero_type_id > 0;
    std::size_t replacement = g_active_skill_data_count;
    for (std::size_t index = 0; index < g_active_skill_data_count; ++index) {
        void* existing = g_active_skill_data[index];
        if (existing == skill_data) {
            replacement = index;
            break;
        }
        if (!incoming_key_valid || !existing) {
            continue;
        }
        std::int32_t existing_skill_id = -1;
        std::int32_t existing_hero_type_id = 0;
        if (safe_read(existing, layout(kSkillId), existing_skill_id) &&
            safe_read(existing, layout(kSkillHeroTypeId), existing_hero_type_id) &&
            existing_skill_id == incoming_skill_id &&
            existing_hero_type_id == incoming_hero_type_id) {
            replacement = index;
            break;
        }
    }
    if (replacement < g_active_skill_data_count) {
        g_active_skill_data[replacement] = skill_data;
    } else if (g_active_skill_data_count < g_active_skill_data.size()) {
        g_active_skill_data[g_active_skill_data_count++] = skill_data;
    }
}

void remember_active_skill_data(void* list) {
    const ObjectListItems items = read_object_list(list);
    AcquireSRWLockExclusive(&g_active_skill_lock);
    for (std::size_t index = 0; index < items.count; ++index) {
        remember_skill_data_locked(items.objects[index]);
    }
    ReleaseSRWLockExclusive(&g_active_skill_lock);
}

void remember_single_skill_data(void* skill_data) {
    if (!skill_data) {
        return;
    }
    AcquireSRWLockExclusive(&g_active_skill_lock);
    remember_skill_data_locked(skill_data);
    ReleaseSRWLockExclusive(&g_active_skill_lock);
}

ObjectListItems active_skill_data_snapshot() {
    ObjectListItems snapshot{};
    AcquireSRWLockShared(&g_active_skill_lock);
    snapshot.count = (std::min)(g_active_skill_data_count,
                                snapshot.objects.size());
    for (std::size_t index = 0; index < snapshot.count; ++index) {
        snapshot.objects[index] = g_active_skill_data[index];
    }
    snapshot.valid = snapshot.count > 0;
    ReleaseSRWLockShared(&g_active_skill_lock);
    return snapshot;
}

void clear_active_skill_data() {
    AcquireSRWLockExclusive(&g_active_skill_lock);
    g_active_skill_data.fill(nullptr);
    g_active_skill_data_count = 0;
    ReleaseSRWLockExclusive(&g_active_skill_lock);
    g_skill_catalog_active_hero_id.store(INT_MIN, std::memory_order_release);
    g_skill_catalog_active_hero_type_id.store(INT_MIN,
                                              std::memory_order_release);
    g_skill_catalog_active_hero_turn_count.store(INT_MIN,
                                                 std::memory_order_release);
    g_skill_catalog_active_hero_form_index.store(INT_MIN,
                                                 std::memory_order_release);
    g_skill_catalog_active_hero_skills_update_counter.store(
        INT_MIN, std::memory_order_release);
}

void diagnostic_dictionary_keys(const char* event, void* dictionary) {
    const IntDictionaryKeys keys = read_int_dictionary_keys(dictionary);
    std::ostringstream message;
    message << event << " dictionary=" << dictionary
            << " valid=" << (keys.valid ? 1 : 0)
            << " stage=" << keys.stage
            << " reported_count=" << keys.reported_count
            << " entries_offset=" << keys.entries_offset
            << " count_offset=" << keys.count_offset
            << " array_length=" << keys.array_length
            << " entry_size=" << keys.entry_size
            << " key_offset=" << keys.key_offset
            << " hash_offset=" << keys.hash_offset << " keys=[";
    for (std::size_t index = 0; index < keys.count; ++index) {
        if (index) {
            message << ',';
        }
        message << keys.values[index];
    }
    message << ']';
    diagnostic(message.str());
}

ResolvedText resolve_object_name(void* object);

bool safe_runtime_invoke_object(const MethodInfo* method, void* instance,
                                void** result) {
    if (!method || !result) {
        return false;
    }
    __try {
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, nullptr, &exception);
        if (exception || !*result || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

void* refresh_app_model_instance() {
    void* latest = nullptr;
    if (safe_runtime_invoke_object(g_app_model_instance_method, nullptr,
                                   &latest) && latest) {
        g_app_model_instance.store(latest, std::memory_order_release);
        return latest;
    }
    // AppModel is destroyed and recreated during scene/account transitions.
    // A failed singleton lookup must never revive an earlier native pointer.
    g_app_model_instance.store(nullptr, std::memory_order_release);
    return nullptr;
}

bool safe_runtime_lookup_by_id(const MethodInfo* method, void* instance,
                               std::int32_t type_id, void** result) {
    if (!method || !instance || !result) {
        return false;
    }
    __try {
        bool throw_if_missing = false;
        void* parameters[2] = {&type_id, &throw_if_missing};
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, parameters, &exception);
        if (exception || !*result || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

bool safe_runtime_invoke_avatar_url(const MethodInfo* method, void* instance,
                                    std::int32_t form_index, void** result) {
    if (!method || !instance || !result) {
        return false;
    }
    __try {
        // A zeroed Nullable<int> represents a missing skin id.  Keeping both the
        // value and has-value storage zero also makes this independent of the
        // generated field order used by this Unity/IL2CPP build.
        std::uint64_t nullable_skin_id = 0;
        void* parameters[2] = {&nullable_skin_id, &form_index};
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, parameters, &exception);
        return !exception && *result;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

void* static_data_section(const char* field_name) {
    void* static_data = nullptr;
    void* app_model = refresh_app_model_instance();
    if (!app_model || !safe_runtime_invoke_object(
            g_app_model_static_data_method, app_model, &static_data)) {
        g_static_data.store(nullptr, std::memory_order_release);
        return nullptr;
    }
    // Read the current owner's StaticData, retained by the enclosing capture.
    // The probe-time snapshot may already have been collected after a reload.
    g_static_data.store(static_data, std::memory_order_release);
    Il2CppClass* static_data_class = nullptr;
    std::size_t field_offset = 0;
    void* section = nullptr;
    if (!safe_read(static_data, 0, static_data_class) || !static_data_class ||
        !find_field_offset(static_data_class, field_name, nullptr, field_offset) ||
        !safe_read(static_data, field_offset, section)) {
        return nullptr;
    }
    return section;
}

bool read_nullable_int_field(void* object, const char* field_name,
                             bool& has_value, std::int32_t& value) {
    has_value = false;
    value = 0;
    Il2CppClass* klass = nullptr;
    std::size_t offset = 0;
    if (!safe_read(object, 0, klass) || !klass ||
        !find_field_offset(klass, field_name, nullptr, offset)) {
        return false;
    }
    bool present = false;
    std::int32_t candidate = 0;
    if (!safe_read(object, offset, present) ||
        !safe_read(object, offset + 4, candidate)) {
        return false;
    }
    has_value = present;
    value = candidate;
    return true;
}

void append_int_list(std::ostringstream& output, const IntListItems& values) {
    output << '[';
    for (std::size_t index = 0; index < values.count; ++index) {
        if (index) {
            output << ',';
        }
        output << values.values[index];
    }
    output << ']';
}

bool try_get_current_chimera_prize_offset(std::int32_t& prize_offset) {
    prize_offset = 0;
    if (g_shared_model_utc_now_method && g_chimera_settings_method &&
        g_chimera_prize_offset_method) {
        void* now_boxed = nullptr;
        void* settings = nullptr;
        if (safe_runtime_invoke_object(g_shared_model_utc_now_method, nullptr,
                                       &now_boxed) &&
            safe_runtime_invoke_object(g_chimera_settings_method, nullptr,
                                       &settings) &&
            now_boxed && settings) {
            __try {
                void* now = g_api.object_unbox(now_boxed);
                void* parameters[2] = {now, settings};
                void* exception = nullptr;
                void* boxed_offset = now
                    ? g_api.runtime_invoke(g_chimera_prize_offset_method,
                                           nullptr, parameters, &exception)
                    : nullptr;
                void* unboxed_offset = boxed_offset && !exception
                    ? g_api.object_unbox(boxed_offset)
                    : nullptr;
                if (unboxed_offset) {
                    const std::int32_t candidate =
                        *reinterpret_cast<std::int32_t*>(unboxed_offset);
                    if (candidate >= 0 && candidate < 4096) {
                        prize_offset = candidate;
                        return true;
                    }
                }
            } __except (EXCEPTION_EXECUTE_HANDLER) {
            }
        }
    }

    // The server-owned ChimeraData exposes the current prize offset directly.
    // It is an adequate startup fallback if the time-aware game helper is not
    // available yet (for example while services are still initializing).
    void* dynamic_data = nullptr;
    std::int32_t candidate = 0;
    if (safe_runtime_invoke_object(g_chimera_dynamic_data_method, nullptr,
                                   &dynamic_data) &&
        safe_read_field(dynamic_data, "PrizeOffset", nullptr, candidate) &&
        candidate >= 0 && candidate < 4096) {
        prize_offset = candidate;
        return true;
    }
    return false;
}

void* find_chimera_challenge_reward(void* chimera_type,
                                    std::int32_t form,
                                    std::int32_t part,
                                    std::int32_t difficulty,
                                    std::int32_t prize_offset) {
    void* reward_groups_list = nullptr;
    if (!safe_read_field(chimera_type, "ChimeraChallengeRewards", nullptr,
                         reward_groups_list) ||
        !reward_groups_list) {
        return nullptr;
    }
    const ObjectListItems reward_groups =
        read_object_list(reward_groups_list);
    std::size_t first_match = reward_groups.count;
    for (std::size_t index = 0; index < reward_groups.count; ++index) {
        void* group = reward_groups.objects[index];
        std::int32_t group_form = -1;
        std::int32_t group_part = -1;
        if (!safe_read_field(group, "Form", nullptr, group_form) ||
            !safe_read_field(group, "Part", nullptr, group_part) ||
            group_form != form || group_part != part) {
            continue;
        }
        first_match = index;
        break;
    }
    if (first_match >= reward_groups.count || reward_groups.count == 0) {
        return nullptr;
    }
    const std::int64_t count =
        static_cast<std::int64_t>(reward_groups.count);
    std::int64_t normalized_offset = prize_offset % count;
    if (normalized_offset < 0) {
        normalized_offset += count;
    }
    const std::size_t selected_index = static_cast<std::size_t>(
        (static_cast<std::int64_t>(first_match) + normalized_offset) % count);
    void* selected_group = reward_groups.objects[selected_index];
    void* rewards_by_difficulty = nullptr;
    if (!safe_read_field(selected_group, "RewardsByChallengeDifficulty",
                         nullptr, rewards_by_difficulty) ||
        !rewards_by_difficulty) {
        return nullptr;
    }
    const IntObjectDictionaryItems rewards =
        read_int_object_dictionary(rewards_by_difficulty);
    for (std::size_t reward_index = 0; reward_index < rewards.count;
         ++reward_index) {
        if (rewards.keys[reward_index] == difficulty) {
            return rewards.objects[reward_index];
        }
    }
    return nullptr;
}

void append_flexible_reward(std::ostringstream& output, void* reward,
                            Il2CppClass* flexible_reward_type_class,
                            Il2CppClass* resource_type_id_class) {
    if (!reward) {
        output << "null";
        return;
    }
    std::int32_t roll_count = 0;
    void* rewards_list = nullptr;
    safe_read_field(reward, "Count", nullptr, roll_count);
    safe_read_field(reward, "Rewards", nullptr, rewards_list);
    const ObjectListItems entries = read_object_list(rewards_list);
    output << "{\"rollCount\":" << roll_count << ",\"entries\":[";
    for (std::size_t index = 0; index < entries.count; ++index) {
        if (index) {
            output << ',';
        }
        void* entry = entries.objects[index];
        std::int32_t type = 0;
        std::int32_t min_count = 0;
        std::int32_t max_count = 0;
        double probability = 0.0;
        bool has_resource = false;
        std::int32_t resource_type = 0;
        bool has_market_item = false;
        std::int32_t market_item_id = 0;
        safe_read_field(entry, "Type", nullptr, type);
        safe_read_field(entry, "Probability", nullptr, probability);
        safe_read_field(entry, "MinCount", nullptr, min_count);
        safe_read_field(entry, "MaxCount", nullptr, max_count);
        read_nullable_int_field(entry, "ResourceTypeId", has_resource,
                                resource_type);
        read_nullable_int_field(entry, "BlackMarketItemId", has_market_item,
                                market_item_id);
        output << "{\"typeId\":" << type << ",\"type\":\""
               << json_escape(enum_member_name(flexible_reward_type_class,
                                               type))
               << "\",\"probability\":" << probability
               << ",\"minCount\":" << min_count
               << ",\"maxCount\":" << max_count;
        if (has_resource) {
            output << ",\"resourceTypeId\":" << resource_type
                   << ",\"resourceType\":\""
                   << json_escape(enum_member_name(resource_type_id_class,
                                                   resource_type))
                   << '"';
        }
        if (has_market_item) {
            output << ",\"blackMarketItemId\":" << market_item_id;
        }
        output << '}';
    }
    output << "]}";
}

void append_flexible_reward_signature(std::ostringstream& output,
                                      void* reward) {
    if (!reward) {
        output << "reward:null;";
        return;
    }
    std::int32_t roll_count = 0;
    void* rewards_list = nullptr;
    safe_read_field(reward, "Count", nullptr, roll_count);
    safe_read_field(reward, "Rewards", nullptr, rewards_list);
    const ObjectListItems entries = read_object_list(rewards_list);
    output << "rolls:" << roll_count << ':' << entries.count << ';';
    for (std::size_t index = 0; index < entries.count; ++index) {
        void* entry = entries.objects[index];
        std::int32_t type = 0;
        std::int32_t min_count = 0;
        std::int32_t max_count = 0;
        double probability = 0.0;
        bool has_resource = false;
        std::int32_t resource_type = 0;
        bool has_market_item = false;
        std::int32_t market_item_id = 0;
        safe_read_field(entry, "Type", nullptr, type);
        safe_read_field(entry, "Probability", nullptr, probability);
        safe_read_field(entry, "MinCount", nullptr, min_count);
        safe_read_field(entry, "MaxCount", nullptr, max_count);
        read_nullable_int_field(entry, "ResourceTypeId", has_resource,
                                resource_type);
        read_nullable_int_field(entry, "BlackMarketItemId", has_market_item,
                                market_item_id);
        output << type << ',' << probability << ',' << min_count << ','
               << max_count << ',' << (has_resource ? resource_type : -1)
               << ',' << (has_market_item ? market_item_id : -1) << ';';
    }
}

void append_static_chimera_signatures(
    std::ostringstream& trial_definitions,
    std::ostringstream& reward_rotation,
    std::ostringstream& attribute_rotation,
    std::int32_t prize_offset) {
    void* alliance_data = static_data_section("AllianceData");
    void* chimera_types_list = nullptr;
    if (!alliance_data ||
        !safe_read_field(alliance_data, "ChimeraTypes", nullptr,
                         chimera_types_list) ||
        !chimera_types_list) {
        trial_definitions << "unavailable";
        reward_rotation << "unavailable";
        attribute_rotation << "unavailable";
        return;
    }
    const ObjectListItems chimera_types =
        read_object_list(chimera_types_list);
    for (std::size_t type_index = 0; type_index < chimera_types.count;
         ++type_index) {
        void* chimera_type = chimera_types.objects[type_index];
        std::int32_t alliance_difficulty = 0;
        std::int64_t health = 0;
        void* stage_ids_list = nullptr;
        void* challenges_dictionary = nullptr;
        safe_read_field(chimera_type, "DifficultyId", nullptr,
                        alliance_difficulty);
        safe_read_field(chimera_type, "Health", nullptr, health);
        safe_read_field(chimera_type, "StageIds", nullptr, stage_ids_list);
        safe_read_field(chimera_type, "_challengeTypeById", nullptr,
                        challenges_dictionary);
        const IntListItems stage_ids = read_int_list(stage_ids_list);
        const IntObjectDictionaryItems challenges =
            read_int_object_dictionary(challenges_dictionary);
        attribute_rotation << "difficulty:" << alliance_difficulty
                           << ",health:" << health << ",stages:";
        for (std::size_t index = 0; index < stage_ids.count; ++index) {
            attribute_rotation << stage_ids.values[index] << ',';
        }
        attribute_rotation << ';';
        trial_definitions << "difficulty:" << alliance_difficulty
                          << ";trials:";
        reward_rotation << "difficulty:" << alliance_difficulty
                        << ";rewards:";
        for (std::size_t challenge_index = 0;
             challenge_index < challenges.count; ++challenge_index) {
            void* challenge_type = challenges.objects[challenge_index];
            std::int32_t skill_type_id = 0;
            std::int32_t form = 0;
            std::int32_t part = 0;
            std::int32_t challenge_difficulty = 0;
            void* effects_list = nullptr;
            safe_read_field(challenge_type, "SkillTypeId", nullptr,
                            skill_type_id);
            safe_read_field(challenge_type, "Form", nullptr, form);
            safe_read_field(challenge_type, "Part", nullptr, part);
            safe_read_field(challenge_type, "Difficulty", nullptr,
                            challenge_difficulty);
            safe_read_field(challenge_type, "Effects", nullptr,
                            effects_list);
            const IntListItems effects = read_int_list(effects_list);
            trial_definitions << challenges.keys[challenge_index] << ','
                              << skill_type_id << ',' << form << ',' << part
                              << ',' << challenge_difficulty << ",effects:";
            for (std::size_t effect_index = 0;
                 effect_index < effects.count; ++effect_index) {
                trial_definitions << effects.values[effect_index] << ',';
            }
            trial_definitions << ';';
            reward_rotation << "trial:"
                            << challenges.keys[challenge_index] << ';';
            append_flexible_reward_signature(
                reward_rotation,
                find_chimera_challenge_reward(
                    chimera_type, form, part, challenge_difficulty,
                    prize_offset));
        }
    }
}

void append_static_chimera_catalog(
    std::ostringstream& output,
    Il2CppClass* alliance_difficulty_class,
    Il2CppClass* form_class,
    Il2CppClass* part_class,
    Il2CppClass* challenge_difficulty_class,
    Il2CppClass* status_effect_type_id_class,
    Il2CppClass* flexible_reward_type_class,
    Il2CppClass* resource_type_id_class,
    std::int32_t prize_offset,
    std::int32_t selected_alliance_difficulty = INT_MIN) {
    void* alliance_data = static_data_section("AllianceData");
    void* chimera_types_list = nullptr;
    if (!alliance_data ||
        !safe_read_field(alliance_data, "ChimeraTypes", nullptr,
                         chimera_types_list) ||
        !chimera_types_list) {
        output << "{\"available\":false,\"difficulties\":[]}";
        return;
    }
    const ObjectListItems chimera_types =
        read_object_list(chimera_types_list);
    output << "{\"available\":true,\"difficulties\":[";
    bool first_type = true;
    for (std::size_t type_index = 0; type_index < chimera_types.count;
         ++type_index) {
        void* chimera_type = chimera_types.objects[type_index];
        std::int32_t alliance_difficulty = 0;
        std::int64_t health = 0;
        void* stage_ids_list = nullptr;
        void* challenges_dictionary = nullptr;
        safe_read_field(chimera_type, "DifficultyId", nullptr,
                        alliance_difficulty);
        if (selected_alliance_difficulty != INT_MIN &&
            alliance_difficulty != selected_alliance_difficulty) {
            continue;
        }
        if (!first_type) {
            output << ',';
        }
        first_type = false;
        safe_read_field(chimera_type, "Health", nullptr, health);
        safe_read_field(chimera_type, "StageIds", nullptr, stage_ids_list);
        safe_read_field(chimera_type, "_challengeTypeById", nullptr,
                        challenges_dictionary);
        const IntListItems stage_ids = read_int_list(stage_ids_list);
        const IntObjectDictionaryItems challenges =
            read_int_object_dictionary(challenges_dictionary);
        output << "{\"difficultyId\":" << alliance_difficulty
               << ",\"difficulty\":\""
               << json_escape(enum_member_name(alliance_difficulty_class,
                                               alliance_difficulty))
               << "\",\"health\":" << health << ",\"stageIds\":";
        append_int_list(output, stage_ids);
        output << ",\"trials\":[";
        for (std::size_t challenge_index = 0;
             challenge_index < challenges.count; ++challenge_index) {
            if (challenge_index) {
                output << ',';
            }
            void* challenge_type = challenges.objects[challenge_index];
            std::int32_t skill_type_id = 0;
            std::int32_t form = 0;
            std::int32_t part = 0;
            std::int32_t challenge_difficulty = 0;
            void* effects_list = nullptr;
            void* description_object = nullptr;
            safe_read_field(challenge_type, "SkillTypeId", nullptr,
                            skill_type_id);
            safe_read_field(challenge_type, "Form", nullptr, form);
            safe_read_field(challenge_type, "Part", nullptr, part);
            safe_read_field(challenge_type, "Difficulty", nullptr,
                            challenge_difficulty);
            safe_read_field(challenge_type, "Effects", nullptr,
                            effects_list);
            safe_read_field(challenge_type, "Description", nullptr,
                            description_object);
            const IntListItems effects = read_int_list(effects_list);
            const ResolvedText description =
                resolve_shared_text(description_object);
            output << "{\"id\":" << challenges.keys[challenge_index]
                   << ",\"skillTypeId\":" << skill_type_id
                   << ",\"formId\":" << form << ",\"form\":\""
                   << json_escape(enum_member_name(form_class, form))
                   << "\",\"partId\":" << part << ",\"part\":\""
                   << json_escape(enum_member_name(part_class, part))
                   << "\",\"difficultyId\":" << challenge_difficulty
                   << ",\"difficulty\":\""
                   << json_escape(enum_member_name(
                          challenge_difficulty_class,
                          challenge_difficulty))
                   << "\",\"name\":\""
                   << json_escape(enum_member_name(form_class, form) + "/" +
                                  enum_member_name(part_class, part) + "/" +
                                  enum_member_name(challenge_difficulty_class,
                                                   challenge_difficulty))
                   << "\",\"descriptionKey\":\""
                   << json_escape(description.key)
                   << "\",\"description\":\""
                   << json_escape(description.display) << "\",\"effects\":[";
            for (std::size_t effect_index = 0;
                 effect_index < effects.count; ++effect_index) {
                if (effect_index) {
                    output << ',';
                }
                const std::int32_t effect_id = effects.values[effect_index];
                output << "{\"id\":" << effect_id << ",\"name\":\""
                       << json_escape(enum_member_name(
                              status_effect_type_id_class, effect_id))
                       << "\"}";
            }
            output << "],\"reward\":";
            append_flexible_reward(
                output,
                find_chimera_challenge_reward(
                    chimera_type, form, part, challenge_difficulty,
                    prize_offset),
                flexible_reward_type_class, resource_type_id_class);
            output << '}';
        }
        output << "]}";
    }
    output << "]}";
}

std::string chimera_rotation_metadata_json(std::int32_t prize_offset,
                                           bool prize_offset_available) {
    void* alliance_data = static_data_section("AllianceData");
    void* sequence_dictionary = nullptr;
    std::int32_t turns_between_forms = 0;
    if (alliance_data) {
        safe_read_field(alliance_data, "ChimeraSequenceForms", nullptr,
                        sequence_dictionary);
        safe_read_field(alliance_data, "ChimeraTurnsCountBetweenForm", nullptr,
                        turns_between_forms);
    }
    IntIntDictionaryItems sequence =
        read_int_int_dictionary(sequence_dictionary);
    for (std::size_t left = 0; left < sequence.count; ++left) {
        for (std::size_t right = left + 1; right < sequence.count; ++right) {
            if (sequence.keys[right] < sequence.keys[left]) {
                (std::swap)(sequence.keys[left], sequence.keys[right]);
                (std::swap)(sequence.values[left], sequence.values[right]);
            }
        }
    }
    std::ostringstream output;
    output << "{\"prizeOffset\":" << prize_offset
           << ",\"prizeOffsetAvailable\":"
           << (prize_offset_available ? "true" : "false")
           << ",\"turnsBetweenForms\":" << turns_between_forms
           << ",\"formSequence\":[";
    for (std::size_t index = 0; index < sequence.count; ++index) {
        if (index) {
            output << ',';
        }
        output << "{\"sequenceIndex\":" << sequence.keys[index]
               << ",\"formId\":" << sequence.values[index]
               << ",\"form\":\""
               << json_escape(enum_member_name(g_chimera_form_class,
                                               sequence.values[index]))
               << "\"}";
    }
    output << "]}";
    return output.str();
}

std::uint64_t fnv1a64(const std::string& value) {
    std::uint64_t hash = 14695981039346656037ULL;
    for (const unsigned char byte : value) {
        hash ^= byte;
        hash *= 1099511628211ULL;
    }
    return hash;
}

std::string fingerprint_text(std::uint64_t fingerprint) {
    std::ostringstream output;
    output << "fnv1a64:" << std::hex << std::setfill('0') << std::setw(16)
           << fingerprint;
    return output.str();
}

bool refresh_chimera_rotation_catalog(bool force) {
    std::int32_t prize_offset = 0;
    const bool prize_offset_available =
        try_get_current_chimera_prize_offset(prize_offset);
    std::ostringstream full_catalog;
    append_static_chimera_catalog(
        full_catalog, g_alliance_chimera_difficulty_class,
        g_chimera_form_class, g_chimera_challenge_part_class,
        g_chimera_challenge_difficulty_class,
        g_status_effect_type_id_class, g_flexible_reward_type_class,
        g_resource_type_id_class, prize_offset);
    const std::string catalog_json = full_catalog.str();
    const std::string status_effects_json =
        enum_catalog_json(g_status_effect_type_id_class);
    const std::string metadata_json = chimera_rotation_metadata_json(
        prize_offset, prize_offset_available);
    std::ostringstream trial_definition_signature;
    std::ostringstream reward_rotation_signature;
    std::ostringstream attribute_rotation_signature;
    append_static_chimera_signatures(
        trial_definition_signature, reward_rotation_signature,
        attribute_rotation_signature, prize_offset);
    const std::string trial_definition_fingerprint = fingerprint_text(
        fnv1a64(trial_definition_signature.str()));
    const std::string reward_rotation_fingerprint = fingerprint_text(
        fnv1a64(reward_rotation_signature.str()));
    const std::string attribute_rotation_fingerprint = fingerprint_text(
        fnv1a64(attribute_rotation_signature.str() + "|" + metadata_json));
    const std::string fingerprint = fingerprint_text(fnv1a64(
        trial_definition_fingerprint + "|" + reward_rotation_fingerprint +
        "|" + attribute_rotation_fingerprint + "|" + status_effects_json));

    AcquireSRWLockShared(&g_chimera_catalog_lock);
    const bool unchanged = fingerprint == g_chimera_rotation_fingerprint;
    ReleaseSRWLockShared(&g_chimera_catalog_lock);
    if (!force && unchanged) {
        return false;
    }

    std::array<std::string, 7> by_difficulty{};
    for (std::int32_t difficulty = 1;
         difficulty < static_cast<std::int32_t>(by_difficulty.size());
         ++difficulty) {
        std::ostringstream selected;
        append_static_chimera_catalog(
            selected, g_alliance_chimera_difficulty_class,
            g_chimera_form_class, g_chimera_challenge_part_class,
            g_chimera_challenge_difficulty_class,
            g_status_effect_type_id_class, g_flexible_reward_type_class,
            g_resource_type_id_class, prize_offset, difficulty);
        by_difficulty[difficulty] = selected.str();
    }

    std::ostringstream identity;
    identity << "{\"catalogFingerprint\":\""
             << json_escape(fingerprint)
             << "\",\"trialDefinitionFingerprint\":\""
             << json_escape(trial_definition_fingerprint)
             << "\",\"rewardRotationFingerprint\":\""
             << json_escape(reward_rotation_fingerprint)
             << "\",\"attributeRotationFingerprint\":\""
             << json_escape(attribute_rotation_fingerprint)
             << "\",\"metadata\":"
             << metadata_json << '}';
    std::ostringstream payload;
    payload << "{\"type\":\"chimera_rotation_catalog\",\"schemaVersion\":2"
            << ",\"pid\":" << GetCurrentProcessId()
            << ",\"observedAtTick\":" << GetTickCount64()
            << ",\"identity\":" << identity.str()
             << ",\"catalog\":" << catalog_json
             << ",\"statusEffects\":" << status_effects_json
             << ",\"hydraHeads\":";
    append_static_hydra_head_catalog(payload);
    payload << '}';

    AcquireSRWLockExclusive(&g_chimera_catalog_lock);
    g_chimera_catalog_by_difficulty = std::move(by_difficulty);
    g_chimera_rotation_identity_json = identity.str();
    g_chimera_rotation_fingerprint = fingerprint;
    ReleaseSRWLockExclusive(&g_chimera_catalog_lock);
    if (g_shared_state) {
        publish_shared_json(g_shared_state->rotation_catalog, payload.str());
    }
    diagnostic("chimera_rotation_catalog_published fingerprint=" +
               fingerprint + " bytes=" +
               std::to_string(payload.str().size()) + " prize_offset=" +
               std::to_string(prize_offset) + " offset_available=" +
               (prize_offset_available ? "1" : "0"));
    return true;
}

struct ChimeraTrialStaticIdentity {
    std::int32_t difficulty_id{};
    std::int32_t form_id{};
    std::int32_t part_id{};
    std::int32_t challenge_difficulty_id{};
};

ChimeraTrialStaticIdentity alliance_chimera_trial_identity(
    std::int32_t trial_id) {
    if (trial_id <= 0) {
        return {};
    }
    void* alliance_data = static_data_section("AllianceData");
    void* chimera_types_list = nullptr;
    if (!alliance_data ||
        !safe_read_field(alliance_data, "ChimeraTypes", nullptr,
                         chimera_types_list) ||
        !chimera_types_list) {
        return {};
    }
    const ObjectListItems chimera_types =
        read_object_list(chimera_types_list);
    for (std::size_t index = 0; index < chimera_types.count; ++index) {
        void* chimera_type = chimera_types.objects[index];
        void* challenges_dictionary = nullptr;
        std::int32_t difficulty = 0;
        if (!safe_read_field(chimera_type, "DifficultyId", nullptr,
                             difficulty) ||
            !safe_read_field(chimera_type, "_challengeTypeById", nullptr,
                             challenges_dictionary) ||
            !challenges_dictionary) {
            continue;
        }
        const IntObjectDictionaryItems challenges =
            read_int_object_dictionary(challenges_dictionary);
        for (std::size_t challenge_index = 0;
             challenge_index < challenges.count; ++challenge_index) {
            if (challenges.keys[challenge_index] == trial_id) {
                std::int32_t form = 0;
                std::int32_t part = 0;
                std::int32_t challenge_difficulty = 0;
                safe_read_field(challenges.objects[challenge_index], "Form",
                                nullptr, form);
                safe_read_field(challenges.objects[challenge_index], "Part",
                                nullptr, part);
                safe_read_field(challenges.objects[challenge_index],
                                "Difficulty", nullptr,
                                challenge_difficulty);
                return {difficulty, form, part, challenge_difficulty};
            }
        }
    }
    return {};
}

std::int32_t alliance_chimera_difficulty_for_trial_id(
    std::int32_t trial_id) {
    return alliance_chimera_trial_identity(trial_id).difficulty_id;
}

std::int32_t chimera_last_rotation_turn_for_form(std::int32_t form_id) {
    if (form_id <= 0) {
        return 0;
    }
    void* alliance_data = static_data_section("AllianceData");
    void* sequence_dictionary = nullptr;
    if (!alliance_data ||
        !safe_read_field(alliance_data, "ChimeraSequenceForms", nullptr,
                         sequence_dictionary) ||
        !sequence_dictionary) {
        return 0;
    }
    const IntIntDictionaryItems sequence =
        read_int_int_dictionary(sequence_dictionary);
    std::int32_t last_turn = 0;
    for (std::size_t index = 0; index < sequence.count; ++index) {
        if (sequence.values[index] == form_id) {
            last_turn = (std::max)(last_turn, sequence.keys[index]);
        }
    }
    return last_turn;
}

ResolvedText resolve_static_type_name(const char* section_field,
                                      const char* getter,
                                      std::int32_t type_id) {
    void* section = static_data_section(section_field);
    Il2CppClass* section_class = nullptr;
    if (!safe_read(section, 0, section_class) || !section_class) {
        return {};
    }
    const MethodInfo* method =
        safe_class_method(section_class, getter, 2);
    void* type_object = nullptr;
    if (!safe_runtime_lookup_by_id(method, section, type_id, &type_object)) {
        return {};
    }
    return resolve_object_name(type_object);
}

void* find_static_hero_type(std::int32_t hero_type_id) {
    void* section = static_data_section("HeroData");
    Il2CppClass* section_class = nullptr;
    if (!safe_read(section, 0, section_class) || !section_class) {
        return nullptr;
    }

    // Team selection exposes hero type ids before a battle model exists.
    // Resolve them from StaticHeroData's already-populated dictionary first;
    // this is both cheaper and more reliable than a managed runtime invoke.
    void* dictionary = nullptr;
    if (safe_read_field(section, "HeroTypeById", nullptr, dictionary) &&
        dictionary) {
        const IntObjectDictionaryItems hero_types =
            read_int_object_dictionary(dictionary);
        for (std::size_t index = 0; index < hero_types.count; ++index) {
            if (hero_types.keys[index] == hero_type_id) {
                return hero_types.objects[index];
            }
        }
    }

    const MethodInfo* method =
        safe_class_method(section_class, "GetHeroType", 2);
    void* hero_type = nullptr;
    return safe_runtime_lookup_by_id(method, section, hero_type_id, &hero_type)
               ? hero_type
               : nullptr;
}

std::string resolve_hero_avatar(void* hero_type,
                                std::int32_t form_index) {
    Il2CppClass* hero_class = nullptr;
    if (!safe_read(hero_type, 0, hero_class) || !hero_class) {
        return {};
    }
    const MethodInfo* method =
        safe_class_method(hero_class, "AvatarUrl", 2);
    void* value = nullptr;
    if (!safe_runtime_invoke_avatar_url(method, hero_type, form_index, &value)) {
        return {};
    }
    return il2cpp_string_utf8(value);
}

std::string resolve_static_hero_avatar(std::int32_t hero_type_id,
                                       std::int32_t form_index) {
    return resolve_hero_avatar(find_static_hero_type(hero_type_id),
                               form_index);
}

ResolvedText resolve_static_hero_name(std::int32_t hero_type_id) {
    return resolve_static_type_name("HeroData", "GetHeroType", hero_type_id);
}

ResolvedText resolve_static_skill_name(std::int32_t skill_type_id) {
    return resolve_static_type_name("SkillData", "GetSkillType", skill_type_id);
}

void* find_static_skill_type(std::int32_t skill_type_id) {
    void* section = static_data_section("SkillData");
    Il2CppClass* section_class = nullptr;
    if (skill_type_id <= 0 || !safe_read(section, 0, section_class) ||
        !section_class) {
        return nullptr;
    }
    const MethodInfo* method =
        safe_class_method(section_class, "GetSkillType", 2);
    void* skill_type = nullptr;
    return safe_runtime_lookup_by_id(method, section, skill_type_id,
                                     &skill_type)
               ? skill_type
               : nullptr;
}

ResolvedText resolve_object_name(void* object) {
    Il2CppClass* klass = nullptr;
    std::size_t name_offset = 0;
    void* shared_name = nullptr;
    if (!safe_read(object, 0, klass) || !klass ||
        !find_field_offset(klass, "Name", nullptr, name_offset) ||
        !safe_read(object, name_offset, shared_name)) {
        return {};
    }
    return resolve_shared_text(shared_name);
}

ResolvedText resolve_object_description(void* object) {
    Il2CppClass* klass = nullptr;
    std::size_t description_offset = 0;
    void* shared_description = nullptr;
    if (!safe_read(object, 0, klass) || !klass ||
        !find_field_offset(klass, "Description", nullptr,
                           description_offset) ||
        !safe_read(object, description_offset, shared_description)) {
        return {};
    }
    return resolve_shared_text(shared_description);
}

void* find_skill_type(void* hero_type, std::int32_t wanted_type_id) {
    Il2CppClass* hero_class = nullptr;
    if (!safe_read(hero_type, 0, hero_class) || !hero_class) {
        return nullptr;
    }
    const MethodInfo* get_all_skills =
        g_api.class_get_method_from_name(hero_class, "get_AllSkillTypes", 0);
    void* list = nullptr;
    if (!safe_runtime_invoke_object(get_all_skills, hero_type, &list)) {
        return nullptr;
    }
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0;
    std::size_t size_offset = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    std::size_t array_length = 0;
    if (!safe_read(list, 0, list_class) || !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(list, items_offset, items) || !items ||
        !safe_read(list, size_offset, size) || size < 0 || size > 64 ||
        !safe_read(items, 24, array_length)) {
        return nullptr;
    }
    const std::size_t used = (std::min)(static_cast<std::size_t>(size),
                                        array_length);
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0; index < used; ++index) {
        void* skill_type = nullptr;
        Il2CppClass* skill_class = nullptr;
        std::size_t id_offset = 0;
        std::int32_t type_id = 0;
        if (!safe_read(vector, index * sizeof(void*), skill_type) ||
            !safe_read(skill_type, 0, skill_class) || !skill_class ||
            !find_field_offset(skill_class, "Id", nullptr, id_offset) ||
            !safe_read(skill_type, id_offset, type_id)) {
            continue;
        }
        if (type_id == wanted_type_id) {
            return skill_type;
        }
    }
    return nullptr;
}

void diagnostic_actor_names(const char* event, void* dictionary,
                            std::int32_t wanted_skill_type_id) {
    const IntObjectDictionaryItems items =
        read_int_object_dictionary(dictionary);
    if (!items.valid) {
        diagnostic(std::string(event) + " names_unavailable=1");
        return;
    }
    for (std::size_t index = 0; index < items.count; ++index) {
        void* actor = items.objects[index];
        Il2CppClass* actor_class = nullptr;
        const char* actor_class_name = "";
        std::int32_t hero_type_id = 0;
        void* hero_type = nullptr;
        if (safe_read(actor, 0, actor_class) && actor_class) {
            actor_class_name = g_api.class_get_name(actor_class);
            std::size_t hero_type_id_offset = 0;
            if (find_field_offset(actor_class, "HeroTypeId",
                                  "<HeroTypeId>k__BackingField",
                                  hero_type_id_offset)) {
                safe_read(actor, hero_type_id_offset, hero_type_id);
            }
            std::size_t hero_type_offset = 0;
            if (find_field_offset(actor_class, "_heroType", nullptr,
                                  hero_type_offset)) {
                safe_read(actor, hero_type_offset, hero_type);
            }
        }

        ResolvedText hero_name{};
        ResolvedText skill_name{};
        if (hero_type) {
            hero_name = resolve_object_name(hero_type);
            void* skill_type = find_skill_type(hero_type, wanted_skill_type_id);
            if (skill_type) {
                skill_name = resolve_object_name(skill_type);
            }
        }
        if (hero_name.display.empty() && hero_type_id > 0) {
            hero_name = resolve_static_hero_name(hero_type_id);
        }

        std::ostringstream message;
        message << event << " actor_id=" << items.keys[index]
                << " actor_class=" << (actor_class_name ? actor_class_name : "")
                << " hero_type_id=" << hero_type_id
                << " hero_name_key=\"" << hero_name.key << "\""
                << " hero_name=\"" << hero_name.display << "\"";
        if (!skill_name.key.empty() || !skill_name.display.empty()) {
            message << " skill_type_id=" << wanted_skill_type_id
                    << " skill_name_key=\"" << skill_name.key << "\""
                    << " skill_name=\"" << skill_name.display << "\"";
        }
        diagnostic(message.str());
    }
}

bool object_has_class_name(void* object, const char* expected) {
    Il2CppClass* klass = nullptr;
    if (!safe_read(object, 0, klass) || !klass || !g_api.class_get_name) {
        return false;
    }
    __try {
        const char* actual = g_api.class_get_name(klass);
        return actual && std::strcmp(actual, expected) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool object_derives_from(void* object, const char* expected) {
    Il2CppClass* klass = nullptr;
    if (!safe_read(object, 0, klass) || !klass || !g_api.class_get_name) {
        return false;
    }
    __try {
        for (int depth = 0; klass && depth < 16; ++depth) {
            const char* actual = g_api.class_get_name(klass);
            if (actual && std::strcmp(actual, expected) == 0) {
                return true;
            }
            klass = g_api.class_get_parent(klass);
        }
        return false;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool dictionary_contains(const IntDictionaryKeys& keys, std::int32_t wanted) {
    if (!keys.valid) {
        return false;
    }
    for (std::size_t index = 0; index < keys.count; ++index) {
        if (keys.values[index] == wanted) {
            return true;
        }
    }
    return false;
}

bool runtime_get_int(const MethodInfo* method, void* instance,
                     std::int32_t* value) {
    __try {
        void* exception = nullptr;
        void* result = g_api.runtime_invoke(method, instance, nullptr, &exception);
        if (exception || !result) {
            return false;
        }
        void* unboxed = g_api.object_unbox(result);
        if (!unboxed) {
            return false;
        }
        *value = *reinterpret_cast<std::int32_t*>(unboxed);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool runtime_get_bool(const MethodInfo* method, void* instance, bool* value) {
    __try {
        void* exception = nullptr;
        void* result = g_api.runtime_invoke(method, instance, nullptr, &exception);
        if (exception || !result) {
            return false;
        }
        void* unboxed = g_api.object_unbox(result);
        if (!unboxed) {
            return false;
        }
        *value = *reinterpret_cast<bool*>(unboxed);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool raw_runtime_invoke_void(const MethodInfo* method, void* instance,
                             void** managed_exception) {
    if (!method || !instance || !managed_exception) {
        return false;
    }
    *managed_exception = nullptr;
    __try {
        g_api.runtime_invoke(method, instance, nullptr, managed_exception);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool raw_format_runtime_exception(void* exception, char* message,
                                  int message_size, char* stack,
                                  int stack_size) {
    __try {
        if (g_api.format_exception) {
            g_api.format_exception(exception, message, message_size);
        }
        if (g_api.format_stack_trace) {
            g_api.format_stack_trace(exception, stack, stack_size);
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool safe_runtime_invoke_void(const MethodInfo* method, void* instance,
                              std::string* failure_reason = nullptr) {
    void* exception = nullptr;
    if (!raw_runtime_invoke_void(method, instance, &exception)) {
        diagnostic("runtime_invoke_void_native_exception");
        if (failure_reason) {
            *failure_reason = "native_exception";
        }
        return false;
    }
    if (!exception) {
        return true;
    }
    std::array<char, 2048> message{};
    std::array<char, 4096> stack{};
    raw_format_runtime_exception(exception, message.data(),
                                 static_cast<int>(message.size()),
                                 stack.data(), static_cast<int>(stack.size()));
    diagnostic(std::string("runtime_invoke_void_managed_exception message=\"") +
               json_escape(message.data()) + "\" stack=\"" +
               json_escape(stack.data()) + "\"");
    if (failure_reason) {
        *failure_reason = message.data();
        if (failure_reason->size() > 512) {
            failure_reason->resize(512);
        }
    }
    return false;
}

bool raw_runtime_invoke_one_bool_void(const MethodInfo* method, void* instance,
                                      bool value, void** managed_exception) {
    if (!method || !instance || !managed_exception) {
        return false;
    }
    *managed_exception = nullptr;
    __try {
        void* parameters[1] = {&value};
        g_api.runtime_invoke(method, instance, parameters, managed_exception);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool safe_runtime_invoke_one_bool_void(const MethodInfo* method,
                                       void* instance, bool value) {
    void* exception = nullptr;
    if (!raw_runtime_invoke_one_bool_void(method, instance, value,
                                          &exception)) {
        diagnostic("runtime_invoke_bool_native_exception");
        return false;
    }
    if (!exception) {
        return true;
    }
    std::array<char, 2048> message{};
    std::array<char, 4096> stack{};
    raw_format_runtime_exception(exception, message.data(),
                                 static_cast<int>(message.size()),
                                 stack.data(), static_cast<int>(stack.size()));
    diagnostic(std::string("runtime_invoke_bool_managed_exception message=\"") +
               json_escape(message.data()) + "\" stack=\"" +
               json_escape(stack.data()) + "\"");
    return false;
}

bool raw_runtime_invoke_two_bool_void(const MethodInfo* method, void* instance,
                                      bool first, bool second,
                                      void** managed_exception) {
    if (!method || !instance || !managed_exception) {
        return false;
    }
    *managed_exception = nullptr;
    __try {
        void* parameters[2] = {&first, &second};
        g_api.runtime_invoke(method, instance, parameters, managed_exception);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool safe_runtime_invoke_two_bool_void(const MethodInfo* method,
                                       void* instance, bool first,
                                       bool second) {
    void* exception = nullptr;
    if (!raw_runtime_invoke_two_bool_void(method, instance, first, second,
                                          &exception)) {
        diagnostic("runtime_invoke_two_bool_native_exception");
        return false;
    }
    if (!exception) {
        return true;
    }
    std::array<char, 2048> message{};
    std::array<char, 4096> stack{};
    raw_format_runtime_exception(exception, message.data(),
                                 static_cast<int>(message.size()),
                                 stack.data(), static_cast<int>(stack.size()));
    diagnostic(
        std::string("runtime_invoke_two_bool_managed_exception message=\"") +
        json_escape(message.data()) + "\" stack=\"" +
        json_escape(stack.data()) + "\"");
    return false;
}

bool raw_runtime_invoke_int_bool_void(const MethodInfo* method, void* instance,
                                      std::int32_t first, bool second,
                                      void** managed_exception) {
    if (!method || !instance || !managed_exception) {
        return false;
    }
    *managed_exception = nullptr;
    __try {
        void* parameters[2] = {&first, &second};
        g_api.runtime_invoke(method, instance, parameters, managed_exception);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool safe_runtime_invoke_int_bool_void(const MethodInfo* method,
                                       void* instance, std::int32_t first,
                                       bool second) {
    void* exception = nullptr;
    if (!raw_runtime_invoke_int_bool_void(method, instance, first, second,
                                          &exception)) {
        diagnostic("runtime_invoke_int_bool_native_exception");
        return false;
    }
    if (!exception) {
        return true;
    }
    std::array<char, 2048> message{};
    std::array<char, 4096> stack{};
    raw_format_runtime_exception(exception, message.data(),
                                 static_cast<int>(message.size()),
                                 stack.data(), static_cast<int>(stack.size()));
    diagnostic(
        std::string("runtime_invoke_int_bool_managed_exception message=\"") +
        json_escape(message.data()) + "\" stack=\"" +
        json_escape(stack.data()) + "\"");
    return false;
}

struct IntArraySnapshot {
    std::array<std::int32_t, 8> values{};
    std::size_t count{};
    bool valid{};
};

IntArraySnapshot read_int_array(void* array) {
    IntArraySnapshot snapshot{};
    std::size_t length = 0;
    if (!array || !safe_read(array, 24, length) || length > 64) {
        return snapshot;
    }
    snapshot.count = (std::min)(length, snapshot.values.size());
    auto* vector = static_cast<unsigned char*>(array) + 32;
    for (std::size_t index = 0; index < snapshot.count; ++index) {
        if (!safe_read(vector, index * sizeof(std::int32_t),
                       snapshot.values[index])) {
            snapshot = {};
            return snapshot;
        }
    }
    snapshot.valid = length <= snapshot.values.size();
    return snapshot;
}

bool runtime_get_fixed_raw(const MethodInfo* method, void* instance,
                           std::int64_t* raw_value) {
    if (!method || !raw_value) {
        return false;
    }
    __try {
        void* exception = nullptr;
        void* result = g_api.runtime_invoke(method, instance, nullptr, &exception);
        if (exception || !result) {
            return false;
        }
        void* unboxed = g_api.object_unbox(result);
        if (!unboxed) {
            return false;
        }
        *raw_value = *reinterpret_cast<std::int64_t*>(unboxed);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool runtime_get_fixed_raw_one_object(const MethodInfo* method,
                                      void* parameter,
                                      std::int64_t* raw_value) {
    if (!method || !parameter || !raw_value) {
        return false;
    }
    __try {
        void* parameters[1] = {parameter};
        void* exception = nullptr;
        void* result =
            g_api.runtime_invoke(method, nullptr, parameters, &exception);
        if (exception || !result) {
            return false;
        }
        void* unboxed = g_api.object_unbox(result);
        if (!unboxed) {
            return false;
        }
        *raw_value = *reinterpret_cast<std::int64_t*>(unboxed);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

const MethodInfo* find_hydra_total_damage_method(Il2CppClass* klass) {
    if (!klass) {
        return nullptr;
    }
    void* iterator = nullptr;
    while (const MethodInfo* method =
               g_api.class_get_methods(klass, &iterator)) {
        const char* name = g_api.method_get_name(method);
        if (!name || std::strcmp(name, "HydraTotalTakenDamage") != 0 ||
            g_api.method_get_param_count(method) != 1) {
            continue;
        }
        char* parameter_type =
            g_api.type_get_name(g_api.method_get_param(method, 0));
        const bool accepts_battle_hero = parameter_type &&
            std::strcmp(parameter_type,
                        "SharedModel.Battle.Core.Hero.BattleHero") == 0;
        if (parameter_type) {
            g_api.free(parameter_type);
        }
        if (accepts_battle_hero) {
            return method;
        }
    }
    return nullptr;
}

const MethodInfo* find_one_int_method(Il2CppClass* klass, const char* wanted) {
    for (int depth = 0; klass && depth < 8; ++depth) {
        void* iterator = nullptr;
        while (const MethodInfo* method =
                   g_api.class_get_methods(klass, &iterator)) {
            const char* name = g_api.method_get_name(method);
            if (!name || std::strcmp(name, wanted) != 0 ||
                g_api.method_get_param_count(method) != 1) {
                continue;
            }
            char* parameter_type =
                g_api.type_get_name(g_api.method_get_param(method, 0));
            const bool is_int = parameter_type &&
                std::strcmp(parameter_type, "System.Int32") == 0;
            if (parameter_type) {
                g_api.free(parameter_type);
            }
            if (is_int) {
                return method;
            }
        }
        klass = g_api.class_get_parent(klass);
    }
    return nullptr;
}

bool safe_runtime_invoke_one_int(const MethodInfo* method, void* instance,
                                 std::int32_t value, void** result) {
    if (!method || !instance || !result) {
        return false;
    }
    __try {
        void* parameters[1] = {&value};
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, parameters, &exception);
        return !exception && *result;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

bool safe_runtime_invoke_pointer_int(const MethodInfo* method, void* instance,
                                     void* pointer, std::int32_t value,
                                     void** result) {
    if (!method || !instance || !pointer || !result) {
        return false;
    }
    __try {
        void* parameters[2] = {pointer, &value};
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, parameters, &exception);
        return !exception && *result;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

bool safe_runtime_invoke_nullable_int_none(const MethodInfo* method,
                                           void* instance, void** result) {
    if (!method || !instance || !result) {
        return false;
    }
    __try {
        // A zero-initialized Nullable<Int32> represents null regardless of
        // whether this IL2CPP build lays out the value or hasValue field first.
        std::array<std::uint8_t, 8> nullable_int{};
        void* parameters[1] = {nullable_int.data()};
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, parameters,
                                       &exception);
        if (exception || !*result) {
            *result = nullptr;
            return false;
        }
        if (!retain_capture_object(*result)) {
            // All callers acquire AppModel.ReadUser. Even when a root cannot
            // be created, the acquired guard must release its managed read lock.
            void* dispose_exception = nullptr;
            raw_runtime_invoke_void(g_user_read_guard_dispose_method, *result, &dispose_exception);
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

bool safe_call_create_manual(void* generator, std::int32_t target_id,
                             std::int32_t skill_id, bool* waiting_after) {
    __try {
        void* arguments[2] = {&target_id, &skill_id};
        void* exception = nullptr;
        g_api.runtime_invoke(g_create_manual_method, generator, arguments,
                             &exception);
        if (exception) {
            return false;
        }
        *waiting_after = false;
        safe_read(generator, layout(kGeneratorWaiting), *waiting_after);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool safe_get_acceptable_targets(void* mode, void* skill_data,
                                 void** targets) {
    __try {
        *targets = g_original_get_acceptable_targets(
            mode, skill_data, g_acceptable_targets_method);
        return *targets != nullptr;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

std::int32_t canonical_runtime_hero_type_id(std::int32_t type_id) {
    // Runtime roster identities commonly use the trailing 6 variant while
    // SkillData keeps the catalog's trailing 0 identity.  They describe the
    // same champion and must not invalidate an otherwise exact turn guard.
    return type_id > 6 && type_id % 10 == 6 ? type_id - 6 : type_id;
}

bool is_chimera_type_id(std::int32_t type_id) {
    const std::int32_t canonical = canonical_runtime_hero_type_id(type_id);
    // The current game uses two Chimera catalog identities.  Runtime actors
    // expose their trailing-6 variants (26866/26876), while older guards only
    // accepted the first family.
    return canonical == 26860 || canonical == 26870;
}

struct AllianceBossIdentity {
    LONG mode{kTakeoverBossModeUnknown};
    LONG requested_mode{kTakeoverBossModeUnknown};
    bool started_selection_valid{};
    bool started_mode_matches{};
    bool active_hero_matches_team{};
    bool chimera_signal{};
    bool hydra_signal{};
    std::size_t boss_count{};
};

bool selection_contains_runtime_hero_type(
    const SelectionSnapshot& selection, std::int32_t active_hero_type_id) {
    if (active_hero_type_id <= 0) {
        return false;
    }
    const std::int32_t canonical_active =
        canonical_runtime_hero_type_id(active_hero_type_id);
    for (std::size_t index = 0; index < selection.hero_count; ++index) {
        if (canonical_runtime_hero_type_id(selection.hero_type_ids[index]) ==
            canonical_active) {
            return true;
        }
    }
    return false;
}

AllianceBossIdentity identify_alliance_boss(
    bool active_hero_valid, std::int32_t active_hero_type_id,
    bool chimera_preset, bool reported_hydra_battle,
    bool chimera_present, std::size_t boss_count) {
    AllianceBossIdentity identity{};
    identity.boss_count = boss_count;
    identity.chimera_signal = chimera_preset || chimera_present;
    identity.hydra_signal = reported_hydra_battle;
    if (g_takeover_state.load(std::memory_order_acquire) == 1) {
        identity.requested_mode =
            g_takeover_boss_mode.load(std::memory_order_acquire);
    }

    SelectionSnapshot started{};
    AcquireSRWLockShared(&g_ui_state_lock);
    started = g_last_started_selection;
    ReleaseSRWLockShared(&g_ui_state_lock);
    identity.started_selection_valid = started.valid;
    identity.active_hero_matches_team = identity.started_selection_valid &&
        active_hero_valid &&
        selection_contains_runtime_hero_type(started, active_hero_type_id);

    const auto started_matches = [&](LONG mode) {
        return identity.started_selection_valid &&
            started.hydra == (mode == kTakeoverBossModeHydra);
    };
    const auto set_mode = [&](LONG mode) {
        identity.mode = mode;
        identity.started_mode_matches = started_matches(mode);
    };

    // The controller-selected mode and the exact team used to start this
    // battle are the primary identity. Area, region and kind IDs are omitted
    // deliberately: the game can change them between rotations. Runtime boss
    // objects are still required so a stale takeover cannot target a menu or
    // an unrelated empty encounter.
    if (identity.requested_mode == kTakeoverBossModeChimera) {
        if ((identity.started_selection_valid && started.hydra) ||
            reported_hydra_battle || boss_count == 0) {
            return identity;
        }
        if (identity.chimera_signal ||
            (started_matches(kTakeoverBossModeChimera) &&
             identity.active_hero_matches_team)) {
            set_mode(kTakeoverBossModeChimera);
        }
        return identity;
    }
    if (identity.requested_mode == kTakeoverBossModeHydra) {
        if ((identity.started_selection_valid && !started.hydra) ||
            identity.chimera_signal || boss_count == 0) {
            return identity;
        }
        if (reported_hydra_battle ||
            (started_matches(kTakeoverBossModeHydra) &&
             (identity.active_hero_matches_team || boss_count >= 2))) {
            set_mode(kTakeoverBossModeHydra);
        }
        return identity;
    }

    // Fallback for diagnostic/manual attachment tools that do not yet send an
    // explicit mode. These paths still need a native boss flag or the team
    // captured by the corresponding preparation dialog.
    if (identity.chimera_signal && !reported_hydra_battle && boss_count > 0) {
        set_mode(kTakeoverBossModeChimera);
    } else if (!identity.chimera_signal && boss_count > 0 &&
               (reported_hydra_battle ||
                (started_matches(kTakeoverBossModeHydra) &&
                 (identity.active_hero_matches_team || boss_count >= 2)))) {
        set_mode(kTakeoverBossModeHydra);
    }
    return identity;
}

bool read_model_boss_guard(const QueueCommandRequest& request, void* mode,
                           std::int32_t expected_active_hero_type_id,
                           std::size_t boss_count,
                           std::int32_t& area_id,
                           std::int32_t& region_id) {
    void* processor = nullptr;
    void* context = nullptr;
    void* state = nullptr;
    if (!safe_read(mode, layout(kModeProcessor), processor) || !processor ||
        !safe_read_field(processor, "<Context>k__BackingField", "Context",
                         context) ||
        !context || !safe_read_field(context, "State", nullptr, state) ||
        !state) {
        diagnostic("command_rejected reason=model_context_unavailable");
        return false;
    }

    Il2CppClass* context_class = nullptr;
    if (!safe_read(context, 0, context_class) || !context_class) {
        diagnostic("command_rejected reason=model_context_class_unavailable");
        return false;
    }
    const MethodInfo* area_method = g_api.class_get_method_from_name(
        context_class, "get_CurrentAreaTypeId", 0);
    const MethodInfo* region_method = g_api.class_get_method_from_name(
        context_class, "get_CurrentRegionTypeId", 0);
    area_id = INT_MIN;
    region_id = INT_MIN;
    if (!runtime_get_int(area_method, context, &area_id)) {
        diagnostic("command_rejected reason=model_area_unavailable");
        return false;
    }
    runtime_get_int(region_method, context, &region_id);

    std::int32_t kind_id = 0;
    std::int32_t round = 0;
    std::int32_t turn = 0;
    std::int32_t player_turn_count = 0;
    bool chimera_preset = false;
    bool hydra_battle = false;
    bool finished = true;
    safe_read_field(state, "_battleKindId", nullptr, kind_id);
    safe_read_field(state, "CurrentRound", nullptr, round);
    safe_read_field(state, "CurrentTurn", nullptr, turn);
    safe_read_field(state, "PlayerTurnCount", nullptr, player_turn_count);
    safe_read_field(state, "IsChimeraPreset", nullptr, chimera_preset);
    safe_read_field(state, "IsHydraBattle", nullptr, hydra_battle);
    safe_read_field(state, "BattleFinished", nullptr, finished);

    void* active_hero = nullptr;
    std::int32_t active_hero_id = 0;
    std::int32_t active_hero_type_id = 0;
    std::int32_t active_hero_turn_count = 0;
    std::int32_t active_hero_form_index = 0;
    bool active_hero_valid = false;
    if (safe_read_field(state, "ActiveHero", nullptr, active_hero) &&
        active_hero) {
        const bool type_read = safe_read_field(
            active_hero, "TypeId", nullptr, active_hero_type_id);
        const bool id_read = safe_read_field(
            active_hero, "<Id>k__BackingField", "Id", active_hero_id);
        safe_read_field(active_hero, "TurnCount", nullptr,
                        active_hero_turn_count);
        safe_read_field(active_hero, "CurrentFormIndex", nullptr,
                        active_hero_form_index);
        active_hero_valid = type_read && id_read && active_hero_id >= 0 &&
            active_hero_type_id > 0;
    }

    Il2CppClass* state_class = nullptr;
    void* chimera = nullptr;
    std::int32_t chimera_id = 0;
    std::int32_t chimera_type_id = 0;
    if (safe_read(state, 0, state_class) && state_class) {
        const MethodInfo* chimera_method =
            g_api.class_get_method_from_name(state_class, "Chimera", 0);
        safe_runtime_invoke_object(chimera_method, state, &chimera);
    }
    if (chimera) {
        safe_read_field(chimera, "<Id>k__BackingField", "Id", chimera_id);
        safe_read_field(chimera, "TypeId", nullptr, chimera_type_id);
    }
    void* target_hero = nullptr;
    std::int32_t model_target_id = 0;
    bool target_hero_valid = false;
    if (state_class) {
        const MethodInfo* find_hero = find_one_int_method(state_class,
                                                          "FindHero");
        safe_runtime_invoke_one_int(find_hero, state, request.target_id,
                                    &target_hero);
    }
    if (target_hero) {
        target_hero_valid = safe_read_field(
            target_hero, "<Id>k__BackingField", "Id", model_target_id) &&
            model_target_id >= 0;
    }

    const AllianceBossIdentity boss_identity = identify_alliance_boss(
        active_hero_valid, active_hero_type_id, chimera_preset, hydra_battle,
        chimera != nullptr && chimera_id >= 0, boss_count);
    const bool active_chimera =
        boss_identity.mode == kTakeoverBossModeChimera;
    const bool active_hydra =
        boss_identity.mode == kTakeoverBossModeHydra;
    const bool expected_area_matches = request.expected_area_id == INT_MIN ||
        request.expected_area_id == area_id;
    const bool expected_region_matches =
        request.expected_region_id == INT_MIN ||
        request.expected_region_id == region_id;
    if ((!active_chimera && !active_hydra) || finished ||
        !expected_area_matches || !expected_region_matches ||
        !active_hero_valid || !target_hero_valid ||
        canonical_runtime_hero_type_id(active_hero_type_id) !=
            canonical_runtime_hero_type_id(expected_active_hero_type_id) ||
        model_target_id != request.target_id ||
        round != request.expected_round ||
        turn != request.expected_turn ||
        player_turn_count != request.expected_player_turn_count ||
        active_hero_id != request.expected_active_hero_id ||
        active_hero_turn_count != request.expected_active_hero_turn_count ||
        active_hero_form_index != request.expected_active_hero_form_index) {
        std::ostringstream message;
        message << "command_rejected reason=model_alliance_boss_guard_failed"
                << " area_id=" << area_id << " region_id=" << region_id
                << " kind_id=" << kind_id
                << " chimera_preset=" << (chimera_preset ? 1 : 0)
                << " hydra_battle=" << (hydra_battle ? 1 : 0)
                << " finished=" << (finished ? 1 : 0)
                << " chimera_id=" << chimera_id
                << " chimera_type_id=" << chimera_type_id
                << " boss_count=" << boss_count
                << " requested_boss_mode="
                << boss_identity.requested_mode
                << " identified_boss_mode=" << boss_identity.mode
                << " started_selection_valid="
                << (boss_identity.started_selection_valid ? 1 : 0)
                << " started_mode_matches="
                << (boss_identity.started_mode_matches ? 1 : 0)
                << " active_hero_matches_team="
                << (boss_identity.active_hero_matches_team ? 1 : 0)
                << " active_hero_id=" << active_hero_id
                << " active_hero_type_id=" << active_hero_type_id
                << " active_hero_turn_count=" << active_hero_turn_count
                << " active_hero_form_index=" << active_hero_form_index
                << " round=" << round << " turn=" << turn
                << " player_turn_count=" << player_turn_count
                << " expected_round=" << request.expected_round
                << " expected_turn=" << request.expected_turn
                << " expected_player_turn_count="
                << request.expected_player_turn_count
                << " expected_active_hero_id="
                << request.expected_active_hero_id
                << " expected_active_hero_turn_count="
                << request.expected_active_hero_turn_count
                << " expected_active_hero_form_index="
                << request.expected_active_hero_form_index
                << " expected_active_hero_type_id="
                << expected_active_hero_type_id
                << " model_target_id=" << model_target_id
                << " target_id=" << request.target_id;
        diagnostic(message.str());
        return false;
    }
    return true;
}

bool read_command_guard(const QueueCommandRequest& request,
                        std::int32_t& area_id, std::int32_t& region_id,
                        bool& chimera_enabled, bool& boss_current) {
    void* context = reinterpret_cast<void*>(request.context);
    void* generator = reinterpret_cast<void*>(request.generator);
    void* mode = reinterpret_cast<void*>(request.mode);
    void* skill_data = reinterpret_cast<void*>(request.skill_data);
    if (!object_has_class_name(generator, "ClientCommandGenerator") ||
        !object_derives_from(mode, "ClientBattleMode") ||
        !object_has_class_name(skill_data, "SkillData")) {
        diagnostic("command_rejected reason=object_class_mismatch");
        return false;
    }

    void* processor = nullptr;
    void* active_generator = nullptr;
    bool waiting = false;
    if (!safe_read(mode, layout(kModeProcessor), processor) || !processor ||
        !safe_read(mode, layout(kModeGenerator), active_generator) || active_generator != generator ||
        !safe_read(generator, layout(kGeneratorWaiting), waiting) || !waiting) {
        diagnostic("command_rejected reason=stale_or_not_waiting");
        return false;
    }

    std::int32_t skill_id = -1;
    std::int32_t skill_type_id = 0;
    std::int32_t cooldown = -1;
    std::int32_t hero_type_id = 0;
    bool passive = true;
    bool blocked = true;
    if (!safe_read(skill_data, layout(kSkillId), skill_id) ||
        !safe_read(skill_data, layout(kSkillCooldown), cooldown) ||
        !safe_read(skill_data, layout(kSkillPassive), passive) ||
        !safe_read(skill_data, layout(kSkillTypeId), skill_type_id) ||
        !safe_read(skill_data, layout(kSkillHeroTypeId), hero_type_id) ||
        !safe_read(skill_data, layout(kSkillBlocked), blocked) ||
        skill_id != request.skill_id || cooldown != 0 || passive || blocked ||
        skill_type_id != request.verified_skill_type_id) {
        diagnostic("command_rejected reason=skill_guard_changed");
        return false;
    }

    if (!g_original_get_acceptable_targets || !g_acceptable_targets_method) {
        diagnostic("command_rejected reason=acceptable_target_method_missing");
        return false;
    }
    void* acceptable_targets = nullptr;
    void* actors = nullptr;
    void* bosses = nullptr;
    if (!safe_get_acceptable_targets(mode, skill_data, &acceptable_targets) ||
        !safe_read(mode, layout(kModeActors), actors) || !safe_read(mode, layout(kModeBosses), bosses)) {
        diagnostic("command_rejected reason=target_collections_unavailable");
        return false;
    }
    const IntDictionaryKeys acceptable_keys =
        read_int_dictionary_keys(acceptable_targets);
    const IntDictionaryKeys actor_keys = read_int_dictionary_keys(actors);
    // Hydra keeps every replaced head actor in this dictionary.  The snapshot
    // is deliberately unbounded (up to the validated game collection size),
    // so membership checks remain correct for both current and historical IDs.
    const IntDictionaryKeys boss_keys = read_int_dictionary_keys(bosses);
    if (!dictionary_contains(acceptable_keys, request.target_id) ||
        (!dictionary_contains(actor_keys, request.target_id) &&
         !dictionary_contains(boss_keys, request.target_id))) {
        diagnostic("command_rejected reason=target_not_acceptable_actor");
        return false;
    }
    diagnostic_actor_names("command_actor_name", actors, skill_type_id);
    diagnostic_actor_names("command_boss_name", bosses, skill_type_id);

    if (!read_model_boss_guard(request, mode, hero_type_id, boss_keys.count,
                               area_id, region_id)) {
        return false;
    }
    boss_current = true;
    chimera_enabled = true;
    const bool has_context =
        context && object_derives_from(context, "ClientBattleViewContext");
    if (!has_context) {
        diagnostic("command_guard_context unavailable_using_model_guard=1");
        std::ostringstream mode_message;
        mode_message << "command_guard nonce=" << request.nonce
                     << " area_id=" << area_id
                     << " region_id=" << region_id
                     << " skill_id=" << skill_id
                     << " skill_type_id=" << skill_type_id
                     << " target_id=" << request.target_id
                     << " acceptable_boss=1 waiting=1";
        diagnostic(mode_message.str());
        return true;
    }
    std::int32_t view_area_id = INT_MIN;
    std::int32_t view_region_id = INT_MIN;
    bool view_chimera_enabled = false;
    bool view_boss_current = false;
    const bool view_area_read = g_area_type_method &&
        runtime_get_int(g_area_type_method, context, &view_area_id);
    const bool view_region_read = g_region_type_method &&
        runtime_get_int(g_region_type_method, context, &view_region_id);
    const bool view_chimera_read = g_chimera_enabled_method &&
        runtime_get_bool(g_chimera_enabled_method, context,
                         &view_chimera_enabled);
    const bool view_boss_read = g_enemy_boss_current_method &&
        runtime_get_bool(g_enemy_boss_current_method, context,
                         &view_boss_current);
    std::ostringstream message;
    message << "command_view_guard_informational nonce=" << request.nonce
            << " model_area_id=" << area_id
            << " model_region_id=" << region_id
            << " view_area_read=" << (view_area_read ? 1 : 0)
            << " view_area_id=" << view_area_id
            << " view_region_read=" << (view_region_read ? 1 : 0)
            << " view_region_id=" << view_region_id
            << " view_chimera_read=" << (view_chimera_read ? 1 : 0)
            << " view_chimera_enabled=" << (view_chimera_enabled ? 1 : 0)
            << " view_boss_read=" << (view_boss_read ? 1 : 0)
            << " view_boss_current=" << (view_boss_current ? 1 : 0)
            << " authoritative_model_and_target_guard=1";
    diagnostic(message.str());
    return true;
}

bool validate_free_regroup_model(void* mode, LONG& validated_mode) {
    validated_mode = kTakeoverBossModeUnknown;
    void* processor = nullptr;
    void* context = nullptr;
    void* state = nullptr;
    if (!mode || !object_derives_from(mode, "ClientBattleMode") ||
        !safe_read(mode, layout(kModeProcessor), processor) || !processor ||
        !safe_read_field(processor, "<Context>k__BackingField", "Context",
                         context) ||
        !context || !safe_read_field(context, "State", nullptr, state) ||
        !state) {
        return false;
    }
    Il2CppClass* context_class = nullptr;
    if (!safe_read(context, 0, context_class) || !context_class) {
        return false;
    }
    bool chimera_preset = false;
    bool hydra_battle = false;
    bool finished = true;
    safe_read_field(state, "IsChimeraPreset", nullptr, chimera_preset);
    safe_read_field(state, "IsHydraBattle", nullptr, hydra_battle);
    safe_read_field(state, "BattleFinished", nullptr, finished);
    Il2CppClass* state_class = nullptr;
    void* chimera = nullptr;
    std::int32_t chimera_id = -1;
    std::int32_t chimera_type_id = 0;
    if (safe_read(state, 0, state_class) && state_class) {
        safe_runtime_invoke_object(g_api.class_get_method_from_name(
                                       state_class, "Chimera", 0),
                                   state, &chimera);
    }
    if (chimera) {
        safe_read_field(chimera, "<Id>k__BackingField", "Id", chimera_id);
        safe_read_field(chimera, "TypeId", nullptr, chimera_type_id);
    }

    void* active_hero = nullptr;
    std::int32_t active_hero_id = -1;
    std::int32_t active_hero_type_id = 0;
    bool active_hero_valid = false;
    if (safe_read_field(state, "ActiveHero", nullptr, active_hero) &&
        active_hero) {
        const bool id_read = safe_read_field(
            active_hero, "<Id>k__BackingField", "Id", active_hero_id);
        const bool type_read = safe_read_field(
            active_hero, "TypeId", nullptr, active_hero_type_id);
        active_hero_valid = id_read && type_read && active_hero_id >= 0 &&
            active_hero_type_id > 0;
    }

    void* bosses_dictionary = nullptr;
    safe_read(mode, layout(kModeBosses), bosses_dictionary);
    const IntDictionaryKeys bosses =
        read_int_dictionary_keys(bosses_dictionary);
    const AllianceBossIdentity identity = identify_alliance_boss(
        active_hero_valid, active_hero_type_id, chimera_preset, hydra_battle,
        chimera != nullptr && chimera_id >= 0, bosses.count);
    const bool active_chimera =
        identity.mode == kTakeoverBossModeChimera && chimera &&
        chimera_id >= 0 &&
        (chimera_preset || is_chimera_type_id(chimera_type_id));
    const bool active_hydra =
        identity.mode == kTakeoverBossModeHydra && bosses.valid &&
        bosses.count > 0 && !chimera;
    if (finished || (!active_chimera && !active_hydra)) {
        diagnostic(
            "free_regroup_guard_failed requested_mode=" +
            std::to_string(identity.requested_mode) +
            " identified_mode=" + std::to_string(identity.mode) +
            " hydra_battle=" + std::to_string(hydra_battle ? 1 : 0) +
            " chimera_present=" + std::to_string(chimera ? 1 : 0) +
            " boss_count=" + std::to_string(bosses.count) +
            " finished=" + std::to_string(finished ? 1 : 0));
        return false;
    }
    validated_mode = identity.mode;
    return true;
}

bool disable_selection_auto_battle(void* context) {
    void* checkbox = nullptr;
    void* selected_property = nullptr;
    Il2CppClass* property_class = nullptr;
    // By name only: the checkbox sits at a different place in each team screen.
    const bool checkbox_read = context &&
        safe_read_field(context, "_autoBattleCheckbox", nullptr, checkbox);
    if (!checkbox_read || !checkbox ||
        !safe_read(checkbox, layout(kCheckboxSelected), selected_property) || !selected_property ||
        !safe_read(selected_property, 0, property_class) || !property_class) {
        diagnostic("selection_auto_disable_missing_property");
        return false;
    }
    const MethodInfo* setter = nullptr;
    bool setter_uses_two_parameters = false;
    std::ostringstream property_methods;
    property_methods << "selection_auto_property_methods";
    Il2CppClass* search_class = property_class;
    for (int depth = 0; search_class && depth < 16 && !setter; ++depth) {
        const char* class_name = g_api.class_get_name(search_class);
        property_methods << " class="
                         << (class_name ? class_name : "<unknown>") << '[';
        void* iterator = nullptr;
        while (const MethodInfo* method =
                   g_api.class_get_methods(search_class, &iterator)) {
            const char* name = g_api.method_get_name(method);
            if (name && (std::strstr(name, "Value") ||
                         std::strstr(name, "value") ||
                         std::strstr(name, "Set") ||
                         std::strstr(name, "set") ||
                         std::strstr(name, "Change") ||
                         std::strstr(name, "Notify"))) {
                property_methods << name << '/'
                                 << g_api.method_get_param_count(method) << ',';
            }
            if (name && g_api.method_get_param_count(method) == 1 &&
                (std::strcmp(name, "set_Value") == 0 ||
                 std::strcmp(name, "SetValue") == 0 ||
                 std::strcmp(name, "set_value") == 0)) {
                setter = method;
                break;
            }
            if (name && std::strcmp(name, "Set") == 0 &&
                g_api.method_get_param_count(method) == 2) {
                setter = method;
                setter_uses_two_parameters = true;
                break;
            }
        }
        property_methods << ']';
        search_class = g_api.class_get_parent(search_class);
    }
    if (!setter) {
        diagnostic(property_methods.str());
        return false;
    }
    const bool updated = setter_uses_two_parameters
        ? safe_runtime_invoke_two_bool_void(setter, selected_property, false,
                                            false)
        : safe_runtime_invoke_one_bool_void(setter, selected_property, false);
    if (!updated) {
        return false;
    }
    diagnostic("selection_auto_disabled");
    return true;
}

bool claim_turn_execution(const QueueCommandRequest& request) {
    const ExecutedTurnToken proposed{
        request.mode,
        request.expected_round,
        request.expected_turn,
        request.expected_player_turn_count,
        request.expected_active_hero_id,
        request.expected_active_hero_turn_count,
        request.expected_active_hero_form_index};
    AcquireSRWLockExclusive(&g_executed_turn_lock);
    const bool duplicate = g_executed_turn_valid &&
        g_executed_turn.mode == proposed.mode &&
        g_executed_turn.round == proposed.round &&
        g_executed_turn.turn == proposed.turn &&
        g_executed_turn.player_turn_count == proposed.player_turn_count &&
        g_executed_turn.active_hero_id == proposed.active_hero_id &&
        g_executed_turn.active_hero_turn_count ==
            proposed.active_hero_turn_count &&
        g_executed_turn.active_hero_form_index ==
            proposed.active_hero_form_index;
    if (!duplicate) {
        g_executed_turn = proposed;
        g_executed_turn_valid = true;
    }
    ReleaseSRWLockExclusive(&g_executed_turn_lock);
    return !duplicate;
}

void clear_executed_turn() {
    AcquireSRWLockExclusive(&g_executed_turn_lock);
    g_executed_turn = {};
    g_executed_turn_valid = false;
    ReleaseSRWLockExclusive(&g_executed_turn_lock);
}

void drain_pending_command() {
    QueueCommandRequest request{};
    AcquireSRWLockExclusive(&g_command_lock);
    if (!g_command_pending.exchange(false, std::memory_order_acq_rel)) {
        ReleaseSRWLockExclusive(&g_command_lock);
        return;
    }
    request = g_pending_command;
    ReleaseSRWLockExclusive(&g_command_lock);

    if (g_takeover_state.load(std::memory_order_acquire) != 1 ||
        g_takeover_session.load(std::memory_order_acquire) !=
            request.session_id) {
        diagnostic("command_rejected reason=takeover_not_active nonce=" +
                   std::to_string(request.nonce));
        publish_ack(request, "rejected", "takeover_not_active");
        return;
    }
    if (!validate_takeover_account()) {
        publish_ack(request, "rejected", "account_changed");
        return;
    }

    std::int32_t area_id = 0;
    std::int32_t region_id = 0;
    bool chimera_enabled = false;
    bool boss_current = false;
    if (!read_command_guard(request, area_id, region_id, chimera_enabled,
                            boss_current)) {
        publish_ack(request, "rejected", "guard_failed");
        return;
    }

    if (!(request.flags & kCommandFlagExecute)) {
        diagnostic("command_probe_complete nonce=" + std::to_string(request.nonce));
        publish_ack(request, "validated");
        return;
    }
    if ((request.expected_area_id != INT_MIN &&
         request.expected_area_id != area_id) ||
        (request.expected_region_id != INT_MIN &&
         request.expected_region_id != region_id)) {
        diagnostic("command_rejected reason=battle_guard_changed nonce=" +
                   std::to_string(request.nonce));
        publish_ack(request, "rejected", "battle_guard_changed");
        return;
    }
    if (request.target_id < 0 || request.skill_id < 0 ||
        request.skill_id > 20 || !g_original_create_manual_command ||
        !g_create_manual_method) {
        diagnostic("command_rejected reason=invalid_action nonce=" +
                   std::to_string(request.nonce));
        publish_ack(request, "rejected", "invalid_action");
        return;
    }
    if (!claim_turn_execution(request)) {
        diagnostic("command_rejected reason=duplicate_turn nonce=" +
                   std::to_string(request.nonce));
        publish_ack(request, "rejected", "duplicate_turn");
        return;
    }

    void* generator = reinterpret_cast<void*>(request.generator);
    diagnostic("command_execute nonce=" + std::to_string(request.nonce) +
               " target_id=" + std::to_string(request.target_id) +
               " skill_id=" + std::to_string(request.skill_id) +
               " main_thread=" + std::to_string(GetCurrentThreadId()));
    bool waiting_after = false;
    if (safe_call_create_manual(generator, request.target_id, request.skill_id,
                                &waiting_after)) {
        diagnostic("command_submitted nonce=" +
                   std::to_string(request.nonce) + " waiting_after=" +
                   std::to_string(waiting_after ? 1 : 0));
        publish_ack(request, "submitted");
    } else {
        diagnostic("command_execute_exception nonce=" +
                   std::to_string(request.nonce));
        publish_ack(request, "exception", "create_manual_exception");
    }
}

void drain_pending_lifecycle_command() {
    LifecycleCommandRequest request{};
    AcquireSRWLockExclusive(&g_lifecycle_command_lock);
    if (!g_lifecycle_command_pending.exchange(false,
                                               std::memory_order_acq_rel)) {
        ReleaseSRWLockExclusive(&g_lifecycle_command_lock);
        return;
    }
    request = g_pending_lifecycle_command;
    ReleaseSRWLockExclusive(&g_lifecycle_command_lock);

    if (g_takeover_state.load(std::memory_order_acquire) != 1 ||
        g_takeover_session.load(std::memory_order_acquire) !=
            request.session_id) {
        publish_lifecycle_ack(request, "rejected", "takeover_not_active");
        return;
    }
    if (!validate_takeover_account()) {
        publish_lifecycle_ack(request, "rejected", "account_changed");
        return;
    }
    if (request.action == kLifecycleRestartHydraResult) {
        void* context = g_result_context.load(std::memory_order_acquire);
        if (!confirmed_result_for_restart(context)) {
            publish_lifecycle_ack(request, "rejected", "result_not_confirmed");
            return;
        }
        if (!context || context != reinterpret_cast<void*>(request.context) ||
            g_screen_state.load(std::memory_order_acquire) != kScreenResult ||
            g_takeover_boss_mode.load(std::memory_order_acquire) !=
                kTakeoverBossModeHydra ||
            !object_has_class_name(
                context, "BattleFinishAllianceHydraDialogContext") ||
            !g_hydra_result_restart_pressed_method) {
            publish_lifecycle_ack(request, "rejected",
                                  "hydra_result_context_changed");
            return;
        }
        diagnostic("lifecycle_hydra_result_regroup_pressed nonce=" +
                   std::to_string(request.nonce));
        g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel);
        const bool invoked = safe_runtime_invoke_void(
            g_hydra_result_restart_pressed_method, context);
        g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel);
        if (!invoked) {
            publish_lifecycle_ack(request, "exception",
                                  "hydra_result_restart_exception");
            return;
        }
        publish_lifecycle_ack(request, "submitted",
                              "hydra_result_restart_submitted");
        return;
    }
    if (request.action == kLifecycleRestartChimeraResult) {
        void* context = g_result_context.load(std::memory_order_acquire);
        if (!confirmed_result_for_restart(context)) {
            publish_lifecycle_ack(request, "rejected", "result_not_confirmed");
            return;
        }
        if (!context || context != reinterpret_cast<void*>(request.context) ||
            g_screen_state.load(std::memory_order_acquire) != kScreenResult ||
            g_takeover_boss_mode.load(std::memory_order_acquire) !=
                kTakeoverBossModeChimera ||
            !object_has_class_name(
                context, "BattleFinishAllianceChimeraDialogContext") ||
            !g_chimera_result_restart_pressed_method) {
            publish_lifecycle_ack(request, "rejected",
                                  "chimera_result_context_changed");
            return;
        }
        diagnostic("lifecycle_chimera_result_regroup_pressed nonce=" +
                   std::to_string(request.nonce));
        g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel);
        std::string invoke_error;
        const bool invoked = safe_runtime_invoke_void(
            g_chimera_result_restart_pressed_method, context,
            &invoke_error);
        g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel);
        if (!invoked) {
            std::string reason = "chimera_result_restart_exception";
            if (!invoke_error.empty()) {
                reason += ":" + invoke_error;
            }
            publish_lifecycle_ack(request, "exception", reason.c_str());
            return;
        }
        publish_lifecycle_ack(request, "submitted",
                              "chimera_result_restart_submitted");
        return;
    }
    if (request.action == kLifecycleFreeRegroup ||
        request.action == kLifecyclePrepareFreeRegroup) {
        void* context = g_battle_context.load(std::memory_order_acquire);
        void* mode = g_battle_mode.load(std::memory_order_acquire);
        if (!context || context != reinterpret_cast<void*>(request.context) ||
            g_screen_state.load(std::memory_order_acquire) != kScreenBattle ||
            !object_has_class_name(context, "ClientBattleViewContext") ||
            !mode) {
            publish_lifecycle_ack(request, "rejected",
                                  "battle_context_changed");
            return;
        }
        LONG validated_mode = kTakeoverBossModeUnknown;
        if (!validate_free_regroup_model(mode, validated_mode)) {
            publish_lifecycle_ack(request, "rejected",
                                  "free_regroup_guard_failed");
            return;
        }
        const MethodInfo* prepare_method =
            validated_mode == kTakeoverBossModeHydra
                ? g_cancel_hydra_method
                : g_cancel_chimera_method;
        const MethodInfo* execute_method =
            validated_mode == kTakeoverBossModeHydra
                ? g_execute_cancel_hydra_method
                : g_execute_cancel_chimera_method;
        if (!prepare_method || !execute_method) {
            publish_lifecycle_ack(request, "rejected",
                                  "free_regroup_method_missing");
            return;
        }
        if (request.action == kLifecyclePrepareFreeRegroup) {
            diagnostic("lifecycle_free_regroup_prepare nonce=" +
                       std::to_string(request.nonce) + " boss_mode=" +
                       std::to_string(validated_mode));
            g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel);
            const bool invoked =
                safe_runtime_invoke_void(prepare_method, context);
            g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel);
            if (!invoked) {
                publish_lifecycle_ack(request, "exception",
                                      "free_regroup_prepare_exception");
                return;
            }
            publish_lifecycle_ack(request, "submitted",
                                  "free_regroup_validation_started");
            return;
        }
        // The game finishes the cancelled battle itself: its ProcessBattleFinish runs
        // ExecuteCancel...BattleCmd once the server has validated the battle. A second
        // call from here could only repeat it. (It never ran on current games anyway:
        // the validation fields it waited for had moved.)
        publish_lifecycle_ack(request, "rejected", "free_regroup_execute_retired");
        return;
    }
    if (request.action != kLifecycleStartBattle &&
        request.action != kLifecycleRefreshTeamSelection &&
        request.action != kLifecycleSelectHeroes) {
        publish_lifecycle_ack(request, "rejected", "unsupported_action");
        return;
    }
    void* context = g_selection_context.load(std::memory_order_acquire);
    if (!context || context != reinterpret_cast<void*>(request.context) ||
        g_screen_state.load(std::memory_order_acquire) !=
            kScreenTeamSelection ||
        (!object_has_class_name(context,
                                "HeroesSelectionChimeraDialogContext") &&
         !object_has_class_name(context,
                                "HeroesSelectionHydraDialogContext"))) {
        publish_lifecycle_ack(request, "rejected",
                              "team_selection_context_changed");
        return;
    }

    capture_selection_state(context, "team_selection_revalidated");
    SelectionSnapshot selection{};
    AcquireSRWLockShared(&g_ui_state_lock);
    selection = g_selection_snapshot;
    ReleaseSRWLockShared(&g_ui_state_lock);
    if (request.action == kLifecycleRefreshTeamSelection) {
        publish_lifecycle_ack(request, "validated",
                              "team_selection_refreshed");
        return;
    }
    if (request.action == kLifecycleSelectHeroes) {
        if (request.hero_count != request.hero_ids.size() ||
            selection.hydra || !g_selection_hero_picked_method ||
            !selection.valid || selection.quick_battle) {
            publish_lifecycle_ack(request, "rejected",
                                  "hero_selection_guard_failed");
            return;
        }
        for (std::size_t index = 0; index < request.hero_count; ++index) {
            if (request.hero_ids[index] <= 0) {
                publish_lifecycle_ack(request, "rejected",
                                      "invalid_hero_selection");
                return;
            }
            for (std::size_t previous = 0; previous < index; ++previous) {
                if (request.hero_ids[index] == request.hero_ids[previous]) {
                    publish_lifecycle_ack(request, "rejected",
                                          "duplicate_hero_selection");
                    return;
                }
            }
        }
        if (selection.hero_count > 0) {
            bool same = selection.hero_count == request.hero_count;
            for (std::size_t index = 0;
                 same && index < request.hero_count; ++index) {
                same = selection.hero_ids[index] == request.hero_ids[index];
            }
            publish_lifecycle_ack(
                request, same ? "validated" : "rejected",
                same ? "hero_selection_already_matches"
                     : "hero_selection_not_empty");
            return;
        }

        diagnostic("lifecycle_select_heroes_execute nonce=" +
                   std::to_string(request.nonce));
        g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel);
        bool invoked = true;
        for (std::size_t index = 0; index < request.hero_count; ++index) {
            if (!safe_runtime_invoke_int_bool_void(
                    g_selection_hero_picked_method, context,
                    request.hero_ids[index], true)) {
                invoked = false;
                break;
            }
        }
        g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel);
        if (!invoked) {
            capture_selection_state(context, "hero_selection_exception");
            publish_lifecycle_ack(request, "exception",
                                  "hero_selection_exception");
            return;
        }
        capture_selection_state(context, "heroes_selected_by_controller");
        AcquireSRWLockShared(&g_ui_state_lock);
        selection = g_selection_snapshot;
        ReleaseSRWLockShared(&g_ui_state_lock);
        bool matches = selection.valid && selection.filled &&
                       selection.hero_count == request.hero_count;
        for (std::size_t index = 0;
             matches && index < request.hero_count; ++index) {
            matches = selection.hero_ids[index] == request.hero_ids[index];
        }
        if (!matches) {
            publish_lifecycle_ack(request, "rejected",
                                  "hero_selection_verification_failed");
            return;
        }
        publish_lifecycle_ack(request, "submitted", "heroes_selected");
        return;
    }
    if (selection.auto_battle) {
        g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel);
        const bool disabled = disable_selection_auto_battle(context);
        g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel);
        if (!disabled) {
            publish_lifecycle_ack(request, "rejected",
                                  "auto_battle_disable_failed");
            return;
        }
        capture_selection_state(context,
                                "team_selection_auto_battle_disabled");
        AcquireSRWLockShared(&g_ui_state_lock);
        selection = g_selection_snapshot;
        ReleaseSRWLockShared(&g_ui_state_lock);
        if (selection.auto_battle) {
            // The observable checkbox value can settle on the next UI tick,
            // especially in the Hydra dialog.  Tell the controller to retry
            // instead of reporting a generic guard failure or pretending the
            // battle was started.
            publish_lifecycle_ack(request, "rejected",
                                  "auto_battle_disable_pending");
            return;
        }
    }
    const MethodInfo* start_battle_click_method = selection.hydra
        ? g_hydra_selection_start_battle_click_method
        : g_selection_start_battle_click_method;
    if (!selection.valid || selection.auto_battle || selection.quick_battle ||
        !start_battle_click_method) {
        publish_lifecycle_ack(request, "rejected",
                              "team_selection_guard_failed");
        return;
    }

    diagnostic("lifecycle_start_battle_execute nonce=" +
               std::to_string(request.nonce));
    g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel);
    const bool invoked = safe_runtime_invoke_void(
        start_battle_click_method, context);
    g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel);
    if (!invoked) {
        publish_lifecycle_ack(request, "exception",
                              "start_battle_exception");
        return;
    }
    publish_lifecycle_ack(request, "submitted");
    publish_lifecycle("start_battle_submitted");
}

void drain_pending_bonus_request() {
    BonusRequest request{};
    AcquireSRWLockExclusive(&g_bonus_lock);
    if (g_bonus_processing.load(std::memory_order_acquire) ||
        !g_bonus_pending.exchange(false, std::memory_order_acq_rel)) {
        ReleaseSRWLockExclusive(&g_bonus_lock);
        return;
    }
    request = g_pending_bonus;
    g_bonus_processing.store(true, std::memory_order_release);
    ReleaseSRWLockExclusive(&g_bonus_lock);
    struct ProcessingRelease {
        ~ProcessingRelease() { g_bonus_processing.store(false, std::memory_order_release); }
    } processing_release;
    try {
        if ((request.kind & 0xFF) == kRequestTeamData) capture_team_data(request);
        else if ((request.kind & 0xFF) == kRequestRoster) capture_roster(request);
        else if ((request.kind & 0xFF) == kRequestSkillTypes) capture_skill_types(request);
        else if ((request.kind & 0xFF) == kRequestQuests) capture_quests(request);
        else if ((request.kind & 0xFF) == kRequestClaimQuests) claim_quests(request);
        else if ((request.kind & 0xFF) == kRequestPveStages) capture_pve_stages(request);
        else if ((request.kind & 0xFF) == kRequestPveOpen) open_pve_selection(request);
        else if ((request.kind & 0xFF) == kRequestPveStart) start_pve_battle(request);
        else if ((request.kind & 0xFF) == kRequestArenaState) capture_arena_state(request);
        else if ((request.kind & 0xFF) == kRequestArenaOpen) open_arena_selection(request);
        else if ((request.kind & 0xFF) == kRequestArenaStart) start_arena_battle(request);
        else if ((request.kind & 0xFF) == kRequestArenaRefresh) refresh_arena_opponents(request);
        else if ((request.kind & 0xFF) == kRequestArenaUi) arena_ui_step(request);
        else if ((request.kind & 0xFF) == kRequestUiState) capture_ui_state(request);
        else if ((request.kind & 0xFF) == kRequestUiPress) press_ui(request);
        else if ((request.kind & 0xFF) == kRequestUiProbe) probe_ui(request, 0);
        else if ((request.kind & 0xFF) == kRequestUiPoke) probe_ui(request, 1);
        else if ((request.kind & 0xFF) == kRequestUiSet) probe_ui(request, 2);
        else if ((request.kind & 0xFF) == kRequestGlobalEvents) capture_global_events(request);
        else if ((request.kind & 0xFF) == kRequestNetState) capture_net_state(request);
        else if ((request.kind & 0xFF) == kRequestNetRetry) capture_net_state(request);
        else capture_account_bonuses(request);
    } catch (...) {
        // Optional reads must not unwind through the game's window procedure.
        try {
            if (!g_shared_state) return;
            const auto kind = request.kind & 0xFF;
            const char* type = kind == kRequestTeamData ? "team_data"
                : kind == kRequestRoster ? "roster"
                : kind == kRequestSkillTypes ? "skill_types"
                : kind == kRequestQuests ? "quests"
                : kind == kRequestClaimQuests ? "quest_claim"
                : kind == kRequestPveStages ? "pve_stages"
                : kind == kRequestPveOpen ? "pve_open"
                : kind == kRequestPveStart ? "pve_start"
                : kind == kRequestArenaState ? "arena_state"
                : kind == kRequestArenaOpen ? "arena_open"
                : kind == kRequestArenaStart ? "arena_start"
                : kind == kRequestArenaRefresh ? "arena_refresh"
                : kind == kRequestArenaUi ? "arena_ui"
                : kind == kRequestUiState ? "ui_state"
                : kind == kRequestUiPress ? "ui_press"
                : kind == kRequestUiProbe ? "ui_probe"
                : kind == kRequestUiPoke ? "ui_poke"
                : kind == kRequestUiSet ? "ui_set"
                : kind == kRequestGlobalEvents ? "global_events"
                : kind == kRequestNetState ? "net_state"
                : kind == kRequestNetRetry ? "net_retry" : "account_bonuses";
            std::ostringstream failure;
            failure << "{\"schema\":" << (kind == kRequestTeamData ? 2 : 1)
                    << ",\"type\":\"" << type << "\",\"nonce\":" << request.nonce
                    << ",\"status\":\"unavailable\",\"reason\":\"native_capture_exception\"}";
            if (kind <= kRequestBonusesByType)
                publish_shared_json(g_shared_state->account_bonuses, failure.str());
            else
                publish_shared_json(g_shared_state->team_data, failure.str());
            diagnostic("bonus_request_native_exception nonce=" + std::to_string(request.nonce));
        } catch (...) {
        }
    }
}

constexpr WPARAM kUnloadWparam = 0x554E4C44;  // 'UNLD': RaidChimeraAgentUnload's game-thread half
LRESULT unload_on_game_thread(HWND window);

LRESULT CALLBACK agent_window_proc(HWND window, UINT message, WPARAM wparam,
                                   LPARAM lparam) {
    struct Depth {
        Depth() { g_window_proc_depth.fetch_add(1, std::memory_order_acq_rel); }
        ~Depth() { g_window_proc_depth.fetch_sub(1, std::memory_order_acq_rel); }
    } depth;
    if (message == g_command_message && wparam == kUnloadWparam) {
        return unload_on_game_thread(window);
    }
    if (message == g_command_message) {
        void* attached_here = nullptr;
        if (!g_api.thread_current()) {
            attached_here = g_api.thread_attach(g_api.domain_get());
        }
        drain_pending_lifecycle_command();
        drain_pending_command();
        drain_pending_bonus_request();
        if (attached_here) {
            g_api.thread_detach(attached_here);
        }
        return 0;
    }
    if (message == WM_TIMER && wparam == kDecisionCaptureTimerId) {
        KillTimer(window, kDecisionCaptureTimerId);
        void* generator = g_command_generator.load(std::memory_order_acquire);
        if (generator) {
            capture_decision_state(generator);
        }
        return 0;
    }
    if (message == WM_TIMER && wparam == kSelectionCaptureTimerId) {
        void* context = g_selection_context.load(std::memory_order_acquire);
        if (context && g_screen_state.load(std::memory_order_acquire) ==
                           kScreenTeamSelection) {
            capture_selection_state(
                context, "team_selection_changed", nullptr, false);
        }
        else {
            KillTimer(window, kSelectionCaptureTimerId);
        }
        return 0;
    }
    if (message == WM_TIMER && wparam == kAccountRefreshTimerId) {
        log_account_identity(refresh_app_model_instance());
        return 0;
    }
    return CallWindowProcW(g_original_window_proc, window, message, wparam, lparam);
}

BOOL CALLBACK find_game_window(HWND window, LPARAM parameter) {
    DWORD pid = 0;
    const DWORD thread_id = GetWindowThreadProcessId(window, &pid);
    if (pid != GetCurrentProcessId() || !IsWindowVisible(window) ||
        GetWindow(window, GW_OWNER)) {
        return TRUE;
    }
    auto* result = reinterpret_cast<HWND*>(parameter);
    *result = window;
    g_window_thread_id = thread_id;
    return FALSE;
}

bool install_window_dispatch() {
    g_command_message =
        RegisterWindowMessageW(L"RaidChimeraAgent.Command.v1");
    HWND window = nullptr;
    if (g_command_message) {
        EnumWindows(&find_game_window, reinterpret_cast<LPARAM>(&window));
    }
    if (!g_command_message || !window) {
        diagnostic("window_dispatch_find_failed error=" +
                   std::to_string(GetLastError()));
        return false;
    }
    SetLastError(ERROR_SUCCESS);
    const LONG_PTR previous = SetWindowLongPtrW(
        window, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(&agent_window_proc));
    if (!previous && GetLastError() != ERROR_SUCCESS) {
        diagnostic("window_dispatch_install_failed error=" +
                   std::to_string(GetLastError()));
        return false;
    }
    g_game_window = window;
    g_original_window_proc = reinterpret_cast<WNDPROC>(previous);
    g_window_dispatch_installed.store(true, std::memory_order_release);
    if (!SetTimer(g_game_window, kAccountRefreshTimerId,
                  kAccountRefreshIntervalMs, nullptr)) {
        diagnostic("account_refresh_timer_failed error=" +
                   std::to_string(GetLastError()));
    }
    diagnostic("window_dispatch_installed window=" +
               std::to_string(reinterpret_cast<std::uintptr_t>(window)) +
               " thread=" + std::to_string(g_window_thread_id));
    return true;
}

bool remove_window_dispatch() {
    g_command_pending.store(false, std::memory_order_release);
    g_lifecycle_command_pending.store(false, std::memory_order_release);
    if (g_game_window) {
        KillTimer(g_game_window, kDecisionCaptureTimerId);
        KillTimer(g_game_window, kSelectionCaptureTimerId);
        KillTimer(g_game_window, kAccountRefreshTimerId);
    }
    if (!g_window_dispatch_installed.exchange(false,
                                               std::memory_order_acq_rel)) {
        return true;
    }
    if (!IsWindow(g_game_window)) {
        g_game_window = nullptr;
        g_original_window_proc = nullptr;
        return true;
    }
    SetLastError(ERROR_SUCCESS);
    const LONG_PTR previous = SetWindowLongPtrW(
        g_game_window, GWLP_WNDPROC,
        reinterpret_cast<LONG_PTR>(g_original_window_proc));
    const DWORD error = GetLastError();
    if (!previous && error != ERROR_SUCCESS) {
        g_window_dispatch_installed.store(true, std::memory_order_release);
        diagnostic("window_dispatch_remove_failed error=" +
                   std::to_string(error));
        return false;
    }
    diagnostic("window_dispatch_removed");
    g_game_window = nullptr;
    g_original_window_proc = nullptr;
    return true;
}

void capture_battle_context(void* context) {
    void* previous_context =
        g_battle_context.exchange(context, std::memory_order_acq_rel);
    if (previous_context != context) {
        begin_result_battle_generation();
        g_last_chimera_damage.store(0, std::memory_order_release);
        g_last_chimera_competition_points.store(0,
                                                std::memory_order_release);
        reset_hydra_damage_tracker(context);
    }
    void* mode = nullptr;
    void* processor = nullptr;
    void* generator = nullptr;
    safe_read(context, layout(kContextMode), mode);
    safe_read(mode, layout(kModeProcessor), processor);
    safe_read(mode, layout(kModeGenerator), generator);
    g_battle_processor.store(processor, std::memory_order_release);
    g_command_generator.store(generator, std::memory_order_release);
    g_battle_mode.store(mode, std::memory_order_release);

    bool waiting = false;
    safe_read(generator, layout(kGeneratorWaiting), waiting);
    Il2CppClass* context_class = nullptr;
    const char* context_class_name = "";
    if (safe_read(context, 0, context_class) && context_class) {
        context_class_name = g_api.class_get_name(context_class);
    }
    std::ostringstream message;
    message << "battle_context_captured context=" << context
            << " class=" << (context_class_name ? context_class_name : "")
            << " mode=" << mode
            << " processor=" << processor << " generator=" << generator
            << " waiting=" << waiting;
    diagnostic(message.str());
}

void capture_generator_state(const char* event, void* generator) {
    g_command_generator.store(generator, std::memory_order_release);

    std::int32_t mode_type = 0;
    std::uint64_t hud_state = 0;
    void* turn_action_generator = nullptr;
    bool waiting = false;
    std::int64_t user_id = 0;
    std::uint64_t selected_skill_raw = 0;
    safe_read(generator, layout(kGeneratorModeType), mode_type);
    safe_read(generator, layout(kGeneratorHudState), hud_state);
    safe_read(generator, layout(kGeneratorTurnAction), turn_action_generator);
    safe_read(generator, layout(kGeneratorWaiting), waiting);
    safe_read(generator, layout(kGeneratorUserId), user_id);
    safe_read(generator, layout(kGeneratorSelectedSkill), selected_skill_raw);

    std::ostringstream message;
    message << event << " generator=" << generator
            << " mode_type=" << mode_type
            << " hud_state_raw=" << hud_state
            << " turn_action_generator=" << turn_action_generator
            << " waiting=" << (waiting ? 1 : 0)
            << " user_id=" << user_id
            << " selected_skill_raw=" << selected_skill_raw;
    diagnostic(message.str());
}

void capture_mode_state(const char* event, void* mode) {
    void* processor = nullptr;
    void* generator = nullptr;
    safe_read(mode, layout(kModeProcessor), processor);
    safe_read(mode, layout(kModeGenerator), generator);
    g_battle_processor.store(processor, std::memory_order_release);
    g_command_generator.store(generator, std::memory_order_release);
    g_battle_mode.store(mode, std::memory_order_release);

    std::ostringstream message;
    message << event << " mode=" << mode << " processor=" << processor
            << " generator=" << generator;
    diagnostic(message.str());
}

void capture_skill_data(const char* event, void* skill_data) {
    std::int32_t id = 0;
    std::int32_t level = 0;
    std::int32_t cooldown = 0;
    bool passive = false;
    bool selected = false;
    std::int32_t type_id = 0;
    std::int32_t hero_type_id = 0;
    void* name_object = nullptr;
    void* description_object = nullptr;
    void* icon_object = nullptr;
    std::int32_t default_cooldown = 0;
    std::uint64_t targets_raw = 0;
    safe_read(skill_data, layout(kSkillId), id);
    safe_read(skill_data, layout(kSkillLevel), level);
    safe_read(skill_data, layout(kSkillCooldown), cooldown);
    safe_read(skill_data, layout(kSkillPassive), passive);
    safe_read(skill_data, layout(kSkillSelected), selected);
    safe_read(skill_data, layout(kSkillTypeId), type_id);
    safe_read(skill_data, layout(kSkillHeroTypeId), hero_type_id);
    safe_read(skill_data, layout(kSkillName), name_object);
    safe_read(skill_data, layout(kSkillDescription), description_object);
    safe_read(skill_data, layout(kSkillIcon), icon_object);
    safe_read(skill_data, layout(kSkillDefaultCooldown), default_cooldown);
    safe_read(skill_data, layout(kSkillTargets), targets_raw);
    const std::string name = il2cpp_string_utf8(name_object);
    const std::string description = il2cpp_string_utf8(description_object);
    const std::string icon = il2cpp_string_utf8(icon_object);
    const ResolvedText hero_name = resolve_static_hero_name(hero_type_id);
    const ResolvedText skill_name = resolve_static_skill_name(type_id);

    std::ostringstream message;
    message << event << " skill_data=" << skill_data << " id=" << id
            << " level=" << level << " cooldown=" << cooldown
            << " passive=" << (passive ? 1 : 0)
            << " selected=" << (selected ? 1 : 0)
            << " type_id=" << type_id << " hero_type_id=" << hero_type_id
            << " name=\"" << name << "\""
            << " description_length=" << description.size()
            << " icon=\"" << icon << "\""
            << " hero_name_key=\"" << hero_name.key << "\""
            << " hero_name=\"" << hero_name.display << "\""
            << " skill_name_key=\"" << skill_name.key << "\""
            << " skill_name=\"" << skill_name.display << "\""
            << " default_cooldown=" << default_cooldown
            << " targets_raw=" << targets_raw;
    diagnostic(message.str());
}

std::int32_t actor_hero_type_id(void* actor) {
    Il2CppClass* klass = nullptr;
    std::size_t offset = 0;
    std::int32_t type_id = 0;
    if (safe_read(actor, 0, klass) && klass &&
        find_field_offset(klass, "HeroTypeId",
                          "<HeroTypeId>k__BackingField", offset)) {
        safe_read(actor, offset, type_id);
    }
    return type_id;
}

void* find_battle_hero(void* mode, std::int32_t actor_id);

void append_model_skills(std::ostringstream& output, void* hero) {
    void* skills_list = nullptr;
    ObjectListItems skills{};
    if (safe_read_field(hero, "_heroSkills", nullptr, skills_list) &&
        skills_list) {
        skills = read_object_list(skills_list);
    }
    if (!skills.count) {
        skills_list = nullptr;
        if (safe_read_field(hero, "Skills", nullptr, skills_list) &&
            skills_list) {
            skills = read_object_list(skills_list);
        }
    }
    output << '[';
    bool first = true;
    for (std::size_t index = 0; index < skills.count; ++index) {
        void* skill = skills.objects[index];
        std::int32_t type_id = 0;
        std::int32_t cooldown = 0;
        std::int32_t max_cooldown = 0;
        std::int32_t level = 0;
        bool disabled = false;
        bool is_hero_skill = false;
        bool hidden_on_hud = false;
        bool active_skill = false;
        safe_read_field(skill, "TypeId", nullptr, type_id);
        safe_read_field(skill, "Cooldown", nullptr, cooldown);
        safe_read_field(skill, "MaxCooldown", nullptr, max_cooldown);
        safe_read_field(skill, "Level", nullptr, level);
        safe_read_field(skill, "<Disabled>k__BackingField", "Disabled",
                        disabled);
        safe_read_field(skill, "<IsHeroSkill>k__BackingField", "IsHeroSkill",
                        is_hero_skill);
        Il2CppClass* skill_class = nullptr;
        if (safe_read(skill, 0, skill_class) && skill_class) {
            const MethodInfo* hidden_method = g_api.class_get_method_from_name(
                skill_class, "IsHiddenOnHud", 0);
            const MethodInfo* active_method = g_api.class_get_method_from_name(
                skill_class, "get_IsActive", 0);
            runtime_get_bool(hidden_method, skill, &hidden_on_hud);
            runtime_get_bool(active_method, skill, &active_skill);
        }
        if (!is_hero_skill) {
            continue;
        }
        if (!first) {
            output << ',';
        }
        first = false;
        const ResolvedText name = resolve_static_skill_name(type_id);
        output << "{\"typeId\":" << type_id
               << ",\"nameKey\":\"" << json_escape(name.key)
               << "\",\"name\":\"" << json_escape(name.display)
               << "\",\"level\":" << level
               << ",\"cooldown\":" << cooldown
               << ",\"maxCooldown\":" << max_cooldown
               << ",\"ready\":"
               << ((!disabled && active_skill && !hidden_on_hud &&
                    cooldown == 0)
                       ? "true" : "false")
               << ",\"disabled\":" << (disabled ? "true" : "false")
               << ",\"heroSkill\":"
               << (is_hero_skill ? "true" : "false")
               << ",\"activeSkill\":"
               << (active_skill ? "true" : "false")
               << ",\"hiddenOnHud\":"
               << (hidden_on_hud ? "true" : "false")
               << '}';
    }
    output << ']';
}

// A HUD skill of a static hero type; with any_skill, also hidden and passive
// skills (the bosses' marks, devour and neck skills), flagged as such.
bool append_static_skill_json(std::ostringstream& output, void* skill_type,
                              std::int32_t slot,
                              std::int32_t form_index,
                              bool& first_skill,
                              bool any_skill = false) {
    Il2CppClass* skill_class = nullptr;
    std::int32_t type_id = 0;
    std::int32_t cooldown = 0;
    bool active = false;
    bool hidden = false;
    if (!safe_read(skill_type, 0, skill_class) || !skill_class ||
        !safe_read_field(skill_type, "Id", nullptr, type_id)) {
        return false;
    }
    safe_read_field(skill_type, "Cooldown", nullptr, cooldown);
    runtime_get_bool(g_api.class_get_method_from_name(
                         skill_class, "get_IsActive", 0),
                     skill_type, &active);
    runtime_get_bool(g_api.class_get_method_from_name(
                         skill_class, "get_IsHiddenOnHud", 0),
                     skill_type, &hidden);
    if (type_id <= 0 || (!any_skill && (!active || hidden))) {
        return false;
    }
    const ResolvedText skill_name = resolve_object_name(skill_type);
    const ResolvedText description = resolve_object_description(skill_type);
    if (!first_skill) {
        output << ',';
    }
    first_skill = false;
    output << "{\"slot\":" << slot
           << ",\"formIndex\":" << form_index
           << ",\"typeId\":" << type_id
           << ",\"nameKey\":\"" << json_escape(skill_name.key)
           << "\",\"name\":\"" << json_escape(skill_name.display)
           << "\",\"descriptionKey\":\""
           << json_escape(description.key)
           << "\",\"description\":\""
           << json_escape(description.display)
           << "\",\"defaultCooldown\":" << cooldown
           << ",\"activeSkill\":" << (active ? "true" : "false")
           << ",\"hiddenOnHud\":" << (hidden ? "true" : "false") << '}';
    return true;
}

void* find_skill_type_in_snapshot(const ObjectListItems& skills,
                                  std::int32_t wanted_type_id) {
    for (std::size_t index = 0; index < skills.count; ++index) {
        std::int32_t type_id = 0;
        if (safe_read_field(skills.objects[index], "Id", nullptr, type_id) &&
            type_id == wanted_type_id) {
            return skills.objects[index];
        }
    }
    return nullptr;
}

bool append_static_hero_json(std::ostringstream& output, void* hero_type,
                             std::int32_t hero_id, bool& first_hero) {
    Il2CppClass* hero_class = nullptr;
    if (hero_id <= 0 || !safe_read(hero_type, 0, hero_class) || !hero_class) {
        return false;
    }
    const ResolvedText hero_name = resolve_object_name(hero_type);
    const std::string avatar = resolve_hero_avatar(hero_type, 0);
    bool is_metamorph = false;
    runtime_get_bool(g_api.class_get_method_from_name(
                         hero_class, "get_IsMetamorph", 0),
                     hero_type, &is_metamorph);

    void* skills_list = nullptr;
    ObjectListItems skill_types{};
    const MethodInfo* all_skills_method =
        g_api.class_get_method_from_name(hero_class, "get_AllSkillTypes", 0);
    if (safe_runtime_invoke_object(all_skills_method, hero_type,
                                   &skills_list)) {
        skill_types = read_object_list(skills_list);
    }
    void* additional_skills_list = nullptr;
    ObjectListItems additional_skill_types{};
    const MethodInfo* all_additional_skills_method =
        g_api.class_get_method_from_name(hero_class,
                                         "get_AllAdditionalSkillTypes", 0);
    if (safe_runtime_invoke_object(all_additional_skills_method, hero_type,
                                   &additional_skills_list)) {
        additional_skill_types = read_object_list(additional_skills_list);
    }

    if (!first_hero) {
        output << ',';
    }
    first_hero = false;
    output << "{\"typeId\":" << hero_id
           << ",\"nameKey\":\"" << json_escape(hero_name.key)
           << "\",\"name\":\"" << json_escape(hero_name.display)
           << "\",\"avatar\":\"" << json_escape(avatar)
           << "\",\"isMetamorph\":"
           << (is_metamorph ? "true" : "false")
           << ",\"skills\":[";

    bool first_skill = true;
    bool used_forms = false;
    void* forms_array = nullptr;
    std::size_t form_count = 0;
    if (safe_read_field(hero_type, "Forms", nullptr, forms_array) &&
        forms_array && safe_read(forms_array, 24, form_count) &&
        form_count > 0 && form_count <= 8) {
        auto* form_vector = static_cast<unsigned char*>(forms_array) + 32;
        for (std::size_t form_index = 0; form_index < form_count;
             ++form_index) {
            void* form = nullptr;
            if (!safe_read(form_vector, form_index * sizeof(void*), form) ||
                !form) {
                continue;
            }
            std::int32_t slot = 0;
            std::array<std::int32_t, 256> seen_type_ids{};
            std::size_t seen_count = 0;
            const std::array<const char*, 2> skill_id_fields = {
                "SkillTypeIds", "AdditionalSkillTypeIds"};
            for (const char* field_name : skill_id_fields) {
                void* skill_ids_list = nullptr;
                if (!safe_read_field(form, field_name, nullptr,
                                     skill_ids_list) ||
                    !skill_ids_list) {
                    continue;
                }
                const IntListItems skill_ids = read_int_list(skill_ids_list);
                for (std::size_t skill_index = 0;
                     skill_index < skill_ids.count; ++skill_index) {
                    const std::int32_t wanted_type_id =
                        skill_ids.values[skill_index];
                    bool duplicate = false;
                    for (std::size_t seen_index = 0;
                         seen_index < seen_count; ++seen_index) {
                        if (seen_type_ids[seen_index] == wanted_type_id) {
                            duplicate = true;
                            break;
                        }
                    }
                    if (duplicate) {
                        continue;
                    }
                    if (seen_count < seen_type_ids.size()) {
                        seen_type_ids[seen_count++] = wanted_type_id;
                    }
                    void* skill_type = find_skill_type_in_snapshot(
                        skill_types, wanted_type_id);
                    if (!skill_type) {
                        skill_type = find_skill_type_in_snapshot(
                            additional_skill_types, wanted_type_id);
                    }
                    if (skill_type && append_static_skill_json(
                                          output, skill_type, slot + 1,
                                          static_cast<std::int32_t>(form_index),
                                          first_skill)) {
                        ++slot;
                        used_forms = true;
                    }
                }
            }
        }
    }
    if (!used_forms) {
        std::int32_t slot = 0;
        for (std::size_t skill_index = 0; skill_index < skill_types.count;
             ++skill_index) {
            if (append_static_skill_json(output,
                                         skill_types.objects[skill_index],
                                         slot + 1, 0, first_skill)) {
                ++slot;
            }
        }
    }
    output << "]}";
    return true;
}

void append_static_hero_catalog(
    std::ostringstream& output,
    const std::array<std::int32_t, 6>& hero_ids,
    std::size_t hero_count) {
    output << '[';
    bool first_hero = true;
    const std::size_t used = (std::min)(hero_count, hero_ids.size());
    for (std::size_t hero_index = 0; hero_index < used; ++hero_index) {
        const std::int32_t hero_id = hero_ids[hero_index];
        append_static_hero_json(output, find_static_hero_type(hero_id),
                                hero_id, first_hero);
    }
    output << ']';
}

void append_static_hydra_head_catalog(std::ostringstream& output) {
    constexpr std::array<std::int32_t, 6> kHydraHeadTypeIds = {
        26040, 26080, 26120, 26160, 26200, 26240,
    };
    output << '[';
    bool first_head = true;
    for (const std::int32_t type_id : kHydraHeadTypeIds) {
        append_static_hero_json(output, find_static_hero_type(type_id),
                                type_id, first_head);
    }
    output << ']';
}

void append_all_static_hero_catalog(std::ostringstream& output) {
    output << '[';
    bool first_hero = true;
    void* section = static_data_section("HeroData");
    void* heroes_list = nullptr;
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0;
    std::size_t size_offset = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    std::size_t array_length = 0;
    if (!section ||
        !safe_read_field(section, "HeroTypes", nullptr, heroes_list) ||
        !heroes_list || !safe_read(heroes_list, 0, list_class) ||
        !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(heroes_list, items_offset, items) || !items ||
        !safe_read(heroes_list, size_offset, size) || size < 0 ||
        size > 16384 || !safe_read(items, 24, array_length) ||
        array_length > 16384) {
        output << ']';
        return;
    }
    const std::size_t used = (std::min)(static_cast<std::size_t>(size),
                                        array_length);
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0; index < used; ++index) {
        void* hero_type = nullptr;
        Il2CppClass* hero_class = nullptr;
        std::int32_t hero_id = 0;
        bool is_boss = false;
        bool is_base = true;
        bool available = true;
        if (!safe_read(vector, index * sizeof(void*), hero_type) ||
            !hero_type || !safe_read(hero_type, 0, hero_class) ||
            !hero_class ||
            !safe_read_field(hero_type, "Id", nullptr, hero_id)) {
            continue;
        }
        const bool boss_known = runtime_get_bool(
            g_api.class_get_method_from_name(hero_class, "get_IsBoss", 0),
            hero_type, &is_boss);
        const bool base_known = runtime_get_bool(
            g_api.class_get_method_from_name(hero_class, "get_IsBaseType", 0),
            hero_type, &is_base);
        const bool available_known = runtime_get_bool(
            g_api.class_get_method_from_name(hero_class,
                                             "get_IsAvailableToUser", 0),
            hero_type, &available);
        if ((boss_known && is_boss) || (base_known && !is_base) ||
            (available_known && !available)) {
            continue;
        }
        append_static_hero_json(output, hero_type, hero_id, first_hero);
    }
    output << ']';
}

void append_model_effects(std::ostringstream& output, void* hero) {
    void* hero_state = nullptr;
    void* effects_list = nullptr;
    ObjectListItems effects{};
    if (safe_read_field(hero, "_heroState", nullptr, hero_state) && hero_state &&
        safe_read_field(hero_state, "AppliedEffects", nullptr, effects_list)) {
        effects = read_object_list(effects_list);
    }
    output << '[';
    for (std::size_t index = 0; index < effects.count; ++index) {
        if (index) {
            output << ',';
        }
        void* effect = effects.objects[index];
        std::int32_t id = 0;
        std::int32_t producer_id = 0;
        std::int32_t skill_type_id = 0;
        std::int32_t effect_type_id = 0;
        std::int32_t effect_kind_id = 0;
        std::int32_t effect_group_id = 0;
        std::int32_t apply_turn = 0;
        std::int32_t lifetime = 0;
        std::int32_t turns_left = 0;
        std::int32_t devoured_hero_id = -1;
        bool has_digestion_info = false;
        safe_read_field(effect, "Id", nullptr, id);
        safe_read_field(effect, "ProducerId", nullptr, producer_id);
        safe_read_field(effect, "SkillTypeId", nullptr, skill_type_id);
        safe_read_field(effect, "EffectTypeId", nullptr, effect_type_id);
        safe_read_field(effect, "ApplyTurn", nullptr, apply_turn);
        safe_read_field(effect, "Lifetime", nullptr, lifetime);
        safe_read_field(effect, "TurnLeft", nullptr, turns_left);
        void* digestion_info = nullptr;
        if (safe_read_field(effect, "DigestionInfo", nullptr,
                            digestion_info) && digestion_info) {
            has_digestion_info = safe_read_field(
                digestion_info, "DevouredHeroId", nullptr,
                devoured_hero_id);
        }
        void* effect_type = nullptr;
        if (safe_read_field(effect, "_type", nullptr, effect_type) &&
            effect_type) {
            safe_read_field(effect_type, "KindId", nullptr, effect_kind_id);
            safe_read_field(effect_type, "Group", nullptr, effect_group_id);
        }
        const std::string effect_kind_name =
            enum_member_name(g_effect_kind_id_class, effect_kind_id);
        output << "{\"id\":" << id
               << ",\"producerId\":" << producer_id
               << ",\"skillTypeId\":" << skill_type_id
               << ",\"effectTypeId\":" << effect_type_id
               << ",\"effectKindId\":" << effect_kind_id
               << ",\"effectKind\":\""
               << json_escape(effect_kind_name) << "\""
               << ",\"effectGroupId\":" << effect_group_id
               << ",\"applyTurn\":" << apply_turn
               << ",\"lifetime\":" << lifetime
               << ",\"turnsLeft\":" << turns_left;
        if (has_digestion_info) {
            output << ",\"devouredHeroId\":" << devoured_hero_id;
        }
        output << '}';
    }
    output << ']';
}

bool read_hydra_digestion_state(void* hero,
                                std::int32_t* devoured_hero_id,
                                std::int32_t* digestion_turns) {
    if (!hero || !devoured_hero_id || !digestion_turns) {
        return false;
    }
    void* hero_state = nullptr;
    void* effects_list = nullptr;
    if (!safe_read_field(hero, "_heroState", nullptr, hero_state) ||
        !hero_state ||
        !safe_read_field(hero_state, "AppliedEffects", nullptr,
                         effects_list) ||
        !effects_list) {
        return false;
    }
    const ObjectListItems effects = read_object_list(effects_list);
    for (std::size_t index = 0; index < effects.count; ++index) {
        void* effect = effects.objects[index];
        void* digestion_info = nullptr;
        if (!safe_read_field(effect, "DigestionInfo", nullptr,
                             digestion_info) ||
            !digestion_info) {
            continue;
        }
        std::int32_t hero_id = -1;
        if (!safe_read_field(digestion_info, "DevouredHeroId", nullptr,
                             hero_id) ||
            hero_id < 0) {
            continue;
        }
        std::int32_t turns = -1;
        if (!safe_read_field(effect, "TurnLeft", nullptr, turns)) {
            safe_read_field(effect, "Lifetime", nullptr, turns);
        }
        *devoured_hero_id = hero_id;
        *digestion_turns = turns;
        return true;
    }
    return false;
}

std::int32_t first_model_challenge_id(void* hero) {
    void* dictionary = nullptr;
    if (!hero ||
        !safe_read_field(hero, "Challenges", nullptr, dictionary) ||
        !dictionary) {
        return 0;
    }
    const IntObjectDictionaryItems challenges =
        read_int_object_dictionary(dictionary);
    return challenges.count ? challenges.keys[0] : 0;
}

struct ModelChallengeSnapshot {
    std::int32_t id{};
    void* challenge{};
    ChimeraTrialStaticIdentity identity{};
    bool started{};
    bool based_on_damage{};
    bool completed{};
    bool can_change_progress{};
    bool can_change_counter{};
    bool in_progress{};
    bool has_can_change_progress{};
    bool has_can_change_counter{};
    bool has_in_progress{};
    std::int64_t target_raw{};
    std::int64_t current_raw{};
    bool has_counter_limit{};
    std::int32_t counter_limit{};
    bool has_current_counter{};
    std::int32_t current_counter{};
    bool has_completed_turn{};
    std::int32_t completed_turn{};
};

void read_model_challenge_snapshot(ModelChallengeSnapshot& snapshot) {
    void* challenge = snapshot.challenge;
    safe_read_field(challenge, "IsStarted", nullptr, snapshot.started);
    safe_read_field(challenge, "BasedOnDamage", nullptr,
                    snapshot.based_on_damage);
    safe_read_field(challenge, "TargetProgress", nullptr,
                    snapshot.target_raw);
    safe_read_field(challenge, "CurrentProgress", nullptr,
                    snapshot.current_raw);
    read_nullable_int_field(challenge, "CounterLimit",
                            snapshot.has_counter_limit,
                            snapshot.counter_limit);
    read_nullable_int_field(challenge, "CurrentCounter",
                            snapshot.has_current_counter,
                            snapshot.current_counter);
    read_nullable_int_field(challenge, "SelfTurnWhichCompleted",
                            snapshot.has_completed_turn,
                            snapshot.completed_turn);
    Il2CppClass* challenge_class = nullptr;
    if (!safe_read(challenge, 0, challenge_class) || !challenge_class) {
        return;
    }
    const MethodInfo* completed_method =
        g_api.class_get_method_from_name(challenge_class,
                                         "get_IsCompleted", 0);
    const MethodInfo* can_change_progress_method =
        g_api.class_get_method_from_name(challenge_class,
                                         "get_CanChangeProgress", 0);
    const MethodInfo* can_change_counter_method =
        g_api.class_get_method_from_name(challenge_class,
                                         "get_CanChangeCounter", 0);
    const MethodInfo* in_progress_method =
        g_api.class_get_method_from_name(challenge_class,
                                         "get_InProgress", 0);
    if (completed_method) {
        runtime_get_bool(completed_method, challenge, &snapshot.completed);
    }
    snapshot.has_can_change_progress = can_change_progress_method &&
        runtime_get_bool(can_change_progress_method, challenge,
                         &snapshot.can_change_progress);
    snapshot.has_can_change_counter = can_change_counter_method &&
        runtime_get_bool(can_change_counter_method, challenge,
                         &snapshot.can_change_counter);
    snapshot.has_in_progress = in_progress_method &&
        runtime_get_bool(in_progress_method, challenge,
                         &snapshot.in_progress);
}

void append_model_challenges(std::ostringstream& output, void* hero) {
    void* dictionary = nullptr;
    std::int32_t chimera_turn_count = INT_MIN;
    std::int32_t chimera_form_id = INT_MIN;
    safe_read_field(hero, "TurnCount", nullptr, chimera_turn_count);
    safe_read_field(hero, "CurrentFormIndex", nullptr, chimera_form_id);
    const IntObjectDictionaryItems challenges =
        safe_read_field(hero, "Challenges", nullptr, dictionary)
        ? read_int_object_dictionary(dictionary)
        : IntObjectDictionaryItems{};
    std::array<ModelChallengeSnapshot, 256> snapshots{};
    const std::size_t snapshot_count =
        (std::min)(challenges.count, snapshots.size());
    for (std::size_t index = 0; index < snapshot_count; ++index) {
        ModelChallengeSnapshot& snapshot = snapshots[index];
        snapshot.id = challenges.keys[index];
        snapshot.challenge = challenges.objects[index];
        snapshot.identity = alliance_chimera_trial_identity(snapshot.id);
        read_model_challenge_snapshot(snapshot);
    }

    const bool has_chimera_trials = std::any_of(
        snapshots.begin(), snapshots.begin() + snapshot_count,
        [](const ModelChallengeSnapshot& snapshot) {
            return snapshot.identity.form_id > 0 &&
                snapshot.identity.part_id > 0 &&
                snapshot.identity.challenge_difficulty_id > 0;
        });
    if (has_chimera_trials) {
        AcquireSRWLockExclusive(&g_completed_challenges_lock);
        g_last_completed_challenge_count = 0;
        for (std::size_t index = 0; index < snapshot_count; ++index) {
            const ModelChallengeSnapshot& snapshot = snapshots[index];
            if (!snapshot.completed || snapshot.id <= 0 ||
                g_last_completed_challenge_count >=
                    g_last_completed_challenge_ids.size()) {
                continue;
            }
            g_last_completed_challenge_ids[
                g_last_completed_challenge_count++] = snapshot.id;
        }
        ReleaseSRWLockExclusive(&g_completed_challenges_lock);
    }

    output << '[';
    for (std::size_t index = 0; index < snapshot_count; ++index) {
        if (index) {
            output << ',';
        }
        const ModelChallengeSnapshot& snapshot = snapshots[index];
        const ChimeraTrialStaticIdentity& identity = snapshot.identity;
        std::array<std::int32_t, 4> prerequisite_ids{};
        std::array<std::int32_t, 4> blocking_prerequisite_ids{};
        std::size_t prerequisite_count = 0;
        std::size_t blocking_prerequisite_count = 0;
        const bool has_chain_identity = identity.form_id > 0 &&
            identity.part_id > 0 && identity.challenge_difficulty_id > 0;
        if (has_chain_identity) {
            for (std::size_t other_index = 0;
                 other_index < snapshot_count; ++other_index) {
                const ModelChallengeSnapshot& other = snapshots[other_index];
                if (other.identity.form_id != identity.form_id ||
                    other.identity.part_id != identity.part_id ||
                    other.identity.challenge_difficulty_id <= 0 ||
                    other.identity.challenge_difficulty_id >=
                        identity.challenge_difficulty_id) {
                    continue;
                }
                if (prerequisite_count < prerequisite_ids.size()) {
                    prerequisite_ids[prerequisite_count++] = other.id;
                }
                if (!other.completed && blocking_prerequisite_count <
                        blocking_prerequisite_ids.size()) {
                    blocking_prerequisite_ids[
                        blocking_prerequisite_count++] = other.id;
                }
            }
        }
        const bool prerequisites_completed =
            blocking_prerequisite_count == 0;
        const bool unlocked = snapshot.completed ||
            (has_chain_identity && prerequisites_completed);
        const bool active_in_chain = !snapshot.completed &&
            has_chain_identity && prerequisites_completed;
        const bool matching_current_form = has_chain_identity &&
            chimera_form_id == identity.form_id;
        const bool eligible_now = active_in_chain && matching_current_form;
        const std::int32_t last_eligible_turn =
            chimera_last_rotation_turn_for_form(identity.form_id);
        const bool has_feasibility = identity.form_id > 0 &&
            last_eligible_turn > 0 && chimera_turn_count >= 0;
        const bool possible = snapshot.completed || !has_feasibility ||
            chimera_turn_count <= last_eligible_turn;
        const double ratio = snapshot.target_raw > 0
            ? static_cast<double>(snapshot.current_raw) /
                  static_cast<double>(snapshot.target_raw)
            : 0.0;
        constexpr double kFixedOne = 4294967296.0;
        output << "{\"id\":" << snapshot.id
               << ",\"started\":"
               << (snapshot.started ? "true" : "false")
               << ",\"completed\":"
               << (snapshot.completed ? "true" : "false")
               << ",\"basedOnDamage\":"
               << (snapshot.based_on_damage ? "true" : "false")
               << ",\"targetRaw\":" << snapshot.target_raw
               << ",\"currentRaw\":" << snapshot.current_raw
               << ",\"target\":"
               << (static_cast<double>(snapshot.target_raw) / kFixedOne)
               << ",\"current\":"
               << (static_cast<double>(snapshot.current_raw) / kFixedOne)
               << ",\"progressRatio\":" << ratio;
        if (identity.form_id > 0) {
            output << ",\"formId\":" << identity.form_id
                   << ",\"form\":\""
                   << json_escape(enum_member_name(
                          g_chimera_form_class, identity.form_id))
                   << "\"";
        }
        if (identity.part_id > 0) {
            output << ",\"partId\":" << identity.part_id
                   << ",\"part\":\""
                   << json_escape(enum_member_name(
                          g_chimera_challenge_part_class,
                          identity.part_id))
                   << "\"";
        }
        if (identity.challenge_difficulty_id > 0) {
            output << ",\"difficultyId\":"
                   << identity.challenge_difficulty_id
                   << ",\"difficulty\":\""
                   << json_escape(enum_member_name(
                          g_chimera_challenge_difficulty_class,
                          identity.challenge_difficulty_id))
                   << "\"";
        }
        if (has_chain_identity) {
            output << ",\"requiredPrerequisiteTrialIds\":[";
            for (std::size_t prerequisite_index = 0;
                 prerequisite_index < prerequisite_count;
                 ++prerequisite_index) {
                if (prerequisite_index) {
                    output << ',';
                }
                output << prerequisite_ids[prerequisite_index];
            }
            output << "],\"blockingPrerequisiteTrialIds\":[";
            for (std::size_t prerequisite_index = 0;
                 prerequisite_index < blocking_prerequisite_count;
                 ++prerequisite_index) {
                if (prerequisite_index) {
                    output << ',';
                }
                output << blocking_prerequisite_ids[prerequisite_index];
            }
            output << "],\"unlocked\":"
                   << (unlocked ? "true" : "false")
                   << ",\"activeInChain\":"
                   << (active_in_chain ? "true" : "false")
                   << ",\"matchingCurrentForm\":"
                   << (matching_current_form ? "true" : "false")
                   << ",\"eligibleNow\":"
                   << (eligible_now ? "true" : "false")
                   << ",\"chainState\":\""
                   << (snapshot.completed
                           ? "completed"
                           : (active_in_chain ? "active" : "locked"))
                   << "\"";
        }
        if (snapshot.has_can_change_progress) {
            output << ",\"canChangeProgress\":"
                   << (snapshot.can_change_progress ? "true" : "false");
        }
        if (snapshot.has_can_change_counter) {
            output << ",\"canChangeCounter\":"
                   << (snapshot.can_change_counter ? "true" : "false");
        }
        if (snapshot.has_in_progress) {
            output << ",\"inProgress\":"
                   << (snapshot.in_progress ? "true" : "false");
        }
        if (has_feasibility) {
            output << ",\"lastEligibleBossTurn\":" << last_eligible_turn
                   << ",\"possible\":"
                   << (possible ? "true" : "false")
                   << ",\"impossible\":"
                   << (possible ? "false" : "true");
            if (!possible) {
                output << ",\"impossibilityReason\":"
                          "\"last_form_window_expired\"";
            }
        }
        if (snapshot.has_counter_limit) {
            output << ",\"counterLimit\":" << snapshot.counter_limit;
        }
        if (snapshot.has_current_counter) {
            output << ",\"currentCounter\":"
                   << snapshot.current_counter;
        }
        if (snapshot.has_completed_turn) {
            output << ",\"selfTurnWhichCompleted\":"
                   << snapshot.completed_turn;
        }
        output << '}';
    }
    output << ']';
}

void append_actor_numeric_observation(std::ostringstream& output, void* hero) {
    void* stats = nullptr;
    const bool stats_read = hero && safe_read_field(
        hero, "<Stats>k__BackingField", "Stats", stats) && stats;
    const char* names[] = {"Health", "Attack", "Defence", "Speed", "Resistance",
                           "Accuracy", "CriticalChance", "CriticalDamage"};
    output << ",\"numericObservation\":{\"schema\":1,\"format\":\"signed_Q32.32_decimal_string\""
           << ",\"statsObjectAvailable\":" << (stats_read ? "true" : "false")
           << ",\"statsRaw\":{";
    for (std::size_t i = 0; i < std::size(names); ++i) {
        if (i) output << ',';
        output << '"' << names[i] << "\":";
        std::int64_t raw = 0;
        if (stats_read && safe_read_field(stats, names[i], nullptr, raw)) output << '"' << raw << '"';
        else output << "null";
    }
    output << "}}";
}

void append_actor_state(std::ostringstream& output, void* mode,
                        const IntObjectDictionaryItems& actors,
                        const char* side, bool living_only = false, bool diagnostic_only = false) {
    output << '[';
    bool first_actor = true;
    for (std::size_t index = 0; index < actors.count; ++index) {
        const std::int32_t actor_id = actors.keys[index];
        std::int32_t type_id = actor_hero_type_id(actors.objects[index]);
        void* hero = find_battle_hero(mode, actor_id);
        std::int32_t model_type_id = 0;
        std::int32_t current_form_index = 0;
        std::int32_t turn_count = 0;
        std::int64_t health_raw = 0;
        std::int64_t max_health_raw = 0;
        bool dead = false;
        bool active = false;
        bool stunned = false;
        bool frozen = false;
        bool sleep = false;
        bool provoked = false;
        bool active_skills_blocked = false;
        bool duel_producer = false;
        bool duel_target = false;
        bool enfeeble = false;
        bool rages = false;
        bool is_hydra_head = false;
        bool is_hydra_neck = false;
        bool is_digesting_now = false;
        std::int32_t devoured_hero_id = -1;
        std::int32_t digestion_turns = -1;
        std::int32_t battle_position = -1;
        void* hero_state = nullptr;
        if (hero) {
            safe_read_field(hero, "TypeId", nullptr, model_type_id);
            if (model_type_id > 0) {
                type_id = model_type_id;
            }
            safe_read_field(hero, "TurnCount", nullptr, turn_count);
            safe_read_field(hero, "CurrentFormIndex", nullptr,
                            current_form_index);
            safe_read_field(hero, "Health", nullptr, health_raw);
            Il2CppClass* hero_class = nullptr;
            if (safe_read(hero, 0, hero_class) && hero_class) {
                const MethodInfo* max_health_method =
                    g_api.class_get_method_from_name(hero_class,
                                                     "get_MaxHealth", 0);
                runtime_get_fixed_raw(max_health_method, hero,
                                      &max_health_raw);
                runtime_get_bool(g_api.class_get_method_from_name(
                                     hero_class, "get_IsHydraHead", 0),
                                 hero, &is_hydra_head);
                runtime_get_bool(g_api.class_get_method_from_name(
                                     hero_class, "get_IsHydraNeck", 0),
                                 hero, &is_hydra_neck);
                runtime_get_bool(g_api.class_get_method_from_name(
                                     hero_class, "get_IsDigestingNow", 0),
                                 hero, &is_digesting_now);
            }
            safe_read_field(hero, "IsHydraHead", nullptr, is_hydra_head);
            safe_read_field(hero, "IsHydraNeck", nullptr, is_hydra_neck);
            if (!safe_read_field(hero, "SlotId", nullptr,
                                 battle_position) &&
                !safe_read_field(hero, "BattlePosition", nullptr,
                                 battle_position) &&
                !safe_read_field(hero, "TeamPosition", nullptr,
                                 battle_position)) {
                safe_read_field(hero, "Slot", nullptr, battle_position);
            }
            read_hydra_digestion_state(hero, &devoured_hero_id,
                                       &digestion_turns);
            if (safe_read_field(hero, "_heroState", nullptr, hero_state) &&
                hero_state) {
                safe_read_field(hero_state, "IsDead", nullptr, dead);
                safe_read_field(hero_state, "IsStunned", nullptr, stunned);
                safe_read_field(hero_state, "IsFrozen", nullptr, frozen);
                safe_read_field(hero_state, "IsSleep", nullptr, sleep);
                safe_read_field(hero_state, "IsProvoked", nullptr, provoked);
                safe_read_field(hero_state, "ActiveSkillsBlocked", nullptr,
                                active_skills_blocked);
                safe_read_field(hero_state, "IsDuelProducer", nullptr,
                                duel_producer);
                safe_read_field(hero_state, "IsDuelTarget", nullptr,
                                duel_target);
                safe_read_field(hero_state, "IsEnfeeble", nullptr, enfeeble);
                safe_read_field(hero_state, "IsRages", nullptr, rages);
                Il2CppClass* state_class = nullptr;
                if (safe_read(hero_state, 0, state_class) && state_class) {
                    const MethodInfo* active_method =
                        g_api.class_get_method_from_name(state_class,
                                                         "get_IsActive", 0);
                    runtime_get_bool(active_method, hero_state, &active);
                }
            }
        }
        // Historical Hydra UI entries may outlive their BattleHero.  They are
        // not current targets even if the stale UI object itself has no dead
        // flag, so require a live model object before publishing a head.
        if (living_only && (!hero || dead)) {
            continue;
        }
        if (!first_actor) {
            output << ',';
        }
        first_actor = false;
        const ResolvedText name = resolve_static_hero_name(type_id);
        const std::string avatar = diagnostic_only ? "" :
            resolve_static_hero_avatar(type_id, current_form_index);
        const double health_percent = max_health_raw > 0
            ? static_cast<double>(health_raw) * 100.0 /
                  static_cast<double>(max_health_raw)
            : 0.0;
        output << "{\"id\":" << actor_id
               << ",\"typeId\":" << type_id
               << ",\"nameKey\":\"" << json_escape(name.key)
               << "\",\"name\":\"" << json_escape(name.display)
               << "\",\"avatar\":\"" << json_escape(avatar)
               << "\",\"side\":\"" << side << "\""
               << ",\"modelFound\":" << (hero ? "true" : "false")
               << ",\"currentFormIndex\":" << current_form_index
               << ",\"turnCount\":" << turn_count
               << ",\"healthRaw\":" << health_raw
               << ",\"maxHealthRaw\":" << max_health_raw
               << ",\"healthPct\":" << health_percent
               << ",\"dead\":" << (dead ? "true" : "false")
               << ",\"active\":" << (active ? "true" : "false")
               << ",\"isHydraHead\":"
               << (is_hydra_head ? "true" : "false")
               << ",\"isHydraNeck\":"
               << (is_hydra_neck ? "true" : "false")
               << ",\"headState\":\""
               << (is_hydra_neck
                       ? "exposed_neck"
                       : (is_hydra_head ? "head" : ""))
               << "\""
               << ",\"devouredHeroId\":" << devoured_hero_id
               << ",\"isDevouring\":"
               << ((is_digesting_now || devoured_hero_id >= 0)
                       ? "true"
                       : "false")
               << ",\"digestionTurns\":" << digestion_turns
               << ",\"battlePosition\":" << battle_position
               << ",\"states\":{\"stunned\":"
               << (stunned ? "true" : "false")
               << ",\"frozen\":" << (frozen ? "true" : "false")
               << ",\"sleep\":" << (sleep ? "true" : "false")
               << ",\"provoked\":" << (provoked ? "true" : "false")
               << ",\"activeSkillsBlocked\":"
               << (active_skills_blocked ? "true" : "false")
               << ",\"duelProducer\":"
               << (duel_producer ? "true" : "false")
               << ",\"duelTarget\":" << (duel_target ? "true" : "false")
               << ",\"enfeeble\":" << (enfeeble ? "true" : "false")
               << ",\"rages\":" << (rages ? "true" : "false") << '}';
        append_actor_numeric_observation(output, hero);
        output << ",\"skills\":";
        if (diagnostic_only) output << "[]";
        else append_model_skills(output, hero);
        output << ",\"effects\":";
        append_model_effects(output, hero);
        output << ",\"challenges\":";
        append_model_challenges(output, hero);
        output << '}';
    }
    output << ']';
}

void append_int_ids(std::ostringstream& output,
                    const IntDictionaryKeys& ids) {
    output << '[';
    for (std::size_t index = 0; index < ids.count; ++index) {
        if (index) {
            output << ',';
        }
        output << ids.values[index];
    }
    output << ']';
}

struct BattleRuntimeState {
    bool valid{};
    std::int32_t area_id{INT_MIN};
    std::int32_t region_id{INT_MIN};
    std::int32_t kind_id{};
    std::int32_t round{};
    std::int32_t turn{};
    std::int32_t player_turn_count{};
    std::int32_t player_auto_turn_count{};
    bool finished{};
    bool auto_mode{};
    bool extra_turn{};
    bool chimera_preset{};
    bool hydra_battle{};
    bool reported_hydra_battle{};
    bool active_hero_valid{};
    std::int32_t active_hero_id{};
    std::int32_t active_hero_type_id{};
    std::int32_t active_hero_turn_count{};
    std::int32_t active_hero_form_index{};
    std::int32_t active_hero_skills_update_counter{};
    bool active_hero_is_metamorph{};
    bool active_hero_is_transformed{};
    std::int32_t chimera_id{};
    std::int32_t chimera_type_id{};
    bool chimera_present{};
    std::int32_t chimera_form_index{};
    std::int32_t chimera_turn_count{};
};

bool battle_model_objects(void* mode, void** context, void** state) {
    void* processor = nullptr;
    *context = nullptr;
    *state = nullptr;
    return safe_read(mode, layout(kModeProcessor), processor) && processor &&
           safe_read_field(processor, "<Context>k__BackingField", "Context",
                           *context) && *context &&
           safe_read_field(*context, "State", nullptr, *state) && *state;
}

bool read_random_frame(void* context, raid::observation::RandomFrame& frame) {
    void* state = nullptr;
    void* random = nullptr;
    void* setup = nullptr;
    if (!context || !safe_read_field(context, "State", nullptr, state) || !state ||
        !safe_read_field(state, "Random", nullptr, random) || !random ||
        !safe_read_field(state, "CurrentTurn", nullptr, frame.turn) ||
        !safe_read_field(state, "PlayerTurnCount", nullptr, frame.player_turn)) return false;
    // Do not invoke GetRandom/Next/Clone or write any live RNG field.
    const char* fields[] = {"_x", "_y", "_z", "_w"};
    for (std::size_t i = 0; i < frame.words.size(); ++i) {
        if (!safe_read_field(random, fields[i], nullptr, frame.words[i])) return false;
    }
    frame.context = reinterpret_cast<std::uintptr_t>(context);
    frame.state = reinterpret_cast<std::uintptr_t>(state);
    frame.random = reinterpret_cast<std::uintptr_t>(random);
    frame.seed_available = safe_read_field(context, "Setup", nullptr, setup) && setup &&
        safe_read_field(setup, "RandomSeed", nullptr, frame.seed);
    frame.setup_id_available = setup && safe_read_field(setup, "Id", nullptr, frame.setup_id) &&
        frame.setup_id != std::array<std::uint8_t, 16>{};
    return true;
}

void append_random_observation(std::ostringstream& output,
    const raid::observation::RandomObservation& observation, const char* capture_point) {
    output << "{\"schema\":1,\"source\":\"BattleState.Random_fields\""
           << ",\"available\":" << (observation.available ? "true" : "false")
           << ",\"readStatus\":\"" << observation.reason << "\""
           << ",\"capturePoint\":\"" << capture_point << "\",\"predictionReady\":false";
    if (observation.available) {
        const auto& frame = observation.frame;
        output << ",\"modelContext\":\"" << frame.context << "\",\"modelState\":\"" << frame.state << '"'
               << ",\"turn\":" << frame.turn << ",\"playerTurnCount\":" << frame.player_turn
               << ",\"words\":[" << frame.words[0] << ',' << frame.words[1] << ','
               << frame.words[2] << ',' << frame.words[3] << ']'
               << ",\"seedAvailable\":" << (frame.seed_available ? "true" : "false");
        if (frame.seed_available) output << ",\"seed\":" << frame.seed;
        output << ",\"battleSetupIdAvailable\":" << (frame.setup_id_available ? "true" : "false");
        if (frame.setup_id_available) {
            // Raw Guid bytes, consistently encoded; no live Guid.ToString call.
            constexpr char hex[] = "0123456789abcdef";
            output << ",\"battleSetupId\":\"";
            for (const auto byte : frame.setup_id) output << hex[byte >> 4] << hex[byte & 15];
            output << '"';
        }
    }
    output << '}';
}

void append_battle_random_observation(std::ostringstream& output, void* mode) {
    const auto observation = raid::observation::observe_random(
        [mode](raid::observation::RandomFrame& frame) {
            void* context = nullptr;
            void* state = nullptr;
            return battle_model_objects(mode, &context, &state) && read_random_frame(context, frame);
        });
    output << ",\"battleRandom\":";
    append_random_observation(output, observation, "published_snapshot");
}

// Capture the exact setup already retained by the active BattleContext, plus
// the current login's BattleSettings. JsonMain is the game's ordinary cache
// serializer. This avoids the retired in-game generic MessagePack/reflection
// path; MessagePack conversion happens only in the isolated offline runner.
const Il2CppImage* replay_image(const char* wanted) {
    if (!g_api.domain_get || !g_api.domain_get_assemblies ||
        !g_api.assembly_get_image || !g_api.image_get_name) return nullptr;
    Il2CppDomain* domain = g_api.domain_get();
    if (!domain) return nullptr;
    std::size_t count = 0;
    const Il2CppAssembly** assemblies = g_api.domain_get_assemblies(domain, &count);
    for (std::size_t index = 0; assemblies && index < count; ++index) {
        const Il2CppImage* image = g_api.assembly_get_image(assemblies[index]);
        const char* name = image ? g_api.image_get_name(image) : nullptr;
        if (name && std::strcmp(name, wanted) == 0) return image;
    }
    return nullptr;
}

bool raw_replay_json_invoke(const MethodInfo* method, void* model,
                            void** result, void** exception) {
    if (!method || !model || !result || !exception || !g_api.runtime_invoke)
        return false;
    *result = nullptr;
    *exception = nullptr;
    bool ignore_names = false;
    void* arguments[2] = {model, &ignore_names};
    __try {
        *result = g_api.runtime_invoke(method, nullptr, arguments, exception);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool raw_replay_string_view(void* value, const wchar_t** characters,
                            std::int32_t* length) {
    if (!value || !characters || !length || !g_api.string_length ||
        !g_api.string_chars) return false;
    __try {
        *length = g_api.string_length(reinterpret_cast<Il2CppString*>(value));
        *characters = g_api.string_chars(reinterpret_cast<Il2CppString*>(value));
        return *characters && *length > 0 && *length <= 1024 * 1024;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool raw_replay_utf8(const wchar_t* characters, int length, char* destination,
                     int capacity, int* written) {
    if (!characters || !destination || !written || length <= 0 || capacity <= 0)
        return false;
    __try {
        *written = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS,
                                       characters, length, destination,
                                       capacity, nullptr, nullptr);
        return *written > 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool serialize_replay_json(const MethodInfo* method, void* model,
                           std::string& output, const char** reason) {
    void* result = nullptr;
    void* exception = nullptr;
    if (!raw_replay_json_invoke(method, model, &result, &exception)) {
        *reason = "json_serializer_native_failure";
        return false;
    }
    if (exception || !result) {
        *reason = exception ? "json_serializer_managed_exception"
                            : "json_serializer_returned_null";
        return false;
    }
    const wchar_t* characters = nullptr;
    std::int32_t length = 0;
    if (!raw_replay_string_view(result, &characters, &length)) {
        *reason = "json_string_length_or_view_invalid";
        return false;
    }
    // A separate raw helper catches invalid managed pointers without putting
    // an SEH frame into this C++ function with destructible strings.
    output.resize(static_cast<std::size_t>(length) * 4);
    int written = 0;
    if (!raw_replay_utf8(characters, length, output.data(),
                         static_cast<int>(output.size()), &written)) {
        *reason = "json_utf8_conversion_failed";
        return false;
    }
    output.resize(static_cast<std::size_t>(written));
    return true;
}

std::atomic<std::uint64_t> g_hydra_replay_captured_generation{};
std::atomic<std::uint64_t> g_hydra_replay_attempted_generation{};
std::atomic<std::uint64_t> g_hydra_replay_next_attempt_tick{};
std::atomic<int> g_hydra_replay_attempt_count{};
std::atomic_flag g_hydra_replay_capture_busy = ATOMIC_FLAG_INIT;

void publish_hydra_replay_failure(std::uint64_t generation, const char* reason,
                                  const char* type_name = "hydra_replay_source") {
    if (!g_shared_state) return;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"" << type_name << "\""
           << ",\"status\":\"unavailable\",\"battleGeneration\":"
           << generation << ",\"reason\":\"" << reason << "\"}";
    publish_shared_json(g_shared_state->replay_input, output.str());
}

// Hydra (KindId 5) and Chimera (KindId 8) share this capture; the caller
// passes the kind its verified boss identity requires.
void capture_hydra_replay_source(void* mode, std::uint64_t generation,
                                 std::int32_t expected_kind = 5,
                                 const char* type_name = "hydra_replay_source") {
    if (!g_shared_state || !mode || !generation ||
        g_hydra_replay_captured_generation.load(std::memory_order_acquire) == generation ||
        g_hydra_replay_capture_busy.test_and_set(std::memory_order_acquire)) return;
    struct BusyRelease {
        ~BusyRelease() { g_hydra_replay_capture_busy.clear(std::memory_order_release); }
    } release;
    if (g_hydra_replay_attempted_generation.load(std::memory_order_acquire) != generation) {
        g_hydra_replay_attempted_generation.store(generation, std::memory_order_release);
        g_hydra_replay_attempt_count.store(0, std::memory_order_release);
        g_hydra_replay_next_attempt_tick.store(0, std::memory_order_release);
    }
    const auto now = GetTickCount64();
    if (g_hydra_replay_attempt_count.load(std::memory_order_acquire) >= 3 ||
        now < g_hydra_replay_next_attempt_tick.load(std::memory_order_acquire)) return;
    g_hydra_replay_attempt_count.fetch_add(1, std::memory_order_acq_rel);
    g_hydra_replay_next_attempt_tick.store(now + 5000, std::memory_order_release);

    const char* reason = "input_unavailable";
    void* context = nullptr;
    void* state = nullptr;
    void* setup = nullptr;
    void* parameters = nullptr;
    void* settings = nullptr;
    std::int32_t kind = 0;
    std::int32_t stage = 0;
    if (!battle_model_objects(mode, &context, &state) ||
        !safe_read_field(context, "Setup", nullptr, setup) || !setup) {
        reason = "active_battle_setup_unavailable";
    } else if (!safe_read_field(setup, "KindId", nullptr, kind) || kind != expected_kind ||
               !safe_read_field(setup, "StageId", nullptr, stage) || stage <= 0) {
        reason = "active_battle_setup_identity_invalid";
    } else {
        const Il2CppImage* shared_image = replay_image("Unity.SharedModel.dll");
        Il2CppClass* manager = shared_image && g_api.class_from_name
            ? g_api.class_from_name(shared_image, "SharedModel", "SharedModelManager")
            : nullptr;
        FieldInfo* game_parameters = manager && g_api.class_get_field_from_name
            ? g_api.class_get_field_from_name(manager, "GameParameters") : nullptr;
        if (!safe_static_field_value(game_parameters, parameters) || !parameters ||
            !safe_read_field(parameters, "BattleSettings", nullptr, settings) ||
            !settings) {
            reason = "current_login_battle_settings_unavailable";
        } else {
            const Il2CppImage* common_image = replay_image("Unity.Plarium.Common.dll");
            Il2CppClass* json_main = common_image && g_api.class_from_name
                ? g_api.class_from_name(common_image,
                    "Plarium.Common.Serialization", "JsonMain") : nullptr;
            const MethodInfo* to_json = json_main && g_api.class_get_method_from_name
                ? g_api.class_get_method_from_name(json_main, "ToJsonStr", 2) : nullptr;
            if (!to_json) {
                reason = "original_json_serializer_unavailable";
            } else {
                const auto observation = raid::observation::observe_random(
                    [mode](raid::observation::RandomFrame& frame) {
                        void* current_context = nullptr;
                        void* current_state = nullptr;
                        return battle_model_objects(mode, &current_context,
                                                    &current_state) &&
                               read_random_frame(current_context, frame);
                    });
                const auto& frame = observation.frame;
                if (!observation.available || !frame.seed_available ||
                    !frame.setup_id_available ||
                    frame.context != reinterpret_cast<std::uintptr_t>(context)) {
                    reason = "stable_battle_random_identity_unavailable";
                } else {
                    std::string setup_json;
                    std::string settings_json;
                    if (!serialize_replay_json(to_json, setup, setup_json, &reason) ||
                        !serialize_replay_json(to_json, settings, settings_json, &reason)) {
                        // The serializer error is published after the attempt.
                    } else {
                        void* final_context = nullptr;
                        void* final_state = nullptr;
                        void* final_setup = nullptr;
                        raid::observation::RandomFrame final_frame{};
                        if (!battle_model_objects(mode, &final_context,
                                                  &final_state) ||
                            final_context != context ||
                            !safe_read_field(final_context, "Setup", nullptr,
                                             final_setup) ||
                            final_setup != setup ||
                            !read_random_frame(final_context, final_frame) ||
                            !final_frame.seed_available ||
                            !final_frame.setup_id_available ||
                            final_frame.seed != frame.seed ||
                            final_frame.setup_id != frame.setup_id) {
                            reason = "battle_changed_during_json_serialization";
                        } else {
                            constexpr char hex[] = "0123456789abcdef";
                            std::ostringstream output;
                            output << "{\"schema\":1,\"type\":\"" << type_name << "\""
                                   << ",\"status\":\"captured\""
                                   << ",\"battleGeneration\":" << generation
                                   << ",\"seed\":" << frame.seed
                                   << ",\"stageId\":" << stage
                                   << ",\"observedAtTick\":" << GetTickCount64()
                                   << ",\"battleSetupId\":\"";
                            for (const auto byte : frame.setup_id)
                                output << hex[byte >> 4] << hex[byte & 15];
                            output << "\",\"battleSetupsSource\":\"BattleContext.Setup.JsonMain.ToJsonStr\""
                                   << ",\"battleSettingsSource\":\"SharedModelManager.GameParameters.BattleSettings.JsonMain.ToJsonStr\""
                                   << ",\"battleSetupsJson\":\""
                                   << json_escape("[" + setup_json + "]")
                                   << "\",\"battleSettingsJson\":\""
                                   << json_escape(settings_json) << "\"}";
                            const std::string payload = output.str();
                            if (payload.size() < sizeof(g_shared_state->replay_input.data)) {
                                publish_shared_json(g_shared_state->replay_input, payload);
                                g_hydra_replay_captured_generation.store(
                                    generation, std::memory_order_release);
                                diagnostic(std::string(type_name) + "_captured generation=" +
                                           std::to_string(generation));
                                return;
                            }
                            reason = "replay_input_shared_slot_capacity_exceeded";
                        }
                    }
                }
            }
        }
    }
    if (g_hydra_replay_attempt_count.load(std::memory_order_acquire) >= 3)
        publish_hydra_replay_failure(generation, reason, type_name);
    diagnostic(std::string(type_name) + "_unavailable reason=" + reason);
}


void capture_finished_battle(void* mode);
void refresh_result_battle_completion() {
    void* mode = g_battle_mode.load(std::memory_order_acquire);
    void* context = nullptr;
    void* state = nullptr;
    bool finished = false;
    if (mode && battle_model_objects(mode, &context, &state) &&
        safe_read_field(state, "BattleFinished", nullptr, finished)) {
        AcquireSRWLockExclusive(&g_result_confirmation_lock);
        const bool was_finished = g_result_confirmation.battle_finished;
        g_result_confirmation.finished_read_status = finished ? 1 : 0;
        if (finished) g_result_confirmation.observe_finished_battle();
        else g_result_confirmation.battle_finished = false;
        const bool became_finished = !was_finished && g_result_confirmation.battle_finished;
        ReleaseSRWLockExclusive(&g_result_confirmation_lock);
        if (became_finished) {
            capture_finished_battle(mode);
            publish_lifecycle("battle_finished_observed");
        }
    } else {
        AcquireSRWLockExclusive(&g_result_confirmation_lock);
        g_result_confirmation.finished_read_status = -1;
        ReleaseSRWLockExclusive(&g_result_confirmation_lock);
    }
}

struct ChimeraBattleMetrics {
    bool valid{};
    double damage{};
    std::int64_t competition_points{};
    const char* source{"unavailable"};
    std::size_t sample_count{};
};

ChimeraBattleMetrics read_chimera_battle_metrics(void* mode) {
    ChimeraBattleMetrics metrics{};
    void* context = nullptr;
    void* state = nullptr;
    if (!battle_model_objects(mode, &context, &state)) {
        return metrics;
    }
    void* statistics_by_multiplier = nullptr;
    if (safe_read_field(state, "ChimeraStatisticsByMultiplier", nullptr,
                        statistics_by_multiplier) &&
        statistics_by_multiplier) {
        const ObjectListItems multiplier_statistics =
            read_object_dictionary_values(statistics_by_multiplier);
        std::int64_t total_damage_raw = 0;
        for (std::size_t index = 0;
             index < multiplier_statistics.count; ++index) {
            std::int64_t damage_raw = 0;
            if (safe_read_field(multiplier_statistics.objects[index],
                                "Damage", nullptr, damage_raw)) {
                total_damage_raw += damage_raw;
            }
        }
        constexpr double kFixedOne = 4294967296.0;
        metrics.damage = static_cast<double>(total_damage_raw) / kFixedOne;
        metrics.valid = multiplier_statistics.valid;
        metrics.source = "chimera_statistics";
        metrics.sample_count = multiplier_statistics.count;
    }
    void* points = nullptr;
    if (safe_read_field(state, "ChimeraCompetitionPoints", nullptr, points) &&
        points) {
        Il2CppClass* points_class = nullptr;
        if (safe_read(points, 0, points_class) && points_class) {
            const MethodInfo* to_long =
                g_api.class_get_method_from_name(points_class, "ToLong", 0);
            std::int64_t current_points = 0;
            if (runtime_get_fixed_raw(to_long, points, &current_points)) {
                metrics.competition_points = current_points;
                metrics.valid = true;
            }
        }
    }
    return metrics;
}

ChimeraBattleMetrics read_hydra_battle_metrics(void* mode) {
    ChimeraBattleMetrics metrics{};
    std::int64_t ui_total_damage = 0;
    std::size_t ui_head_count = 0;
    if (read_hydra_ui_damage(&ui_total_damage, &ui_head_count)) {
        metrics.damage = static_cast<double>(ui_total_damage);
        metrics.valid = true;
        metrics.source = "hydra_ui_counter";
        metrics.sample_count = ui_head_count;
        return metrics;
    }

    void* context = nullptr;
    void* state = nullptr;
    if (!battle_model_objects(mode, &context, &state)) {
        return metrics;
    }

    // In RAID 11.70 / Unity 6000.3, HydraTotalTakenDamage is overloaded for
    // BattleHero and BattleHeroSnapshot.  The BattleStateSnapshot overload
    // assumed by the earlier implementation does not exist.  Read every head
    // actor retained by the battle dictionary and remember each monotonic
    // contribution, so replacements never erase earlier damage and long
    // battles are not capped at an arbitrary number of heads.  RAID 11.90
    // changed the extension's result from Fixed to whole HP (Int64).
    void* bosses_dictionary = nullptr;
    if (!safe_read(mode, layout(kModeBosses), bosses_dictionary)) {
        return metrics;
    }
    const IntObjectDictionaryItems bosses =
        read_int_object_dictionary(bosses_dictionary);
    if (!bosses.valid) {
        return metrics;
    }

    double accumulated_damage = -1.0;
    bool used_extension = false;
    bool used_field_fallback = false;
    for (std::size_t index = 0; index < bosses.count; ++index) {
        const std::int32_t actor_id = bosses.keys[index];
        void* hero = find_battle_hero(mode, actor_id);
        if (!hero) {
            continue;
        }
        std::int64_t head_damage_raw = 0;
        // The damage-taken field stays Fixed; the extension is whole HP since 11.90.
        constexpr double kFixedOne = 4294967296.0;
        double unit = g_hydra_total_damage_whole ? 1.0 : kFixedOne;
        bool damage_read = runtime_get_fixed_raw_one_object(
            g_hydra_total_damage_method, hero, &head_damage_raw);
        used_extension = used_extension || damage_read;
        if (!damage_read) {
            unit = kFixedOne;
            // RAID 11.90 renamed the field to LimitedDamageTaken.
            damage_read = safe_read_field(
                hero, "DamageTaken", nullptr, head_damage_raw) ||
                safe_read_field(
                    hero, "LimitedDamageTaken", nullptr, head_damage_raw);
            used_field_fallback = used_field_fallback || damage_read;
        }
        if (!damage_read || head_damage_raw < 0) {
            continue;
        }
        const double observed = observe_hydra_damage(
            context, actor_id, hero, head_damage_raw, unit);
        if (observed >= 0) {
            accumulated_damage = observed;
            ++metrics.sample_count;
        }
    }

    if (metrics.sample_count > 0 && accumulated_damage >= 0) {
        metrics.damage = accumulated_damage;
        metrics.valid = true;
        metrics.source = used_extension
            ? "hydra_total_taken_damage"
            : (used_field_fallback ? "hydra_damage_taken_field"
                                   : "unavailable");
    }
    return metrics;
}

ChimeraBattleMetrics read_alliance_boss_metrics(
    void* mode, const BattleRuntimeState& runtime) {
    return runtime.hydra_battle
        ? read_hydra_battle_metrics(mode)
        : read_chimera_battle_metrics(mode);
}

void* find_battle_hero(void* mode, std::int32_t actor_id) {
    void* context = nullptr;
    void* state = nullptr;
    Il2CppClass* state_class = nullptr;
    if (actor_id < 0 || !battle_model_objects(mode, &context, &state) ||
        !safe_read(state, 0, state_class) || !state_class) {
        return nullptr;
    }
    const MethodInfo* find_hero =
        find_one_int_method(state_class, "FindHero");
    void* hero = nullptr;
    return safe_runtime_invoke_one_int(find_hero, state, actor_id, &hero)
        ? hero
        : nullptr;
}

BattleRuntimeState read_battle_runtime_state(void* mode) {
    BattleRuntimeState snapshot{};
    void* context = nullptr;
    void* state = nullptr;
    if (!battle_model_objects(mode, &context, &state)) {
        return snapshot;
    }

    Il2CppClass* context_class = nullptr;
    if (safe_read(context, 0, context_class) && context_class) {
        const MethodInfo* area_method = g_api.class_get_method_from_name(
            context_class, "get_CurrentAreaTypeId", 0);
        const MethodInfo* region_method = g_api.class_get_method_from_name(
            context_class, "get_CurrentRegionTypeId", 0);
        runtime_get_int(area_method, context, &snapshot.area_id);
        runtime_get_int(region_method, context, &snapshot.region_id);
    }

    safe_read_field(state, "_battleKindId", nullptr, snapshot.kind_id);
    safe_read_field(state, "CurrentRound", nullptr, snapshot.round);
    safe_read_field(state, "CurrentTurn", nullptr, snapshot.turn);
    safe_read_field(state, "PlayerTurnCount", nullptr,
                    snapshot.player_turn_count);
    safe_read_field(state, "PlayerAutoTurnCount", nullptr,
                    snapshot.player_auto_turn_count);
    safe_read_field(state, "BattleFinished", nullptr, snapshot.finished);
    safe_read_field(state, "IsAutoBattleMode", nullptr, snapshot.auto_mode);
    safe_read_field(state, "IsExtraTurn", nullptr, snapshot.extra_turn);
    safe_read_field(state, "IsChimeraPreset", nullptr,
                    snapshot.chimera_preset);
    safe_read_field(state, "IsHydraBattle", nullptr,
                    snapshot.reported_hydra_battle);
    snapshot.hydra_battle = snapshot.reported_hydra_battle;

    void* active_hero = nullptr;
    if (safe_read_field(state, "ActiveHero", nullptr, active_hero) &&
        active_hero) {
        const bool id_read = safe_read_field(
            active_hero, "<Id>k__BackingField", "Id",
            snapshot.active_hero_id);
        const bool type_read = safe_read_field(
            active_hero, "TypeId", nullptr,
            snapshot.active_hero_type_id);
        snapshot.active_hero_valid = id_read && type_read &&
            snapshot.active_hero_id >= 0 &&
            snapshot.active_hero_type_id > 0;
        safe_read_field(active_hero, "TurnCount", nullptr,
                        snapshot.active_hero_turn_count);
        safe_read_field(active_hero, "CurrentFormIndex", nullptr,
                        snapshot.active_hero_form_index);
        safe_read_field(active_hero, "CurrentSkillsUpdateCounter", nullptr,
                        snapshot.active_hero_skills_update_counter);
        Il2CppClass* active_hero_class = nullptr;
        if (safe_read(active_hero, 0, active_hero_class) && active_hero_class) {
            runtime_get_bool(g_api.class_get_method_from_name(
                                 active_hero_class, "get_IsMetamorph", 0),
                             active_hero,
                             &snapshot.active_hero_is_metamorph);
            bool model_is_transformed = false;
            runtime_get_bool(g_api.class_get_method_from_name(
                                 active_hero_class, "get_IsTransformed", 0),
                             active_hero, &model_is_transformed);
            (void)model_is_transformed;
        }
        // get_IsTransformed is false outside the short transition phase on
        // some mythical heroes. CurrentFormIndex is the persistent battle
        // state and is therefore authoritative for strategy decisions.
        snapshot.active_hero_is_transformed =
            snapshot.active_hero_form_index != 0;
    }

    Il2CppClass* state_class = nullptr;
    void* chimera = nullptr;
    if (safe_read(state, 0, state_class) && state_class) {
        const MethodInfo* chimera_method =
            g_api.class_get_method_from_name(state_class, "Chimera", 0);
        safe_runtime_invoke_object(chimera_method, state, &chimera);
    }
    if (chimera) {
        snapshot.chimera_present = true;
        safe_read_field(chimera, "<Id>k__BackingField", "Id",
                        snapshot.chimera_id);
        safe_read_field(chimera, "TypeId", nullptr,
                        snapshot.chimera_type_id);
        safe_read_field(chimera, "CurrentFormIndex", nullptr,
                        snapshot.chimera_form_index);
        safe_read_field(chimera, "TurnCount", nullptr,
                        snapshot.chimera_turn_count);
    }
    snapshot.valid = true;
    return snapshot;
}

void capture_finished_battle(void* mode) {
    const auto runtime = read_battle_runtime_state(mode);
    if (!runtime.valid || !runtime.finished) return;
    void* actors = nullptr;
    void* bosses = nullptr;
    const bool actors_read = safe_read(mode, layout(kModeActors), actors) && actors;
    const bool bosses_read = safe_read(mode, layout(kModeBosses), bosses) && bosses;
    const auto actor_items = read_int_object_dictionary(actors);
    const auto boss_items = read_int_object_dictionary(bosses);
    const auto confirmation = result_confirmation_snapshot();
    std::ostringstream summary;
    summary << "{\"observedAtTick\":" << GetTickCount64()
            << ",\"battleGeneration\":" << confirmation.generation
            << ",\"source\":\"BattleFinished_transition\",\"battle\":{\"finished\":true,\"round\":" << runtime.round
            << ",\"turn\":" << runtime.turn << ",\"playerTurnCount\":" << runtime.player_turn_count << '}'
            << ",\"chimera\":{\"turnCount\":" << runtime.chimera_turn_count
            << ",\"currentForm\":\"" << json_escape(enum_member_name(g_chimera_form_class, runtime.chimera_form_index)) << "\"}"
            << ",\"actorsAvailable\":" << (actors_read && actor_items.valid ? "true" : "false")
            << ",\"bossesAvailable\":" << (bosses_read && boss_items.valid ? "true" : "false");
    // IsHydraBattle is not a backing field in every supported game build.
    // Terminal snapshots retain RNG for either supported boss mode, including
    // a final devour after the ordinary decision publisher has stopped.
    append_battle_random_observation(summary, mode);
    const auto prefix = summary.str();
    summary << ",\"heroes\":";
    append_actor_state(summary, mode, actor_items, "ally", false, true);
    summary << ",\"bosses\":";
    append_actor_state(summary, mode, boss_items, "enemy", false, true);
    summary << '}';
    auto payload = summary.str();
    if (payload.size() > 48000) payload = prefix + ",\"entitiesTruncated\":true}";
    AcquireSRWLockExclusive(&g_result_confirmation_lock);
    g_terminal_battle_json = payload;
    ReleaseSRWLockExclusive(&g_result_confirmation_lock);
    if (g_shared_state) publish_shared_json(g_shared_state->battle_ledger,
        "{\"type\":\"terminal_battle_observation\",\"terminalState\":" + payload + "}");
}

void capture_battle_state(void* mode, void* skill_data,
                          void* acceptable_targets, void* actors_dictionary,
                          void* bosses_dictionary) {
    const IntDictionaryKeys valid_targets =
        read_int_dictionary_keys(acceptable_targets);
    const IntDictionaryKeys boss_ids =
        read_int_dictionary_keys(bosses_dictionary);
    const IntObjectDictionaryItems actors =
        read_int_object_dictionary(actors_dictionary);
    const IntObjectDictionaryItems bosses =
        read_int_object_dictionary(bosses_dictionary);

    std::int32_t skill_id = -1;
    std::int32_t level = 0;
    std::int32_t cooldown = -1;
    bool passive = false;
    std::int32_t skill_type_id = 0;
    std::int32_t hero_type_id = 0;
    std::int32_t default_cooldown = 0;
    safe_read(skill_data, layout(kSkillId), skill_id);
    safe_read(skill_data, layout(kSkillLevel), level);
    safe_read(skill_data, layout(kSkillCooldown), cooldown);
    safe_read(skill_data, layout(kSkillPassive), passive);
    safe_read(skill_data, layout(kSkillTypeId), skill_type_id);
    safe_read(skill_data, layout(kSkillHeroTypeId), hero_type_id);
    safe_read(skill_data, layout(kSkillDefaultCooldown), default_cooldown);

    void* generator = nullptr;
    bool waiting = false;
    safe_read(mode, layout(kModeGenerator), generator);
    safe_read(generator, layout(kGeneratorWaiting), waiting);

    std::int32_t active_actor_id = 0;
    std::size_t matching_actors = 0;
    for (std::size_t index = 0; index < actors.count; ++index) {
        if (actor_hero_type_id(actors.objects[index]) == hero_type_id) {
            active_actor_id = actors.keys[index];
            ++matching_actors;
        }
    }
    if (matching_actors != 1) {
        active_actor_id = 0;
    }

    BattleRuntimeState runtime = read_battle_runtime_state(mode);
    refresh_result_battle_completion();
    const AllianceBossIdentity boss_identity = identify_alliance_boss(
        runtime.active_hero_valid, runtime.active_hero_type_id,
        runtime.chimera_preset, runtime.reported_hydra_battle,
        runtime.chimera_present, bosses.count);
    runtime.hydra_battle =
        boss_identity.mode == kTakeoverBossModeHydra;
    const ChimeraBattleMetrics metrics =
        read_alliance_boss_metrics(mode, runtime);
    if (runtime.active_hero_valid) {
        for (std::size_t index = 0; index < actors.count; ++index) {
            if (actors.keys[index] == runtime.active_hero_id) {
                active_actor_id = runtime.active_hero_id;
                break;
            }
        }
    }

    std::int32_t area_id = runtime.area_id;
    std::int32_t region_id = runtime.region_id;
    bool chimera_enabled = false;
    bool boss_current = !boss_ids.valid || boss_ids.count > 0;
    void* context = g_battle_context.load(std::memory_order_acquire);
    if (context && object_derives_from(context, "ClientBattleViewContext")) {
        // The Hydra view context reports 0 for these identifiers on some
        // screens.  The battle-model values above are authoritative; use the
        // view only as a fallback when the model did not expose a value.
        if (area_id == INT_MIN) {
            runtime_get_int(g_area_type_method, context, &area_id);
        }
        if (region_id == INT_MIN) {
            runtime_get_int(g_region_type_method, context, &region_id);
        }
        runtime_get_bool(g_chimera_enabled_method, context, &chimera_enabled);
        runtime_get_bool(g_enemy_boss_current_method, context, &boss_current);
    }

    const ResolvedText hero_name = resolve_static_hero_name(hero_type_id);
    const ResolvedText skill_name = resolve_static_skill_name(skill_type_id);
    const std::uint64_t sequence =
        g_state_sequence.fetch_add(1, std::memory_order_acq_rel) + 1;

    std::ostringstream output;
    output << "battle_state {\"type\":\"battle_state\",\"sequence\":"
           << sequence << ",\"pid\":" << GetCurrentProcessId()
           << ",\"bossMode\":\""
           << (runtime.hydra_battle ? "hydra" : "chimera") << "\""
           << ",\"battle\":{\"runtimeStateValid\":"
           << (runtime.valid ? "true" : "false")
           << ",\"areaTypeId\":";
    if (area_id == INT_MIN) {
        output << "null";
    } else {
        output << area_id;
    }
    output << ",\"regionTypeId\":";
    if (region_id == INT_MIN) {
        output << "null";
    } else {
        output << region_id;
    }
    output << ",\"kindId\":" << runtime.kind_id
           << ",\"round\":" << runtime.round
           << ",\"turn\":" << runtime.turn
           << ",\"playerTurnCount\":" << runtime.player_turn_count
           << ",\"playerAutoTurnCount\":"
           << runtime.player_auto_turn_count
           << ",\"finished\":" << (runtime.finished ? "true" : "false")
           << ",\"autoMode\":" << (runtime.auto_mode ? "true" : "false")
           << ",\"extraTurn\":" << (runtime.extra_turn ? "true" : "false")
           << ",\"chimeraPreset\":"
           << (runtime.chimera_preset ? "true" : "false")
           << ",\"hydraBattle\":"
           << (runtime.hydra_battle ? "true" : "false")
           << ",\"chimeraCompetitionEnabled\":"
           << (chimera_enabled ? "true" : "false")
           << ",\"bossPresent\":" << (boss_current ? "true" : "false")
           << ",\"waitingForManualCommand\":"
           << (waiting ? "true" : "false")
           << ",\"metricsAvailable\":"
           << (metrics.valid ? "true" : "false")
           << ",\"currentDamage\":" << metrics.damage
           << ",\"metricsSource\":\"" << metrics.source << "\""
           << ",\"metricsSampleCount\":" << metrics.sample_count
           << ",\"currentCompetitionPoints\":"
           << metrics.competition_points << "}"
           << ",\"activeHeroId\":" << active_actor_id
           << ",\"activeHeroTypeId\":" << hero_type_id
           << ",\"modelActiveHeroId\":" << runtime.active_hero_id
           << ",\"modelActiveHeroTypeId\":"
           << runtime.active_hero_type_id
           << ",\"activeHeroTurnCount\":"
           << runtime.active_hero_turn_count
           << ",\"activeHeroNameKey\":\"" << json_escape(hero_name.key)
           << "\",\"activeHeroName\":\""
           << json_escape(hero_name.display) << "\""
           << ",\"selectedSkill\":{\"slot\":" << (skill_id + 1)
           << ",\"skillId\":" << skill_id
           << ",\"typeId\":" << skill_type_id
           << ",\"nameKey\":\"" << json_escape(skill_name.key)
           << "\",\"name\":\"" << json_escape(skill_name.display)
           << "\",\"level\":" << level
           << ",\"cooldown\":" << cooldown
           << ",\"defaultCooldown\":" << default_cooldown
           << ",\"passive\":" << (passive ? "true" : "false")
           << ",\"validTargetIds\":";
    append_int_ids(output, valid_targets);
    output << '}';
    // Both boss modes: offline parity checks compare these words per turn.
    append_battle_random_observation(output, mode);
    output << ",\"heroes\":";
    append_actor_state(output, mode, actors, "ally");
    output << ",\"bosses\":";
    append_actor_state(output, mode, bosses, "enemy",
                       runtime.hydra_battle);
    output << ",\"chimera\":{\"id\":" << runtime.chimera_id
           << ",\"typeId\":" << runtime.chimera_type_id
           << ",\"currentFormIndex\":" << runtime.chimera_form_index
           << ",\"currentForm\":\""
           << json_escape(enum_member_name(g_chimera_form_class,
                                           runtime.chimera_form_index))
           << "\""
           << ",\"turnCount\":" << runtime.chimera_turn_count << '}';
    output << ",\"bossTargetIds\":";
    append_int_ids(output, boss_ids);
    output << '}';
    diagnostic(output.str());
}

void append_decision_skills(std::ostringstream& output, void* mode,
                            std::int32_t active_hero_type_id) {
    const ObjectListItems skills = active_skill_data_snapshot();
    output << '[';
    bool first = true;
    for (std::size_t index = 0; index < skills.count; ++index) {
        void* skill_data = skills.objects[index];
        if (!object_has_class_name(skill_data, "SkillData")) {
            continue;
        }
        std::int32_t skill_id = -1;
        std::int32_t type_id = 0;
        std::int32_t hero_type_id = 0;
        std::int32_t cooldown = -1;
        std::int32_t default_cooldown = 0;
        bool passive = true;
        bool blocked = true;
        void* live_name_object = nullptr;
        void* description_object = nullptr;
        void* icon_object = nullptr;
        safe_read_field(skill_data, "Id", nullptr, skill_id);
        safe_read_field(skill_data, "TypeId", nullptr, type_id);
        safe_read_field(skill_data, "HeroTypeId", nullptr, hero_type_id);
        safe_read_field(skill_data, "Cooldown", nullptr, cooldown);
        safe_read_field(skill_data, "DefaultCooldown", nullptr,
                        default_cooldown);
        safe_read_field(skill_data, "IsPassive", nullptr, passive);
        safe_read_field(skill_data, "IsBlockedSkill", nullptr, blocked);
        safe_read_field(skill_data, "Name", nullptr, live_name_object);
        safe_read_field(skill_data, "Description", nullptr,
                        description_object);
        safe_read_field(skill_data, "Icon", nullptr, icon_object);
        if (hero_type_id != active_hero_type_id || skill_id < 0 ||
            type_id <= 0) {
            continue;
        }

        IntDictionaryKeys valid_targets{};
        void* targets = nullptr;
        if (!passive && !blocked && cooldown == 0) {
            safe_get_acceptable_targets(mode, skill_data, &targets);
            valid_targets = read_int_dictionary_keys(targets);
        }
        const ResolvedText static_name = resolve_static_skill_name(type_id);
        const std::string live_name = il2cpp_string_utf8(live_name_object);
        const std::string description =
            il2cpp_string_utf8(description_object);
        const std::string icon = il2cpp_string_utf8(icon_object);
        const std::string display_name =
            live_name.empty() ? static_name.display : live_name;
        if (!first) {
            output << ',';
        }
        first = false;
        output << "{\"slot\":" << (skill_id + 1)
               << ",\"skillId\":" << skill_id
               << ",\"typeId\":" << type_id
               << ",\"nameKey\":\"" << json_escape(static_name.key)
               << "\",\"name\":\"" << json_escape(display_name)
               << "\",\"description\":\"" << json_escape(description)
               << "\",\"icon\":\"" << json_escape(icon)
               << "\",\"cooldown\":" << cooldown
               << ",\"defaultCooldown\":" << default_cooldown
               << ",\"passive\":" << (passive ? "true" : "false")
               << ",\"blocked\":" << (blocked ? "true" : "false")
               << ",\"ready\":"
               << ((!passive && !blocked && cooldown == 0 &&
                    valid_targets.valid && valid_targets.count > 0)
                       ? "true" : "false")
               << ",\"skillDataPtr\":"
               << reinterpret_cast<std::uintptr_t>(skill_data)
               << ",\"validTargetIds\":";
        append_int_ids(output, valid_targets);
        output << '}';
    }
    output << ']';
}

void capture_decision_state(void* generator) {
    refresh_result_battle_completion();
    void* mode = g_battle_mode.load(std::memory_order_acquire);
    void* active_generator = nullptr;
    bool waiting = false;
    if (!mode || !object_derives_from(mode, "ClientBattleMode") ||
        !safe_read(mode, layout(kModeGenerator), active_generator) ||
        active_generator != generator ||
        !safe_read(generator, layout(kGeneratorWaiting), waiting)) {
        diagnostic("decision_state_skipped reason=mode_or_generator_unavailable");
        return;
    }

    BattleRuntimeState runtime = read_battle_runtime_state(mode);
    void* actors_dictionary = nullptr;
    void* bosses_dictionary = nullptr;
    safe_read(mode, layout(kModeActors), actors_dictionary);
    safe_read(mode, layout(kModeBosses), bosses_dictionary);
    const IntObjectDictionaryItems actors =
        read_int_object_dictionary(actors_dictionary);
    const IntObjectDictionaryItems bosses =
        read_int_object_dictionary(bosses_dictionary);
    const AllianceBossIdentity boss_identity = identify_alliance_boss(
        runtime.active_hero_valid, runtime.active_hero_type_id,
        runtime.chimera_preset, runtime.reported_hydra_battle,
        runtime.chimera_present, bosses.count);
    runtime.hydra_battle =
        boss_identity.mode == kTakeoverBossModeHydra;
    const ChimeraBattleMetrics metrics =
        read_alliance_boss_metrics(mode, runtime);
    const bool active_chimera =
        boss_identity.mode == kTakeoverBossModeChimera;
    const bool active_hydra =
        boss_identity.mode == kTakeoverBossModeHydra;
    if (!runtime.valid || !runtime.active_hero_valid ||
        runtime.active_hero_type_id <= 0 ||
        (!active_chimera && !active_hydra) || runtime.finished) {
        std::ostringstream message;
        message << "decision_state_skipped reason=not_active_alliance_boss"
                << " runtime_valid=" << (runtime.valid ? 1 : 0)
                << " active_hero_valid="
                << (runtime.active_hero_valid ? 1 : 0)
                << " active_hero_id=" << runtime.active_hero_id
                << " active_hero_type_id=" << runtime.active_hero_type_id
                << " area_id=" << runtime.area_id
                << " region_id=" << runtime.region_id
                << " kind_id=" << runtime.kind_id
                << " chimera_preset=" << (runtime.chimera_preset ? 1 : 0)
                << " reported_hydra_battle="
                << (runtime.reported_hydra_battle ? 1 : 0)
                << " boss_count=" << bosses.count
                << " requested_boss_mode="
                << boss_identity.requested_mode
                << " identified_boss_mode=" << boss_identity.mode
                << " started_selection_valid="
                << (boss_identity.started_selection_valid ? 1 : 0)
                << " started_mode_matches="
                << (boss_identity.started_mode_matches ? 1 : 0)
                << " active_hero_matches_team="
                << (boss_identity.active_hero_matches_team ? 1 : 0)
                << " finished=" << (runtime.finished ? 1 : 0)
                << " round=" << runtime.round
                << " turn=" << runtime.turn
                << " player_turn_count=" << runtime.player_turn_count;
        diagnostic(message.str());
        return;
    }

    if (metrics.valid) {
        if (metrics.damage > 0) {
            g_last_chimera_damage.store(
                static_cast<std::int64_t>(metrics.damage + 0.5),
                std::memory_order_release);
        }
        if (metrics.competition_points > 0) {
            g_last_chimera_competition_points.store(
                metrics.competition_points, std::memory_order_release);
        }
    }

    if (g_screen_state.load(std::memory_order_acquire) != kScreenBattle) {
        g_selection_context.store(nullptr, std::memory_order_release);
        g_result_context.store(nullptr, std::memory_order_release);
        g_screen_state.store(kScreenBattle, std::memory_order_release);
        publish_lifecycle(active_hydra
                              ? "hydra_battle_verified"
                              : "chimera_battle_verified");
    }
    AcquireSRWLockExclusive(&g_result_confirmation_lock);
    g_result_confirmation.observe_running_battle();
    ReleaseSRWLockExclusive(&g_result_confirmation_lock);
    const std::uint64_t battle_generation =
        result_confirmation_snapshot().generation;
    if (active_hydra || active_chimera) {
        const char* replay_type =
            active_hydra ? "hydra_replay_source" : "chimera_replay_source";
        try {
            capture_hydra_replay_source(mode, battle_generation,
                                        active_hydra ? 5 : 8, replay_type);
        } catch (...) {
            // A failed optional capture must never unwind through the game's
            // decision callback or interrupt an otherwise valid player turn.
            g_hydra_replay_attempt_count.store(3,
                                               std::memory_order_release);
            try {
                publish_hydra_replay_failure(
                    battle_generation, "native_capture_exception", replay_type);
            } catch (...) {
            }
        }
    }

    const bool skill_catalog_fresh =
        g_skill_catalog_active_hero_id.load(std::memory_order_acquire) ==
            runtime.active_hero_id &&
        g_skill_catalog_active_hero_type_id.load(std::memory_order_acquire) ==
            runtime.active_hero_type_id &&
        g_skill_catalog_active_hero_turn_count.load(
            std::memory_order_acquire) == runtime.active_hero_turn_count &&
        g_skill_catalog_active_hero_form_index.load(
            std::memory_order_acquire) == runtime.active_hero_form_index &&
        g_skill_catalog_active_hero_skills_update_counter.load(
            std::memory_order_acquire) ==
            runtime.active_hero_skills_update_counter;
    if (!skill_catalog_fresh) {
        diagnostic("decision_state_skill_catalog_stale");
    }

    bool active_actor_present = false;
    for (std::size_t index = 0; index < actors.count; ++index) {
        active_actor_present = active_actor_present ||
            actors.keys[index] == runtime.active_hero_id;
    }
    if (!active_actor_present) {
        diagnostic("decision_state_skipped reason=active_actor_not_in_ui");
        return;
    }
    const ResolvedText hero_name =
        resolve_static_hero_name(runtime.active_hero_type_id);
    void* chimera_model = active_chimera && runtime.chimera_present
        ? find_battle_hero(mode, runtime.chimera_id)
        : nullptr;
    const std::int32_t first_trial_id =
        first_model_challenge_id(chimera_model);
    const std::int32_t alliance_difficulty =
        alliance_chimera_difficulty_for_trial_id(first_trial_id);
    const std::uint64_t sequence =
        g_state_sequence.fetch_add(1, std::memory_order_acq_rel) + 1;

    std::ostringstream output;
    output << "{\"type\":\"decision_state\",\"sequence\":"
           << sequence << ",\"pid\":" << GetCurrentProcessId()
           << ",\"bossMode\":\""
           << (runtime.hydra_battle ? "hydra" : "chimera") << "\""
           << ",\"observedAtTick\":" << GetTickCount64()
           << ",\"battleGeneration\":" << battle_generation
           << ",\"battle\":{\"areaTypeId\":" << runtime.area_id
           << ",\"regionTypeId\":" << runtime.region_id
           << ",\"kindId\":" << runtime.kind_id
           << ",\"round\":" << runtime.round
           << ",\"turn\":" << runtime.turn
           << ",\"playerTurnCount\":" << runtime.player_turn_count
           << ",\"finished\":" << (runtime.finished ? "true" : "false")
           << ",\"autoMode\":" << (runtime.auto_mode ? "true" : "false")
           << ",\"chimeraPreset\":"
           << (runtime.chimera_preset ? "true" : "false")
           << ",\"hydraBattle\":"
           << (runtime.hydra_battle ? "true" : "false")
           << ",\"reportedHydraBattle\":"
           << (runtime.reported_hydra_battle ? "true" : "false")
           << ",\"identityEvidence\":{\"requestedMode\":"
           << boss_identity.requested_mode
           << ",\"startedSelectionValid\":"
           << (boss_identity.started_selection_valid ? "true" : "false")
           << ",\"startedModeMatches\":"
           << (boss_identity.started_mode_matches ? "true" : "false")
           << ",\"activeHeroMatchesTeam\":"
           << (boss_identity.active_hero_matches_team ? "true" : "false")
           << ",\"bossCount\":" << boss_identity.boss_count << '}'
           << ",\"waitingForManualCommand\":"
           << (waiting ? "true" : "false")
           << ",\"metricsAvailable\":"
           << (metrics.valid ? "true" : "false")
           << ",\"currentDamage\":" << metrics.damage
           << ",\"metricsSource\":\"" << metrics.source << "\""
           << ",\"metricsSampleCount\":" << metrics.sample_count
           << ",\"currentCompetitionPoints\":"
           << metrics.competition_points << "}"
           << ",\"activeHeroId\":" << runtime.active_hero_id
           << ",\"activeHeroTypeId\":" << runtime.active_hero_type_id
           << ",\"activeHeroTurnCount\":"
           << runtime.active_hero_turn_count
           << ",\"activeHeroFormIndex\":"
           << runtime.active_hero_form_index
           << ",\"activeHeroSkillsUpdateCounter\":"
           << runtime.active_hero_skills_update_counter
           << ",\"activeHeroIsMetamorph\":"
           << (runtime.active_hero_is_metamorph ? "true" : "false")
           << ",\"activeHeroIsTransformed\":"
           << (runtime.active_hero_is_transformed ? "true" : "false")
           << ",\"skillCatalogFresh\":"
           << (skill_catalog_fresh ? "true" : "false")
           << ",\"activeHeroNameKey\":\"" << json_escape(hero_name.key)
           << "\",\"activeHeroName\":\""
           << json_escape(hero_name.display) << "\""
           << ",\"pointers\":{\"context\":"
           << reinterpret_cast<std::uintptr_t>(
                  g_battle_context.load(std::memory_order_acquire))
           << ",\"generator\":" << reinterpret_cast<std::uintptr_t>(generator)
           << ",\"mode\":" << reinterpret_cast<std::uintptr_t>(mode)
           << "},\"skills\":";
    if (skill_catalog_fresh) {
        append_decision_skills(output, mode, runtime.active_hero_type_id);
    } else {
        output << "[]";
    }
    // Both boss modes: offline parity checks compare these words per turn.
    append_battle_random_observation(output, mode);
    output << ",\"heroes\":";
    append_actor_state(output, mode, actors, "ally");
    output << ",\"bosses\":";
    append_actor_state(output, mode, bosses, "enemy",
                       runtime.hydra_battle);
    output << ",\"chimera\":{\"id\":" << runtime.chimera_id
           << ",\"typeId\":" << runtime.chimera_type_id
           << ",\"currentFormIndex\":" << runtime.chimera_form_index
           << ",\"currentForm\":\""
           << json_escape(enum_member_name(g_chimera_form_class,
                                           runtime.chimera_form_index))
           << "\",\"turnCount\":" << runtime.chimera_turn_count << '}'
           << ",\"hydra\":{\"active\":"
           << (runtime.hydra_battle ? "true" : "false")
           << ",\"turnCount\":" << runtime.turn << '}'
           << ",\"allianceChimeraDifficultyId\":"
           << alliance_difficulty;
    SelectionSnapshot started_selection{};
    AcquireSRWLockShared(&g_ui_state_lock);
    started_selection = g_last_started_selection;
    ReleaseSRWLockShared(&g_ui_state_lock);
    if (started_selection.valid && started_selection.stage_id > 0) {
        output << ",\"chimeraStageId\":" << started_selection.stage_id;
        if (runtime.hydra_battle && started_selection.hero_count == 6) {
            output << ",\"hydraStartSelection\":{\"stageId\":"
                   << started_selection.stage_id << ",\"heroIds\":[";
            for (std::size_t index = 0; index < 6; ++index) {
                if (index) output << ',';
                output << started_selection.hero_ids[index];
            }
            output << "],\"heroTypeIds\":[";
            for (std::size_t index = 0; index < 6; ++index) {
                if (index) output << ',';
                output << started_selection.hero_type_ids[index];
            }
            output << "]}";
        } else if (!runtime.hydra_battle && !started_selection.hydra &&
                   started_selection.hero_count == 5) {
            output << ",\"chimeraStartSelection\":{\"stageId\":"
                   << started_selection.stage_id << ",\"heroIds\":[";
            for (std::size_t index = 0; index < 5; ++index) {
                if (index) output << ',';
                output << started_selection.hero_ids[index];
            }
            output << "],\"heroTypeIds\":[";
            for (std::size_t index = 0; index < 5; ++index) {
                if (index) output << ',';
                output << started_selection.hero_type_ids[index];
            }
            output << "]}";
        }
    }
    std::string trial_catalog;
    std::string rotation_identity;
    AcquireSRWLockShared(&g_chimera_catalog_lock);
    if (alliance_difficulty > 0 &&
        static_cast<std::size_t>(alliance_difficulty) <
            g_chimera_catalog_by_difficulty.size() &&
        !g_chimera_catalog_by_difficulty[alliance_difficulty].empty()) {
        trial_catalog =
            g_chimera_catalog_by_difficulty[alliance_difficulty];
    }
    rotation_identity = g_chimera_rotation_identity_json;
    ReleaseSRWLockShared(&g_chimera_catalog_lock);
    output << ",\"rotationIdentity\":"
           << (rotation_identity.empty() ? "null" : rotation_identity)
           << ",\"trialCatalog\":"
           << (trial_catalog.empty() ? "null" : trial_catalog);
    output << '}';
    if (g_shared_state) {
        publish_shared_json(g_shared_state->decision, output.str());
    }
    diagnostic("decision_state_published sequence=" +
               std::to_string(sequence));
}

bool resolve_selected_hero_type_id(void* selection_context,
                                   void* selection_user,
                                   std::int32_t hero_instance_id,
                                   const MethodInfo* hero_method,
                                   std::int32_t* hero_type_id) {
    if (!selection_context || !selection_user || hero_instance_id <= 0 ||
        !hero_type_id || !hero_method) {
        return false;
    }
    void* hero = nullptr;
    if (!safe_runtime_invoke_pointer_int(
            hero_method, selection_context, selection_user,
            hero_instance_id, &hero) || !hero) {
        return false;
    }
    std::int32_t type_id = 0;
    bool type_read = safe_read_field(
        hero, "TypeId", "<TypeId>k__BackingField", type_id);
    if (!type_read) {
        Il2CppClass* hero_class = nullptr;
        if (safe_read(hero, 0, hero_class) && hero_class) {
            type_read = runtime_get_int(
                g_api.class_get_method_from_name(hero_class, "get_TypeId", 0),
                hero, &type_id);
        }
    }
    if (!type_read || type_id <= 0 || !find_static_hero_type(type_id)) {
        return false;
    }
    *hero_type_id = type_id;
    return true;
}

bool selection_snapshots_equal(const SelectionSnapshot& left,
                               const SelectionSnapshot& right) {
    return left.valid == right.valid && left.filled == right.filled &&
           left.auto_battle == right.auto_battle &&
           left.quick_battle == right.quick_battle &&
           left.hydra == right.hydra && left.area_id == right.area_id &&
           left.stage_id == right.stage_id &&
           left.hero_count == right.hero_count &&
           left.hero_ids == right.hero_ids &&
           left.hero_type_ids == right.hero_type_ids;
}

// Prepared-team preview: the team the preparation screen shows, as the game
// builds it for a battle (SiegeBuildingSlotExtensions.TeamSetup), plus each
// hero's equipped artifacts and the localized names the tool cannot resolve
// itself. Everything is serialized with the game's JsonMain; the tool decodes
// it. Runs only on the game window thread, only when the selected heroes
// change (or a failed attempt is 5 s old), and never changes game state.
ClassLocation find_class_in_namespace(Il2CppApi& api, const char* wanted_namespace,
                                      const char* wanted_name);

struct TeamPreviewMethods {
    bool resolved{};
    const MethodInfo* get_heroes{};
    const MethodInfo* get_hero{};
    const MethodInfo* hero_by_id{};
    const MethodInfo* hero_power{};
    const MethodInfo* get_equipment{};
    const MethodInfo* hero_slot_artifact{};
    const MethodInfo* get_relics{};
    const MethodInfo* relics_by_hero{};
    const MethodInfo* first_relic_id{};
    const MethodInfo* all_relics{};
    Il2CppClass* hero_stats_class{};
    const MethodInfo* hero_stats_ctor{};
    const MethodInfo* hero_stats_base{};
    const MethodInfo* hero_stats_bonus{};
    Il2CppClass* hero_with_form_class{};
    const MethodInfo* hero_with_form_ctor{};
    Il2CppClass* artifact_class{};
    Il2CppClass* relic_class{};
    const MethodInfo* set_icon_url{};
    const MethodInfo* blessing_icon_url{};
    const MethodInfo* to_json{};
    // Battle-setup parts, built by the game's shared code the way the server
    // builds a battle's hero setups (see tools/team_setups.py).
    const MethodInfo* hero_get_type{};
    const MethodInfo* get_academy{};
    const MethodInfo* academy_setup{};
    const MethodInfo* get_village{};
    const MethodInfo* village_hero_building{};
    const MethodInfo* village_capitol{};
    const MethodInfo* village_observatory{};
    const MethodInfo* artifact_setup_from{};
    const MethodInfo* artifact_set_bonuses{};
    Il2CppClass* artifact_setup_list_class{};
    const MethodInfo* artifact_setup_list_ctor{};
    const MethodInfo* artifact_setup_list_add{};
    const MethodInfo* blessing_from{};
    const MethodInfo* relic_setups{};
    // The parts of a relic setup the server adds (skill level, relic and stone skills, relic info).
    const MethodInfo* relic_skill_level{};
    const MethodInfo* relic_get_type{};
    const MethodInfo* stone_get_type{};
    const MethodInfo* all_stones{};
    const MethodInfo* relic_id_by_stone{};
};

// The one-argument overload whose parameter type name contains `wanted_type`.
const MethodInfo* find_method_with_parameter(Il2CppClass* klass, const char* wanted, const char* wanted_type) {
    for (int depth = 0; klass && depth < 8; ++depth) {
        void* iterator = nullptr;
        while (const MethodInfo* method = g_api.class_get_methods(klass, &iterator)) {
            const char* name = g_api.method_get_name(method);
            if (!name || std::strcmp(name, wanted) != 0 || g_api.method_get_param_count(method) != 1) continue;
            char* parameter_type = g_api.type_get_name(g_api.method_get_param(method, 0));
            const bool matches = parameter_type && std::strstr(parameter_type, wanted_type) != nullptr;
            if (parameter_type) g_api.free(parameter_type);
            if (matches) return method;
        }
        klass = g_api.class_get_parent(klass);
    }
    return nullptr;
}

TeamPreviewMethods& team_preview_methods() {
    static TeamPreviewMethods methods{};
    if (methods.resolved) return methods;
    auto klass = [](const char* name_space, const char* name) {
        return find_class_in_namespace(g_api, name_space, name).klass;
    };
    auto method = [](Il2CppClass* owner, const char* method_name, int arguments) -> const MethodInfo* {
        return owner && g_api.class_get_method_from_name
            ? g_api.class_get_method_from_name(owner, method_name, arguments) : nullptr;
    };
    Il2CppClass* guard = klass("Client.Model.Guard", "UserReadGuard");
    Il2CppClass* heroes = klass("Client.Model.Gameplay.Heroes", "HeroesWrapperReadOnly");
    Il2CppClass* equipment = klass("Client.Model.Gameplay.Artifacts", "EquipmentWrapperReadonly");
    Il2CppClass* relics = klass("Client.Model.Gameplay.Relics", "RelicsWrapperReadonly");
    methods.get_heroes = method(guard, "get_Heroes", 0);
    // GetHero also has a Nullable<int> overload; the int one takes the id as is.
    methods.get_hero = find_one_int_method(heroes, "GetHero");
    methods.hero_power = method(heroes, "GetHeroPower", 1);
    methods.hero_by_id = method(heroes, "HeroById", 0);
    methods.get_equipment = method(guard, "get_Equipment", 0);
    methods.hero_slot_artifact = method(equipment, "GetHeroSlotArtifact", 2);
    methods.get_relics = method(guard, "get_Relics", 0);
    methods.relics_by_hero = find_one_int_method(relics, "RelicsByHeroId");
    methods.first_relic_id = find_one_int_method(relics, "GetFirstRelicByHeroId");
    methods.all_relics = method(relics, "get_Relics", 0);
    // The hero screen's own numbers: Base and Bonus of DefaultHeroStats.
    methods.hero_stats_class = klass("Client.ViewModel.Contextes.HeroesInfoDialog.HeroDetails.HeroStats",
                                     "DefaultHeroStats");
    methods.hero_stats_ctor = method(methods.hero_stats_class, ".ctor", 0);
    methods.hero_stats_base = method(methods.hero_stats_class, "Base", 2);
    methods.hero_stats_bonus = method(methods.hero_stats_class, "Bonus", 4);
    methods.hero_with_form_class = klass("Client.ViewModel.Contextes.HeroesInfoDialog.HeroAndForms", "HeroWithForm");
    methods.hero_with_form_ctor = method(methods.hero_with_form_class, ".ctor", 2);
    methods.artifact_class = klass("SharedModel.Meta.Artifacts", "Artifact");
    methods.relic_class = klass("SharedModel.Meta.Relics.UserData", "Relic");
    methods.set_icon_url = method(klass("Client.ViewModel.Contextes.Artifacts.Extensions", "ArtifactSetKindIdExtensions"),
                                  "GetArtifactSetIconUrl", 1);
    methods.blessing_icon_url = method(klass("Client.ViewModel.Contextes.Extensions", "BlessingTypeIdExtensions"),
                                       "IconUrl", 1);
    methods.to_json = method(klass("Plarium.Common.Serialization", "JsonMain"), "ToJsonStr", 2);
    methods.hero_get_type = method(klass("SharedModel.Meta.Heroes", "Hero"), "get_Type", 0);
    methods.get_academy = method(guard, "get_Academy", 0);
    methods.academy_setup = find_method_with_parameter(
        klass("Client.Model.Gameplay.Academy", "AcademyWrapperReadOnly"), "Setup", "HeroType");
    methods.get_village = method(guard, "get_Village", 0);
    Il2CppClass* village = klass("Client.Model.Gameplay.Village", "VillageWrapperReadOnly");
    methods.village_hero_building = find_method_with_parameter(village, "MakeHeroBuildingSetup", "HeroType");
    methods.village_capitol = find_method_with_parameter(village, "HeroCapitolBuildingSetup", "HeroType");
    methods.village_observatory = find_method_with_parameter(village, "HeroObservatoryBuildingSetup", "ObservatoryLocationId");
    methods.artifact_setup_from = find_method_with_parameter(
        klass("SharedModel.Battle.Core.Setup", "ArtifactSetup"), "FromArtifact", "Artifact");
    methods.artifact_set_bonuses = find_method_with_parameter(
        klass("SharedModel.Meta.Artifacts", "ArtifactExtensions"), "GetArtifactSetBonuses", "ArtifactSetup");
    if (methods.artifact_set_bonuses && g_api.class_from_type) {
        // List<ArtifactSetup>, the method's own parameter type.
        methods.artifact_setup_list_class = g_api.class_from_type(g_api.method_get_param(methods.artifact_set_bonuses, 0));
        methods.artifact_setup_list_ctor = method(methods.artifact_setup_list_class, ".ctor", 0);
        methods.artifact_setup_list_add = method(methods.artifact_setup_list_class, "Add", 1);
    }
    methods.blessing_from = find_method_with_parameter(
        klass("SharedModel.Battle.Core.Setup", "BlessingSetup"), "From", "Hero");
    methods.relic_setups = find_method_with_parameter(
        klass("SharedModel.Meta.Relics", "RelicExtensions"), "ToRelicSetups", "Relic");
    methods.relic_skill_level = find_method_with_parameter(
        klass("SharedModel.Meta.Relics", "RelicExtensions"), "GetRelicSkillLevel", "Relic");
    methods.relic_get_type = method(klass("SharedModel.Meta.Relics.UserData", "Relic"), "get_Type", 0);
    methods.stone_get_type = method(klass("SharedModel.Meta.Relics.UserData", "RelicStone"), "get_Type", 0);
    methods.all_stones = method(relics, "get_Stones", 0);
    methods.relic_id_by_stone = find_one_int_method(relics, "RelicIdByStoneId");
    methods.resolved = methods.get_heroes && methods.get_hero && methods.get_equipment &&
                       methods.hero_slot_artifact && methods.to_json && g_api.array_new && g_api.object_new;
    return methods;
}

bool raw_invoke(const MethodInfo* method, void* instance, void** parameters, void** result) {
    if (!method || !result || !g_api.runtime_invoke) return false;
    *result = nullptr;
    __try {
        void* exception = nullptr;
        *result = g_api.runtime_invoke(method, instance, parameters, &exception);
        if (exception || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

// A new managed object, constructed with its .ctor.
bool raw_construct(Il2CppClass* klass, const MethodInfo* constructor, void** parameters, void** result) {
    if (!klass || !constructor || !result || !g_api.object_new || !g_api.runtime_invoke) return false;
    *result = nullptr;
    __try {
        *result = g_api.object_new(klass);
        if (!*result || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        void* exception = nullptr;
        g_api.runtime_invoke(constructor, *result, parameters, &exception);
        if (exception) {
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

bool raw_new_object_array(Il2CppClass* element, void* const* values, std::size_t count, void** result) {
    __try {
        *result = g_api.array_new(element, count);
        if (!*result || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        auto** vector = reinterpret_cast<void**>(static_cast<unsigned char*>(*result) + 32);
        for (std::size_t index = 0; index < count; ++index) {
            if (g_api.gc_wbarrier_set_field) g_api.gc_wbarrier_set_field(*result, &vector[index], values[index]);
            else vector[index] = values[index];
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

bool raw_unbox_double(void* boxed, double* value) {
    __try {
        void* data = boxed ? g_api.object_unbox(boxed) : nullptr;
        if (!data) return false;
        std::memcpy(value, data, sizeof(double));
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

// A boxed Nullable<int> result is either null or a boxed int.
bool raw_unbox_int(void* boxed, std::int32_t* value) {
    __try {
        void* data = boxed ? g_api.object_unbox(boxed) : nullptr;
        if (!data) return false;
        std::memcpy(value, data, sizeof(std::int32_t));
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

// The element of a List<T> whose int field equals the wanted value.
void* find_list_object_by_int_field(void* list, const char* field, std::int32_t wanted) {
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0, size_offset = 0, array_length = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    if (!safe_read(list, 0, list_class) || !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(list, items_offset, items) || !items || !safe_read(list, size_offset, size) ||
        size < 0 || size > 100000 || !safe_read(items, 24, array_length)) return nullptr;
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0; index < (std::min)(static_cast<std::size_t>(size), array_length); ++index) {
        void* object = nullptr;
        std::int32_t value = 0;
        if (safe_read(vector, index * sizeof(void*), object) && object &&
            safe_read_field(object, field, nullptr, value) && value == wanted) return object;
    }
    return nullptr;
}

bool raw_new_string(const char* value, Il2CppString** result) {
    __try {
        *result = g_api.string_new(value);
        if (!*result || !retain_capture_object(*result)) {
            *result = nullptr;
            return false;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        return false;
    }
}

std::string localize_static_key(const std::string& key_text) {
    void* localizer = refresh_localizer_instance();
    Il2CppString* key = nullptr;
    if (!localizer || !g_localize_method || !g_api.string_new ||
        !raw_new_string(key_text.c_str(), &key)) return {};
    for (std::int32_t priority = 0; priority < 2; ++priority) {
        void* result = nullptr;
        if (!safe_invoke_localize(localizer, g_localize_method, key, priority, &result)) continue;
        const std::string candidate = il2cpp_string_utf8(result);
        if (!candidate.empty() && candidate != key_text) return candidate;
    }
    return {};
}

std::string static_icon_url(const MethodInfo* method, std::int32_t id) {
    void* result = nullptr;
    void* parameters[1] = {&id};
    return method && raw_invoke(method, nullptr, parameters, &result) && result
        ? il2cpp_string_utf8(result) : std::string{};
}

// Nullable<int>-like field (e.g. HeroDoubleAscendData.BlessingId), read with
// the runtime's own layout of the nullable struct.
bool read_nullable_int_field(void* object, const char* name, std::int32_t* value) {
    Il2CppClass* klass = nullptr;
    if (!safe_read(object, 0, klass) || !klass || !g_api.class_get_field_from_name || !g_api.class_from_type)
        return false;
    FieldInfo* field = g_api.class_get_field_from_name(klass, name);
    const Il2CppType* type = field ? g_api.field_get_type(field) : nullptr;
    Il2CppClass* nullable = type ? g_api.class_from_type(type) : nullptr;
    std::size_t has_value_offset = 0;
    std::size_t value_offset = 0;
    if (!nullable || !find_field_offset(nullable, "hasValue", nullptr, has_value_offset) ||
        !find_field_offset(nullable, "value", nullptr, value_offset) ||
        has_value_offset < 16 || value_offset < 16) return false;
    const std::size_t base = g_api.field_get_offset(field);
    bool has_value = false;
    return safe_read(object, base + has_value_offset - 16, has_value) && has_value &&
           safe_read(object, base + value_offset - 16, *value);
}

std::string serialized(const MethodInfo* to_json, void* value) {
    std::string output;
    const char* reason = nullptr;
    return value && serialize_replay_json(to_json, value, output, &reason) ? output : std::string{};
}

std::array<std::int32_t, 6> g_team_preview_hero_ids{};
std::uint64_t g_team_preview_tick{};
bool g_team_preview_ok{};

void reset_team_preview_capture() {
    g_team_preview_hero_ids = {};
    g_team_preview_tick = 0;
    g_team_preview_ok = false;
}

// One setup part serialized with the game's JsonMain, as a JSON string field.
void append_setup_part(std::ostringstream& output, bool& first, const char* name, const MethodInfo* to_json,
                       void* value) {
    const std::string json = value ? serialized(to_json, value) : std::string{};
    if (json.empty()) return;
    output << (first ? "" : ",") << '"' << name << "\":\"" << json_escape(json) << '"';
    first = false;
}

// The objects of a List<T> of reference types.
std::vector<void*> list_objects(void* list) {
    std::vector<void*> result;
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0, size_offset = 0, array_length = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    if (!list || !safe_read(list, 0, list_class) || !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(list, items_offset, items) || !items || !safe_read(list, size_offset, size) ||
        size < 0 || size > 100000 || !safe_read(items, 24, array_length)) return result;
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0; index < (std::min)(static_cast<std::size_t>(size), array_length); ++index) {
        void* object = nullptr;
        if (safe_read(vector, index * sizeof(void*), object) && object) result.push_back(object);
    }
    return result;
}

// The values of a List<int> (or of an int-backed enum).
std::vector<std::int32_t> int_list(void* list) {
    std::vector<std::int32_t> result;
    Il2CppClass* list_class = nullptr;
    std::size_t items_offset = 0, size_offset = 0, array_length = 0;
    void* items = nullptr;
    std::int32_t size = 0;
    if (!list || !safe_read(list, 0, list_class) || !list_class ||
        !find_field_offset(list_class, "_items", "items", items_offset) ||
        !find_field_offset(list_class, "_size", "size", size_offset) ||
        !safe_read(list, items_offset, items) || !items || !safe_read(list, size_offset, size) ||
        size < 0 || size > 10000 || !safe_read(items, 24, array_length)) return result;
    auto* vector = static_cast<unsigned char*>(items) + 32;
    for (std::size_t index = 0; index < (std::min)(static_cast<std::size_t>(size), array_length); ++index) {
        std::int32_t value = 0;
        if (safe_read(vector, index * sizeof(std::int32_t), value)) result.push_back(value);
    }
    return result;
}

void append_int_array(std::ostringstream& output, const std::vector<std::int32_t>& values) {
    output << '[';
    for (std::size_t index = 0; index < values.size(); ++index) output << (index ? "," : "") << values[index];
    output << ']';
}

// A hero's artifact kinds in the account's order (HeroArtifactData.ArtifactIdByKind),
// the order the server lists them in a battle's hero setup.
std::vector<std::int32_t> hero_artifact_kind_order(void* equipment, std::int32_t hero_id) {
    void* data = nullptr;
    void* by_hero = nullptr;
    if (!equipment || !safe_read_field(equipment, "ArtifactData", nullptr, data) || !data ||
        !safe_read_field(data, "ArtifactDataByHeroId", nullptr, by_hero) || !by_hero) return {};
    const IntObjectDictionaryItems heroes = read_int_object_dictionary(by_hero);
    if (!heroes.valid) return {};
    for (std::size_t index = 0; index < heroes.keys.size() && index < heroes.objects.size(); ++index) {
        if (heroes.keys[index] != hero_id || !heroes.objects[index]) continue;
        void* by_kind = nullptr;
        if (!safe_read_field(heroes.objects[index], "ArtifactIdByKind", nullptr, by_kind) || !by_kind) return {};
        const IntDictionaryKeys kinds = read_int_dictionary_keys(by_kind);
        return kinds.valid ? kinds.values : std::vector<std::int32_t>{};
    }
    return {};
}

// What the server adds to a relic's setup: the relic (as the game serializes it),
// its skill level, the relic type's skills (also by faction), the hero's faction
// and the socketed stones with their skills. tools/team_setups.py assembles them.
std::string relic_battle_json(const TeamPreviewMethods& methods, void* relics_wrapper, void* relic,
                              void* hero_type) {
    const std::string relic_json = relic ? serialized(methods.to_json, relic) : std::string{};
    if (relic_json.empty()) return {};
    std::ostringstream output;
    output << "{\"relic\":\"" << json_escape(relic_json) << '"';
    std::int32_t relic_id = 0;
    safe_read_field(relic, "Id", nullptr, relic_id);
    void* relic_parameters[1] = {relic};
    void* boxed_level = nullptr;
    std::int32_t skill_level = 0;
    if (methods.relic_skill_level && raw_invoke(methods.relic_skill_level, nullptr, relic_parameters, &boxed_level) &&
        raw_unbox_int(boxed_level, &skill_level))
        output << ",\"skillLevel\":" << skill_level;
    void* relic_type = nullptr;
    if (methods.relic_get_type) safe_runtime_invoke_object(methods.relic_get_type, relic, &relic_type);
    if (relic_type) {
        void* skill_ids = nullptr;
        safe_read_field(relic_type, "SkillIds", nullptr, skill_ids);
        output << ",\"skills\":";
        append_int_array(output, int_list(skill_ids));
        void* by_faction = nullptr;
        safe_read_field(relic_type, "SkillIdsByFaction", nullptr, by_faction);
        output << ",\"factionSkills\":[";
        bool first_bonus = true;
        for (void* bonus : list_objects(by_faction)) {
            std::int32_t fraction = 0;
            void* bonus_skills = nullptr;
            safe_read_field(bonus, "FractionId", nullptr, fraction);
            safe_read_field(bonus, "SkillIds", nullptr, bonus_skills);
            output << (first_bonus ? "" : ",") << "{\"fraction\":" << fraction << ",\"skills\":";
            append_int_array(output, int_list(bonus_skills));
            output << '}';
            first_bonus = false;
        }
        output << ']';
    }
    std::int32_t hero_fraction = 0;
    if (hero_type && safe_read_field(hero_type, "Fraction", nullptr, hero_fraction))
        output << ",\"fraction\":" << hero_fraction;
    // Stones socketed in this relic (their order comes from the relic's sockets).
    void* stones = nullptr;
    output << ",\"stones\":[";
    bool first_stone = true;
    if (relics_wrapper && relic_id > 0 && methods.all_stones && methods.relic_id_by_stone &&
        safe_runtime_invoke_object(methods.all_stones, relics_wrapper, &stones)) {
        for (void* stone : list_objects(stones)) {
            std::int32_t stone_id = 0, stone_type_id = 0, owner = 0;
            if (!safe_read_field(stone, "Id", nullptr, stone_id) || stone_id <= 0) continue;
            void* stone_parameters[1] = {&stone_id};
            void* boxed_owner = nullptr;
            if (!raw_invoke(methods.relic_id_by_stone, relics_wrapper, stone_parameters, &boxed_owner) ||
                !raw_unbox_int(boxed_owner, &owner) || owner != relic_id) continue;
            safe_read_field(stone, "TypeId", nullptr, stone_type_id);
            void* stone_type = nullptr;
            void* stone_skills = nullptr;
            if (methods.stone_get_type && safe_runtime_invoke_object(methods.stone_get_type, stone, &stone_type) &&
                stone_type)
                safe_read_field(stone_type, "SkillIds", nullptr, stone_skills);
            output << (first_stone ? "" : ",") << "{\"id\":" << stone_id << ",\"typeId\":" << stone_type_id
                   << ",\"skills\":";
            append_int_array(output, int_list(stone_skills));
            output << '}';
            first_stone = false;
        }
    }
    output << "]}";
    return output.str();
}

// The account's bonuses for one hero type: academy, building and capitol.
void append_account_parts(std::ostringstream& output, bool& first, const TeamPreviewMethods& methods,
                          void* academy, void* village, void* hero_type) {
    if (!hero_type) return;
    void* type_parameters[1] = {hero_type};
    void* academy_setup = nullptr;
    if (academy && methods.academy_setup &&
        raw_invoke(methods.academy_setup, academy, type_parameters, &academy_setup))
        append_setup_part(output, first, "academy", methods.to_json, academy_setup);
    void* building = nullptr;
    if (village && methods.village_hero_building &&
        raw_invoke(methods.village_hero_building, village, type_parameters, &building))
        append_setup_part(output, first, "building", methods.to_json, building);
    void* capitol = nullptr;
    if (village && methods.village_capitol &&
        raw_invoke(methods.village_capitol, village, type_parameters, &capitol))
        append_setup_part(output, first, "capitol", methods.to_json, capitol);
}

// Area bonus of each ObservatoryLocationId (1 PotionKeeps .. 14 Siege; 6 Hydra, 7 AllianceBoss).
void append_observatory(std::ostringstream& output, const TeamPreviewMethods& methods, void* village) {
    if (!village || !methods.village_observatory) return;
    output << ",\"observatory\":{";
    bool first_location = true;
    for (std::int32_t location = 1; location <= 14; ++location) {
        void* location_parameters[1] = {&location};
        void* area = nullptr;
        if (!raw_invoke(methods.village_observatory, village, location_parameters, &area) || !area) continue;
        const std::string json = serialized(methods.to_json, area);
        if (json.empty()) continue;
        output << (first_location ? "" : ",") << '"' << location << "\":\"" << json_escape(json) << '"';
        first_location = false;
    }
    output << '}';
}

struct TeamJson {
    std::string payload;
    const char* reason{};  // why the team is unavailable; null when captured
    bool stats{};
};

// Hero-screen data and battle-setup parts of these heroes, read from the
// account (the preparation screen or a tool request); `head` opens the object.
TeamJson team_json(void* user, const std::vector<std::int32_t>& hero_ids, const std::string& head) {
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    TeamJson result;
    std::ostringstream output;
    output << head << ",\"heroIds\":[";
    for (std::size_t index = 0; index < hero_ids.size(); ++index)
        output << (index ? "," : "") << hero_ids[index];
    output << ']';
    TeamPreviewMethods& methods = team_preview_methods();
    void* heroes = nullptr;
    void* equipment = nullptr;
    void* relics = nullptr;
    const char* reason = !roots.ready() || !roots.keep(user) ? "capture_gc_roots_unavailable"
        : hero_ids.empty() ? "no_heroes_selected"
        : !methods.resolved ? "preview_methods_unavailable"
        : !safe_runtime_invoke_object(methods.get_heroes, user, &heroes) ? "heroes_unavailable"
        : !safe_runtime_invoke_object(methods.get_equipment, user, &equipment) ? "equipment_unavailable"
        : nullptr;
    if (reason) {
        output << ",\"status\":\"unavailable\",\"reason\":\"" << reason << "\"}";
        result.payload = output.str();
        result.reason = reason;
        return result;
    }
    if (methods.get_relics) safe_runtime_invoke_object(methods.get_relics, user, &relics);
    void* academy = nullptr;
    void* village = nullptr;
    if (methods.get_academy) safe_runtime_invoke_object(methods.get_academy, user, &academy);
    if (methods.get_village) safe_runtime_invoke_object(methods.get_village, user, &village);
    void* hero_stats = nullptr;
    const bool stats_ready = methods.hero_stats_class && methods.hero_stats_ctor && methods.hero_stats_base &&
                             methods.hero_stats_bonus && methods.hero_with_form_class && methods.hero_with_form_ctor &&
                             methods.artifact_class && methods.relic_class &&
                             raw_construct(methods.hero_stats_class, methods.hero_stats_ctor, nullptr, &hero_stats);

    std::map<std::int32_t, std::string> set_names, set_icons, blessing_names, blessing_icons, relic_names,
        mastery_names;
    output << ",\"status\":\"captured\",\"heroes\":[";
    bool first_hero = true;
    for (std::int32_t hero_id : hero_ids) {
        void* hero = nullptr;
        void* parameters[1] = {&hero_id};
        if (!raw_invoke(methods.get_hero, heroes, parameters, &hero) || !hero) continue;
        output << (first_hero ? "" : ",") << "{\"heroId\":" << hero_id
               << ",\"heroJson\":\"" << json_escape(serialized(methods.to_json, hero)) << '"';
        first_hero = false;
        void* power = nullptr;
        void* power_parameters[1] = {hero};
        double power_value = 0.0;
        if (methods.hero_power && raw_invoke(methods.hero_power, heroes, power_parameters, &power) &&
            raw_unbox_double(power, &power_value))
            output << ",\"power\":" << std::fixed << std::setprecision(1) << power_value << std::defaultfloat;
        // Equipped artifacts: slot, set, rank and rarity only.
        std::vector<void*> equipped;
        output << ",\"artifacts\":[";
        std::vector<std::int32_t> kinds = hero_artifact_kind_order(equipment, hero_id);
        for (std::int32_t kind = 1; kind <= 9; ++kind)
            if (std::find(kinds.begin(), kinds.end(), kind) == kinds.end()) kinds.push_back(kind);
        for (std::int32_t kind : kinds) {
            void* artifact = nullptr;
            void* slot_parameters[2] = {&hero_id, &kind};
            if (!raw_invoke(methods.hero_slot_artifact, equipment, slot_parameters, &artifact) || !artifact) continue;
            std::int32_t set_id = 0, rank = 0, rarity = 0;
            safe_read_field(artifact, "_setKindId", nullptr, set_id);
            safe_read_field(artifact, "_rankId", nullptr, rank);
            safe_read_field(artifact, "_rarityId", nullptr, rarity);
            output << (equipped.empty() ? "" : ",") << "{\"kind\":" << kind << ",\"set\":" << set_id
                   << ",\"rank\":" << rank << ",\"rarity\":" << rarity << '}';
            equipped.push_back(artifact);
            if (set_id > 0 && !set_names.count(set_id)) {
                set_names[set_id] = localize_static_key("l10n:artifact-set/name?id=" + std::to_string(set_id) + "#static");
                set_icons[set_id] = static_icon_url(methods.set_icon_url, set_id);
            }
        }
        output << ']';
        // The relic for display: its id by hero, then the relic itself from the list.
        void* relic_parameters[1] = {&hero_id};
        void* boxed_relic_id = nullptr;
        void* relic_list = nullptr;
        std::int32_t relic_id = 0;
        void* battle_relic = nullptr;
        if (relics && methods.first_relic_id && methods.all_relics &&
            raw_invoke(methods.first_relic_id, relics, relic_parameters, &boxed_relic_id) &&
            raw_unbox_int(boxed_relic_id, &relic_id) && relic_id > 0 &&
            safe_runtime_invoke_object(methods.all_relics, relics, &relic_list)) {
            void* relic = find_list_object_by_int_field(relic_list, "Id", relic_id);
            battle_relic = relic;
            std::int32_t type_id = 0, rank = 0, level = 0;
            if (relic && safe_read_field(relic, "TypeId", nullptr, type_id) && type_id > 0) {
                safe_read_field(relic, "Rank", nullptr, rank);
                safe_read_field(relic, "Level", nullptr, level);
                output << ",\"relic\":{\"id\":" << relic_id << ",\"typeId\":" << type_id
                       << ",\"rank\":" << rank << ",\"level\":" << level << '}';
                if (!relic_names.count(type_id))
                    relic_names[type_id] = localize_static_key("l10n:relic/name?id=" + std::to_string(type_id) + "#static");
            }
        }
        // All of the hero's relics feed the hero screen's bonus.
        void* hero_relics = nullptr;
        if (relics && methods.relics_by_hero)
            raw_invoke(methods.relics_by_hero, relics, relic_parameters, &hero_relics);
        if (stats_ready) {
            void* hero_with_form = nullptr;
            std::int32_t form = 0;
            void* form_parameters[2] = {hero, &form};
            void* artifact_array = nullptr;
            void* base = nullptr;
            void* bonus = nullptr;
            void* base_parameters[2] = {user, nullptr};
            void* bonus_parameters[4] = {user, nullptr, nullptr, hero_relics};
            void* no_relics = nullptr;
            if (!hero_relics && raw_new_object_array(methods.relic_class, nullptr, 0, &no_relics))
                bonus_parameters[3] = no_relics;
            if (!raw_construct(methods.hero_with_form_class, methods.hero_with_form_ctor, form_parameters,
                               &hero_with_form) ||
                !raw_new_object_array(methods.artifact_class, equipped.data(), equipped.size(), &artifact_array)) {
                output << ",\"statsReason\":\"hero_stats_inputs_unavailable\"";
            } else {
                base_parameters[1] = hero_with_form;
                bonus_parameters[1] = hero_with_form;
                bonus_parameters[2] = artifact_array;
                if (!raw_invoke(methods.hero_stats_base, hero_stats, base_parameters, &base) || !base ||
                    !raw_invoke(methods.hero_stats_bonus, hero_stats, bonus_parameters, &bonus) || !bonus) {
                    output << ",\"statsReason\":\"hero_stats_failed\"";
                } else {
                    output << ",\"baseStats\":\"" << json_escape(serialized(methods.to_json, base))
                           << "\",\"bonusStats\":\"" << json_escape(serialized(methods.to_json, bonus)) << '"';
                }
            }
        } else {
            output << ",\"statsReason\":\"hero_stats_unavailable\"";
        }
        // Battle-setup parts: equipment, sets, blessing, relics, academy and buildings.
        output << ",\"setup\":{";
        bool first_part = true;
        void* hero_type = nullptr;
        if (methods.hero_get_type) safe_runtime_invoke_object(methods.hero_get_type, hero, &hero_type);
        void* artifact_setups = nullptr;
        if (methods.artifact_setup_from && methods.artifact_setup_list_class && methods.artifact_setup_list_ctor &&
            methods.artifact_setup_list_add &&
            raw_construct(methods.artifact_setup_list_class, methods.artifact_setup_list_ctor, nullptr,
                          &artifact_setups)) {
            for (void* artifact : equipped) {
                void* artifact_setup = nullptr;
                void* from_parameters[1] = {artifact};
                void* ignored = nullptr;
                void* add_parameters[1] = {nullptr};
                if (raw_invoke(methods.artifact_setup_from, nullptr, from_parameters, &artifact_setup) &&
                    artifact_setup) {
                    add_parameters[0] = artifact_setup;
                    raw_invoke(methods.artifact_setup_list_add, artifact_setups, add_parameters, &ignored);
                }
            }
            append_setup_part(output, first_part, "artifacts", methods.to_json, artifact_setups);
            void* set_setups = nullptr;
            void* set_parameters[1] = {artifact_setups};
            if (methods.artifact_set_bonuses &&
                raw_invoke(methods.artifact_set_bonuses, nullptr, set_parameters, &set_setups))
                append_setup_part(output, first_part, "sets", methods.to_json, set_setups);
        }
        void* blessing_setup = nullptr;
        void* hero_parameters[1] = {hero};
        if (methods.blessing_from && raw_invoke(methods.blessing_from, nullptr, hero_parameters, &blessing_setup))
            append_setup_part(output, first_part, "blessing", methods.to_json, blessing_setup);
        void* relic_setups = nullptr;
        void* relic_setup_parameters[1] = {hero_relics};
        if (methods.relic_setups && hero_relics &&
            raw_invoke(methods.relic_setups, nullptr, relic_setup_parameters, &relic_setups))
            append_setup_part(output, first_part, "relics", methods.to_json, relic_setups);
        const std::string relic_battle = relic_battle_json(methods, relics, battle_relic, hero_type);
        if (!relic_battle.empty()) {
            output << (first_part ? "" : ",") << "\"relicBattle\":" << relic_battle;
            first_part = false;
        }
        append_account_parts(output, first_part, methods, academy, village, hero_type);
        output << '}';
        output << '}';
        // Blessing and masteries straight from the hero model.
        void* ascend = nullptr;
        std::int32_t blessing_id = 0;
        if (safe_read_field(hero, "DoubleAscendData", nullptr, ascend) && ascend &&
            read_nullable_int_field(ascend, "BlessingId", &blessing_id) && blessing_id > 0 &&
            !blessing_names.count(blessing_id)) {
            blessing_names[blessing_id] =
                localize_static_key("l10n:blessing/name?id=" + std::to_string(blessing_id) + "#static");
            blessing_icons[blessing_id] = static_icon_url(methods.blessing_icon_url, blessing_id);
        }
        void* mastery_data = nullptr;
        void* mastery_list = nullptr;
        const IntListItems masteries = safe_read_field(hero, "MasteryData", nullptr, mastery_data) && mastery_data &&
                                       safe_read_field(mastery_data, "Masteries", nullptr, mastery_list)
            ? read_int_list(mastery_list) : IntListItems{};
        for (std::size_t index = 0; index < masteries.count; ++index) {
            const std::int32_t id = masteries.values[index];
            if (!mastery_names.count(id)) mastery_names[id] = resolve_static_skill_name(id).display;
        }
    }
    output << ']';
    if (first_hero) {
        result.payload = head + ",\"status\":\"unavailable\",\"reason\":\"heroes_not_found\"}";
        result.reason = "heroes_not_found";
        return result;
    }
    auto append_map = [&](const char* name, const std::map<std::int32_t, std::string>& values, bool first) {
        output << (first ? "" : ",") << '"' << name << "\":{";
        bool first_value = true;
        for (const auto& [id, value] : values) {
            if (value.empty()) continue;
            output << (first_value ? "" : ",") << '"' << id << "\":\"" << json_escape(value) << '"';
            first_value = false;
        }
        output << '}';
    };
    output << ",\"names\":{";
    append_map("sets", set_names, true);
    append_map("blessings", blessing_names, false);
    append_map("relics", relic_names, false);
    append_map("masteries", mastery_names, false);
    output << "},\"icons\":{";
    append_map("sets", set_icons, true);
    append_map("blessings", blessing_icons, false);
    output << '}';
    append_observatory(output, methods, village);
    output << '}';
    result.payload = output.str();
    result.stats = stats_ready;
    return result;
}

// Publish team data, or why it is unavailable; true when captured.
bool publish_team_json(SharedJsonSlot<524288>& slot, const TeamJson& team, const std::string& head,
                       const char* label, std::size_t heroes) {
    if (team.reason) {
        publish_shared_json(slot, team.payload);
        diagnostic(std::string(label) + "_unavailable reason=" + team.reason);
        return false;
    }
    if (team.payload.size() >= sizeof(slot.data)) {
        publish_shared_json(slot, head + ",\"status\":\"unavailable\",\"reason\":\"team_preview_capacity_exceeded\"}");
        diagnostic(std::string(label) + "_unavailable reason=capacity_exceeded");
        return false;
    }
    publish_shared_json(slot, team.payload);
    diagnostic(std::string(label) + "_captured heroes=" + std::to_string(heroes) +
               " stats=" + std::to_string(team.stats ? 1 : 0) + " bytes=" + std::to_string(team.payload.size()));
    return true;
}

std::int64_t capture_account_user_id(void* app_model) {
    void* wrapper = nullptr;
    void* user = nullptr;
    std::int64_t user_id = 0;
    return app_model && safe_read_field(app_model, "_userWrapper", nullptr, wrapper) && wrapper &&
        safe_read_field(wrapper, "User", nullptr, user) && user &&
        safe_read_field(user, "Id", nullptr, user_id) && user_id > 0 ? user_id : 0;
}

struct ScopedUserReadGuard {
    void*& user;
    ~ScopedUserReadGuard() noexcept {
        try {
            if (user) safe_runtime_invoke_void(g_user_read_guard_dispose_method, user);
        } catch (...) {
        }
    }
};

void capture_team_preview(void* user, const SelectionSnapshot& snapshot) {
    if (!g_shared_state || !user || !g_game_window ||
        GetWindowThreadProcessId(g_game_window, nullptr) != GetCurrentThreadId()) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    if (!roots.ready() || !roots.keep(user)) return;
    std::vector<std::int32_t> hero_ids;
    for (std::size_t index = 0; index < snapshot.hero_count; ++index)
        if (snapshot.hero_ids[index] > 0) hero_ids.push_back(snapshot.hero_ids[index]);
    const auto now = GetTickCount64();
    if (snapshot.hero_ids == g_team_preview_hero_ids &&
        (g_team_preview_ok || now - g_team_preview_tick < 5000)) return;
    g_team_preview_hero_ids = snapshot.hero_ids;
    g_team_preview_tick = now;
    g_team_preview_ok = false;
    std::ostringstream head;
    head << "{\"schema\":2,\"type\":\"team_preview\",\"bossMode\":\""
         << (snapshot.hydra ? "hydra" : "chimera") << "\",\"observedAtTick\":" << now
         << ",\"userId\":" << capture_account_user_id(refresh_app_model_instance());
    g_team_preview_ok = publish_team_json(g_shared_state->team_preview, team_json(user, hero_ids, head.str()),
                                          head.str(), "team_preview", hero_ids.size());
}

// The current data of any of the account's heroes (a strategy group's team),
// answered on the game thread into the team_data slot. Read only.
void capture_team_data(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    void* app_model = roots.ready() ? refresh_app_model_instance() : nullptr;
    std::ostringstream head;
    head << "{\"schema\":2,\"type\":\"team_data\",\"nonce\":" << request.nonce << ",\"bossMode\":\""
         << ((request.kind & kRequestHydra) ? "hydra" : "chimera") << "\",\"observedAtTick\":" << GetTickCount64()
         << ",\"userId\":" << capture_account_user_id(app_model);
    std::vector<std::int32_t> hero_ids;
    const std::size_t count = (std::min)(static_cast<std::size_t>(request.count), kBonusRequestHeroes);
    for (std::size_t index = 0; index < count; ++index)
        if (request.hero_ids[index] > 0) hero_ids.push_back(request.hero_ids[index]);
    void* user = nullptr;
    ScopedUserReadGuard guard{user};
    const bool acquired = g_app_model_read_user_method &&
        safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, app_model, &user) &&
        user;
    TeamJson team;
    if (acquired) {
        team = team_json(user, hero_ids, head.str());
    } else {
        team.payload = head.str() + ",\"status\":\"unavailable\",\"reason\":\"user_unavailable\"}";
        team.reason = "user_unavailable";
    }
    publish_team_json(g_shared_state->team_data, team, head.str(), "team_data", hero_ids.size());
}


// The account's champions for choosing a strategy group's team without the
// preparation screen: id, type, rarity, stars, level, empowerment, power and whether
// the champion is in the Master Vault (InStorage) or the Reserve Vault
// (InBathhouse). Read only.
// The account's quests as the game keeps them (read request kind 5), field by
// field by name through IL2CPP reflection (managed_runtime.hpp, shared with the
// offline engine): the periodic groups (daily, weekly, monthly) with each quest's
// state, and the advanced daily quests among the opened quest states. Only
// getters of the read-only user model are invoked.
//   periodic: [{group, deadlineTicks, quests: [state + periodicStateId, bonusReceived]}]
//   advanced: {milestoneId, completedThisPeriod, quests: [state]}
//   state:    {questId, prototypeId, stateId, prizeGiven, completions: [{kind, stateId, required, collected, points}]}
void capture_quests(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    void* user = nullptr;
    ScopedUserReadGuard guard{user};
    const bool acquired = roots.ready() && g_app_model_read_user_method &&
        safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) &&
        user;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"quests\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << battle_activity_json_safe();
    if (!acquired) {
        output << ",\"status\":\"unavailable\",\"reason\":\"user_unavailable\"}";
        publish_shared_json(g_shared_state->team_data, output.str());
        return;
    }
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    auto items = [&](void* list) {
        std::vector<void*> result;
        if (!list) return result;
        void* array = model.get<void*>(list, "_items");
        const int size = model.get<int>(list, "_size");
        for (int index = 0; array && index < size && index < 2000; ++index)
            result.push_back(*reinterpret_cast<void**>(static_cast<unsigned char*>(array) + header + index * sizeof(void*)));
        return result;
    };
    auto field_names = model.api<const char* (*)(void*)>("il2cpp_field_get_name");
    auto class_fields = model.api<void* (*)(void*, void**)>("il2cpp_class_get_fields");
    auto field_flags = model.api<int (*)(void*)>("il2cpp_field_get_flags");
    auto field_type = model.api<const void* (*)(void*)>("il2cpp_field_get_type");
    auto type_kind = model.api<int (*)(const void*)>("il2cpp_type_get_type");
    // A periodic quest's target and its second number (a grade or an artifact level).
    auto periodic_target_json = [&](void* periodic) {
        std::ostringstream out;
        out << ",\"required\":" << model.get<int>(periodic, "NeedCollectPoints");
        void* filter = model.get<void*>(periodic, "Filter");
        for (const char* level_field : {"HeroGrade", "ArtifactLevel"}) {
            if (!filter || !model.has_field(filter, level_field)) continue;
            const auto value = model.get<std::array<unsigned char, 8>>(filter, level_field);
            std::int32_t level = 0;
            std::memcpy(&level, value.data() + 4, sizeof(level));
            if (value[0]) out << ",\"level\":" << level;
        }
        return out.str();
    };
    // One quest condition: what it counts and how far it is.
    auto completion_json = [&](void* completion) {
        std::ostringstream out;
        out << "{\"stateId\":" << model.get<int>(completion, "StateId");
        // The one condition object that is set (ByBattle, Periodic, ByHero, ...).
        void* iterator = nullptr;
        while (void* field = class_fields(model.object_class(completion), &iterator)) {
            constexpr int kStatic = 0x10;
            constexpr int kClass = 0x12;  // IL2CPP_TYPE_CLASS
            if ((field_flags(field) & kStatic) || type_kind(field_type(field)) != kClass) continue;
            const char* name = field_names(field);
            void* condition = model.get<void*>(completion, name);
            if (!condition) continue;
            out << ",\"kind\":\"" << json_escape(name) << '"';
            if (model.has_field(condition, "CountRequired"))
                out << ",\"required\":" << model.get<std::int64_t>(condition, "CountRequired");
            if (model.has_field(condition, "CountCollected"))
                out << ",\"collected\":" << model.get<std::int64_t>(condition, "CountCollected");
            if (model.has_field(condition, "CurrentPoints"))
                out << ",\"points\":" << model.get<std::int64_t>(condition, "CurrentPoints");
            // A periodic quest's target and its second number (a grade or an artifact level).
            void* periodic = model.has_field(condition, "QuestData") ? model.get<void*>(condition, "QuestData") : nullptr;
            if (periodic) out << periodic_target_json(periodic);
            break;
        }
        out << '}';
        return out.str();
    };
    // One quest state: its completions say what the quest counts and how far it is.
    auto state_json = [&](void* state) {
        std::ostringstream out;
        out << "{\"questId\":" << model.get<int>(state, "QuestId")
            << ",\"prototypeId\":" << model.get<int>(state, "PrototypeId")
            << ",\"stateId\":" << model.get<int>(state, "StateId")
            << ",\"prizeGiven\":" << (model.get<bool>(state, "PrizeGiven") ? "true" : "false") << ",\"completions\":[";
        bool first = true;
        for (void* completion : items(model.get<void*>(state, "Completions"))) {
            if (!completion) continue;
            out << (first ? "" : ",") << completion_json(completion);
            first = false;
        }
        out << "]}";
        return out.str();
    };
    std::string periodic = "[";
    std::string advanced = "null";
    std::string reason;
    // Quest states by id: a daily quest's own QuestState can be empty while the
    // quests wrapper holds its state.
    std::unordered_map<int, void*> opened;
    try {
        void* quests = model.call(user, "get_Quests");
        void* data = quests ? model.get<void*>(quests, "QuestData") : nullptr;
        for (void* state : items(data ? model.get<void*>(data, "OpenedStates") : nullptr))
            if (state) opened[model.get<int>(state, "QuestId")] = state;
    } catch (const std::exception& error) {
        reason += std::string("opened:") + error.what() + ";";
    }
    // A daily quest without any state yet: its prototype and target from its static data.
    auto unstarted_json = [&](void* quest) {
        void* data = model.call(quest, "get_QuestStaticData");
        const int periodic_state = model.get<int>(quest, "QuestStateId");
        const bool done = periodic_state == 15 || periodic_state == 20;  // Completed, Closed
        const int required = data ? model.get<int>(data, "NeedCollectPoints") : 0;
        std::ostringstream out;
        out << "{\"questId\":" << model.get<int>(quest, "QuestId")
            << ",\"prototypeId\":" << (data ? model.get<int>(data, "PrototypeId") : 0)
            << ",\"stateId\":" << (done ? 30 : 0) << ",\"prizeGiven\":false,\"started\":false"
            << ",\"completions\":[{\"stateId\":" << (done ? 9 : 0) << ",\"kind\":\"Periodic\",\"points\":"
            << (done ? required : 0) << (data ? periodic_target_json(data) : std::string{}) << "}]}";
        return out.str();
    };
    try {
        void* wrapper = model.call(user, "get_PeriodicQuests");
        void* data = wrapper ? model.call(wrapper, "get_PeriodicData") : nullptr;
        bool first_group = true;
        for (void* group : items(data ? model.get<void*>(data, "Groups") : nullptr)) {
            if (!group) continue;
            int group_id = model.get<int>(group, "GroupId");
            std::ostringstream out;
            out << "{\"group\":" << group_id
                << ",\"deadlineTicks\":" << (model.get<std::int64_t>(group, "DeadLine") & 0x3FFFFFFFFFFFFFFFLL) << ",\"quests\":[";
            // The progress the game's quest tab shows: the group's completions, matched to a
            // quest by its prototype (QuestTabContext.UpdateQuests). A quest's own state can lag.
            std::unordered_map<int, void*> live;
            try {
                for (void* completion : items(model.call(wrapper, "GetQuestCompletions", {&group_id}))) {
                    void* condition = completion && model.has_field(completion, "Periodic")
                        ? model.get<void*>(completion, "Periodic") : nullptr;
                    void* target = condition ? model.get<void*>(condition, "QuestData") : nullptr;
                    if (target) live[model.get<int>(target, "PrototypeId")] = completion;
                }
            } catch (const std::exception& error) {
                reason += std::string("progress:") + error.what() + ";";
            }
            bool first = true;
            for (void* quest : items(model.get<void*>(group, "PeriodicQuestsData"))) {
                if (!quest) continue;
                void* state = model.get<void*>(quest, "QuestState");
                if (!state) {
                    const auto found = opened.find(model.get<int>(quest, "QuestId"));
                    if (found != opened.end()) state = found->second;
                }
                void* target = model.call(quest, "get_QuestStaticData");
                const int prototype = target ? model.get<int>(target, "PrototypeId") : 0;
                const auto progress = live.find(prototype);
                std::string body;
                if (progress != live.end()) {
                    const int periodic_state = model.get<int>(quest, "QuestStateId");
                    const bool done = periodic_state == 15 || periodic_state == 20;  // Completed, Closed
                    std::ostringstream row;
                    row << "{\"questId\":" << model.get<int>(quest, "QuestId") << ",\"prototypeId\":" << prototype
                        << ",\"stateId\":" << (state ? model.get<int>(state, "StateId") : (done ? 30 : 0))
                        << ",\"prizeGiven\":" << (state && model.get<bool>(state, "PrizeGiven") ? "true" : "false")
                        << ",\"progressFrom\":\"group\",\"completions\":[" << completion_json(progress->second) << "]}";
                    body = row.str();
                } else {
                    body = state ? state_json(state) : unstarted_json(quest);
                }
                body.insert(body.size() - 1, ",\"periodicStateId\":" + std::to_string(model.get<int>(quest, "QuestStateId")) +
                            ",\"bonusReceived\":" + (model.get<bool>(quest, "IsReceivedBonus") ? "true" : "false"));
                out << (first ? "" : ",") << body;
                first = false;
            }
            out << "]}";
            periodic += (first_group ? "" : ",") + out.str();
            first_group = false;
        }
    } catch (const std::exception& error) {
        reason += std::string("periodic:") + error.what() + ";";
    }
    periodic += ']';
    try {
        void* wrapper = model.call(user, "get_Quests");
        void* data = wrapper ? model.get<void*>(wrapper, "QuestData") : nullptr;
        void* daily = data ? model.get<void*>(data, "AdvancedDailyData") : nullptr;
        std::ostringstream out;
        out << "{\"milestoneId\":" << (daily ? model.get<int>(daily, "MilestoneId") : -1)
            << ",\"completedThisPeriod\":" << (daily ? model.get<int>(daily, "CompletedThisPeriodDailyQuests") : -1)
            << ",\"milestoneSteps\":[";
        {
            void* steps = daily ? model.get<void*>(daily, "MilestoneTotalSteps") : nullptr;
            void* array = steps ? model.get<void*>(steps, "_items") : nullptr;
            const int count = steps ? model.get<int>(steps, "_size") : 0;
            for (int index = 0; array && index < count && index < 16; ++index)
                out << (index ? "," : "") << *reinterpret_cast<int*>(static_cast<unsigned char*>(array) + header + index * sizeof(int));
        }
        out << "],\"quests\":[";
        bool first = true;
        for (void* state : items(data ? model.get<void*>(data, "OpenedStates") : nullptr)) {
            if (!state) continue;
            const int prototype = model.get<int>(state, "PrototypeId");
            if (prototype < 5360000 || prototype >= 5370000) continue;  // the advanced daily pool
            out << (first ? "" : ",") << state_json(state);
            first = false;
        }
        out << "]}";
        advanced = out.str();
    } catch (const std::exception& error) {
        reason += std::string("advanced:") + error.what() + ";";
    }
    output << ",\"status\":\"captured\",\"periodic\":" << periodic << ",\"advanced\":" << advanced;
    if (!reason.empty()) output << ",\"partial\":\"" << json_escape(reason) << '"';
    output << '}';
    publish_shared_json(g_shared_state->team_data, output.str());
}

// Claims every quest reward that is ready, as the game's own "claim all" button
// does (QuestClaimAllButtonContext.OnClick): one CollectAllQuestsRewardsCmd with
// the quest ids, executed on the game thread. Ready means a periodic quest
// (daily, weekly, monthly) that is completed and whose bonus was not received,
// or an advanced daily quest or milestone the game's own CanClaimReward accepts.
// Nothing else is claimed and nothing is spent. Like the game, the user model is
// read under its read guard, which is released before the command runs.
// Request kind 6, answer in the team_data slot:
//   {status: "submitted"|"nothing"|"unavailable", questIds, reason}
void claim_quests(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"quest_claim\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64();
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    auto items = [&](void* list) {
        std::vector<void*> result;
        if (!list) return result;
        void* array = model.get<void*>(list, "_items");
        const int size = model.get<int>(list, "_size");
        for (int index = 0; array && index < size && index < 2000; ++index)
            result.push_back(*reinterpret_cast<void**>(static_cast<unsigned char*>(array) + header + index * sizeof(void*)));
        return result;
    };
    std::vector<int> ready;
    try {
        void* user = nullptr;
        ScopedUserReadGuard guard{user};
        if (!g_app_model_read_user_method ||
            !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
            !user)
            return finish("unavailable", "user_unavailable");
        constexpr int kPeriodicCompleted = 15;   // PeriodicQuestStateId.Completed
        void* periodic_wrapper = model.call(user, "get_PeriodicQuests");
        void* data = periodic_wrapper ? model.call(periodic_wrapper, "get_PeriodicData") : nullptr;
        for (void* group : items(data ? model.get<void*>(data, "Groups") : nullptr)) {
            for (void* quest : items(group ? model.get<void*>(group, "PeriodicQuestsData") : nullptr)) {
                if (quest && model.get<int>(quest, "QuestStateId") == kPeriodicCompleted &&
                    !model.get<bool>(quest, "IsReceivedBonus"))
                    ready.push_back(model.get<int>(quest, "QuestId"));
            }
        }
        // Advanced daily quests and their milestones: completed (QuestStateId.Completed)
        // and the prize not given, as the advanced tab's claim button and its "claim all"
        // (AdvancedQuestsTabContext.GetClaimableQuests) offer them. QuestExtensions.
        // CanClaimReward never accepted them (2026-12-09: finished advanced quests stayed
        // unclaimed); it stays a second way in. Each advanced state is reported.
        constexpr int kQuestCompleted = 30;  // QuestStateId.Completed
        void* wrapper = model.call(user, "get_Quests");
        void* quest_data = wrapper ? model.get<void*>(wrapper, "QuestData") : nullptr;
        void* extensions = model.klass_anywhere("Client.ViewModel.Contextes.Quests.Extensions", "QuestExtensions");
        void* can_claim = model.method(extensions, "CanClaimReward", 2);
        std::ostringstream advanced;  // written out whole: a throw midway leaves no half array
        bool first_advanced = true;
        for (void* state : items(quest_data ? model.get<void*>(quest_data, "OpenedStates") : nullptr)) {
            if (!state) continue;
            const int prototype = model.get<int>(state, "PrototypeId");
            if (prototype < 5361000 || prototype >= 5370000) continue;
            int quest_id = model.get<int>(state, "QuestId");
            const int state_id = model.get<int>(state, "StateId");
            const bool given = model.get<bool>(state, "PrizeGiven");
            bool claimable = state_id == kQuestCompleted && !given;
            if (!claimable && !given) {
                void* quest = model.call(wrapper, "GetQuest", {&quest_id});
                void* allowed = quest ? model.invoke(can_claim, nullptr, {quest, user}) : nullptr;
                claimable = allowed && model.unbox<bool>(allowed);
            }
            advanced << (first_advanced ? "" : ",") << '[' << prototype << ',' << state_id << ','
                   << (given ? 1 : 0) << ',' << (claimable ? 1 : 0) << ']';
            first_advanced = false;
            if (claimable) ready.push_back(quest_id);
        }
        output << ",\"advanced\":[" << advanced.str() << ']';
    } catch (const std::exception& error) {
        return finish("unavailable", error.what());
    }
    output << ",\"questIds\":[";
    for (std::size_t index = 0; index < ready.size(); ++index) output << (index ? "," : "") << ready[index];
    output << ']';
    if (ready.empty()) return finish("nothing", "");
    struct InternalAction {
        InternalAction() { g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel); }
        ~InternalAction() { g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel); }
    };
    try {
        void* command_class = model.klass_anywhere("Client.Model.Gameplay.Quests.Commands", "CollectAllQuestsRewardsCmd");
        void* constructor = model.method(command_class, ".ctor", 1);
        void* ids = model.allocate(model.parameter_class(constructor, 0), true);
        for (int quest_id : ready) model.call(ids, "Add", {&quest_id});
        void* command = model.allocate(command_class);
        model.invoke(constructor, command, {ids});
        InternalAction internal;
        model.call(command, "Execute");
        diagnostic("quest_claim_submitted count=" + std::to_string(ready.size()));
        finish("submitted", "");
    } catch (const std::exception& error) {
        finish("unavailable", error.what());
    }
}

// ---------------------------------------------------------------------------
// Battles on ordinary stages (campaign, dungeons) for the daily board. Three
// requests, all on the game thread, answered in the team_data slot:
//   7 pve_stages  the account's records for campaign and dungeon stages (read
//                 only): passed, stars, wins, losses, last battle, energy price
//   8 pve_open    open a passed stage's team selection the way the game's map
//                 and replay buttons do: Routing.Open(view, State{StageId})
//   9 pve_start   start one ordinary battle of that stage with the team the game
//                 put in the dialog, single (never Super Raid), on the area's auto
//                 battle. Only when the account can pay it; nothing is ever bought
//                 or refilled. The tool starts the next battle after this one ends.
// ---------------------------------------------------------------------------

constexpr int kViewHeroesSelectionStory = 1006;     // ViewKey.HeroesSelectionDialogToStory
constexpr int kViewHeroesSelectionDungeons = 1008;  // ViewKey.HeroesSelectionDialogToDungeons
constexpr int kSourceDungeonsMap = 13;              // BattleRequestSourceId.DungeonsMap
constexpr int kSourceStorylineMap = 14;             // BattleRequestSourceId.StorylineMap
constexpr int kResourceEnergy = 1;                  // ResourceTypeId.Energy
constexpr int kBattleFinished = 6;                  // BattleProcessingState.Finished
constexpr int kBattleUnloading = 7;                 // BattleProcessingState.Unloading
constexpr int kBattleStopped = 8;                   // BattleProcessingState.Stopped

std::atomic<std::uint64_t> g_pve_open_generation{};

struct ScopedInternalAction {
    ScopedInternalAction() { g_internal_action_depth.fetch_add(1, std::memory_order_acq_rel); }
    ~ScopedInternalAction() { g_internal_action_depth.fetch_sub(1, std::memory_order_acq_rel); }
};

constexpr int kResourceFortressKey = 1101;  // ResourceTypeId.DoubleAscend_FortressKey
constexpr int kRegionFortressFirst = 211, kRegionFortressLast = 215;  // the Iron Twins' fortress (DoubleAscend)

bool pve_region(int region) {
    return (region >= 101 && region <= 112) || (region >= 201 && region <= 217) || (region >= 501 && region <= 517);
}

// Dictionary<int-sized key, TValue> slots in storage order: the key and the
// address of the value. Freed slots (negative hash) are skipped.
std::vector<std::pair<int, unsigned char*>> dictionary_slots(const ManagedRuntime& model, void* dictionary,
                                                             std::size_t limit = 8192) {
    std::vector<std::pair<int, unsigned char*>> result;
    if (!dictionary) return result;
    for (const char* wrapped : {"m_dictionary", "_dictionary"}) {
        if (!model.has_field(dictionary, "_entries") && !model.has_field(dictionary, "entries") &&
            model.has_field(dictionary, wrapped))
            dictionary = model.get<void*>(dictionary, wrapped);
        if (!dictionary) return result;
    }
    const bool modern = model.has_field(dictionary, "_entries");
    void* entries = model.get<void*>(dictionary, modern ? "_entries" : "entries");
    const int count = model.get<int>(dictionary, modern ? "_count" : "count");
    if (!entries || count < 0 || static_cast<std::size_t>(count) > limit) return result;
    void* entry_class = model.api<void* (*)(void*)>("il2cpp_class_get_element_class")(model.object_class(entries));
    const auto size = static_cast<std::size_t>(model.api<int (*)(void*)>("il2cpp_class_array_element_size")(entry_class));
    auto offset = [&](const char* name) -> std::size_t {
        void* field = model.api<void* (*)(void*, const char*)>("il2cpp_class_get_field_from_name")(entry_class, name);
        if (!field) throw std::runtime_error(std::string("Dictionary entry has no ") + name);
        return model.api<std::size_t (*)(void*)>("il2cpp_field_get_offset")(field) - 16;
    };
    const std::size_t hash = offset("hashCode"), key = offset("key"), value = offset("value");
    const auto length = model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(entries);
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    auto* data = static_cast<unsigned char*>(entries) + header;
    for (std::size_t i = 0; i < static_cast<std::size_t>(count) && i < length; ++i) {
        auto* entry = data + i * size;
        if (*reinterpret_cast<int*>(entry + hash) < 0) continue;
        result.emplace_back(*reinterpret_cast<int*>(entry + key), entry + value);
    }
    return result;
}

// Whether a battle is being fought: the app is in its battle state and the
// battle has not reached its result screen or the way out.
struct BattleActivity {
    bool battle_scene{};
    int processing{-1};
    bool active() const {
        return battle_scene && processing != kBattleFinished && processing != kBattleUnloading &&
               processing != kBattleStopped;
    }
};

BattleActivity read_battle_activity(const ManagedRuntime& model) {
    BattleActivity result;
    void* app = refresh_app_model_instance();
    if (!app) throw std::runtime_error("app_model_unavailable");
    void* scene = model.call(app, "get_IsBattleState");
    result.battle_scene = scene && model.unbox<bool>(scene);
    void* notifier = model.get<void*>(app, "BattleStateNotifier");
    result.processing = notifier ? model.get<int>(notifier, "<State>k__BackingField") : -1;
    return result;
}

std::string battle_activity_json(const BattleActivity& battle) {
    std::ostringstream out;
    out << ",\"battle\":{\"active\":" << (battle.active() ? "true" : "false")
        << ",\"scene\":" << (battle.battle_scene ? "true" : "false") << ",\"state\":" << battle.processing << '}';
    return out.str();
}

// The battle part of the quests read: the daily board waits on it.
std::string battle_activity_json_safe() {
    try {
        ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
        return battle_activity_json(read_battle_activity(model));
    } catch (...) {
        return {};
    }
}

void capture_pve_stages(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"pve_stages\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64();
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    std::ostringstream stages;
    int count = 0;
    std::map<int, void*> crypts;  // Faction Wars regions met, asked whether they are open today below
    try {
        output << battle_activity_json(read_battle_activity(model));
        void* app = refresh_app_model_instance();
        void* static_data = app ? model.call(app, "get_StaticData") : nullptr;
        void* stage_data = static_data ? model.get<void*>(static_data, "StageData") : nullptr;
        if (!stage_data) return finish("unavailable", "static_data_unavailable");
        std::unordered_map<int, void*> by_id;
        for (const auto& [id, slot] : dictionary_slots(model, model.get<void*>(stage_data, "StagesById"), 50000))
            by_id[id] = *reinterpret_cast<void**>(slot);
        void* user = nullptr;
        ScopedUserReadGuard guard{user};
        if (!g_app_model_read_user_method ||
            !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, app, &user) || !user)
            return finish("unavailable", "user_unavailable");
        void* account = model.call(user, "get_Account");
        int energy_type = kResourceEnergy;
        void* energy = account ? model.call(account, "ResourceCount", {&energy_type}) : nullptr;
        output << ",\"energy\":" << (energy ? static_cast<long long>(model.unbox<double>(energy)) : -1);
        output << ",\"keys\":{";
        for (int key = 501, listed = 0; key <= 518; ++key) {
            if (key == 518) key = kResourceFortressKey;  // the Iron Twins' keys after the crypts'
            void* held = account ? model.call(account, "ResourceCount", {&key}) : nullptr;
            if (!held) continue;
            output << (listed++ ? "," : "") << '"' << key << "\":" << static_cast<long long>(model.unbox<double>(held));
        }
        output << '}';
        void* wrapper = model.call(user, "get_Stages");
        void* results = wrapper ? model.call(wrapper, "get_BattleResultsByStageId") : nullptr;
        // Closed today by its open days (the keeps' and the Iron Twins' daily affinity): the game's
        // own test, the one the Start button refuses with (live 2026-12-14: the fortress quest picked
        // the affinity played last, closed that day). Asked once a region; unread: open.
        void* locked_by_day = nullptr;
        try {
            void* extensions = model.klass_anywhere("Client.ViewModel.Contextes.Extensions", "RegionExtensions");
            locked_by_day = extensions ? model.method(extensions, "IsLockedByOpenDay", 2) : nullptr;
        } catch (const std::exception&) {
            locked_by_day = nullptr;
        }
        std::map<int, bool> closed_regions;
        for (const auto& [stage_id, slot] : dictionary_slots(model, results)) {
            void* stats = *reinterpret_cast<void**>(slot);
            const auto found = by_id.find(stage_id);
            if (!stats || found == by_id.end() || !found->second) continue;
            void* stage = found->second;
            void* region_object = model.call(stage, "get_Region");
            const int region = region_object ? model.get<int>(region_object, "Id") : 0;
            if (!pve_region(region)) continue;
            if (region >= 501 && region_object && !crypts.count(region) && roots.keep(region_object))
                crypts[region] = region_object;
            int wins = 0, losses = 0;
            for (const auto& [result, value] : dictionary_slots(model, model.get<void*>(stats, "BattleResults"), 16)) {
                if (result == 1) wins = *reinterpret_cast<int*>(value);        // BattleResultType.Victory
                else if (result == 2) losses = *reinterpret_cast<int*>(value);  // BattleResultType.Defeat
            }
            void* condition = model.get<void*>(stage, "StartCondition");
            void* price = condition ? model.get<void*>(condition, "StartPrice") : nullptr;
            void* price_energy = price ? model.call(price, "GetResource", {&energy_type}) : nullptr;
            // A crypt's key resource is its region id; the Iron Twins' fortress takes fortress keys.
            int key_type = region >= 501 ? region : kResourceFortressKey;
            const bool keyed = region >= 501 || (region >= kRegionFortressFirst && region <= kRegionFortressLast);
            void* price_keys = price && keyed ? model.call(price, "GetResource", {&key_type}) : nullptr;
            // A crypt's (and the fortress's) keys are the stage's finish price, paid for a won battle
            // only (live 2026-12-14: StartPrice holds none; the crypt list shows 1..4 keys a battle by
            // stage number; the fortress quest counted one key a battle while its price read 0).
            void* finish = condition && keyed ? model.get<void*>(condition, "FinishPrice") : nullptr;
            void* finish_keys = finish ? model.call(finish, "GetResource", {&key_type}) : nullptr;
            const long long keys_price = (price_keys ? static_cast<long long>(model.unbox<double>(price_keys)) : 0) +
                                         (finish_keys ? static_cast<long long>(model.unbox<double>(finish_keys)) : 0);
            int id = stage_id;
            void* climb = model.call(wrapper, "GetAutoClimbModeForStageWith", {&id});
            const auto last = model.get<std::uint64_t>(stats, "LastBattleTime") & 0x3FFFFFFFFFFFFFFFULL;
            bool closed = false;
            if (region >= 201 && region < 501 && locked_by_day && region_object) {  // dungeons and the fortress
                auto known = closed_regions.find(region);
                if (known == closed_regions.end()) {
                    bool locked = false;
                    try {
                        void* answer = model.invoke(locked_by_day, nullptr, {region_object, user});
                        locked = answer && model.unbox<bool>(answer);
                    } catch (const std::exception&) {
                        locked = false;
                    }
                    known = closed_regions.emplace(region, locked).first;
                }
                closed = known->second;
            }
            stages << (count++ ? "," : "") << "{\"id\":" << stage_id << ",\"region\":" << region
                   << ",\"difficulty\":" << model.unbox<int>(model.call(stage, "get_Difficulty"))
                   << ",\"number\":" << model.unbox<int>(model.call(stage, "get_Number"))
                   << ",\"boss\":" << (model.get<bool>(stage, "HasBoss") ? "true" : "false")
                   << ",\"passed\":" << (model.get<bool>(stats, "Passed") ? "true" : "false")
                   << ",\"stars\":" << model.get<int>(stats, "Stars") << ",\"wins\":" << wins
                   << ",\"losses\":" << losses << ",\"last\":" << last
                   << ",\"energy\":" << (price_energy ? static_cast<long long>(model.unbox<double>(price_energy)) : 0)
                   << ",\"keys\":" << keys_price
                   << ",\"autoClimb\":" << (climb && model.unbox<bool>(climb) ? "true" : "false")
                   << ",\"lockedToday\":" << (closed ? "true" : "false") << '}';
        }
    } catch (const std::exception& error) {
        return finish("unavailable", error.what());
    }
    // The crypts open today, as the Faction Wars map shows them: the game's own test
    // (FactionRegionAccess.Opened: open by its date, or a region pass). Asked after the
    // read guard above is released, since the test reads the account itself.
    try {
        void* access = model.klass_anywhere("Client.ViewModel.Contextes.FractionWars", "FactionRegionAccess");
        void* opened = access && !crypts.empty() ? model.method(access, "Opened", 1) : nullptr;
        output << ",\"openCrypts\":[";
        int listed = 0;
        for (const auto& [region, region_object] : crypts) {
            void* open = opened ? model.invoke(opened, nullptr, {region_object}) : nullptr;
            if (open && model.unbox<bool>(open)) output << (listed++ ? "," : "") << region;
        }
        output << ']';
    } catch (const std::exception& error) {
        output << ",\"openCryptsError\":\"" << json_escape(error.what()) << '"';
    }
    output << ",\"stages\":[" << stages.str() << ']';
    finish("captured", "");
}

void open_pve_selection(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int stage_id = request.count >= 1 ? request.hero_ids[0] : 0;
    const int view = request.count >= 2 ? request.hero_ids[1] : 0;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"pve_open\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"stageId\":" << stage_id;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if (stage_id <= 0 || (view != kViewHeroesSelectionStory && view != kViewHeroesSelectionDungeons))
        return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";  // named in the reason when the game throws
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        step = "stage_passed";
        {
            void* user = nullptr;
            ScopedUserReadGuard guard{user};
            if (!g_app_model_read_user_method ||
                !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
                !user)
                return finish("unavailable", "user_unavailable");
            int id = stage_id;
            void* passed = model.call(model.call(user, "get_Stages"), "IsPassed", {&id});
            if (!passed || !model.unbox<bool>(passed)) return finish("rejected", "stage_not_passed");
        }
        step = "open";
        void* dialog = model.klass_anywhere("Client.ViewModel.Contextes.HeroesSelectionDialog",
                                            "HeroesSelectionPveDialogContext");
        void* state = model.allocate(model.nested_class(dialog, "State"), true);
        model.set<int>(state, "StageId", stage_id);
        model.set<int>(state, "RequestSourceId",
                       view == kViewHeroesSelectionStory ? kSourceStorylineMap : kSourceDungeonsMap);
        void* view_model = model.klass_anywhere("Client.ViewModel", "AppViewModel");
        void* routing = model.invoke(model.method(view_model, "get_Routing", 0), nullptr);
        if (!routing) return finish("unavailable", "routing_unavailable");
        g_pve_open_generation.store(g_pve_selection_generation.load(std::memory_order_acquire),
                                    std::memory_order_release);
        int key = view;
        {
            ScopedInternalAction internal;
            model.invoke(model.method(model.object_class(routing), "Open", 2), routing, {&key, state});
        }
        diagnostic("pve_selection_open stage=" + std::to_string(stage_id) + " view=" + std::to_string(view));
        finish("opened", "");
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

void* ui_screen(const ManagedRuntime&, raid::capture::ScopedManagedRoots&, int);

std::vector<int> selection_ids(const ManagedRuntime& model, void* context) {
    void* heroes = model.call(context, "HeroesForBattle");
    std::vector<int> ids;
    if (!heroes) return ids;
    const auto length = model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(heroes);
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    for (std::uintptr_t i = 0; i < length && i < 10; ++i) {
        const int id = *reinterpret_cast<int*>(static_cast<unsigned char*>(heroes) + header + i * sizeof(int));
        if (id > 0) ids.push_back(id);
    }
    return ids;
}

// A compact change detector for the ordered squad (the host also checks the full list).
int squad_stamp(const std::vector<int>& ids) {
    std::uint32_t stamp = 1;
    for (const int id : ids) stamp = stamp * 1000003u + static_cast<std::uint32_t>(id);
    return static_cast<int>((stamp & 0x7fffffffU) | 1u);
}

void start_pve_battle(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int stage_id = request.count >= 1 ? request.hero_ids[0] : 0;
    const int requested = request.count >= 2 ? request.hero_ids[1] : 0;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"pve_start\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"stageId\":" << stage_id;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if (stage_id <= 0 || requested < 1 || requested > 100) return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";  // named in the reason when the game throws
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        step = "dialog";
        // Only the dialog this request's open produced: a newer OnEnabled than the open.
        const bool scoring = request.count == 5;
        if (!scoring && g_pve_selection_generation.load(std::memory_order_acquire) <=
            g_pve_open_generation.load(std::memory_order_acquire))
            return finish("waiting", "selection_not_open");
        void* context = scoring ? ui_screen(model, roots, kUiPveSelection)
                                : capture_root_target(g_pve_selection_root.load(std::memory_order_acquire));
        if (!context || !roots.keep(context)) return finish("waiting", "selection_not_open");
        const int dialog_stage = model.unbox<int>(model.call(context, "get_StageId"));
        if (dialog_stage != stage_id) return finish("rejected", "other_stage");
        step = "team";
        const auto hero_ids = selection_ids(model, context);
        if (scoring && (capture_account_user_id(refresh_app_model_instance()) != request.hero_ids[3] ||
                        squad_stamp(hero_ids) != request.hero_ids[4] || request.hero_ids[2] != 1 ||
                        ui_screen(model, roots, kUiAutoBattle) || ui_screen(model, roots, kUiMessageBox)))
            return finish("rejected", "selection_changed");
        output << ",\"heroIds\":[";
        for (std::size_t index = 0; index < hero_ids.size(); ++index) output << (index ? "," : "") << hero_ids[index];
        output << ']';
        if (hero_ids.empty()) return finish("rejected", "no_team");
        // Super Raid as the run's rule asks (ids[2]: BattleMultiplier 1 None, 2 Double,
        // 3 Triple; none given: a single battle). The dialog hands its Multiplier to
        // CreatePveBattleCmd and to its price, for this start only; the account's own
        // Super Raid setting is not changed.
        if (!model.has_field(context, "Multiplier")) return finish("rejected", "super_raid_unknown");
        const int multiplier = model.get<int>(context, "Multiplier");
        output << ",\"superRaid\":" << multiplier;
        constexpr int kSingleBattle = 1;  // BattleMultiplier.None
        const int wanted = request.count >= 3 && request.hero_ids[2] >= 1 && request.hero_ids[2] <= 3
                               ? request.hero_ids[2] : kSingleBattle;
        output << ",\"multiplier\":" << wanted;
        if (multiplier != wanted) model.set<int>(context, "Multiplier", wanted);
        step = "price";
        void* price = model.call(context, "get_StartPrice");
        void* stage = model.call(context, "get_LazyStage");
        int affordable = 0;
        bool locked = false, climb = false, auto_battle = false;
        std::string overflow;
        {
            void* user = nullptr;
            ScopedUserReadGuard guard{user};
            if (!g_app_model_read_user_method ||
                !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
                !user)
                return finish("unavailable", "user_unavailable");
            step = "affordable";
            void* account = model.call(user, "get_Account");
            // How many starts the account can pay, per priced resource. Not the game's
            // Account.Count: it skips resources missing from the account, and energy at
            // zero is missing, so it ends on an empty Nullable and throws.
            affordable = 0;
            if (account && price) {
                affordable = 100;
                for (const auto& [type, slot] : dictionary_slots(model, model.get<void*>(price, "RawValues"), 64)) {
                    const double need = *reinterpret_cast<double*>(slot);
                    if (need <= 0) continue;
                    if (scoring && type != kResourceEnergy) return finish("rejected", "other_cost");
                    int resource = type;
                    void* have = model.call(account, "ResourceCount", {&resource});
                    const double amount = have ? model.unbox<double>(have) : 0.0;
                    affordable = std::min(affordable, amount > 0 ? static_cast<int>(amount / need) : 0);
                }
            }
            step = "account_checks";
            // Auto battle. The dialog's auto battle checkbox is enabled only where a battle
            // can be fought by hand (the game enables it for event dungeon challenge stages,
            // get_IsAutoBattleCheckboxEnabled); there it must be ticked. Everywhere else the
            // checkbox is off and ordinary battles are fought on auto.
            auto_battle = true;
            void* has_option = model.call(context, "get_IsAutoBattleCheckboxEnabled");
            if (has_option && model.unbox<bool>(has_option)) {
                void* checkbox = model.get<void*>(context, "AutoBattleCheckbox");
                void* ticked = checkbox ? model.call(checkbox, "get_AutoBattleSelected") : nullptr;
                auto_battle = ticked && model.unbox<bool>(ticked);
            }
            void* inbox = model.call(user, "get_Inbox");
            void* warning = inbox && stage ? model.call(inbox, "PrizeOverflowWarningKey", {stage}) : nullptr;
            overflow = model.string_value(warning);
            int id = stage_id;
            void* auto_climb = model.call(model.call(user, "get_Stages"), "GetAutoClimbModeForStageWith", {&id});
            climb = auto_climb && model.unbox<bool>(auto_climb);
            void* region = stage ? model.call(stage, "get_Region") : nullptr;
            void* extensions = model.klass_anywhere("Client.ViewModel.Contextes.Extensions", "RegionExtensions");
            void* open_day = region ? model.invoke(model.method(extensions, "IsLockedByOpenDay", 2), nullptr, {region, user})
                                    : nullptr;
            locked = open_day && model.unbox<bool>(open_day);
        }
        output << ",\"affordable\":" << affordable;
        if (locked) return finish("rejected", "locked_today");
        if (climb) return finish("rejected", "auto_climb_on");
        if (!overflow.empty()) return finish("rejected", "storage_full");
        if (!auto_battle) return finish("rejected", "auto_battle_off");
        if (affordable < 1) return finish("rejected", "not_enough_energy");
        // One ordinary battle per start: the game's own repeat (an auto battle count)
        // stalled on the result screen after the first battle when started from here.
        const int runs = 1;
        output << ",\"runs\":" << runs;
        if (!property_bool(model, context, "BattleButtonEnabled")) return finish("rejected", "start_disabled");
        step = "start";
        // The dialog's Start button (command "StartBattle"): one ordinary battle, after
        // the checks above (energy there, Super Raid off, no auto climb, storage room).
        if (!press_command(model, context, "StartBattle")) return finish("unavailable", "no_start_command");
        diagnostic("pve_battle_started stage=" + std::to_string(stage_id) + " runs=" + std::to_string(runs) +
                   " heroes=" + std::to_string(hero_ids.size()));
        finish("submitted", "");
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

// ---------------------------------------------------------------------------
// Arena battles for the daily board: Classic Arena and Tag Team Arena, started
// the way the game's own arena lists start them. Four requests on the game
// thread, answered in the team_data slot; ids[0] is the arena (1 Classic,
// 2 Tag Team), an opponent is ids[1] and ids[2]: its user id in 30-bit parts,
// each plus one (request ids must be positive).
//   10 arena_state    the opponent list as the game keeps it (read only): result,
//                     power, champions per team, cooldown; tokens, free refresh,
//                     defence
//   11 arena_open     open the team selection for one opponent, as the list's
//                     Start button does: Routing.Open(view, opponent state)
//   12 arena_start    start that battle with the team the game put in the dialog,
//                     on the dialog's auto battle, only when the account holds the
//                     tokens; nothing is bought or refilled, gems never. ids[3] 2:
//                     not against an opponent stronger than that team (closes it)
//   13 arena_refresh  the free opponent refresh (never the paid one)
// ---------------------------------------------------------------------------

constexpr int kViewHeroesSelectionArena = 1011;     // ViewKey of HeroesSelectionArenaDialogContext
constexpr int kViewHeroesSelectionArena3x3 = 1110;  // ViewKey of HeroesSelectionArena3x3DialogContext
constexpr int kResourceArenaToken = 3;              // ResourceTypeId.Token
constexpr int kResourceGem = 4;                     // ResourceTypeId.Gem
constexpr int kResourceArena3x3Token = 6;           // ResourceTypeId.Arena3x3Token
constexpr int kOpponentWon = 2;                     // ArenaOpponentStatus.Won: beaten, the game disables its Start

std::atomic<std::uint64_t> g_arena_open_generation{};

long long arena_opponent_id(const BonusRequest& request) {
    if (request.count < 3 || request.hero_ids[1] < 1 || request.hero_ids[2] < 1) return 0;
    return static_cast<long long>(request.hero_ids[1] - 1) | (static_cast<long long>(request.hero_ids[2] - 1) << 30);
}

const char* arena_dialog_class(int mode) {
    return mode == kArenaClassic ? "HeroesSelectionArenaDialogContext" : "HeroesSelectionArena3x3DialogContext";
}

// The references of a List<T>, ReadOnlyCollection<T> or T[].
std::vector<void*> managed_items(const ManagedRuntime& model, void* collection, std::size_t limit = 2000) {
    std::vector<void*> result;
    if (!collection) return result;
    if (!model.has_field(collection, "_items") && model.has_field(collection, "list"))
        collection = model.get<void*>(collection, "list");  // ReadOnlyCollection<T>
    if (!collection) return result;
    void* array = collection;
    std::size_t size = 0;
    if (model.has_field(collection, "_items") && model.has_field(collection, "_size")) {
        array = model.get<void*>(collection, "_items");
        const int count = model.get<int>(collection, "_size");
        size = count > 0 ? static_cast<std::size_t>(count) : 0;
    } else if (model.api<int (*)(void*)>("il2cpp_class_get_rank")(model.object_class(collection)) > 0) {
        size = static_cast<std::size_t>(model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(collection));
    } else {
        throw std::runtime_error("unsupported_collection");
    }
    if (!array) return result;
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    const auto length = static_cast<std::size_t>(model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(array));
    for (std::size_t index = 0; index < size && index < length && index < limit; ++index)
        result.push_back(*reinterpret_cast<void**>(static_cast<unsigned char*>(array) + header + index * sizeof(void*)));
    return result;
}

#include "tournament_rewards.hpp"

// The account's global events as the game keeps them (read request kind 20):
// UserWrapper.GlobalEvents.EventsData, its solo events, tournaments, clan
// tournaments and events without completion, each with its id and dates. A date
// is a Nullable<DateTime> sent as its 16 raw bytes (hex), decoded by the reader.
// The board (argument 2) reads tournaments, solo events and their own quest states.
//   lists: {soloEvents|tournaments|cvcTournaments|withoutCompletion: [{id, gboId, revision, questId,
//           teaserStart, start, end, takePrizeDeadline, settings}]}
void capture_global_events(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"global_events\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64();
    void* app = roots.ready() ? refresh_app_model_instance() : nullptr;
    void* user_wrapper = nullptr;
    if (app) safe_read_field(app, "_userWrapper", nullptr, user_wrapper);
    if (!user_wrapper) {
        output << ",\"status\":\"unavailable\",\"reason\":\"user_wrapper_unavailable\"}";
        publish_shared_json(g_shared_state->team_data, output.str());
        return;
    }
    const bool board = request.hero_ids[0] == 2;
    std::vector<int> prototypes;
    std::unordered_map<int, void*> solo_info;
    if (board) output << ",\"userId\":" << capture_account_user_id(app);
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    std::string stage = "GlobalEvents";
    try {
        void* wrapper = model.get<void*>(user_wrapper, "GlobalEvents");
        stage = "EventsData";
        void* data = wrapper ? model.get<void*>(wrapper, "EventsData") : nullptr;
        if (!data) throw std::runtime_error("no_events_data");
        auto field_names = model.api<const char* (*)(void*)>("il2cpp_field_get_name");
        auto class_fields = model.api<void* (*)(void*, void**)>("il2cpp_class_get_fields");
        auto field_flags = model.api<int (*)(void*)>("il2cpp_field_get_flags");
        auto field_type = model.api<const void* (*)(void*)>("il2cpp_field_get_type");
        auto type_kind = model.api<int (*)(const void*)>("il2cpp_type_get_type");
        auto class_name = model.api<const char* (*)(void*)>("il2cpp_class_get_name");
        // An object's own int fields and the class names of its set object fields.
        auto int_fields = [&](void* object) {
            std::ostringstream out;
            out << "{\"class\":\"" << json_escape(class_name(model.object_class(object))) << '"';
            void* iterator = nullptr;
            while (void* field = class_fields(model.object_class(object), &iterator)) {
                constexpr int kStatic = 0x10;
                constexpr int kInt32 = 0x08;   // IL2CPP_TYPE_I4
                constexpr int kInt64 = 0x0a;   // IL2CPP_TYPE_I8
                constexpr int kClass = 0x12;   // IL2CPP_TYPE_CLASS
                if (field_flags(field) & kStatic) continue;
                const char* name = field_names(field);
                const int kind = type_kind(field_type(field));
                if (kind == kInt32) out << ",\"" << json_escape(name) << "\":" << model.get<int>(object, name);
                else if (kind == kInt64) out << ",\"" << json_escape(name) << "\":" << model.get<std::int64_t>(object, name);
                else if (kind == kClass) {
                    void* value = model.get<void*>(object, name);
                    if (value) out << ",\"" << json_escape(name) << "\":\"<" << json_escape(class_name(model.object_class(value))) << ">\"";
                }
            }
            out << '}';
            return out.str();
        };
        auto hex = [](const std::array<unsigned char, 16>& bytes) {
            static const char digits[] = "0123456789abcdef";
            std::string text;
            for (unsigned char value : bytes) {
                text += digits[value >> 4];
                text += digits[value & 15];
            }
            return text;
        };
        output << ",\"lists\":{";
        bool first_list = true;
        for (const char* name : {"_soloEvents", "_tournaments", "_cvcTournaments", "_withoutCompletionEvents"}) {
            const bool solo = std::strcmp(name, "_soloEvents") == 0;
            if (board && !solo && std::strcmp(name, "_tournaments") != 0) continue;
            stage = name;
            output << (first_list ? "" : ",") << '"' << (name + 1) << "\":[";
            first_list = false;
            void* collection = model.has_field(data, name) ? model.get<void*>(data, name) : nullptr;
            bool first = true;
            for (void* event : managed_items(model, collection, 400)) {
                if (!event) continue;
                output << (first ? "" : ",") << "{\"id\":" << model.get<int>(event, "Id")
                       << ",\"gboId\":" << model.get<int>(event, "GboId")
                       << ",\"revision\":" << model.get<int>(event, "Revision");
                first = false;
                void* quest_data = model.get<void*>(event, "QuestData");
                void* quest = quest_data && model.has_field(quest_data, "Quest") ? model.get<void*>(quest_data, "Quest") : nullptr;
                if (quest && board) {
                    const int prototype = model.get<int>(quest, "PrototypeId");
                    if (prototype > 0) prototypes.push_back(prototype);
                    output << ",\"quest\":{\"PrototypeId\":" << prototype << '}';
                    const auto title = resolve_object_name(quest);
                    output << ",\"name\":\"" << json_escape(title.display) << '"';
                    auto* info = tournament::field(model, quest, "GlobalEventInfo");
                    if (solo && prototype > 0) solo_info[prototype] = info;
                    int kind = 0;
                    bool has_kind = false;
                    if (!solo && info && read_nullable_int_field(info, "TournamentKindId", has_kind, kind) && has_kind)
                        output << ",\"kind\":\"" << json_escape(tournament::kind_name(model, kind)) << '"';
                } else if (quest) output << ",\"quest\":" << int_fields(quest);
                void* dates = model.get<void*>(event, "DateCondition");
                if (dates) {
                    for (const auto& [key, field] : {std::pair{"teaserStart", "TeaserStart"}, std::pair{"start", "Start"},
                                                     std::pair{"end", "End"}, std::pair{"takePrizeDeadline", "TakePrizeDeadline"},
                                                     std::pair{"bracketDuration", "BracketDuration"}, std::pair{"rewardDuration", "RewardDuration"}}) {
                        if (model.has_field(dates, field))
                            output << ",\"" << key << "\":\"" << hex(model.get<std::array<unsigned char, 16>>(dates, field)) << '"';
                    }
                }
                if (board) { output << '}'; continue; }
                std::string settings = il2cpp_string_utf8(model.get<void*>(event, "InterfaceSettingsJson"));
                if (settings.size() > 600) settings.resize(600);
                output << ",\"settings\":\"" << json_escape(settings) << "\"}";
            }
            output << ']';
        }
        output << '}';
        // The user's opened quest states: a tournament's points are its state's completions.
        stage = "OpenedStates";
        output << ",\"opened\":[";
        void* quests = model.get<void*>(user_wrapper, "Quests");
        void* quest_data = quests ? model.get<void*>(quests, "QuestData") : nullptr;
        std::unordered_map<int, int> event_points;
        if (board && !solo_info.empty()) {
            auto* globals = tournament::field(model, quest_data, "GlobalEventsData");
            const auto values = read_int_int_dictionary(tournament::field(model, globals, "SoloEventPointsByStateId"));
            if (values.valid)
                for (std::size_t i = 0; i < values.count; ++i) event_points[values.keys[i]] = values.values[i];
        }
        bool first_state = true;
        for (void* state : managed_items(model, quest_data ? model.get<void*>(quest_data, "OpenedStates") : nullptr, 1000)) {
            if (!state) continue;
            if (board && std::find(prototypes.begin(), prototypes.end(), model.get<int>(state, "PrototypeId")) == prototypes.end())
                continue;
            output << (first_state ? "" : ",") << "{\"questId\":" << model.get<int>(state, "QuestId")
                   << ",\"prototypeId\":" << model.get<int>(state, "PrototypeId")
                   << ",\"stateId\":" << model.get<int>(state, "StateId");
            {
                const auto opened_at = model.get<std::array<unsigned char, 8>>(state, "TimeOpened");
                std::array<unsigned char, 16> padded{};
                padded[0] = 1;
                std::memcpy(padded.data() + 8, opened_at.data(), 8);
                output << ",\"timeOpened\":\"" << hex(padded) << '"';
            }
            for (const auto& [key, field] : {std::pair{"timeStarted", "TimeStarted"}, std::pair{"timeDeadline", "TimeDeadline"},
                                             std::pair{"takePrizeDeadline", "TakePrizeDeadline"}}) {
                if (model.has_field(state, field))
                    output << ",\"" << key << "\":\"" << hex(model.get<std::array<unsigned char, 16>>(state, field)) << '"';
            }
            output << ",\"completions\":[";
            first_state = false;
            bool first_completion = true;
            const auto solo = solo_info.find(model.get<int>(state, "PrototypeId"));
            if (board && solo != solo_info.end()) {
                try {
                    output << tournament::solo_json(model, state, solo->second, event_points);
                } catch (const std::exception&) {
                    output << "{}";
                }
                output << "]}";
                continue;
            }
            for (void* completion : managed_items(model, model.get<void*>(state, "Completions"), 50)) {
                if (!completion) continue;
                if (board) {
                    auto* condition = tournament::field(model, completion, "ByTournament");
                    auto* rating = tournament::field(model, condition, "GlobalRatingInfo");
                    if (!rating) continue;
                    output << (first_completion ? "" : ",") << tournament::rating_json(model, rating);
                    first_completion = false;
                    continue;
                }
                output << (first_completion ? "" : ",") << int_fields(completion);
                first_completion = false;
                void* iterator = nullptr;
                while (void* field = class_fields(model.object_class(completion), &iterator)) {
                    constexpr int kStatic = 0x10;
                    constexpr int kClass = 0x12;
                    if ((field_flags(field) & kStatic) || type_kind(field_type(field)) != kClass) continue;
                    void* condition = model.get<void*>(completion, field_names(field));
                    if (!condition) continue;
                    output << "," << int_fields(condition);
                    void* rating = model.has_field(condition, "GlobalRatingInfo") ? model.get<void*>(condition, "GlobalRatingInfo") : nullptr;
                    if (rating)
                        output << ",{\"ratingType\":" << model.get<int>(rating, "TypeId")
                               << ",\"points\":" << model.get<std::int64_t>(rating, "Points")
                               << ",\"lastUpdate\":\"" << hex(model.get<std::array<unsigned char, 16>>(rating, "LastUpdateTime")) << "\"}";
                }
            }
            output << "]}";
        }
        output << "],\"status\":\"captured\"}";
    } catch (const std::exception& error) {
        output.str("");
        output << "{\"schema\":1,\"type\":\"global_events\",\"nonce\":" << request.nonce
               << ",\"status\":\"unavailable\",\"reason\":\"" << json_escape(stage + ": " + error.what()) << "\"}";
    }
    publish_shared_json(g_shared_state->team_data, output.str());
}

// The game's server command queue (read request kind 21): AppModel.CmdQueue, its
// current command (_current) and the pending ones (_pending), each with its
// fields through the class hierarchy: numbers, flags, enums, DateTime ticks,
// short strings, and the class names of object fields. Only fields are read.
void capture_net_state(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    const bool retry = (request.kind & 0xFF) == kRequestNetRetry;
    const bool retry_now = retry && request.count >= 1 && request.hero_ids[0] == 2;
    const bool resend_now = retry && request.count >= 1 && request.hero_ids[0] == 3;
    const bool village_now = retry && request.count >= 1 && request.hero_ids[0] == 4;
    output << "{\"schema\":1,\"type\":\"" << (retry ? "net_retry" : "net_state") << "\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << battle_activity_json_safe();
    void* app = roots.ready() ? refresh_app_model_instance() : nullptr;
    if (!app) {
        output << ",\"status\":\"unavailable\",\"reason\":\"app_model_unavailable\"}";
        publish_shared_json(g_shared_state->team_data, output.str());
        return;
    }
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    std::string stage = "CmdQueue";
    try {
        auto field_names = model.api<const char* (*)(void*)>("il2cpp_field_get_name");
        auto class_fields = model.api<void* (*)(void*, void**)>("il2cpp_class_get_fields");
        auto field_flags = model.api<int (*)(void*)>("il2cpp_field_get_flags");
        auto field_type = model.api<const void* (*)(void*)>("il2cpp_field_get_type");
        auto field_offset = model.api<std::size_t (*)(void*)>("il2cpp_field_get_offset");
        auto type_kind = model.api<int (*)(const void*)>("il2cpp_type_get_type");
        auto class_from_type = model.api<void* (*)(const void*)>("il2cpp_class_from_type");
        auto class_is_enum = model.api<bool (*)(void*)>("il2cpp_class_is_enum");
        auto class_parent = model.api<void* (*)(void*)>("il2cpp_class_get_parent");
        auto class_name = model.api<const char* (*)(void*)>("il2cpp_class_get_name");
        auto class_is_valuetype = model.api<bool (*)(void*)>("il2cpp_class_is_valuetype");
        auto class_field = model.api<void* (*)(void*, const char*)>("il2cpp_class_get_field_from_name");
        // A value type's field offsets count the boxed object's header.
        const std::size_t box_header = sizeof(void*) * 2;
        // A plain number of the given type kind at an address (enums as int); false otherwise.
        auto number_at = [&](std::ostringstream& value, const void* type, const unsigned char* at) {
            const int kind = type_kind(type);
            if (kind == 0x02) value << (*at ? "true" : "false");
            else if (kind == 0x08 || kind == 0x09) value << *reinterpret_cast<const std::int32_t*>(at);
            else if (kind == 0x0a || kind == 0x0b) value << *reinterpret_cast<const std::int64_t*>(at);
            else if (kind == 0x11) {
                void* value_class = class_from_type(type);
                const char* value_name = value_class ? class_name(value_class) : "";
                if (value_class && class_is_enum(value_class)) value << *reinterpret_cast<const std::int32_t*>(at);
                else if (value_name && std::strcmp(value_name, "DateTime") == 0)
                    value << (*reinterpret_cast<const std::int64_t*>(at) & 0x3FFFFFFFFFFFFFFFLL);
                else return false;
            } else return false;
            return true;
        };
        // An object's instance fields up its class hierarchy, read by offset.
        auto fields_json = [&](void* object) {
            std::ostringstream out;
            out << "{\"class\":\"" << json_escape(class_name(model.object_class(object))) << '"';
            auto* base = static_cast<unsigned char*>(object);
            for (void* klass = model.object_class(object); klass; klass = class_parent(klass)) {
                const char* owner = class_name(klass);
                if (owner && std::strcmp(owner, "Object") == 0) break;
                void* iterator = nullptr;
                while (void* field = class_fields(klass, &iterator)) {
                    constexpr int kStatic = 0x10;
                    if (field_flags(field) & kStatic) continue;
                    const char* name = field_names(field);
                    const void* type = field_type(field);
                    const int kind = type_kind(type);
                    const std::size_t offset = field_offset(field);
                    if (offset == 0 || offset > 0x1000) continue;
                    unsigned char* at = base + offset;
                    std::ostringstream value;
                    bool have = true;
                    void* generic_class = kind == 0x15 ? class_from_type(type) : nullptr;
                    const bool generic_value = generic_class && class_is_valuetype(generic_class);
                    if (kind == 0x0e) {
                        std::string text = il2cpp_string_utf8(*reinterpret_cast<void**>(at));
                        if (text.size() > 120) text.resize(120);
                        value << '"' << json_escape(text) << '"';
                    } else if (generic_value) {
                        // Nullable<T>: its hasValue flag, then T when it has one; other structs are skipped.
                        const char* generic_name = class_name(generic_class);
                        void* has_field = class_field(generic_class, "hasValue");
                        void* value_field = class_field(generic_class, "value");
                        if (!generic_name || std::strncmp(generic_name, "Nullable", 8) != 0 || !has_field || !value_field) {
                            have = false;
                        } else if (!at[field_offset(has_field) - box_header]) {
                            value << "null";
                        } else {
                            std::ostringstream inner;
                            if (number_at(inner, field_type(value_field), at + field_offset(value_field) - box_header))
                                value << inner.str();
                            else value << "\"<value>\"";
                        }
                    } else if (kind == 0x12 || kind == 0x15 || kind == 0x1d || kind == 0x1c || kind == 0x14) {
                        void* reference = *reinterpret_cast<void**>(at);
                        if (reference) value << "\"<" << json_escape(class_name(model.object_class(reference))) << ">\"";
                        else value << "null";
                    } else {
                        have = number_at(value, type, at);
                    }
                    if (have) out << ",\"" << json_escape(name) << "\":" << value.str();
                }
            }
            out << '}';
            return out.str();
        };
        void* queue = model.get<void*>(app, "CmdQueue");
        if (!queue) throw std::runtime_error("no_cmd_queue");
        output << ",\"queue\":" << fields_json(queue);
        stage = "_current";
        void* current = model.has_field(queue, "_current") ? model.get<void*>(queue, "_current") : nullptr;
        output << ",\"current\":" << (current ? fields_json(current) : std::string("null"));
        if (current && model.has_field(current, "_state")) {
            void* state = model.get<void*>(current, "_state");
            if (state) output << ",\"currentState\":" << fields_json(state);
        }
        stage = "_pending";
        output << ",\"pending\":[";
        void* pending = model.has_field(queue, "_pending") ? model.get<void*>(queue, "_pending") : nullptr;
        if (pending && model.has_field(pending, "_array")) {
            void* array = model.get<void*>(pending, "_array");
            const int head = model.get<int>(pending, "_head");
            const int size = model.get<int>(pending, "_size");
            const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
            const auto length = array ? static_cast<int>(model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(array)) : 0;
            for (int index = 0; index < size && index < 50 && length > 0; ++index) {
                void* item = *reinterpret_cast<void**>(static_cast<unsigned char*>(array) + header +
                                                       ((head + index) % length) * sizeof(void*));
                output << (index ? "," : "") << (item ? fields_json(item) : std::string("null"));
            }
        }
        output << ']';
        // The battle view's finish command: the request that sends a battle's result. When it
        // fails, the game's error box offers 再次尝试 (its ManualRetry) and 重新登录; once the box
        // is gone the command is never sent again and the battle screen waits for it.
        stage = "battleView";
        void* view = nullptr;
        for (void* context : probe_view_contexts(model, roots)) {
            if (context && std::strcmp(class_name(model.object_class(context)), "ClientBattleViewContext") == 0) {
                view = context;
                break;
            }
        }
        void* command = nullptr;
        bool failed = false;
        if (view) {
            output << ",\"battleView\":{\"validationInProgress\":"
                   << (model.has_field(view, "_validationInProgress") && model.get<bool>(view, "_validationInProgress") ? "true" : "false");
            command = model.has_field(view, "_validationCommand") ? model.get<void*>(view, "_validationCommand") : nullptr;
            if (command) {
                output << ",\"command\":" << fields_json(command);
                void* state = model.has_field(command, "_state") ? model.get<void*>(command, "_state") : nullptr;
                if (state) output << ",\"commandState\":" << fields_json(state);
                // A failed send: the command's state is Error (12), Finished (13) or ManualAbort (15)
                // while its CmdStatus is not Success (11). Pending/running/retrying states are left alone.
                const int status = model.has_field(command, "_status") ? model.get<int>(command, "_status") : -1;
                const int state_type = state && model.has_field(state, "_state") ? model.get<int>(state, "_state") : -1;
                failed = status != 11 && (state_type == 12 || state_type == 13 || state_type == 15);
                output << ",\"cmdStatus\":" << status << ",\"cmdState\":" << state_type
                       << ",\"failed\":" << (failed ? "true" : "false");
            }
            output << '}';
        }
        if (retry) {
            stage = resend_now ? "ExecuteBattleFinishCmd" : village_now ? "Village" : "ManualRetry";
            const char* outcome = !view ? "no_battle_view" : !command ? "no_command" : !failed ? "not_failed"
                : resend_now ? "resent" : village_now ? "village" : !retry_now ? "would_retry" : "retried";
            const bool act = view && command && failed;
            if (retry_now && act) model.call(command, "ManualRetry");
            if (resend_now && act) model.call(view, "ExecuteBattleFinishCmd");
            if (village_now && act) {
                void* error_state = model.klass_anywhere("Client.ViewModel.Contextes.Generic.MessageBox.State", "ErrorState");
                model.invoke(model.method(error_state, "Village", 0), nullptr);
            }
            output << ",\"retry\":\"" << outcome << '"';
        }
        output << ",\"status\":\"captured\"}";
    } catch (const std::exception& error) {
        output.str("");
        output << "{\"schema\":1,\"type\":\"net_state\",\"nonce\":" << request.nonce
               << ",\"status\":\"unavailable\",\"reason\":\"" << json_escape(stage + ": " + error.what()) << "\"}";
    }
    publish_shared_json(g_shared_state->team_data, output.str());
}

// The values of a List<int> (or of an int-sized enum).
std::vector<int> managed_ints(const ManagedRuntime& model, void* list, std::size_t limit = 64) {
    std::vector<int> result;
    if (!list || !model.has_field(list, "_items")) return result;
    void* array = model.get<void*>(list, "_items");
    const int size = model.get<int>(list, "_size");
    if (!array || size <= 0) return result;
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    const auto length = static_cast<std::size_t>(model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(array));
    for (std::size_t index = 0; index < static_cast<std::size_t>(size) && index < length && index < limit; ++index)
        result.push_back(*reinterpret_cast<int*>(static_cast<unsigned char*>(array) + header + index * sizeof(int)));
    return result;
}

void* arena_wrapper(const ManagedRuntime& model, void* user, int mode) {
    return model.call(user, mode == kArenaClassic ? "get_Arena" : "get_Arena3x3");
}

std::vector<void*> arena_opponents(const ManagedRuntime& model, void* arena, int mode) {
    return managed_items(model, model.call(arena, mode == kArenaClassic ? "GetOpponents" : "get_Opponents"), 64);
}

// ---------------------------------------------------------------------------
// The arena screens as the player sees them. The views bind each button to a
// command a context registers by name (Context.TryGetCommand); pressing one runs
// exactly what a click runs. A screen counts while its context is enabled.
// ---------------------------------------------------------------------------
constexpr int kViewArenaDialog = 1051;     // ViewKey.ArenaDialog
constexpr int kViewArena3x3Dialog = 1107;  // ViewKey.Arena3x3Dialog
constexpr int kViewPortalDialog = 1035;    // ViewKey.PortalDialog
constexpr int kViewVillage = 1032;         // ViewKey.Village (the routing adds its HUD, the default child)

bool context_enabled(const ManagedRuntime& model, void* context) {
    void* value = context ? model.call(context, "get_Enabled") : nullptr;
    return value && model.unbox<bool>(value);
}

// The newest instance of a tracked screen while it shows, else null.
void* ui_screen(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots, int kind) {
    void* context = capture_root_target(g_ui_roots[kind].load(std::memory_order_acquire));
    if (!context || !roots.keep(context)) return nullptr;
    return context_enabled(model, context) ? context : nullptr;
}

// Milliseconds since that screen was last enabled (0 when never).
unsigned long long ui_screen_age(int kind) {
    const std::uint64_t at = g_ui_enabled_at[kind].load(std::memory_order_acquire);
    return at ? GetTickCount64() - at : 0;
}

long long property_int(const ManagedRuntime& model, void* owner, const char* field) {
    void* property = owner ? model.get<void*>(owner, field) : nullptr;
    void* value = property ? model.call(property, "get_Value") : nullptr;
    return value ? model.unbox<int>(value) : -1;
}

bool property_bool(const ManagedRuntime& model, void* owner, const char* field) {
    void* property = owner ? model.get<void*>(owner, field) : nullptr;
    void* value = property ? model.call(property, "get_Value") : nullptr;
    return value && model.unbox<bool>(value);
}

// A click the view hands to the context's own handler instead of a command (the
// village's buildings are clicked in the 3D scene; a shard tile calls its OnClick):
// the handler method itself, the code the click runs. Only for those screens.
bool press_handler(const ManagedRuntime& model, void* context, const char* name) {
    if (!context) return false;
    void* klass = model.object_class(context);
    void* handler = model.api<void* (*)(void*, const char*, int)>("il2cpp_class_get_method_from_name")(klass, name, 0);
    if (!handler) return false;
    ScopedInternalAction internal;
    model.invoke(handler, context);
    return true;
}

// Presses a button: invokes the command its view is bound to.
bool press_command(const ManagedRuntime& model, void* context, const char* name) {
    if (!context || !g_api.string_new) return false;
    void* key = g_api.string_new(name);
    void* command = nullptr;
    void* found = model.invoke(model.method(model.object_class(context), "TryGetCommand", 2), context, {key, &command});
    if (!found || !model.unbox<bool>(found) || !command) return false;
    ScopedInternalAction internal;
    model.invoke(model.method(model.object_class(command), "Invoke", 0), command);
    return true;
}

// Classic Arena's battle tab (ArenaDialogContext._battle); Tag Team Arena's list
// is tracked as its battle tab itself.
void* arena_battle_tab(const ManagedRuntime& model, void* list, int mode) {
    if (mode != kArenaClassic) return list;
    void* property = model.get<void*>(list, "_battle");
    return property ? model.call(property, "get_Value") : nullptr;
}

// The list entry of one opponent (CurrentOpponentContext / Arena3x3BattleOpponentItemContext).
void* arena_list_item(const ManagedRuntime& model, void* list, int mode, long long opponent_id) {
    void* tab = arena_battle_tab(model, list, mode);
    void* entries = tab ? model.get<void*>(tab, "_opponents") : nullptr;
    void* items = entries ? model.get<void*>(entries, "_list") : nullptr;
    for (void* item : managed_items(model, items, 64)) {
        void* opponent = item ? model.get<void*>(item, mode == kArenaClassic ? "_opponent" : "_arenaOpponent") : nullptr;
        if (opponent && model.get<long long>(opponent, "UserId") == opponent_id) return item;
    }
    return nullptr;
}

// Where the player is: which arena screens show, Classic Arena's result page
// (DialogState 0 the battle, 1 the points), and how long each has shown.
std::string arena_screen_json(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots, int mode) {
    const int list_kind = mode == kArenaClassic ? kUiArenaList : kUiTagList;
    const int result_kind = mode == kArenaClassic ? kUiArenaResult : kUiTagResult;
    void* list = ui_screen(model, roots, list_kind);
    void* tab = list ? arena_battle_tab(model, list, mode) : nullptr;
    void* result = ui_screen(model, roots, result_kind);
    void* reward = mode == kArenaTag ? ui_screen(model, roots, kUiTagReward) : nullptr;
    void* selection = capture_root_target(g_arena_selection_root.load(std::memory_order_acquire));
    const bool choosing = selection && roots.keep(selection) && g_arena_selection_mode.load(std::memory_order_acquire) == mode &&
        object_has_class_name(selection, arena_dialog_class(mode)) && context_enabled(model, selection);
    // The result as its screen shows it (1 won, 0 lost or drawn, -1 no result screen):
    // Classic Arena's BattleResultType (1 Victory, 2 Defeat, 3 Draw), Tag Team Arena's
    // reward screen (IsBattleWon) or result screen (SummaryDefeat). A quick battle
    // shows its result before the opponent list has it.
    int won = -1;
    if (result && mode == kArenaClassic) {
        const long long type = property_int(model, result, "_battleResultType");
        won = type == 1 ? 1 : type == 2 || type == 3 ? 0 : -1;
    } else if (reward) {
        won = property_bool(model, reward, "_isBattleWon") ? 1 : 0;
    } else if (result) {
        won = property_bool(model, result, "_summaryDefeat") ? 0 : 1;
    }
    std::ostringstream out;
    out << "{\"list\":" << (list ? "true" : "false")
        << ",\"listLoading\":" << (mode == kArenaClassic && tab && property_bool(model, tab, "_isLoading") ? "true" : "false")
        << ",\"listMs\":" << (list ? ui_screen_age(list_kind) : 0)
        << ",\"result\":" << (result ? "true" : "false")
        << ",\"resultPage\":" << (result && mode == kArenaClassic ? property_int(model, result, "_dialogState") : 0)
        << ",\"resultMs\":" << (result ? ui_screen_age(result_kind) : 0)
        << ",\"reward\":" << (reward ? "true" : "false")
        << ",\"rewardMs\":" << (reward ? ui_screen_age(kUiTagReward) : 0)
        << ",\"resultWon\":" << won
        << ",\"selection\":" << (choosing ? "true" : "false") << '}';
    return out.str();
}

std::vector<void*> arena_opponent_teams(const ManagedRuntime& model, void* opponent, int mode) {
    if (mode == kArenaClassic) return {model.get<void*>(opponent, "TeamSetup")};
    return managed_items(model, model.get<void*>(opponent, "MultiTeamSetup"), 8);
}

// The opponent's team power as the arena list shows it: its team's CombatPower, for Tag
// Team Arena the three teams' sum (CurrentOpponentContext.Set,
// Arena3x3BattleOpponentItemContext.Set). ArenaOpponent.TotalPower is the whole account's.
long long arena_opponent_power(const ManagedRuntime& model, void* opponent, int mode) {
    long long power = 0;
    for (void* team : arena_opponent_teams(model, opponent, mode))
        if (team) power += model.get<int>(team, "CombatPower");
    return power;
}

// Our team power as the team selection shows it: the squad's TeamPower, for Tag Team Arena
// the three squads' sum. 0 while the dialog has not computed it.
long long arena_team_power(const ManagedRuntime& model, void* context, int mode) {
    std::vector<void*> squads;
    if (mode == kArenaClassic) {
        squads.push_back(model.get<void*>(context, "MySquad"));
    } else {
        void* user_squads = model.get<void*>(context, "_userSquads");
        void* list = user_squads ? model.get<void*>(user_squads, "_heroesSquads") : nullptr;
        squads = managed_items(model, list ? model.get<void*>(list, "_list") : nullptr, 8);
    }
    long long power = 0;
    for (void* squad : squads)
        if (squad) power += model.get<int>(squad, "<TeamPower>k__BackingField");
    return power;
}

std::string arena_opponent_json(const ManagedRuntime& model, void* opponent, void* arena, int mode) {
    const std::vector<void*> teams = arena_opponent_teams(model, opponent, mode);
    std::ostringstream out;
    out << "{\"id\":" << model.get<long long>(opponent, "UserId") << ",\"status\":" << model.get<int>(opponent, "Status")
        << ",\"teams\":[";
    for (std::size_t index = 0; index < teams.size(); ++index) {
        void* team = teams[index];
        const std::size_t heroes = team ? managed_items(model, model.get<void*>(team, "HeroSlotSetups"), 16).size() : 0;
        out << (index ? "," : "") << heroes;
    }
    out << "],\"multi\":[";
    const std::vector<int> multi = managed_ints(model, model.get<void*>(opponent, "MultiStatus"), 8);
    for (std::size_t index = 0; index < multi.size(); ++index) out << (index ? "," : "") << multi[index];
    out << "],\"power\":" << arena_opponent_power(model, opponent, mode);
    if (mode == kArenaClassic) {
        void* cooldown = model.call(arena, "IsOpponentOnCooldown", {opponent});
        out << ",\"cooldown\":" << (cooldown && model.unbox<bool>(cooldown) ? "true" : "false");
    }
    out << '}';
    return out.str();
}

// Why the game would not let this opponent be fought now ("" when it would):
// the checks of the list's own Start button.
std::string arena_refusal(const ManagedRuntime& model, void* arena, int mode, void* opponent) {
    if (opponent && model.get<int>(opponent, "Status") == kOpponentWon) return "already_won";
    void* defence = model.call(arena, mode == kArenaClassic ? "HasDefence" : "get_HasDefence");
    if (!defence || !model.unbox<bool>(defence)) return "no_defence";
    if (mode == kArenaClassic) {
        void* cooldown = opponent ? model.call(arena, "IsOpponentOnCooldown", {opponent}) : nullptr;
        if (cooldown && model.unbox<bool>(cooldown)) return "opponent_cooldown";
        // Platinum ranking stage not yet confirmed by a Platinum player: the game asks the
        // player first (CurrentOpponentContext.NeedToOpenPointStopConfirmOverlay).
        constexpr int kLeaguePlatinum = 30;  // ArenaLeagueId.Platinum
        void* stop = model.get<void*>(arena, "PlatinumLeaguePointStop");
        void* active = stop ? model.call(stop, "get_IsActive") : nullptr;
        if (active && model.unbox<bool>(active)) {
            void* confirmed = model.call(stop, "get_ConfirmedPointStop");
            void* league = model.call(arena, "get_League");
            if (!(confirmed && model.unbox<bool>(confirmed)) && league && model.unbox<int>(league) == kLeaguePlatinum)
                return "point_stop";
        }
    } else {
        void* league = model.get<void*>(arena, "League");
        void* recalculating = league ? model.call(league, "Recalculating") : nullptr;
        if (recalculating && model.unbox<bool>(recalculating)) return "league_recalculating";
    }
    return {};
}

void capture_arena_state(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int mode = request.count >= 1 ? request.hero_ids[0] : 0;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"arena_state\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"mode\":" << mode;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if (mode != kArenaClassic && mode != kArenaTag) return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";  // named in the reason when the game throws
    std::ostringstream opponents;
    int count = 0;
    try {
        output << battle_activity_json(read_battle_activity(model));
        step = "screen";
        output << ",\"screen\":" << arena_screen_json(model, roots, mode);
        step = "user";
        void* user = nullptr;
        ScopedUserReadGuard guard{user};
        if (!g_app_model_read_user_method ||
            !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
            !user)
            return finish("unavailable", "user_unavailable");
        step = "arena";
        void* arena = arena_wrapper(model, user, mode);
        if (!arena) return finish("unavailable", "arena_unavailable");
        output << ",\"refusal\":\"" << json_escape(arena_refusal(model, arena, mode, nullptr)) << '"';
        void* refresh = model.call(arena, mode == kArenaClassic ? "GetFreeRefreshTimeLeft" : "FreeRefreshTimeLeft");
        const long long ticks = refresh ? model.unbox<long long>(refresh) : 0;  // TimeSpan
        output << ",\"freeRefreshSeconds\":" << (ticks > 0 ? (ticks + 9999999) / 10000000 : 0);
        if (mode == kArenaTag) {
            void* current = model.call(arena, "get_CurrentOpponent");
            output << ",\"currentOpponent\":" << (current ? model.get<long long>(current, "UserId") : 0);
        }
        step = "tokens";
        void* account = model.call(user, "get_Account");
        int token = mode == kArenaClassic ? kResourceArenaToken : kResourceArena3x3Token;
        void* tokens = account ? model.call(account, "ResourceCount", {&token}) : nullptr;
        output << ",\"tokens\":" << (tokens ? static_cast<long long>(model.unbox<double>(tokens)) : -1);
        step = "opponents";
        for (void* opponent : arena_opponents(model, arena, mode)) {
            if (opponent) opponents << (count++ ? "," : "") << arena_opponent_json(model, opponent, arena, mode);
        }
    } catch (const std::exception& error) {
        return finish("unavailable", std::string(step) + ": " + error.what());
    }
    output << ",\"opponents\":[" << opponents.str() << ']';
    finish("captured", "");
}

void open_arena_selection(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int mode = request.count >= 1 ? request.hero_ids[0] : 0;
    const long long opponent_id = arena_opponent_id(request);
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"arena_open\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"mode\":" << mode << ",\"opponent\":" << opponent_id;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if ((mode != kArenaClassic && mode != kArenaTag) || opponent_id <= 0) return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        step = "list";
        // The opponent's own Start button on the arena list the player sees, never a
        // team selection opened from elsewhere.
        void* list = ui_screen(model, roots, mode == kArenaClassic ? kUiArenaList : kUiTagList);
        if (!list) return finish("rejected", "list_not_open");
        void* item = arena_list_item(model, list, mode, opponent_id);
        if (!item || !roots.keep(item)) return finish("rejected", "opponent_gone");
        void* opponent = model.get<void*>(item, mode == kArenaClassic ? "_opponent" : "_arenaOpponent");
        if (!opponent) return finish("rejected", "opponent_gone");
        step = "checks";
        {
            void* user = nullptr;
            ScopedUserReadGuard guard{user};
            if (!g_app_model_read_user_method ||
                !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
                !user)
                return finish("unavailable", "user_unavailable");
            void* arena = arena_wrapper(model, user, mode);
            if (!arena) return finish("unavailable", "arena_unavailable");
            const std::string refusal = arena_refusal(model, arena, mode, opponent);
            if (!refusal.empty()) return finish("rejected", refusal);
        }
        if (mode == kArenaClassic && !property_bool(model, item, "_playable")) return finish("rejected", "not_playable");
        step = "press";
        g_arena_open_generation.store(g_arena_selection_generation.load(std::memory_order_acquire),
                                      std::memory_order_release);
        // CurrentOpponentContext "OnStartClick" / Arena3x3BattleOpponentItemContext
        // "StartBattle": the commands the two lists' Start buttons are bound to.
        if (!press_command(model, item, mode == kArenaClassic ? "OnStartClick" : "StartBattle"))
            return finish("unavailable", "no_start_command");
        diagnostic("arena_opponent_start_pressed mode=" + std::to_string(mode));
        finish("opened", "");
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

void start_arena_battle(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int mode = request.count >= 1 ? request.hero_ids[0] : 0;
    const long long opponent_id = arena_opponent_id(request);
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"arena_start\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"mode\":" << mode << ",\"opponent\":" << opponent_id;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if ((mode != kArenaClassic && mode != kArenaTag) || opponent_id <= 0) return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        step = "dialog";
        // Only the dialog this request's open produced: a newer OnEnabled than the open.
        if (g_arena_selection_generation.load(std::memory_order_acquire) <=
            g_arena_open_generation.load(std::memory_order_acquire))
            return finish("waiting", "selection_not_open");
        void* context = capture_root_target(g_arena_selection_root.load(std::memory_order_acquire));
        if (!context || !roots.keep(context)) return finish("waiting", "selection_not_open");
        if (g_arena_selection_mode.load(std::memory_order_acquire) != mode ||
            !object_has_class_name(context, arena_dialog_class(mode)))
            return finish("rejected", "other_dialog");
        void* state = model.get<void*>(context, "<CurrentState>k__BackingField");
        void* opponent = mode == kArenaClassic ? (state ? model.get<void*>(state, "Opponent") : nullptr) : state;
        if (!opponent || model.get<long long>(opponent, "UserId") != opponent_id)
            return finish("rejected", "other_opponent");
        step = "team";
        void* heroes = model.call(context, "HeroesForBattle");
        std::vector<int> hero_ids;
        if (heroes) {
            const auto length = model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(heroes);
            const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
            for (std::uintptr_t index = 0; index < length && index < 16; ++index) {
                const int hero = *reinterpret_cast<int*>(static_cast<unsigned char*>(heroes) + header + index * sizeof(int));
                if (hero > 0) hero_ids.push_back(hero);
            }
        }
        output << ",\"heroIds\":[";
        for (std::size_t index = 0; index < hero_ids.size(); ++index) output << (index ? "," : "") << hero_ids[index];
        output << ']';
        if (hero_ids.empty()) return finish("rejected", "no_team");
        if (mode == kArenaTag) {
            // Three teams, each with a champion (the dialog's own Start checks the same).
            void* squads = model.get<void*>(context, "_userSquads");
            void* filled = squads ? model.call(squads, "EachSquadNotEmpty") : nullptr;
            if (!filled || !model.unbox<bool>(filled)) return finish("rejected", "team_incomplete");
        }
        step = "power";
        // ids[3] == 2: the rule "skip opponents stronger than our team", by the powers the
        // arena list and the team selection show. A stronger opponent is not fought: the
        // dialog closes as its back button does (DialogContext.Close: Routing.OpenPrevious).
        const bool skip_stronger = request.count >= 4 && request.hero_ids[3] == 2;
        const long long our_power = arena_team_power(model, context, mode);
        const long long their_power = arena_opponent_power(model, opponent, mode);
        output << ",\"ourPower\":" << our_power << ",\"opponentPower\":" << their_power;
        if (skip_stronger && our_power <= 0) return finish("waiting", "power_pending");
        if (skip_stronger && their_power > our_power) {
            {
                ScopedInternalAction internal;
                model.invoke(model.method(model.object_class(context), "Close", 0), context);
            }
            return finish("rejected", "opponent_stronger");
        }
        step = "auto_battle";
        // Arena battles can be fought by hand: the dialog's auto battle must be ticked.
        void* checkbox = model.get<void*>(context, "_autoBattleCheckbox");
        void* ticked = checkbox ? model.call(checkbox, "get_AutoBattleSelected") : nullptr;
        const bool auto_battle = ticked && model.unbox<bool>(ticked);
        bool quick = false;
        if (mode == kArenaTag) {
            void* quick_box = model.get<void*>(context, "_quickBattleCheckbox");
            void* active = quick_box ? model.call(quick_box, "get_Active") : nullptr;
            quick = active && model.unbox<bool>(active);
        }
        step = "price";
        void* price = model.call(context, "get_StartPrice");
        int affordable = 0;
        bool gems = false, quick_explained = true;
        std::string refusal;
        {
            void* user = nullptr;
            ScopedUserReadGuard guard{user};
            if (!g_app_model_read_user_method ||
                !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
                !user)
                return finish("unavailable", "user_unavailable");
            step = "affordable";
            void* account = model.call(user, "get_Account");
            if (account && price) {
                affordable = 100;
                for (const auto& [type, slot] : dictionary_slots(model, model.get<void*>(price, "RawValues"), 64)) {
                    const double need = *reinterpret_cast<double*>(slot);
                    if (need <= 0) continue;
                    if (type == kResourceGem) gems = true;
                    int resource = type;
                    void* have = model.call(account, "ResourceCount", {&resource});
                    const double amount = have ? model.unbox<double>(have) : 0.0;
                    affordable = std::min(affordable, amount > 0 ? static_cast<int>(amount / need) : 0);
                }
            }
            step = "account_checks";
            void* arena = arena_wrapper(model, user, mode);
            if (!arena) return finish("unavailable", "arena_unavailable");
            refusal = arena_refusal(model, arena, mode, opponent);
            if (mode == kArenaTag && quick) {
                // The first quick battle opens the game's explanation instead of starting.
                void* explained = model.call(arena, "get_QuickBattleDontExplainConfirmed");
                quick_explained = explained && model.unbox<bool>(explained);
            }
        }
        output << ",\"affordable\":" << affordable;
        if (gems) return finish("rejected", "price_needs_gems");
        if (!refusal.empty()) return finish("rejected", refusal);
        if (!auto_battle) return finish("rejected", "auto_battle_off");
        if (!quick_explained) return finish("rejected", "quick_battle_confirm");
        if (affordable < 1) return finish("rejected", "not_enough_tokens");
        if (!property_bool(model, context, "BattleButtonEnabled")) return finish("rejected", "start_disabled");
        step = "start";
        // The dialog's Start button (command "StartBattle"), pressed only after the
        // checks above: with the tokens there, its refill offer never shows.
        if (!press_command(model, context, "StartBattle")) return finish("unavailable", "no_start_command");
        diagnostic("arena_battle_started mode=" + std::to_string(mode) + " heroes=" + std::to_string(hero_ids.size()));
        finish("submitted", "");
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

// 14 arena_ui: the screens around the arena list, one step at a time as a player
// moves through them. ids[0] the arena, ids[1] the step:
//   1 continue  the result screen's own button: Classic Arena's Continue (first the
//               points page, then back to the list), Tag Team Arena's close on its
//               result screen and then on its reward screen
//   2 list      open the arena's list as the arena map's entry does
//               (ArenaMapItemContext.OnClick: Routing.Open(ArenaDialog | Arena3x3Dialog))
void arena_ui_step(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int mode = request.count >= 1 ? request.hero_ids[0] : 0;
    const int action = request.count >= 2 ? request.hero_ids[1] : 0;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"arena_ui\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"mode\":" << mode << ",\"action\":" << action;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if ((mode != kArenaClassic && mode != kArenaTag) || action < 1 || action > 3) return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        if (action == 1) {
            step = "continue";
            void* reward = mode == kArenaTag ? ui_screen(model, roots, kUiTagReward) : nullptr;
            void* result = reward ? nullptr : ui_screen(model, roots, mode == kArenaClassic ? kUiArenaResult : kUiTagResult);
            if (!reward && !result) return finish("rejected", "no_result");
            const char* command = mode == kArenaClassic ? "OnContinueClick" : "Close";
            if (!press_command(model, reward ? reward : result, command)) return finish("unavailable", "no_continue_command");
            diagnostic(std::string("arena_result_continue mode=") + std::to_string(mode) + (reward ? " reward" : " result"));
            return finish("pressed", "");
        }
        if (action == 3) {
            // The list's own refresh button, as a player taps it, and only while the list
            // offers it free (a paid refresh costs gems): the button's free flag and the
            // free refresh command's own test (static IsFree) must both say so.
            step = "refresh";
            void* list = ui_screen(model, roots, mode == kArenaClassic ? kUiArenaList : kUiTagList);
            if (!list) return finish("rejected", "list_not_open");
            void* tab = arena_battle_tab(model, list, mode);
            if (!tab || !roots.keep(tab)) return finish("unavailable", "no_battle_tab");
            if (!property_bool(model, tab, "_freeRefreshAvailable")) return finish("rejected", "not_free");
            void* command_class = model.klass_anywhere("Client.Model.Gameplay.Battle.Commands",
                                                       mode == kArenaClassic ? "FreeRefreshArenaOpponentsCmd"
                                                                             : "FreeRefreshArena3x3OpponentsCmd");
            {
                void* user = nullptr;
                ScopedUserReadGuard guard{user};
                if (!g_app_model_read_user_method ||
                    !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
                    !user)
                    return finish("unavailable", "user_unavailable");
                void* arena = arena_wrapper(model, user, mode);
                if (!arena) return finish("unavailable", "arena_unavailable");
                void* due = model.invoke(model.method(command_class, "IsFree", 1), nullptr, {arena});
                if (!due || !model.unbox<bool>(due)) return finish("rejected", "not_free");
            }
            const char* handler = mode == kArenaClassic ? "OnRefreshClick" : "RefreshClick";
            if (!press_command(model, tab, handler) && !press_handler(model, tab, handler))
                return finish("unavailable", std::string("no_handler_") + handler);
            diagnostic("arena_refresh_pressed mode=" + std::to_string(mode));
            return finish("pressed", "");
        }
        step = "list";
        if (ui_screen(model, roots, mode == kArenaClassic ? kUiArenaList : kUiTagList)) return finish("opened", "already_open");
        void* view_model = model.klass_anywhere("Client.ViewModel", "AppViewModel");
        void* routing = model.invoke(model.method(view_model, "get_Routing", 0), nullptr);
        if (!routing) return finish("unavailable", "routing_unavailable");
        int key = mode == kArenaClassic ? kViewArenaDialog : kViewArena3x3Dialog;
        {
            ScopedInternalAction internal;
            model.invoke(model.method(model.object_class(routing), "Open", 2), routing, {&key, nullptr});
        }
        diagnostic("arena_list_open mode=" + std::to_string(mode));
        finish("opened", "");
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

// ---------------------------------------------------------------------------
// Moving through the game's screens one button at a time, as a player does:
// the village's Battle button, the battle menu, the arena map, the dungeon and
// campaign maps, a region's stage list, a result screen's buttons.
//   15 ui_state  which tracked screens show (and for how long), the stage list
//                that shows, the maps' difficulty, whether a PvE result screen's
//                buttons are still blocked by its animations
//   16 ui_press  ids[0] the button, ids[1] its argument (see kUiPress*)
// ---------------------------------------------------------------------------
constexpr int kUiPressVillageBattle = 1;   // village HUD: Battle (BattleMapButtonContext "WorldMapClick")
constexpr int kUiPressMenuCampaign = 2;    // battle menu: Campaign ("OnClick")
constexpr int kUiPressMenuDungeons = 3;    // battle menu: Dungeons ("OnClick")
constexpr int kUiPressMenuArena = 4;       // battle menu: Arena ("OnClick")
constexpr int kUiPressArenaEntry = 5;      // arena map: Classic (1) or Tag Team (2) ("OnClick")
constexpr int kUiPressDungeonRegion = 6;   // dungeon map: the dungeon of region ids[1] ("OnClick")
constexpr int kUiPressCampaignRegion = 7;  // campaign map: the region ids[1] ("OnClick")
constexpr int kUiPressStage = 8;           // a stage list: the stage ids[1] ("OnClick": its team selection)
constexpr int kUiPressDifficulty = 9;      // the campaign map's or a dungeon's difficulty ids[1] (1 Normal .. 4)
constexpr int kUiPressPveRestart = 10;     // PvE result: Replay ("OnRestartPressed")
constexpr int kUiPressPveLobby = 11;       // PvE result: Village ("OnLobbyPressed")
constexpr int kUiPressPveWorld = 12;       // PvE result: Map ("OnWorldPressed")
constexpr int kUiPressClose = 13;          // the screen kind ids[1]: its back button ("Close")
constexpr int kUiPressVillageBuilding = 14;   // village: building ids[1] (1 Portal, 2 Market, 3 Tavern, 4 Forge)
constexpr int kUiPressShard = 15;             // portal: select the shard type ids[1] (ShardItemContext "OnClick")
constexpr int kUiPressSummonOne = 16;         // portal: summon one with the selected shard ids[1] ("SingleSummon")
constexpr int kUiPressMarketBuy = 17;         // market: buy the item ids[1] (MarketSlotContext "BuyItem")
constexpr int kUiPressConfirmMarketBuy = 18;  // the market's purchase question: its buy button
constexpr int kResourceSilver = 2;            // ResourceTypeId.Silver
constexpr int kUiPressMenuFactionWars = 19;   // battle menu: Faction Wars ("OnClick")
constexpr int kUiPressFwRegion = 20;          // Faction Wars map: the crypt of region ids[1] ("OnClick")
constexpr int kUiPressSummonLocation = 21;   // portal: summon to ids[1] (1 the roster, 2 the Vault): its switch
constexpr int kUiPressVaultConfirm = 22;     // the game's notice on summoning to the Vault: Continue
constexpr int kUiPressMarketHeroBuy = 23;    // a market champion's page: Get, for the market item ids[1]
constexpr int kUiPressHome = 24;             // straight to the village (the routing), from any screen
constexpr int kUiPressTavernTab = 25;        // the tavern: its tab ids[1] (TavernTabsType; 3 Ascend)
constexpr int kUiPressOpenMixer = 26;        // the tavern's Ascend tab: the potion mixer button
constexpr int kUiPressMixerRecipe = 27;      // the potion mixer: the ingredient potion ids[1] (ResourceTypeId; makes the next grade)
constexpr int kUiPressMix = 28;              // the potion mixer: Mix, one of the selected potion ids[1]
constexpr int kUiPressTavernHero = 29;       // the tavern's Level Up tab: champion ids[1] as the one to level
constexpr int kUiPressTavernBrew = 30;       // the tavern's Level Up tab: one XP brew ids[1] (BlackMarketItemId)
constexpr int kUiPressLevelUp = 31;          // the tavern's Level Up tab: Level Up, with one XP brew only
constexpr int kUiPressTavernDeselect = 32;   // the tavern: the chosen champion's slot, emptied
constexpr int kUiPressLevelUpDone = 33;      // the tavern: the level-up result, clicked away
constexpr int kUiPressArtifactOpen = 34;     // the Power Up screen of artifact ids[1] (0: the cheapest free piece)
constexpr int kUiPressArtifactPowerUp = 35;  // the Power Up screen: one upgrade attempt of artifact ids[1], for silver
constexpr int kUiPressArtifactSell = 36;     // the Power Up screen: Sell, for artifact ids[1], only a junk piece
constexpr int kUiPressConfirmSell = 37;      // the game's question on that sale: its sell button
constexpr int kUiPressAscendSlider = 38;     // the tavern's Ascend tab: its step slider to ids[1] (0 one step, 1 all)
constexpr int kUiPressAscend = 39;           // the tavern's Ascend tab: Ascend, the slider at ids[1] (0 one step, 1 all)
constexpr int kUiPressForgeSet = 40;         // the forge: the set ids[1] in its list
constexpr int kUiPressForgeRank = 41;        // the forge: the star range ids[1] (OutputRankVariationId 10, 20, 30)
constexpr int kUiPressForgeBoosterSlot = 42; // the forge: the booster slot of charm type ids[1] (opens its boosters)
constexpr int kUiPressForgeBooster = 43;     // the forge's boosters: booster ids[1] (BlackMarketItemId) put in
constexpr int kUiPressForgeBoosterOff = 44;  // the forge's boosters: booster ids[1] taken out
constexpr int kUiPressForgeCraft = 45;       // the forge: Craft, one piece of recipe ids[1] with ids[2] boosters
constexpr int kUiPressForgeBoostersBack = 46; // the forge's boosters: back to the sets
constexpr int kUiPressPrizeBuy = 47;         // the item window of a market item: Get, at exactly ids[1] silver
constexpr int kUiPressMixerOne = 48;         // the potion mixer: its slider from 0 to one mix of potion ids[1] (its +)
constexpr int kOpenEnergy = 49, kInboxEnergy = 50, kGemEnergy = 51, kCloseEnergy = 52;
constexpr int kPiecesAny = 0, kPiecesArtifacts = 1, kPiecesAccessories = 2, kPiecesJunk = 3;  // ARTIFACT_OPEN ids[2]
constexpr int kJunkMaxRank = 3;              // a piece the run may sell: never upgraded, at most 3 stars,
constexpr int kJunkMaxRarity = 3;            // at most Rare (ItemRarity), worn by no champion, in no preset
constexpr int kMixerPotions = 1;             // OrbsMixerOverlay RequestSource.Potion
constexpr int kTavernLevelUpTab = 0;         // TavernTabsType.LevelUp
constexpr int kTavernAscendTab = 3;          // TavernTabsType.Ascend
constexpr int kTavernItemHero = 1;           // ItemTypeId.Hero (the tavern list: champions and brews)
constexpr int kTavernItemBrew = 2;           // ItemTypeId.Bmi
constexpr int kSelectedAsMaterial = 1;       // DevelopmentItemSelectionType.AsMaterial
constexpr int kBrewFirst = 5501;             // BlackMarketItemId.HeroLevelUpItemMagic .. Force, Spirit, Void,
constexpr int kBrewLast = 5505;              // HeroLevelUpItemRandom (XP Brew); never 5506, the XP Barrel
constexpr int kViewArtifactPowerUp = 1048;   // ViewKey.ArtifactPowerUpOverlay
constexpr int kArtifactMaxLevel = 16;

const char* const kUiScreenNames[kUiScreens] = {
    "arenaList", "tagList", "arenaResult", "tagResult", "tagReward", "village", "battleMenu", "arenaMap",
    "dungeonMap", "dungeonStages", "campaignMap", "campaignHud", "campaignStages", "campaignResult",
    "dungeonResult", "ascendResult", "pveSelection", "dungeonHud", "tagDialog", "arenaHud",
    "villageMain", "portal", "market", "messageBox", "summonResult", "fwMap", "fwHud", "fwStages",
    "fwResult", "fwSelection", "shop", "tavern", "heroInfo", "vaultConfirm", "buySlots", "mixer",
    "artifactUpgrade", "forge", "forgeCraft", "prizeInfo", "towerMap", "towerHud", "towerSelection", "towerResult",
    "autoBattle", "backgroundStatus", "autoBattleRewards", "backgroundRewards"};

constexpr const char* kDungeonRegionFields[] = {
    "_hallOfMagicRegionItem", "_hallOfLightRegionItem", "_hallOfWindRegionItem", "_hallOfFireRegionItem",
    "_hallOfWaterRegionItem", "_dragonsLairRegionItem", "_fireGolemRegionItem", "_iceGolemRegionItem",
    "_spiderCaveRegionItem", "_minotaurCaveRegionItem", "_doubleAscendRegionItem", "_artifactAscendRegionItem",
    "_accessoryAscendRegionItem", "_eventDungeonRegionItem"};

// A delegate's method name (nullptr: none).
const char* delegate_method_name(const ManagedRuntime& model, void* call) {
    const MethodInfo* method = call && model.has_field(call, "method") ? model.get<const MethodInfo*>(call, "method") : nullptr;
    return method ? g_api.method_get_name(method) : nullptr;
}

// Whether a message box button's click runs code of the named method: its own lambda
// (e.g. <OnBuyItem>b__0), or the callback a shared question box was opened with (12.00:
// the sale question is ResourceUtils.OpenResourceConfirmationMessageBox, whose OK button
// runs <OpenResourceConfirmationMessageBox>b__1 and that one the callback it captured).
// The callback a shared question box's button runs (nullptr: none).
void* button_callback(const ManagedRuntime& model, void* button) {
    void* click = button && model.has_field(button, "_onClick") ? model.get<void*>(button, "_onClick") : nullptr;
    void* target = click && model.has_field(click, "m_target") ? model.get<void*>(click, "m_target") : nullptr;
    return target && model.has_field(target, "callback") ? model.get<void*>(target, "callback") : nullptr;
}

bool button_runs(const ManagedRuntime& model, void* button, const char* origin) {
    void* click = button && model.has_field(button, "_onClick") ? model.get<void*>(button, "_onClick") : nullptr;
    const char* name = delegate_method_name(model, click);
    if (!name) return false;
    if (std::strstr(name, origin)) return true;
    const char* inner = delegate_method_name(model, button_callback(model, button));
    return inner && std::strstr(inner, origin);
}

// 12.00: Sell on the Power Up screen goes through ArtifactExtensions.Sell, whose question box
// runs <SellConfirmationCallback>b__N of a closure holding the artifact (directly, or through
// CS$<>8__locals1). The sale's OK button and the artifact it sells; {nullptr, 0}: none, or more
// than one such button.
struct SaleQuestion { void* button = nullptr; int artifact = 0; };
SaleQuestion sale_question(const ManagedRuntime& model, void* box) {
    SaleQuestion found;
    int matching = 0;
    void* entries = box ? model.get<void*>(box, "_buttons") : nullptr;
    for (void* button : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 8)) {
        void* callback = button_callback(model, button);
        const char* name = delegate_method_name(model, callback);
        if (!name || !std::strstr(name, "SellConfirmationCallback")) continue;
        ++matching;
        void* closure = model.has_field(callback, "m_target") ? model.get<void*>(callback, "m_target") : nullptr;
        if (closure && !model.has_field(closure, "artifact") && model.has_field(closure, "CS$<>8__locals1"))
            closure = model.get<void*>(closure, "CS$<>8__locals1");
        void* artifact = closure && model.has_field(closure, "artifact") ? model.get<void*>(closure, "artifact") : nullptr;
        found = {button, artifact && model.has_field(artifact, "_id") ? model.get<int>(artifact, "_id") : 0};
    }
    return matching == 1 && found.artifact > 0 ? found : SaleQuestion{};
}

// A message box's button whose click runs code of the named method: the question that
// code asked, never another.
void* message_box_button(const ManagedRuntime& model, void* box, const char* origin) {
    void* entries = box ? model.get<void*>(box, "_buttons") : nullptr;
    for (void* button : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 8))
        if (button_runs(model, button, origin)) return button;
    return nullptr;
}

// A market item's price by currency (MagicShopItem.Price.RawValues).
struct ShopPrice { double silver = 0, gems = 0, other = 0; };
ShopPrice shop_item_price(const ManagedRuntime& model, void* item) {
    ShopPrice price;
    void* resources = item ? model.get<void*>(item, "Price") : nullptr;
    if (!resources) return price;
    for (const auto& [type, value] : dictionary_slots(model, model.get<void*>(resources, "RawValues"), 16)) {
        const double amount = *reinterpret_cast<double*>(value);
        (type == kResourceSilver ? price.silver : type == kResourceGem ? price.gems : price.other) += amount;
    }
    return price;
}

// A Resources value as {"type":amount,...}, and its first type (0: none).
std::string resources_json(const ManagedRuntime& model, void* resources) {
    std::ostringstream out;
    out << '{';
    int count = 0;
    if (resources)
        for (const auto& [type, value] : dictionary_slots(model, model.get<void*>(resources, "RawValues"), 16))
            out << (count++ ? "," : "") << '"' << type << "\":" << static_cast<long long>(*reinterpret_cast<double*>(value));
    out << '}';
    return out.str();
}

int resources_first(const ManagedRuntime& model, void* resources) {
    if (resources)
        for (const auto& [type, value] : dictionary_slots(model, model.get<void*>(resources, "RawValues"), 16))
            return type;
    return 0;
}

// The potion mixer's request source (1 potions; 2, 3 the artifact mixers), -1 unread.
int mixer_source(const ManagedRuntime& model, void* mixer) {
    if (!mixer || !model.has_field(mixer, "<CurrentState>k__BackingField")) return -1;
    void* state = model.get<void*>(mixer, "<CurrentState>k__BackingField");
    return state ? model.get<int>(state, "RequestSource") : -1;
}

// The account (UserReadGuard) for one read, released when it ends; user is null when the game has
// none. Never kept across a press: the game's own commands write to the account.
struct AccountRead {
    void* user = nullptr;
    ScopedUserReadGuard guard{user};
    AccountRead() {
        if (!g_app_model_read_user_method ||
            !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user))
            user = nullptr;
    }
    AccountRead(const AccountRead&) = delete;
    AccountRead& operator=(const AccountRead&) = delete;
};

// The account's amount of a resource (UserAccount.Resources), -1 when unread.
long long account_resource(const ManagedRuntime& model, void* user, int type) {
    void* account = user ? model.call(user, "get_Account") : nullptr;
    void* data = account ? model.get<void*>(account, "AccountData") : nullptr;
    void* resources = data ? model.get<void*>(data, "Resources") : nullptr;
    if (!resources) return -1;
    // Every resource the account ever had (potions, forge materials, keys...): well over 64 on a
    // grown account, and a dictionary over the limit reads as empty (0 silver, 0 materials, 2026-12-11).
    for (const auto& [kind, value] : dictionary_slots(model, model.get<void*>(resources, "RawValues"), 8192))
        if (kind == type) return static_cast<long long>(*reinterpret_cast<double*>(value));
    return 0;
}

// A champion's affinity (HeroType.DefaultElement: 1 Magic, 2 Force, 3 Spirit, 4 Void), 0 unread.
int hero_element(const ManagedRuntime& model, void* hero) {
    void* type = hero ? model.call(hero, "get_Type") : nullptr;
    void* element = type ? model.call(type, "get_DefaultElement") : nullptr;
    return element ? model.unbox<int>(element) : 0;
}

// A champion's ascension (HeroType.AscendLevel), -1 unread.
int hero_ascension(const ManagedRuntime& model, void* hero) {
    void* type = hero ? model.call(hero, "get_Type") : nullptr;
    void* level = type ? model.call(type, "get_AscendLevel") : nullptr;
    return level ? model.unbox<int>(level) : -1;
}

// A champion as the tavern lists it: [id, rank, level, ascension, rarity].
std::string tavern_hero_row(const ManagedRuntime& model, void* hero) {
    void* type = model.call(hero, "get_Type");
    void* ascension = type ? model.call(type, "get_AscendLevel") : nullptr;
    std::ostringstream out;
    out << '[' << model.get<int>(hero, "Id") << ',' << model.get<int>(hero, "Grade") << ',' << model.get<int>(hero, "Level")
        << ',' << (ascension ? model.unbox<int>(ascension) : -1) << ',' << (type ? model.get<int>(type, "Rarity") : 0) << ']';
    return out.str();
}

// The Ascend tab's price for the slider's step: [[ResourceTypeId, count, held enough], ...]
// (RequiredItemContext), and whether it is potions and silver only, all held.
std::string ascend_required_json(const ManagedRuntime& model, void* ascend) {
    void* entries = model.get<void*>(ascend, "_requiredEssences");
    std::ostringstream out;
    out << '[';
    int count = 0;
    for (void* item : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 16)) {
        if (!item) continue;
        out << (count++ ? "," : "") << '[' << model.get<int>(item, "_resourceTypeId") << ','
            << property_int(model, item, "_requiredCount") << ',' << (property_bool(model, item, "_isEnough") ? 1 : 0) << ']';
    }
    out << ']';
    return out.str();
}

bool ascend_price_payable(const ManagedRuntime& model, void* ascend) {
    void* entries = model.get<void*>(ascend, "_requiredEssences");
    int count = 0;
    for (void* item : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 16)) {
        if (!item) continue;
        const int type = model.get<int>(item, "_resourceTypeId");
        if (type != kResourceSilver && (type < 101 || type > 143)) return false;  // potions and silver only
        if (!property_bool(model, item, "_isEnough")) return false;
        ++count;
    }
    return count > 0;
}

bool hero_max_level(const ManagedRuntime& model, void* hero) {
    return model.get<int>(hero, "Level") >= model.get<int>(hero, "Grade") * 10;  // 10 a star
}

// The tavern's Level Up tab, the champion chosen to level, and the tavern's list
// (HeroesDevelopmentDialogContext._heroes: the brews, then the champions).
void* tavern_level_up(const ManagedRuntime& model, void* tavern) {
    return model.has_field(tavern, "<LevelUpTab>k__BackingField")
        ? model.get<void*>(tavern, "<LevelUpTab>k__BackingField") : nullptr;
}

void* tavern_main_hero(const ManagedRuntime& model, void* tavern) {
    return model.has_field(tavern, "<MainHero>k__BackingField")
        ? model.get<void*>(tavern, "<MainHero>k__BackingField") : nullptr;
}

// The tavern's two lists: _heroes (champions only, shown before a champion is chosen) and
// _heroesWithMaterials (the brews, then the champions: shown once one is chosen). The brews are
// only in the second (2026-12-11, test account C: brews read as none from _heroes alone).
int tavern_item_type(const ManagedRuntime& model, void* item);

std::vector<void*> tavern_items(const ManagedRuntime& model, void* tavern) {
    std::vector<void*> items, heroes;
    for (const char* name : {"_heroes", "_heroesWithMaterials"}) {  // a champion's own tile first
        if (!model.has_field(tavern, name)) continue;
        void* entries = model.get<void*>(tavern, name);
        for (void* item : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 4000)) {
            if (!item || std::find(items.begin(), items.end(), item) != items.end()) continue;
            if (tavern_item_type(model, item) == 1) {  // ItemTypeId.Hero: each champion once
                void* hero = model.get<void*>(item, "<Hero>k__BackingField");
                if (hero && std::find(heroes.begin(), heroes.end(), hero) != heroes.end()) continue;
                heroes.push_back(hero);
            }
            items.push_back(item);
        }
    }
    return items;
}

int tavern_item_type(const ManagedRuntime& model, void* item) {
    return model.get<int>(item, "<Type>k__BackingField");
}

// A brew tile's BlackMarketItemId (0: none).
int tavern_item_brew(void* item) {
    bool has = false;
    std::int32_t id = 0;
    return read_nullable_int_field(item, "<BlackMarketItemId>k__BackingField", has, id) && has ? id : 0;
}

// A brew tile's bottles: held, and chosen as material (its StackableItem).
std::pair<int, int> tavern_stack(const ManagedRuntime& model, void* item) {
    void* context = model.get<void*>(item, "_stackableItem");
    void* stack = context ? model.get<void*>(context, "_stack") : nullptr;
    if (!stack) return {0, 0};
    return {model.get<int>(stack, "<TotalCount>k__BackingField"), model.get<int>(stack, "<SelectedCount>k__BackingField")};
}

// What is chosen as material: XP brew bottles, other items, champions. The run only ever chooses
// one XP brew; a level-up with anything else chosen is refused.
struct TavernMaterials { int brews = 0, other_items = 0, heroes = 0; };
TavernMaterials tavern_materials(const ManagedRuntime& model, void* tavern) {
    TavernMaterials chosen;
    for (void* item : tavern_items(model, tavern)) {
        if (!item) continue;
        if (tavern_item_type(model, item) == kTavernItemBrew) {
            const int bottles = (std::max)(0, tavern_stack(model, item).second);
            const int brew = tavern_item_brew(item);
            (brew >= kBrewFirst && brew <= kBrewLast ? chosen.brews : chosen.other_items) += bottles;
        } else if (model.get<int>(item, "<SelectionState>k__BackingField") == kSelectedAsMaterial) {
            ++chosen.heroes;
        }
    }
    return chosen;
}

// The account's artifacts and accessories (UserArtifactData.Artifacts) and the ids its champions
// wear (ArtifactDataByHeroId: every champion's, the Vault's too).
struct ArtifactPool {
    std::vector<void*> items;
    std::vector<int> worn;
    std::size_t cached = 0, listed = 0, updated = 0, deleted = 0;  // where the pieces came from (diagnostics)
};
ArtifactPool artifact_pool(const ManagedRuntime& model, void* user) {
    ArtifactPool pool;
    void* equipment = user ? model.call(user, "get_Equipment") : nullptr;
    void* data = equipment ? model.get<void*>(equipment, "ArtifactData") : nullptr;
    if (!data) return pool;
    // The pieces: the client's own store of every piece (ArtifactStorageResolver._implementation, an
    // ExternalArtifactsStorage: _cachedArtifacts._artifacts by id; the account data's Artifacts list
    // is empty on the client, 2026-12-11 test account C: 0 listed, 10 updated), the base list, each newer
    // copy in UpdatedArtifacts (new and changed pieces), less the deleted ids.
    std::map<int, void*> by_id;
    try {
        void* resolver = model.klass_anywhere("SharedModel.Meta.Artifacts.ArtifactStorage", "ArtifactStorageResolver");
        void* storage = resolver ? model.get_static<void*>(resolver, "_implementation") : nullptr;
        void* cache = storage && model.has_field(storage, "_cachedArtifacts") ? model.get<void*>(storage, "_cachedArtifacts") : nullptr;
        for (const auto& [id, value] : dictionary_slots(model, cache ? model.get<void*>(cache, "_artifacts") : nullptr, 100000)) {
            if (void* artifact = *reinterpret_cast<void**>(value)) {
                by_id[id] = artifact;
                ++pool.cached;
            }
        }
    } catch (const std::exception&) {
        // an older client without the store: the account data's lists below
    }
    for (void* artifact : managed_items(model, model.get<void*>(data, "Artifacts"), 20000)) {
        if (!artifact) continue;
        by_id[model.get<int>(artifact, "_id")] = artifact;
        ++pool.listed;
    }
    for (const auto& [id, value] : dictionary_slots(model, model.get<void*>(data, "UpdatedArtifacts"), 20000)) {
        if (void* artifact = *reinterpret_cast<void**>(value)) {
            by_id[id] = artifact;
            ++pool.updated;
        }
    }
    void* deleted = model.get<void*>(data, "DeletedArtifactIds");
    if (deleted && model.has_field(deleted, "_items") && model.has_field(deleted, "_size")) {
        void* array = model.get<void*>(deleted, "_items");
        const int size = model.get<int>(deleted, "_size");
        const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
        for (int index = 0; array && index < size && index < 20000; ++index) {
            by_id.erase(reinterpret_cast<const std::int32_t*>(static_cast<unsigned char*>(array) + header)[index]);
            ++pool.deleted;
        }
    }
    for (const auto& [id, artifact] : by_id) pool.items.push_back(artifact);
    for (const auto& [hero, value] : dictionary_slots(model, model.get<void*>(data, "ArtifactDataByHeroId"), 20000)) {
        void* gear = *reinterpret_cast<void**>(value);
        void* by_kind = gear ? model.get<void*>(gear, "ArtifactIdByKind") : nullptr;
        for (const auto& [kind, id] : dictionary_slots(model, by_kind, 64)) pool.worn.push_back(*reinterpret_cast<int*>(id));
    }
    std::sort(pool.worn.begin(), pool.worn.end());
    return pool;
}

// Whether no champion wears the piece (its own flag and the champions' gear both say so).
bool artifact_free(const ManagedRuntime& model, const ArtifactPool& pool, void* artifact) {
    return artifact && !model.get<bool>(artifact, "_isActivated")
        && !std::binary_search(pool.worn.begin(), pool.worn.end(), model.get<int>(artifact, "_id"));
}

void* artifact_by_id(const ManagedRuntime& model, const ArtifactPool& pool, int id) {
    for (void* artifact : pool.items)
        if (artifact && model.get<int>(artifact, "_id") == id) return artifact;
    return nullptr;
}

bool artifact_is_accessory(const ManagedRuntime& model, void* artifact) {
    return model.get<int>(artifact, "_kindId") >= 7;  // ArtifactKindId Ring, Cloak, Banner
}

// Whether a piece is in one of the account's presets or on trial in the checkroom (true when unread).
bool artifact_kept(const ManagedRuntime& model, void* user, int id) {
    void* equipment = user ? model.call(user, "get_Equipment") : nullptr;
    void* checkroom = equipment ? model.call(equipment, "get_Checkroom") : nullptr;
    if (!checkroom) return true;
    void* checking = model.call(checkroom, "ArtifactIsChecking", {&id});
    if (!checking || model.unbox<bool>(checking)) return true;
    void* presets = model.call(checkroom, "get_ArtifactPresets");
    void* by_hero = presets ? model.call(presets, "PresetsIndexByArtifact", {&id}) : nullptr;
    return !presets || (by_hero && !dictionary_slots(model, by_hero, 4096).empty());
}

// A piece the run may sell (5366003, the rule of 2026-12-09): worn by no champion, never upgraded,
// at most 3 stars and Rare, in no preset, not on trial.
bool artifact_junk(const ManagedRuntime& model, const ArtifactPool& pool, void* user, void* artifact) {
    return artifact_free(model, pool, artifact) && !model.get<bool>(artifact, "<ReadOnly>k__BackingField")
        && model.get<int>(artifact, "_level") == 0 && model.get<int>(artifact, "_rankId") <= kJunkMaxRank
        && model.get<int>(artifact, "_rarityId") <= kJunkMaxRarity
        && !artifact_kept(model, user, model.get<int>(artifact, "_id"));
}

// The cheapest piece for a quest (the user's rule of 2026-12-09), worn by no champion:
// - to upgrade: below the top level; the lowest rank, then the lowest level, then the lowest rarity;
// - to a quest's level (`toward`): below it; the lowest rank, then the fewest levels to go;
// - to sell (kPiecesJunk): a junk piece, the lowest rank, then the lowest rarity.
// `pieces` keeps artifacts or accessories only.
void* cheapest_free_artifact(const ManagedRuntime& model, const ArtifactPool& pool, void* user, int pieces = kPiecesAny,
                             int toward = 0) {
    const int top = toward > 0 && toward <= kArtifactMaxLevel ? toward : kArtifactMaxLevel;
    std::vector<std::pair<std::tuple<int, int, int, int>, void*>> candidates;
    for (void* artifact : pool.items) {
        if (!artifact_free(model, pool, artifact) || model.get<bool>(artifact, "<ReadOnly>k__BackingField")) continue;
        const bool accessory = artifact_is_accessory(model, artifact);
        if ((pieces == kPiecesArtifacts && accessory) || (pieces == kPiecesAccessories && !accessory)) continue;
        const int level = model.get<int>(artifact, "_level"), rank = model.get<int>(artifact, "_rankId");
        const int rarity = model.get<int>(artifact, "_rarityId"), id = model.get<int>(artifact, "_id");
        if (pieces == kPiecesJunk) {
            if (level != 0 || rank > kJunkMaxRank || rarity > kJunkMaxRarity) continue;
            candidates.push_back({{rank, rarity, 0, id}, artifact});
        } else if (level < top) {
            // Attempts (the user's rule, 2026-12-09): the lowest rank, then the lowest level (the
            // cheapest attempt). A quest's level: the lowest rank, then the fewest levels to go.
            candidates.push_back({{rank, toward > 0 ? top - level : level, rarity, id}, artifact});
        }
    }
    std::sort(candidates.begin(), candidates.end(),
              [](const auto& left, const auto& right) { return left.first < right.first; });
    for (const auto& [key, artifact] : candidates)
        if (pieces != kPiecesJunk || artifact_junk(model, pool, user, artifact)) return artifact;
    return nullptr;
}

// The Power Up screen: its piece (State.ArtifactId, 0 unread), its price (UpgradeArtifactContext
// ._price) and whether an attempt is running.
int artifact_upgrade_id(const ManagedRuntime& model, void* overlay) {
    if (!model.has_field(overlay, "<CurrentState>k__BackingField")) return 0;
    void* state = model.get<void*>(overlay, "<CurrentState>k__BackingField");
    return state ? model.get<int>(state, "ArtifactId") : 0;
}

void* artifact_upgrade_price(const ManagedRuntime& model, void* overlay) {
    void* upgrade = model.get<void*>(overlay, "_upgradeContext");
    void* price = upgrade ? model.get<void*>(upgrade, "_price") : nullptr;
    return price ? model.get<void*>(price, "<Value>k__BackingField") : nullptr;
}

bool artifact_upgrade_busy(const ManagedRuntime& model, void* overlay) {
    void* running = model.call(overlay, "get_UpgradeInProgress");
    return property_bool(model, overlay, "_isBusy") || (running && model.unbox<bool>(running));
}

// ---------------------------------------------------------------------------
// The forge (ForgeDialogContext): its sets, star ranges, boosters and Craft button.
// ---------------------------------------------------------------------------
bool forge_material(int type) {  // ResourceTypeId Forge_* (601..699, 6900..6999)
    return (type >= 601 && type <= 699) || (type >= 6900 && type <= 6999);
}

// A context list's entries (ContextList / UserContextList: their List in _list).
std::vector<void*> list_entries(const ManagedRuntime& model, void* owner, const char* field, std::size_t limit = 400) {
    void* list = owner ? model.get<void*>(owner, field) : nullptr;
    return managed_items(model, list ? model.get<void*>(list, "_list") : nullptr, limit);
}

void* forge_tab(const ManagedRuntime& model, void* dialog) {
    return dialog ? model.get<void*>(dialog, "_forgeTab") : nullptr;
}

bool forge_busy(const ManagedRuntime& model, void* tab) {
    return tab && (model.get<bool>(tab, "<CraftInProgress>k__BackingField")
                   || model.get<bool>(tab, "<MultipleCraftInProgress>k__BackingField"));
}

int forge_selected_recipe(const ManagedRuntime& model, void* tab) {
    void* id = tab ? model.call(tab, "get_SelectedRecipeId") : nullptr;
    return id ? model.unbox<int>(id) : 0;
}

std::vector<void*> forge_sets(const ManagedRuntime& model, void* tab) {
    void* recipes = tab ? model.get<void*>(tab, "_recipes") : nullptr;
    return list_entries(model, recipes, "_sets");
}

std::vector<void*> forge_ranks(const ManagedRuntime& model, void* tab) {
    void* recipes = tab ? model.get<void*>(tab, "_recipes") : nullptr;
    void* ranks = recipes ? model.get<void*>(recipes, "_ranks") : nullptr;
    return list_entries(model, ranks, "_ranks");
}

// The boosters as the boosters tab lists them, with their charm type.
std::vector<std::pair<void*, int>> forge_boosters(const ManagedRuntime& model, void* tab) {
    std::vector<std::pair<void*, int>> result;
    void* boosters = tab ? model.get<void*>(tab, "_boosters") : nullptr;
    for (void* category : list_entries(model, boosters, "_categories", 16)) {
        if (!category) continue;
        const int type = model.get<int>(category, "<TypeId>k__BackingField");
        for (void* item : list_entries(model, category, "_items", 64))
            if (item) result.push_back({item, type});
    }
    return result;
}

// The craft scene's booster slots (BoostersSlotContext).
std::vector<void*> forge_booster_slots(const ManagedRuntime& model, void* tab) {
    void* scene = tab ? model.get<void*>(tab, "_sceneContext") : nullptr;
    void* view = scene ? model.get<void*>(scene, "_sceneViewContext") : nullptr;
    return list_entries(model, view, "_boosters", 16);
}

// The boosters put in for the next craft (one of each chosen kind goes into a craft): the kinds
// selected in the boosters list, or the slots holding one. A slot's _selectedCount is how many of
// its chosen kind the account holds (550 with one booster put in, 2026-12-11 live), not a count put in.
int forge_boosters_chosen(const ManagedRuntime& model, void* tab) {
    int listed = 0, slotted = 0;
    for (const auto& [item, type] : forge_boosters(model, tab))
        if (property_bool(model, item, "_isSelected")) ++listed;
    for (void* slot : forge_booster_slots(model, tab))
        if (slot && property_int(model, slot, "_selectedCount") > 0) ++slotted;
    return std::max(listed, slotted);
}

struct ForgeRecipe { int id = 0, set = 0, variation = 0; void* price = nullptr; };

// The forge's recipes (static data, StaticForgeData.ForgeArtifactRecipes).
std::vector<ForgeRecipe> forge_recipes(const ManagedRuntime& model) {
    std::vector<ForgeRecipe> result;
    void* app = refresh_app_model_instance();
    void* static_data = app ? model.call(app, "get_StaticData") : nullptr;
    void* forge = static_data ? model.get<void*>(static_data, "ForgeData") : nullptr;
    for (void* recipe : managed_items(model, forge ? model.get<void*>(forge, "ForgeArtifactRecipes") : nullptr, 4000))
        if (recipe)
            result.push_back({model.get<int>(recipe, "Id"), model.get<int>(recipe, "ArtifactSetKindId"),
                              model.get<int>(recipe, "OutputRankVariationId"), model.get<void*>(recipe, "Price")});
    return result;
}

// A recipe's price: only forge materials and silver (never gems or anything else), and all held.
struct ForgePrice { bool allowed = true, held = true; };
ForgePrice forge_price(const ManagedRuntime& model, void* user, void* price) {
    ForgePrice result;
    int count = 0;
    for (const auto& [type, value] : dictionary_slots(model, price ? model.get<void*>(price, "RawValues") : nullptr, 16)) {
        const double need = *reinterpret_cast<double*>(value);
        if (need <= 0) continue;
        ++count;
        if (type != kResourceSilver && !forge_material(type)) result.allowed = false;
        if (account_resource(model, user, type) < static_cast<long long>(need + 0.5)) result.held = false;
    }
    if (!count) result.allowed = result.held = false;
    return result;
}

bool artifact_room(const ManagedRuntime& model, void* user) {
    void* equipment = user ? model.call(user, "get_Equipment") : nullptr;
    int one = 1;
    void* enough = equipment ? model.call(equipment, "EnoughArtifactSlots", {&one}) : nullptr;
    return enough && model.unbox<bool>(enough);
}

void* pve_result_screen(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots, int* kind = nullptr) {
    for (int candidate : {kUiCampaignResult, kUiDungeonResult, kUiAscendResult, kUiFwResult}) {
        if (void* context = ui_screen(model, roots, candidate)) {
            if (kind) *kind = candidate;
            return context;
        }
    }
    return nullptr;
}

void* stage_list_screen(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots) {
    if (void* context = ui_screen(model, roots, kUiCampaignStages)) return context;
    if (void* context = ui_screen(model, roots, kUiFwStages)) return context;
    return ui_screen(model, roots, kUiDungeonStages);
}

std::vector<void*> stage_items(const ManagedRuntime& model, void* list) {
    void* entries = list ? model.get<void*>(list, "Stages") : nullptr;
    return managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 64);
}

int stage_item_id(const ManagedRuntime& model, void* item) {
    void* stage = item ? model.get<void*>(item, "_stage") : nullptr;
    return stage ? model.get<int>(stage, "Id") : 0;
}

bool pve_result_blocked(const ManagedRuntime& model, void* result) {
    void* blocked = result ? model.call(result, "IsButtonsBlocked") : nullptr;
    return !blocked || model.unbox<bool>(blocked);
}

// Screens shown before the agent came (a fresh injection or a hot reload) never
// passed through an OnEnabled the agent saw: the views on screen name them. Every
// active view (Client.MVVM.Base.View.BaseView, a MonoBehaviour) holds its context;
// a tracked screen not noted yet is noted now. Returns how many were found.
int discover_ui_screens(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots) {
    void* base_view = model.klass_anywhere("Client.MVVM.Base.View", "BaseView");
    void* unity_object = model.klass_anywhere("UnityEngine", "Object");
    if (!base_view || !unity_object) return 0;
    void* find = model.method_exact(unity_object, "FindObjectsOfType", {"System.Type"});
    void* views = model.invoke(find, nullptr, {model.type_object(base_view)});
    if (!views || !roots.keep(views)) return 0;
    int found = 0;
    for (void* view : managed_items(model, views, 8192)) {
        void* context = view ? model.get<void*>(view, "<Context>k__BackingField") : nullptr;
        if (!context) continue;
        const int kind = ui_kind_of(context);
        if (kind < 0 || ui_screen(model, roots, kind) || !context_enabled(model, context)) continue;
        note_ui_screen(context);
        ++found;
    }
    return found;
}

std::string tower_ui_json(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots);

void capture_ui_state(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"ui_state\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64();
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";
    try {
        output << battle_activity_json(read_battle_activity(model));
        if (request.count == 1 && request.hero_ids[0] == 3) return finish("captured", "");
        step = "discover";
        bool known = false;
        for (int kind = 0; kind < kUiScreens && !known; ++kind) known = ui_screen(model, roots, kind) != nullptr;
        if (!known) output << ",\"discovered\":" << discover_ui_screens(model, roots);
        step = "screens";
        output << ",\"screens\":{";
        int shown = 0;
        for (int kind = 0; kind < kUiScreens; ++kind) {
            if (!ui_screen(model, roots, kind)) continue;
            output << (shown++ ? "," : "") << '"' << kUiScreenNames[kind] << "\":" << ui_screen_age(kind);
        }
        output << '}';
        step = "pve_result";
        if (void* result = pve_result_screen(model, roots))
            output << ",\"pveResultBlocked\":" << (pve_result_blocked(model, result) ? "true" : "false");
        if (request.count == 1 && request.hero_ids[0] == 2) {
            step = "score_selection";
            output << ",\"userId\":" << capture_account_user_id(refresh_app_model_instance());
            if (void* selection = ui_screen(model, roots, kUiPveSelection)) {
                void* id = model.call(selection, "get_StageId");
                const int stage = id ? model.unbox<int>(id) : 0;
                const auto ids = selection_ids(model, selection);
                output << ",\"selection\":{\"stage\":" << stage << ",\"stamp\":" << squad_stamp(ids)
                       << ",\"heroes\":[";
                for (std::size_t i = 0; i < ids.size(); ++i) output << (i ? "," : "") << ids[i];
                output << "]}";
            }
            AccountRead account;
            output << ",\"energy\":" << account_resource(model, account.user, kResourceEnergy)
                   << ",\"gems\":" << account_resource(model, account.user, kResourceGem);
            return finish("captured", "");
        }
        step = "stages";
        if (void* list = stage_list_screen(model, roots)) {
            output << ",\"stages\":[";
            int count = 0;
            for (void* item : stage_items(model, list))
                if (const int id = stage_item_id(model, item)) output << (count++ ? "," : "") << id;
            output << ']';
        }
        step = "portal";
        if (void* portal = ui_screen(model, roots, kUiPortal)) {
            void* tab = model.get<void*>(portal, "_summonTab");
            output << ",\"portal\":{\"blocked\":" << (property_bool(model, portal, "_uiBlocked") ? "true" : "false")
                   << ",\"heroes\":" << property_int(model, portal, "_heroesCount")
                   << ",\"slots\":" << property_int(model, portal, "_totalHeroesSlotsCount")
                   << ",\"selected\":" << (tab ? property_int(model, tab, "_selectedShardTypeId") : -1) << ",\"shards\":{";
            void* entries = tab ? model.get<void*>(tab, "_shards") : nullptr;
            int count = 0;
            for (void* shard : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 16)) {
                if (!shard) continue;
                output << (count++ ? "," : "") << '"' << property_int(model, shard, "_shardTypeId") << "\":"
                       << property_int(model, shard, "_count");
            }
            output << '}';
            // Where summoned champions go: its switch (SummonToBathhouseContext; 1 the roster,
            // 2 the Vault, 0 locked) and the Vault's room.
            void* vault = model.get<void*>(portal, "_summonToBathhouse");
            output << ",\"location\":" << (vault ? property_int(model, vault, "_buttonState") : 0)
                   << ",\"vaultEnabled\":" << (vault && property_bool(model, vault, "_enabled") ? "true" : "false")
                   << ",\"vault\":" << (vault ? property_int(model, vault, "_bathhouseHeroesCount") : -1)
                   << ",\"vaultSlots\":" << (vault ? property_int(model, vault, "_totalBathhouseHeroesSlotsCount") : -1)
                   << '}';
        }
        step = "hero_info";
        if (void* info = ui_screen(model, roots, kUiHeroInfo)) {
            void* item = model.get<void*>(info, "_magicShopItem");  // set only for a market champion
            const ShopPrice price = shop_item_price(model, item);
            output << ",\"heroInfo\":{\"item\":" << (item ? model.get<int>(item, "Id") : 0)
                   << ",\"buy\":" << (property_bool(model, info, "_isBuyButtonAvailable") ? "true" : "false")
                   << ",\"busy\":" << (model.get<bool>(info, "_purchaseInProgress") ? "true" : "false")
                   << ",\"silver\":" << static_cast<long long>(price.silver)
                   << ",\"gems\":" << static_cast<long long>(price.gems)
                   << ",\"other\":" << static_cast<long long>(price.other) << '}';
        }
        step = "tavern";
        if (void* tavern = ui_screen(model, roots, kUiTavern)) {
            void* ascend = model.get<void*>(tavern, "_ascendTab");
            const long long tab = property_int(model, tavern, "_activeTabType");
            output << ",\"tavern\":{\"tab\":" << tab << ",\"fuse\":"
                   << (ascend && property_bool(model, ascend, "_fuseFeatureIsAvailable") ? "true" : "false");
            void* level_up = tab == kTavernLevelUpTab ? tavern_level_up(model, tavern) : nullptr;
            if (level_up) {
                // The Level Up tab: the champion chosen, the materials chosen, the price, the brews
                // held and, with no champion chosen, the champions to choose from.
                void* result = model.get<void*>(level_up, "_successfulLevelUp");
                const TavernMaterials chosen = tavern_materials(model, tavern);
                output << ",\"used\":" << property_int(model, level_up, "_usedMaterialsCount")
                       << ",\"price\":" << property_int(model, level_up, "_levelUpPrice")
                       << ",\"busy\":" << (model.get<bool>(level_up, "<LevelUpInProgress>k__BackingField") ? "true" : "false")
                       << ",\"done\":" << (result && context_enabled(model, result) ? "true" : "false")
                       << ",\"heroMaterials\":" << chosen.heroes << ",\"otherMaterials\":" << chosen.other_items;
                void* main = tavern_main_hero(model, tavern);
                if (main)
                    output << ",\"main\":{\"id\":" << model.get<int>(main, "Id") << ",\"grade\":" << model.get<int>(main, "Grade")
                           << ",\"level\":" << model.get<int>(main, "Level") << ",\"element\":" << hero_element(model, main) << '}';
                std::ostringstream heroes;
                int brews = 0, listed = 0;
                output << ",\"brews\":[";
                for (void* item : tavern_items(model, tavern)) {
                    if (!item) continue;
                    if (tavern_item_type(model, item) == kTavernItemBrew) {
                        const auto [held, selected] = tavern_stack(model, item);
                        output << (brews++ ? "," : "") << '[' << tavern_item_brew(item) << ',' << held << ',' << selected
                               << ',' << (property_bool(model, item, "_isLocked") ? 0 : 1) << ']';
                    } else if (!main && tavern_item_type(model, item) == kTavernItemHero) {
                        void* hero = model.get<void*>(item, "<Hero>k__BackingField");
                        if (hero) heroes << (listed++ ? "," : "") << tavern_hero_row(model, hero);
                    }
                }
                output << ']';
                if (!main) output << ",\"heroes\":[" << heroes.str() << ']';
                AccountRead account;
                output << ",\"silver\":" << account_resource(model, account.user, kResourceSilver);
            }
            if (tab == kTavernAscendTab && ascend) {
                // The Ascend tab: the champion chosen (its ascension), the step slider (value, min, max),
                // the potions it asks with whether they are held, the result shown and, with no
                // champion chosen, the champions it lists.
                void* result = model.get<void*>(ascend, "_successfulAscend");
                void* slider = model.get<void*>(ascend, "_slider");
                output << ",\"can\":" << (property_bool(model, ascend, "_canBeAscended") ? "true" : "false")
                       << ",\"done\":" << (result && context_enabled(model, result) ? "true" : "false");
                if (slider)
                    output << ",\"slider\":[" << property_int(model, slider, "Value") << ',' << property_int(model, slider, "MinValue")
                           << ',' << property_int(model, slider, "MaxValue") << ']';
                output << ",\"required\":" << ascend_required_json(model, ascend);
                void* main = tavern_main_hero(model, tavern);
                if (main) {
                    void* type = model.call(main, "get_Type");
                    void* top = type ? model.call(type, "get_IsMaxAscended") : nullptr;
                    output << ",\"main\":{\"id\":" << model.get<int>(main, "Id") << ",\"grade\":" << model.get<int>(main, "Grade")
                           << ",\"level\":" << model.get<int>(main, "Level") << ",\"ascension\":" << hero_ascension(model, main)
                           << ",\"rarity\":" << (type ? model.get<int>(type, "Rarity") : 0)
                           << ",\"maxAscended\":" << (top && model.unbox<bool>(top) ? "true" : "false") << '}';
                } else {
                    output << ",\"heroes\":[";
                    int listed = 0;
                    for (void* item : tavern_items(model, tavern)) {
                        void* hero = item && tavern_item_type(model, item) == kTavernItemHero
                            ? model.get<void*>(item, "<Hero>k__BackingField") : nullptr;
                        if (hero) output << (listed++ ? "," : "") << tavern_hero_row(model, hero);
                    }
                    output << ']';
                }
            }
            output << '}';
        }
        step = "artifact_upgrade";
        if (void* overlay = ui_screen(model, roots, kUiArtifactUpgrade)) {
            // An artifact's Power Up screen: its piece, whether a champion wears it, the price and
            // the silver held.
            const int id = artifact_upgrade_id(model, overlay);
            void* upgrade = model.get<void*>(overlay, "_upgradeContext");
            output << ",\"artifactUpgrade\":{\"id\":" << id << ",\"tab\":" << property_int(model, overlay, "_activeTab")
                   << ",\"busy\":" << (artifact_upgrade_busy(model, overlay) ? "true" : "false")
                   << ",\"max\":" << (upgrade && property_bool(model, upgrade, "_maxLevelIsReached") ? "true" : "false")
                   << ",\"price\":" << resources_json(model, artifact_upgrade_price(model, overlay));
            AccountRead account;
            const ArtifactPool pool = artifact_pool(model, account.user);
            if (void* artifact = artifact_by_id(model, pool, id))
                output << ",\"rank\":" << model.get<int>(artifact, "_rankId") << ",\"level\":" << model.get<int>(artifact, "_level")
                       << ",\"rarity\":" << model.get<int>(artifact, "_rarityId") << ",\"kind\":" << model.get<int>(artifact, "_kindId")
                       << ",\"failed\":" << model.get<int>(artifact, "_failedUpgrades")
                       << ",\"free\":" << (artifact_free(model, pool, artifact) ? "true" : "false");
            output << ",\"silver\":" << account_resource(model, account.user, kResourceSilver) << '}';
        }
        step = "forge";
        if (void* dialog = ui_screen(model, roots, kUiForge)) {
            // The forge: its tab (0 sets, 1 boosters), a craft running, the recipe chosen; the sets
            // listed [set, chosen, count], the star ranges of the set [variation, chosen, count], the
            // boosters listed [id, charm type, held, chosen, blocked], the booster slots [charm type,
            // count], the Craft button; the listed sets' recipes [id, set, variation, materials and
            // silver only, all held], the chosen recipe's price and room in the artifact storage.
            void* tab = forge_tab(model, dialog);
            const int chosen = forge_selected_recipe(model, tab);
            output << ",\"forge\":{\"tab\":" << (tab ? property_int(model, tab, "_currentTab") : -1)
                   << ",\"busy\":" << (forge_busy(model, tab) ? "true" : "false") << ",\"recipe\":" << chosen;
            std::vector<int> listed_sets;
            output << ",\"sets\":[";
            int count = 0;
            for (void* item : forge_sets(model, tab)) {
                if (!item) continue;
                const int set = model.get<int>(item, "_setKindId");
                listed_sets.push_back(set);
                output << (count++ ? "," : "") << '[' << set << ',' << (property_bool(model, item, "_isSelected") ? 1 : 0)
                       << ',' << property_int(model, item, "_count") << ']';
            }
            output << "],\"ranks\":[";
            count = 0;
            for (void* item : forge_ranks(model, tab)) {
                if (!item) continue;
                output << (count++ ? "," : "") << '[' << model.get<int>(item, "_rankVariationId") << ','
                       << (property_bool(model, item, "_isSelected") ? 1 : 0) << ',' << property_int(model, item, "_count") << ']';
            }
            output << "],\"boosters\":[";
            count = 0;
            for (const auto& [item, type] : forge_boosters(model, tab))
                output << (count++ ? "," : "") << '[' << model.get<int>(item, "_id") << ',' << type << ','
                       << model.get<int>(item, "_count") << ',' << (property_bool(model, item, "_isSelected") ? 1 : 0) << ','
                       << (property_bool(model, item, "_isBlocked") ? 1 : 0) << ']';
            output << "],\"slots\":[";
            count = 0;
            for (void* slot : forge_booster_slots(model, tab)) {
                if (!slot) continue;
                output << (count++ ? "," : "") << '[' << model.get<int>(slot, "ForgeCharmTypeId") << ','
                       << property_int(model, slot, "_selectedCount") << ']';
            }
            void* boosters_tab = tab ? model.get<void*>(tab, "_boosters") : nullptr;
            output << "],\"chosenBoosters\":" << forge_boosters_chosen(model, tab)
                   << ",\"category\":" << (boosters_tab ? model.get<int>(boosters_tab, "_selectedForgeCharmTypeId") : 0);
            if (void* button = ui_screen(model, roots, kUiForgeCraft))
                output << ",\"craft\":{\"enough\":" << (property_bool(model, button, "_isEnough") ? "true" : "false") << '}';
            AccountRead account;
            output << ",\"recipes\":[";
            count = 0;
            std::string chosen_price = "{}";
            for (const ForgeRecipe& recipe : forge_recipes(model)) {
                if (recipe.id == chosen) chosen_price = resources_json(model, recipe.price);
                if (std::find(listed_sets.begin(), listed_sets.end(), recipe.set) == listed_sets.end()) continue;
                const ForgePrice price = forge_price(model, account.user, recipe.price);
                output << (count++ ? "," : "") << '[' << recipe.id << ',' << recipe.set << ',' << recipe.variation << ','
                       << (price.allowed ? 1 : 0) << ',' << (price.held ? 1 : 0) << ']';
            }
            output << "],\"price\":" << chosen_price
                   << ",\"room\":" << (artifact_room(model, account.user) ? "true" : "false") << '}';
        }
        step = "mixer";
        if (void* mixer = ui_screen(model, roots, kUiMixer)) {
            void* recipe = model.get<void*>(mixer, "_selectedRecipe");
            output << ",\"mixer\":{\"source\":" << mixer_source(model, mixer) << ",\"selected\":"
                   << resources_first(model, recipe ? model.get<void*>(recipe, "ResourcesOutput") : nullptr)
                   << ",\"count\":" << property_int(model, mixer, "_selectedCount")
                   << ",\"mixes\":" << property_int(model, mixer, "_sliderCount")
                   << ",\"enough\":" << (property_bool(model, mixer, "_isEnoughOrbs") ? "true" : "false")
                   << ",\"price\":" << resources_json(model, recipe ? model.get<void*>(recipe, "<Price>k__BackingField") : nullptr)
                   << ",\"material\":"
                   << resources_json(model, recipe ? model.get<void*>(recipe, "<Material>k__BackingField") : nullptr)
                   << ",\"recipes\":[";
            void* entries = model.get<void*>(mixer, "_recipes");
            int count = 0;
            for (void* item : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 64)) {
                bool has = false;
                std::int32_t id = 0;
                if (!item || !read_nullable_int_field(item, "_resourceTypeId", has, id) || !has) continue;
                output << (count++ ? "," : "") << '[' << id << ',' << (model.get<bool>(item, "_canBeSelected") ? 1 : 0) << ']';
            }
            output << "]}";
        }
        step = "market";
        if (void* market = ui_screen(model, roots, kUiMarket)) {
            output << ",\"market\":[";
            void* entries = model.get<void*>(market, "_items");
            int count = 0;
            for (void* slot : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 32)) {
                void* item = slot ? model.get<void*>(slot, "_magicShopItem") : nullptr;
                if (!item) continue;
                double silver = 0, gems = 0, other = 0;
                if (void* price = model.get<void*>(item, "Price")) {
                    for (const auto& [type, value] : dictionary_slots(model, model.get<void*>(price, "RawValues"), 16)) {
                        const double amount = *reinterpret_cast<double*>(value);
                        (type == kResourceSilver ? silver : type == kResourceGem ? gems : other) += amount;
                    }
                }
                output << (count++ ? "," : "") << "{\"id\":" << model.get<int>(item, "Id") << ",\"type\":"
                       << model.get<int>(item, "TypeId") << ",\"silver\":" << static_cast<long long>(silver)
                       << ",\"gems\":" << static_cast<long long>(gems) << ",\"other\":" << static_cast<long long>(other)
                       << ",\"state\":" << property_int(model, slot, "_state") << '}';
            }
            output << ']';
        }
        step = "message_box";
        if (void* box = ui_screen(model, roots, kUiMessageBox))
        {
            // Which question it is: the market's purchase, an artifact sale (and the artifact it sells);
            // its buttons' callbacks, the shared box's captured callback after a colon.
            const SaleQuestion sale = sale_question(model, box);
            output << ",\"messageBox\":{\"marketBuy\":" << (message_box_button(model, box, "OnBuyItem") ? "true" : "false")
                   << ",\"sell\":" << (sale.button || message_box_button(model, box, "OnSellClick") ? "true" : "false")
                   << ",\"sellArtifact\":" << sale.artifact << ",\"buttons\":[";
            void* entries = model.get<void*>(box, "_buttons");
            int count = 0;
            for (void* button : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 8)) {
                void* click = button && model.has_field(button, "_onClick") ? model.get<void*>(button, "_onClick") : nullptr;
                const MethodInfo* method = click && model.has_field(click, "method") ? model.get<const MethodInfo*>(click, "method") : nullptr;
                const char* name = method ? g_api.method_get_name(method) : nullptr;
                const char* inner = delegate_method_name(model, button_callback(model, button));
                output << (count++ ? "," : "") << '"' << json_escape(name ? name : "")
                       << (inner ? std::string(":") + json_escape(inner) : std::string()) << '"';
            }
            output << "]}";
        }
        step = "prize_info";
        if (void* prize = ui_screen(model, roots, kUiPrizeInfo))
        {
            // The item window (a market item that is not a champion opens it): what it offers
            // (PrizeAction 1 Buy), its price, and its buttons' callbacks.
            void* current = model.has_field(prize, "<CurrentState>k__BackingField")
                                ? model.get<void*>(prize, "<CurrentState>k__BackingField") : nullptr;
            output << ",\"prizeInfo\":{\"action\":" << (current ? model.get<int>(current, "PrizeAction") : -1)
                   << ",\"price\":" << resources_json(model, current ? model.get<void*>(current, "BuyPrice") : nullptr)
                   << ",\"buttons\":[";
            void* entries = model.get<void*>(prize, "_buttons");
            int count = 0;
            for (void* button : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 8)) {
                void* click = button && model.has_field(button, "_onClick") ? model.get<void*>(button, "_onClick") : nullptr;
                const MethodInfo* method = click && model.has_field(click, "method") ? model.get<const MethodInfo*>(click, "method") : nullptr;
                const char* name = method ? g_api.method_get_name(method) : nullptr;
                output << (count++ ? "," : "") << '"' << json_escape(name ? name : "") << '"';
            }
            output << "]}";
        }
        step = "difficulty";
        if (void* hud = ui_screen(model, roots, kUiCampaignHud))
            output << ",\"campaignDifficulty\":" << property_int(model, hud, "_selectedDifficulty");
        if (void* list = ui_screen(model, roots, kUiDungeonStages))
            output << ",\"dungeonDifficulty\":" << property_int(model, list, "_selectedDifficulty");
        if (void* hud = ui_screen(model, roots, kUiFwHud)) {
            void* dropdown = model.get<void*>(hud, "_dropdown");
            if (dropdown) output << ",\"fwDifficulty\":" << property_int(model, dropdown, "_selectedDifficulty");
        }
        step = "tower";
        output << tower_ui_json(model, roots);
    } catch (const std::exception& error) {
        return finish("unavailable", std::string(step) + ": " + error.what());
    }
    finish("captured", "");
}

// The Doom Tower and the multi-battle screens as a player sees them; a part the
// game does not have names its error instead of failing the whole state.
std::string tower_ui_json(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots) {
    std::ostringstream out;
    auto stage_id = [&](void* item) {
        void* stage = item && model.has_field(item, "_stage") ? model.get<void*>(item, "_stage") : nullptr;
        return stage ? model.get<int>(stage, "Id") : 0;
    };
    auto items = [&](void* owner, const char* field) {
        void* entries = owner && model.has_field(owner, field) ? model.get<void*>(owner, field) : nullptr;
        return managed_items(model, entries && model.has_field(entries, "_list") ? model.get<void*>(entries, "_list")
                                                                                  : nullptr, 256);
    };
    // A background run's marker as the game shows it (BackgroundBattleCounterContext): shown, running,
    // battle n of total; shown and not running = finished, its results not looked at yet.
    auto counter = [&](void* owner) {
        void* marker = owner && model.has_field(owner, "_backgroundBattleCounter")
            ? model.get<void*>(owner, "_backgroundBattleCounter") : nullptr;
        std::ostringstream text;
        if (!marker) return std::string("null");
        text << '[' << (property_bool(model, marker, "_visible") ? 1 : 0) << ','
             << (property_bool(model, marker, "_inProgress") ? 1 : 0) << ','
             << property_int(model, marker, "_currentBattle") << ',' << property_int(model, marker, "_totalBattles") << ']';
        return text.str();
    };
    try {
        if (void* menu = ui_screen(model, roots, kUiBattleMenu)) {
            out << ",\"backgroundCounters\":{";
            int count = 0;
            for (const auto& [name, field] : {std::pair{"campaign", "_adventure"}, std::pair{"dungeon", "_dungeon"},
                                              std::pair{"factionWars", "_fractionWars"}, std::pair{"tower", "_tower"}}) {
                void* tile = model.has_field(menu, field) ? model.get<void*>(menu, field) : nullptr;
                out << (count++ ? "," : "") << '"' << name << "\":" << counter(tile);
            }
            out << '}';
        }
    } catch (const std::exception& error) {
        out << ",\"backgroundCountersError\":\"" << json_escape(error.what()) << '"';
    }
    try {
        if (ui_screen(model, roots, kUiTowerMap) || ui_screen(model, roots, kUiTowerSelection) ||
            ui_screen(model, roots, kUiAutoBattle) || ui_screen(model, roots, kUiBattleMenu) ||
            ui_screen(model, roots, kUiVillage)) {
            AccountRead account;  // the keys the tower's HUD shows (ResourceTypeId 700 gold, 701 silver)
            out << ",\"towerKeys\":{\"gold\":" << account_resource(model, account.user, 700)
                << ",\"silver\":" << account_resource(model, account.user, 701) << '}';
        }
    } catch (const std::exception& error) {
        out << ",\"towerKeysError\":\"" << json_escape(error.what()) << '"';
    }
    try {
        if (void* map = ui_screen(model, roots, kUiTowerMap)) {
            // Floors: [stage id, status, on quarantine, background battle state (0 none, 1 running,
            // 2 pending, 3 completed, 4 failed)]; the map's difficulty (DifficultyId) and opened floor.
            out << ",\"towerMap\":{\"difficulty\":" << model.get<int>(map, "_difficulty")
                << ",\"hard\":" << (property_bool(model, map, "_isHardDifficulty") ? "true" : "false")
                << ",\"opened\":" << property_int(model, map, "_openedStageId");
            // Floors with a background run or climb on them, any kind: [stage id, auto climb, state,
            // climb counter, marker] (DoomTowerBackgroundBattleStatusContext, BackgroundBattleCounterContext).
            std::ostringstream runs;
            int run_count = 0;
            for (const char* list : {"_bossStages", "_secretStages", "_stages"}) {
                out << ",\"" << (list[1] == 'b' ? "bosses" : list[1] == 's' && list[2] == 'e' ? "secret" : "floors")
                    << "\":[";
                int count = 0;
                for (void* item : items(map, list)) {
                    if (!item) continue;
                    void* status = model.has_field(item, "_backgroundBattleStatus")
                        ? model.get<void*>(item, "_backgroundBattleStatus") : nullptr;
                    const std::string mark = counter(item);
                    const long long state = status ? property_int(model, status, "_state") : 0;
                    if (state > 0 || mark.rfind("[1,", 0) == 0)
                        runs << (run_count++ ? "," : "") << '[' << stage_id(item) << ','
                             << (status && property_bool(model, status, "_isAutoClimb") ? 1 : 0) << ',' << state << ','
                             << (status ? property_int(model, status, "_counter") : 0) << ',' << mark << ']';
                    out << (count++ ? "," : "") << '[' << stage_id(item) << ',' << property_int(model, item, "_status")
                        << ',' << (property_bool(model, item, "_onQuarantine") ? 1 : 0) << ','
                        << (status ? property_int(model, status, "_state") : -1);
                    // A boss floor's portrait (its icon names the boss type) and level, as the map shows.
                    void* boss = model.has_field(item, "_bossAvatar") ? model.get<void*>(item, "_bossAvatar") : nullptr;
                    if (boss && list[1] == 'b') {
                        void* icon = model.get<void*>(boss, "_iconUrl");
                        void* url = icon ? model.call(icon, "get_Value") : nullptr;
                        out << ",\"" << json_escape(url ? model.string_value(url) : "") << "\","
                            << property_int(model, boss, "_level") << ',' << counter(item);
                    }
                    out << ']';
                }
                out << ']';
            }
            out << ",\"runs\":[" << runs.str() << "]}";
        }
    } catch (const std::exception& error) {
        out << ",\"towerMapError\":\"" << json_escape(error.what()) << '"';
    }
    try {
        if (void* selection = ui_screen(model, roots, kUiTowerSelection)) {
            void* multi = model.has_field(selection, "_multiRun") ? model.get<void*>(selection, "_multiRun") : nullptr;
            void* button = model.has_field(selection, "_autoBattle") ? model.get<void*>(selection, "_autoBattle") : nullptr;
            void* stage = model.get<void*>(selection, "_stage");
            out << ",\"towerSelection\":{\"stage\":" << (stage ? model.get<int>(stage, "Id") : 0)
                << ",\"passed\":" << (model.get<bool>(selection, "_stagePassed") ? "true" : "false")
                << ",\"multiplier\":" << model.get<int>(selection, "_multiplier");
            if (multi)
                out << ",\"superRaid\":{\"active\":" << (property_bool(model, multi, "_active") ? "true" : "false")
                    << ",\"enabled\":" << (property_bool(model, multi, "_enabled") ? "true" : "false")
                    << ",\"locked\":" << (property_bool(model, multi, "_locked") ? "true" : "false")
                    << ",\"multiplier\":" << property_int(model, multi, "_multiplier") << '}';
            if (button)
                out << ",\"autoBattle\":{\"enabled\":" << (property_bool(model, button, "_isEnabled") ? "true" : "false")
                    << ",\"passed\":" << (property_bool(model, button, "_stagePassed") ? "true" : "false") << '}';
            out << '}';
        }
    } catch (const std::exception& error) {
        out << ",\"towerSelectionError\":\"" << json_escape(error.what()) << '"';
    }
    try {
        if (void* window = ui_screen(model, roots, kUiAutoBattle)) {
            // The multi-battle window: the battles set, its bounds, the gem options (never on in a
            // run), background battles, the stage and Super Raid multiplier it starts.
            void* stage = model.get<void*>(window, "_stage");
            out << ",\"autoBattle\":{\"stage\":" << (stage ? model.get<int>(stage, "Id") : 0)
                << ",\"count\":" << property_int(model, window, "_ticketsCount")
                << ",\"min\":" << property_int(model, window, "_minTicketsCount")
                << ",\"max\":" << property_int(model, window, "_maxTicketsCount")
                << ",\"buyEnergy\":" << (property_bool(model, window, "_autoBuyEnergy") ? "true" : "false")
                << ",\"buyKeys\":" << (property_bool(model, window, "_autoBuyFortressKeys") ? "true" : "false")
                << ",\"onDefeat\":" << (property_bool(model, window, "_continueOnDefeat") ? "true" : "false")
                << ",\"onMaxLevel\":" << (property_bool(model, window, "_continueOnMaxLevel") ? "true" : "false")
                << ",\"background\":" << (property_bool(model, window, "_backgroundBattleEnabled") ? "true" : "false")
                << ",\"backgroundUnlocked\":" << (property_bool(model, window, "_backgroundBattlesUnlocked") ? "true" : "false")
                << ",\"multiplier\":" << model.get<int>(window, "_multiplier") << '}';
        }
    } catch (const std::exception& error) {
        out << ",\"autoBattleError\":\"" << json_escape(error.what()) << '"';
    }
    try {
        if (void* status = ui_screen(model, roots, kUiBackgroundStatus)) {
            void* progress = model.has_field(status, "_progression") ? model.get<void*>(status, "_progression") : nullptr;
            out << ",\"backgroundStatus\":{\"stopped\":" << (property_bool(model, status, "_stopped") ? "true" : "false")
                << ",\"results\":" << (property_bool(model, status, "_resultsAvailable") ? "true" : "false");
            if (progress)
                out << ",\"current\":" << property_int(model, progress, "_currentBattle")
                    << ",\"total\":" << property_int(model, progress, "_totalBackgroundBattles");
            out << '}';
        }
        for (const int kind : {kUiAutoBattleRewards, kUiBackgroundRewards}) {
            void* rewards = ui_screen(model, roots, kind);
            if (!rewards) continue;
            auto number = [&](const char* field) {
                void* property = model.has_field(rewards, field) ? model.get<void*>(rewards, field) : nullptr;
                void* value = property ? model.call(property, "get_Value") : nullptr;
                return value ? static_cast<long long>(model.unbox<double>(value)) : -1LL;
            };
            out << ",\"" << kUiScreenNames[kind] << "\":{\"started\":" << property_int(model, rewards, "_startedBattleCount")
                << ",\"scheduled\":" << property_int(model, rewards, "_scheduledBattlesCount")
                << ",\"won\":" << (model.has_field(rewards, "_battlesWonCount") ? property_int(model, rewards, "_battlesWonCount") : -1)
                << ",\"silverKeys\":" << number("_totalUsedSilverKeys") << ",\"goldKeys\":" << number("_totalUsedGoldKeys")
                << ",\"cryptKeys\":" << number("_totalUsedFactionWarsKeys")
                << ",\"fortressKeys\":" << number("_totalUsedFortressKeys")
                << ",\"autoClimb\":" << (model.has_field(rewards, "_isAutoClimb") && property_bool(model, rewards, "_isAutoClimb") ? "true" : "false")
                << ",\"gems\":" << number("_totalUsedGems")
                << ",\"energy\":" << number("_totalUsedEnergy") << '}';
        }
    } catch (const std::exception& error) {
        out << ",\"backgroundError\":\"" << json_escape(error.what()) << '"';
    }
    return out.str();
}

// ---------------------------------------------------------------------------
// Exploring a screen before a feature is built on it (a developer's tool, used
// on a live client to try each step the way a player would): what a context
// offers the views - its commands (Context._delegates, the buttons), values
// (_properties), child contexts (_childContextes) and lists (_collections) - and
// one of those commands run as a click. The daily run never uses it.
//   probe ids: [root, depth + 1, path + 1 ...]   poke ids: [root, command + 1, path + 1 ..., class hash]
//   root: a tracked screen kind + 1, or 1000 + n for the n-th active view's context
//   (probe root 999 lists the active views). A path step picks a child by its "i";
//   a list's step is followed by the item's index.
// ---------------------------------------------------------------------------
constexpr int kProbeViews = 999, kProbeViewFirst = 1000;

// Dictionary<reference key, reference value> entries in storage order.
std::vector<std::pair<void*, void*>> dictionary_objects(const ManagedRuntime& model, void* dictionary,
                                                        std::size_t limit = 512) {
    std::vector<std::pair<void*, void*>> result;
    if (!dictionary) return result;
    const bool modern = model.has_field(dictionary, "_entries");
    void* entries = model.get<void*>(dictionary, modern ? "_entries" : "entries");
    const int count = model.get<int>(dictionary, modern ? "_count" : "count");
    if (!entries || count < 0 || static_cast<std::size_t>(count) > limit) return result;
    void* entry_class = model.api<void* (*)(void*)>("il2cpp_class_get_element_class")(model.object_class(entries));
    const auto size = static_cast<std::size_t>(model.api<int (*)(void*)>("il2cpp_class_array_element_size")(entry_class));
    auto offset = [&](const char* name) -> std::size_t {
        void* field = model.api<void* (*)(void*, const char*)>("il2cpp_class_get_field_from_name")(entry_class, name);
        if (!field) throw std::runtime_error(std::string("Dictionary entry has no ") + name);
        return model.api<std::size_t (*)(void*)>("il2cpp_field_get_offset")(field) - 16;
    };
    const std::size_t hash = offset("hashCode"), key = offset("key"), value = offset("value");
    const auto length = model.api<std::uintptr_t (*)(void*)>("il2cpp_array_length")(entries);
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    auto* data = static_cast<unsigned char*>(entries) + header;
    for (std::size_t i = 0; i < static_cast<std::size_t>(count) && i < length; ++i) {
        auto* entry = data + i * size;
        if (*reinterpret_cast<int*>(entry + hash) < 0) continue;
        result.emplace_back(*reinterpret_cast<void**>(entry + key), *reinterpret_cast<void**>(entry + value));
    }
    return result;
}

std::string probe_class_name(const ManagedRuntime& model, void* object) {
    const char* name = object ? model.api<const char* (*)(void*)>("il2cpp_class_get_name")(model.object_class(object))
                              : nullptr;
    return name ? name : "?";
}

// A boxed value as JSON: numbers, booleans, strings; an enum as "Type:value"; else "<Type>".
std::string probe_value_json(const ManagedRuntime& model, void* value) {
    if (!value) return "null";
    void* klass = model.object_class(value);
    const std::string type = probe_class_name(model, value);
    auto number = [](double v) {
        if (!std::isfinite(v)) return std::string("null");
        std::ostringstream text;
        text << v;
        return text.str();
    };
    if (type == "Boolean") return model.unbox<bool>(value) ? "true" : "false";
    if (type == "Int32") return std::to_string(model.unbox<int>(value));
    if (type == "Int64") return std::to_string(model.unbox<long long>(value));
    if (type == "Single") return number(model.unbox<float>(value));
    if (type == "Double") return number(model.unbox<double>(value));
    if (type == "String") return '"' + json_escape(model.string_value(value)) + '"';
    if (model.api<bool (*)(void*)>("il2cpp_class_is_enum")(klass)) {
        const int size = model.api<int (*)(void*, std::uint32_t*)>("il2cpp_class_value_size")(klass, nullptr);
        long long raw = size == 1 ? model.unbox<unsigned char>(value) : size == 2 ? model.unbox<short>(value)
                      : size == 8 ? model.unbox<long long>(value) : model.unbox<int>(value);
        return '"' + json_escape(type) + ':' + std::to_string(raw) + '"';
    }
    return "\"<" + json_escape(type) + ">\"";
}

struct ProbeChild { std::string name; void* context; void* list; };

std::vector<void*> probe_list_items(const ManagedRuntime& model, void* collection) {
    if (!collection) return {};
    if (model.has_field(collection, "_list")) return managed_items(model, model.get<void*>(collection, "_list"), 512);
    return {};
}

std::vector<ProbeChild> probe_children(const ManagedRuntime& model, void* context) {
    std::vector<ProbeChild> children;
    if (model.has_field(context, "_childContextes"))
        for (const auto& [key, child] : dictionary_objects(model, model.get<void*>(context, "_childContextes")))
            if (child) children.push_back({model.string_value(key), child, nullptr});
    if (model.has_field(context, "_collections"))
        for (const auto& [key, list] : dictionary_objects(model, model.get<void*>(context, "_collections")))
            if (list) children.push_back({model.string_value(key), nullptr, list});
    return children;
}

std::vector<std::pair<std::string, void*>> probe_commands(const ManagedRuntime& model, void* context) {
    std::vector<std::pair<std::string, void*>> commands;
    if (model.has_field(context, "_delegates"))
        for (const auto& [key, command] : dictionary_objects(model, model.get<void*>(context, "_delegates")))
            commands.emplace_back(model.string_value(key), command);
    return commands;
}

void probe_context_json(std::ostringstream& out, const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots,
                        void* context, int depth) {
    roots.keep(context);
    out << "{\"class\":\"" << json_escape(probe_class_name(model, context)) << "\",\"enabled\":"
        << (context_enabled(model, context) ? "true" : "false") << ",\"commands\":[";
    int count = 0;
    for (const auto& [name, command] : probe_commands(model, context))
        out << (count++ ? "," : "") << '"' << json_escape(name) << '"';
    out << "],\"values\":{";
    count = 0;
    if (model.has_field(context, "_properties")) {
        for (const auto& [key, property] : dictionary_objects(model, model.get<void*>(context, "_properties"))) {
            std::string value = "null";
            try {
                value = property ? probe_value_json(model, model.call(property, "get_Value")) : "null";
            } catch (const std::exception&) {
                value = "\"<error>\"";
            }
            out << (count++ ? "," : "") << '"' << json_escape(model.string_value(key)) << "\":" << value;
        }
    }
    out << "},\"children\":[";
    const auto children = probe_children(model, context);
    for (std::size_t i = 0; i < children.size(); ++i) {
        out << (i ? "," : "") << "{\"i\":" << i << ",\"name\":\"" << json_escape(children[i].name) << '"';
        if (children[i].context) {
            if (depth > 0) {
                out << ",\"context\":";
                probe_context_json(out, model, roots, children[i].context, depth - 1);
            } else {
                out << ",\"class\":\"" << json_escape(probe_class_name(model, children[i].context)) << '"';
            }
        } else {
            const auto items = probe_list_items(model, children[i].list);
            out << ",\"count\":" << items.size();
            if (depth > 0) {
                out << ",\"items\":[";
                for (std::size_t item = 0; item < items.size() && item < 8; ++item) {
                    out << (item ? "," : "");
                    if (items[item]) probe_context_json(out, model, roots, items[item], depth - 1);
                    else out << "null";
                }
                out << ']';
            }
        }
        out << '}';
    }
    out << "]}";
}

// The active views' contexts (Client.MVVM.Base.View.BaseView), in the order Unity lists them.
std::vector<void*> probe_view_contexts(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots) {
    std::vector<void*> contexts;
    void* base_view = model.klass_anywhere("Client.MVVM.Base.View", "BaseView");
    void* unity_object = model.klass_anywhere("UnityEngine", "Object");
    if (!base_view || !unity_object) return contexts;
    void* views = model.invoke(model.method_exact(unity_object, "FindObjectsOfType", {"System.Type"}), nullptr,
                               {model.type_object(base_view)});
    if (!views || !roots.keep(views)) return contexts;
    for (void* view : managed_items(model, views, 8192)) {
        void* context = view ? model.get<void*>(view, "<Context>k__BackingField") : nullptr;
        if (context && std::find(contexts.begin(), contexts.end(), context) == contexts.end() && roots.keep(context))
            contexts.push_back(context);
    }
    return contexts;
}

int probe_hash(const std::string& text) {  // FNV-1a, 31 bits (a request id must be positive)
    std::uint32_t hash = 2166136261u;
    for (const unsigned char c : text) hash = (hash ^ c) * 16777619u;
    return static_cast<int>(hash & 0x7FFFFFFF) | 1;
}

void probe_ui(const BonusRequest& request, int mode) {
    if (!g_shared_state) return;
    const bool poke = mode == 1, set = mode == 2;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"" << (set ? "ui_set" : poke ? "ui_poke" : "ui_probe") << "\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64();
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const int count = static_cast<int>(request.count);
    const int root = count >= 1 ? request.hero_ids[0] : 0;
    const int second = count >= 2 ? request.hero_ids[1] - 1 : 0;
    // A poke's last id: the target's class name hash; a set's: the new value + 1, then that hash.
    const int path_end = set ? count - 2 : poke ? count - 1 : count;
    const char* step = "root";
    try {
        void* context = nullptr;
        if (root == kProbeViews) {
            output << ",\"views\":[";
            const auto contexts = probe_view_contexts(model, roots);
            for (std::size_t i = 0; i < contexts.size(); ++i)
                output << (i ? "," : "") << "{\"n\":" << i << ",\"class\":\"" << json_escape(probe_class_name(model, contexts[i]))
                       << "\",\"enabled\":" << (context_enabled(model, contexts[i]) ? "true" : "false") << '}';
            output << ']';
            return finish("captured", "");
        }
        if (root >= kProbeViewFirst) {
            const auto contexts = probe_view_contexts(model, roots);
            const auto n = static_cast<std::size_t>(root - kProbeViewFirst);
            if (n >= contexts.size()) return finish("rejected", "no_such_view");
            context = contexts[n];
        } else if (root >= 1 && root <= kUiScreens) {
            context = ui_screen(model, roots, root - 1);
            if (!context) return finish("rejected", std::string("not_on_") + kUiScreenNames[root - 1]);
        } else {
            return finish("rejected", "bad_request");
        }
        step = "path";
        output << ",\"path\":[";
        for (int i = 2; i < path_end; ++i) {
            const int index = request.hero_ids[i] - 1;
            output << (i > 2 ? "," : "") << index;
            const auto children = probe_children(model, context);
            if (index < 0 || static_cast<std::size_t>(index) >= children.size()) {
                output << ']';
                return finish("rejected", "bad_path");
            }
            if (children[index].context) {
                context = children[index].context;
                continue;
            }
            const auto items = probe_list_items(model, children[index].list);
            if (++i >= path_end) {
                output << ']';
                return finish("rejected", "path_ends_at_list");
            }
            const int item = request.hero_ids[i] - 1;
            output << ',' << item;
            if (item < 0 || static_cast<std::size_t>(item) >= items.size() || !items[item]) {
                output << ']';
                return finish("rejected", "bad_item");
            }
            context = items[item];
        }
        output << ']';
        if (!context || !roots.keep(context)) return finish("unavailable", "no_context");
        if (!poke && !set) {
            step = "probe";
            output << ",\"context\":";
            probe_context_json(output, model, roots, context, second < 0 ? 0 : (second > 4 ? 4 : second));
            return finish("captured", "");
        }
        step = set ? "set" : "poke";
        const std::string klass = probe_class_name(model, context);
        if (set) {
            // A checkbox: a Boolean value its view binds both ways, set as a click on it sets it.
            if (count < 4 || request.hero_ids[count - 1] != probe_hash(klass))
                return finish("rejected", "class_changed:" + klass);
            const bool value = request.hero_ids[count - 2] == 2;
            const auto properties = model.has_field(context, "_properties")
                ? dictionary_objects(model, model.get<void*>(context, "_properties")) : decltype(dictionary_objects(model, nullptr)){};
            if (second < 0 || static_cast<std::size_t>(second) >= properties.size()) return finish("rejected", "bad_value");
            const std::string name = model.string_value(properties[second].first);
            void* property = properties[second].second;
            output << ",\"class\":\"" << json_escape(klass) << "\",\"value\":\"" << json_escape(name) << "\",\"to\":"
                   << (value ? "true" : "false");
            // Anything that buys may only be switched off.
            if (value && (name.find("Buy") != std::string::npos || name.find("Gem") != std::string::npos ||
                          name.find("Refill") != std::string::npos))
                return finish("rejected", "refused_value");
            if (!property || !roots.keep(property)) return finish("unavailable", "no_value");
            void* current = model.call(property, "get_Value");
            // The multi-battle window's battle count, within the window's own bounds (the fortress's
            // count follows the multi-battle tickets, thousands, not its keys; live 2026-12-18): the
            // request's value is the count plus one. Nothing else numeric is set.
            // Cursed City's difficulty, as its HUD dropdown sets it (agent 2026121901), and the Grim
            // Forest's, its HUD's dropdown (agent 2026121902): 1 Normal, 2 Hard.
            if (current && probe_class_name(model, current) == "Int32" &&
                (klass == "CursedCityHUDContext" || klass == "FoggyForestDifficultyDropdownContext") &&
                name == "SelectedDifficulty") {
                const int wanted = request.hero_ids[count - 2] - 1;
                if (wanted != 1 && wanted != 2) return finish("rejected", "out_of_range");
                {
                    ScopedInternalAction internal;
                    int raw = wanted;
                    model.call(property, "Set", {&raw, nullptr});
                }
                output << ",\"now\":" << property_int(model, context, "_selectedDifficulty");
                diagnostic("ui_set " + klass + " " + name + " " + std::to_string(wanted));
                return finish("set", "");
            }
            if (current && probe_class_name(model, current) == "Int32") {
                if (klass != "AutoBattleSettingsOverlayContext" || name != "TicketsCount")
                    return finish("rejected", "refused_value");
                const int wanted = request.hero_ids[count - 2] - 1;
                const long long low = property_int(model, context, "_minTicketsCount");
                const long long high = property_int(model, context, "_maxTicketsCount");
                if (wanted < low || wanted > high) return finish("rejected", "out_of_range");
                {
                    ScopedInternalAction internal;
                    int raw = wanted;
                    model.call(property, "Set", {&raw, nullptr});
                }
                output << ",\"now\":" << property_int(model, context, "_ticketsCount");
                diagnostic("ui_set " + klass + " " + name + " " + std::to_string(wanted));
                return finish("set", "");
            }
            if (!current || probe_class_name(model, current) != "Boolean") return finish("rejected", "not_a_checkbox");
            {
                ScopedInternalAction internal;
                bool raw = value;
                model.call(property, "Set", {&raw, nullptr});  // Property<T>.Set(value, sender): the view's write
            }
            void* after = model.call(property, "get_Value");
            output << ",\"now\":" << (after && model.unbox<bool>(after) ? "true" : "false");
            diagnostic("ui_set " + klass + " " + name + (value ? " true" : " false"));
            return finish("set", "");
        }
        if (count < 3 || request.hero_ids[count - 1] != probe_hash(klass))
            return finish("rejected", "class_changed:" + klass);
        const auto commands = probe_commands(model, context);
        if (second < 0 || static_cast<std::size_t>(second) >= commands.size()) return finish("rejected", "bad_command");
        const auto& [name, command] = commands[second];
        output << ",\"class\":\"" << json_escape(klass) << "\",\"command\":\"" << json_escape(name) << '"';
        // Refilling is allowed only through the checked, one-unit action below.
        if (klass == "ResourceMultiRefillButtonsContext") return finish("rejected", "refused_command");
        // Never anything that spends or buys: exploring stays on free steps.
        for (const char* word : {"Buy", "buy", "Purchase", "Gem", "Refill", "Pay", "Offer", "Sell", "Delete", "Remove"})
            if (name.find(word) != std::string::npos) return finish("rejected", "refused_command");
        // A multi-battle starts only with the window's gem options off: auto-refill of energy and
        // auto-buy of fortress keys spend gems on every battle that runs short.
        if (klass == "AutoBattleSettingsOverlayContext" && name.rfind("OnStart", 0) == 0 &&
            (property_bool(model, context, "_autoBuyEnergy") || property_bool(model, context, "_autoBuyFortressKeys")))
            return finish("rejected", "gem_option_on");
        if (!command || !roots.keep(command)) return finish("unavailable", "no_command");
        void* invoke = model.api<void* (*)(void*, const char*, int)>("il2cpp_class_get_method_from_name")(
            model.object_class(command), "Invoke", 0);
        if (!invoke) return finish("rejected", "command_takes_arguments");
        {
            ScopedInternalAction internal;
            model.invoke(invoke, command);
        }
        diagnostic("ui_poked " + klass + " " + name);
        return finish("pressed", "");
    } catch (const std::exception& error) {
        return finish("unavailable", std::string(step) + ": " + error.what());
    }
}

// Compare the same values shown by the public UI probe on the game thread, at click time.
std::string shown_value(const ManagedRuntime& model, void* context, const char* name) {
    if (context && model.has_field(context, "_properties"))
        for (const auto& [key, property] : dictionary_objects(model, model.get<void*>(context, "_properties")))
            if (property && model.string_value(key) == name)
                return probe_value_json(model, model.call(property, "get_Value"));
    return {};
}

bool score_energy(const ManagedRuntime& model, raid::capture::ScopedManagedRoots& roots, const BonusRequest& r) {
    // [action, account, stage, squad stamp, minimum energy for one run, approved price + 1]
    if (r.count != 6 || capture_account_user_id(refresh_app_model_instance()) != r.hero_ids[1] ||
        ui_screen(model, roots, kUiMessageBox) || ui_screen(model, roots, kUiAutoBattle)) return false;
    const int action = r.hero_ids[0];
    void* selection = ui_screen(model, roots, kUiPveSelection);
    if (!selection) return false;
    void* id = model.call(selection, "get_StageId");
    if (!id || model.unbox<int>(id) != r.hero_ids[2] || squad_stamp(selection_ids(model, selection)) != r.hero_ids[3])
        return false;
    void* offer = nullptr;
    void* add = nullptr;
    for (void* view : probe_view_contexts(model, roots)) {
        if (object_has_class_name(view, "ResourceMultiRefillOverlayContext") && context_enabled(model, view)) {
            if (offer) return false;
            offer = view;
        }
        if (action == kOpenEnergy && object_has_class_name(view, "UserResourceContext") && context_enabled(model, view)
            && shown_value(model, view, "IconUrl") == "\"UI/ResourceIcons/Energy\""
            && shown_value(model, view, "CanAddResource") == "true") add = view;
    }
    if (action == kOpenEnergy)
        return !offer && add && press_command(model, add, "OnAddClick");
    if (!offer || shown_value(model, offer, "IconUrl") != "\"UI/Icons/Bmi/ResourceEnergyMax\"") return false;
    if (action == kCloseEnergy) return press_command(model, offer, "Close");
    auto child = [&](void* parent, const char* name) -> void* {
        if (parent) for (const auto& entry : probe_children(model, parent))
            if (entry.name == name) return entry.context;
        return nullptr;
    };
    void* slider = child(offer, "Slider");
    void* buttons = child(offer, "Buttons");
    if (!slider || !buttons || !object_has_class_name(buttons, "ResourceMultiRefillButtonsContext")
        || shown_value(model, slider, "Value") != "1") return false;
    const auto inbox = shown_value(model, offer, "InboxCount");
    const auto tab = shown_value(model, offer, "ToggleState");
    const bool paid = action == kGemEnergy;
    if (paid) {
        if (tab != "1" || inbox != "0" || r.hero_ids[5] != 41 || shown_value(model, buttons, "CanPurchase") != "true")
            return false;
        void* price = child(buttons, "Price");
        if (!price) return false;
        bool verified = false;
        for (const auto& entry : probe_children(model, price)) {
            if (entry.name != "Resources") continue;
            const auto list = probe_list_items(model, entry.list);
            verified = list.size() == 1 && shown_value(model, list[0], "IconUrl") == "\"UI/ResourceIcons/Gem\""
                       && shown_value(model, list[0], "Count") == "\"40\"";
        }
        if (!verified) return false;
    } else if (action != kInboxEnergy || r.hero_ids[5] != 1 || tab != "0" || inbox.empty()
               || inbox[0] < '1' || inbox[0] > '9' || inbox.find_first_not_of("0123456789") != std::string::npos)
        return false;
    {
        AccountRead account;
        const auto energy = account_resource(model, account.user, kResourceEnergy);
        if (energy < 0 || energy >= r.hero_ids[4] || r.hero_ids[4] > 100 ||
            (paid && account_resource(model, account.user, kResourceGem) < 40)) return false;
    }
    return press_command(model, buttons, paid ? "OnPurchaseClick" : "OnClaimClick");
}

void press_ui(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int action = request.count >= 1 ? request.hero_ids[0] : 0;
    const int argument = request.count >= 2 ? request.hero_ids[1] - 1 : 0;  // sent plus one: ids are positive
    const int option = request.count >= 3 ? request.hero_ids[2] - 1 : 0;    // a second and third value, likewise
    const int option2 = request.count >= 4 ? request.hero_ids[3] - 1 : 0;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"ui_press\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"action\":" << action << ",\"argument\":" << argument;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";
    // The screen must show; its child context (a field) or itself gets the press.
    auto press = [&](int kind, const char* child, const char* command) {
        void* screen = ui_screen(model, roots, kind);
        if (!screen) return finish("rejected", std::string("not_on_") + kUiScreenNames[kind]);
        void* target = child ? model.get<void*>(screen, child) : screen;
        if (!target || !roots.keep(target)) return finish("unavailable", std::string("no_") + (child ? child : "screen"));
        if (!press_command(model, target, command)
            && !(std::strcmp(command, "Close") == 0 && press_handler(model, target, "Close")))
            return finish("unavailable", std::string("no_command_") + command);
        diagnostic(std::string("ui_pressed ") + kUiScreenNames[kind] + " " + command + " " + std::to_string(argument));
        finish("pressed", "");
    };
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        step = "press";
        switch (action) {
        case kOpenEnergy: case kInboxEnergy: case kGemEnergy: case kCloseEnergy:
            if (!score_energy(model, roots, request)) return finish("rejected", "energy_check_failed");
            return finish("pressed", "");
        case kUiPressVillageBattle: return press(kUiVillage, "_battleMap", "WorldMapClick");
        case kUiPressMenuCampaign: return press(kUiBattleMenu, "_adventure", "OnClick");
        case kUiPressMenuDungeons: return press(kUiBattleMenu, "_dungeon", "OnClick");
        case kUiPressMenuArena: return press(kUiBattleMenu, "_arenas", "OnClick");
        case kUiPressMenuFactionWars: return press(kUiBattleMenu, "_fractionWars", "OnClick");
        case kUiPressFwRegion: {
            void* map = ui_screen(model, roots, kUiFwMap);
            if (!map) return finish("rejected", "not_on_fwMap");
            void* entries = model.get<void*>(map, "_fractionRegions");
            for (void* item : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 32)) {
                void* region = item ? model.get<void*>(item, "_region") : nullptr;
                if (!region || model.get<int>(region, "Id") != argument) continue;
                if (!roots.keep(item) || !press_command(model, item, "OnClick")) return finish("unavailable", "no_command_OnClick");
                diagnostic("ui_pressed fwMap region " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "region_not_on_map");
        }
        case kUiPressArenaEntry:
            if (argument != kArenaClassic && argument != kArenaTag) return finish("rejected", "bad_request");
            return press(kUiArenaMap, argument == kArenaClassic ? "_arena1x1" : "_arena3x3", "OnClick");
        case kUiPressDungeonRegion: {
            void* map = ui_screen(model, roots, kUiDungeonMap);
            if (!map) return finish("rejected", "not_on_dungeonMap");
            for (const char* field : kDungeonRegionFields) {
                if (!model.has_field(map, field)) continue;
                void* item = model.get<void*>(map, field);
                if (!item || model.get<int>(item, "_setRegionTypeId") != argument) continue;
                if (!roots.keep(item) || !press_command(model, item, "OnClick")) return finish("unavailable", "no_command_OnClick");
                diagnostic("ui_pressed dungeonMap region " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "region_not_on_map");
        }
        case kUiPressCampaignRegion: {
            void* map = ui_screen(model, roots, kUiCampaignMap);
            if (!map) return finish("rejected", "not_on_campaignMap");
            for (int index = 1; index <= 12; ++index) {
                const std::string field = "_region" + std::to_string(index);
                if (!model.has_field(map, field.c_str())) continue;
                void* item = model.get<void*>(map, field.c_str());
                if (!item || model.get<int>(item, "_regionType") != argument) continue;
                if (!roots.keep(item) || !press_command(model, item, "OnClick")) return finish("unavailable", "no_command_OnClick");
                diagnostic("ui_pressed campaignMap region " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "region_not_on_map");
        }
        case kUiPressStage: {
            void* list = stage_list_screen(model, roots);
            if (!list) return finish("rejected", "not_on_stages");
            for (void* item : stage_items(model, list)) {
                if (stage_item_id(model, item) != argument) continue;
                g_pve_open_generation.store(g_pve_selection_generation.load(std::memory_order_acquire),
                                            std::memory_order_release);
                if (!roots.keep(item) || !press_command(model, item, "OnClick")) return finish("unavailable", "no_command_OnClick");
                diagnostic("ui_pressed stage " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "stage_not_listed");
        }
        case kUiPressDifficulty: {
            void* owner = ui_screen(model, roots, kUiDungeonStages);
            if (!owner) owner = ui_screen(model, roots, kUiCampaignHud);
            if (!owner) {  // Faction Wars: its map HUD's dropdown (FactionWarsDifficultyIdClient 1 Normal, 2 Hard)
                void* hud = ui_screen(model, roots, kUiFwHud);
                owner = hud ? model.get<void*>(hud, "_dropdown") : nullptr;
            }
            // Doom Tower: its HUD's dropdown, the same property (DifficultyId 1 Normal, 2 Hard).
            if (!owner) owner = ui_screen(model, roots, kUiTowerHud);
            if (!owner) return finish("rejected", "no_difficulty");
            if (argument < 1 || argument > 4) return finish("rejected", "bad_request");
            // The dropdown's own change: its index into the property. Both screens listen to
            // the property (OnDifficultyChanged on its OnChange: MapHUDContext from its
            // constructor, DungeonsDialogContext from OnEnabled); there is no command.
            void* property = model.get<void*>(owner, "_selectedDifficulty");
            if (!property) return finish("unavailable", "no_difficulty_property");
            // The property holds the DifficultyId itself (1 Normal .. 4 Nightmare), not a list
            // index: both handlers pass its value to SetDifficulty / SetDungeonDifficultyCmd.
            int value = argument;
            {
                ScopedInternalAction internal;
                model.invoke(model.method(model.object_class(property), "Set", 2), property, {&value, nullptr});
            }
            diagnostic("ui_pressed difficulty " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressPveRestart:
        case kUiPressPveLobby:
        case kUiPressPveWorld: {
            int kind = 0;
            void* result = pve_result_screen(model, roots, &kind);
            if (!result) return finish("rejected", "no_result");
            if (pve_result_blocked(model, result)) return finish("waiting", "result_buttons_blocked");
            if (action == kUiPressPveRestart)
                g_pve_open_generation.store(g_pve_selection_generation.load(std::memory_order_acquire),
                                            std::memory_order_release);
            return press(kind, nullptr, action == kUiPressPveRestart ? "OnRestartPressed"
                                        : action == kUiPressPveLobby ? "OnLobbyPressed" : "OnWorldPressed");
        }
        case kUiPressVillageBuilding: {
            const char* field = argument == 1 ? "_portal" : argument == 2 ? "_market" : argument == 3 ? "_tavern"
                              : argument == 4 ? "_forge" : nullptr;
            if (!field) return finish("rejected", "bad_request");
            void* village = ui_screen(model, roots, kUiVillageMain);
            if (!village) return finish("rejected", "not_on_villageMain");
            if (argument == 1) {
                // The portal building has no click handler (PortalBuildingContext is no
                // BuildingContext): a tap on it opens the portal dialog on its Summon tab,
                // as the game's own portal shortcuts do (PortalClickerState.OpenPortal).
                void* state_class = model.klass_anywhere("Client.ViewModel.Contextes.PortalDialog", "PortalDialogContextState");
                if (!state_class) return finish("unavailable", "no_portal_state");
                void* state = model.allocate(state_class, true);
                model.set<int>(state, "Tab", 0);  // PortalTabsType.Summon
                model.set<bool>(state, "UiVisibility", true);
                void* view_model = model.klass_anywhere("Client.ViewModel", "AppViewModel");
                void* routing = model.invoke(model.method(view_model, "get_Routing", 0), nullptr);
                if (!routing) return finish("unavailable", "routing_unavailable");
                int key = kViewPortalDialog;
                {
                    ScopedInternalAction internal;
                    model.invoke(model.method(model.object_class(routing), "Open", 2), routing, {&key, state});
                }
                diagnostic("ui_pressed building _portal");
                return finish("pressed", "");
            }
            void* building = model.get<void*>(village, field);
            if (!building || !roots.keep(building)) return finish("unavailable", std::string("no_") + field);
            // BuildingContext.OnClick: what a tap on the building runs (no view command).
            if (!press_command(model, building, "OnClick") && !press_handler(model, building, "OnClick"))
                return finish("unavailable", "no_handler_OnClick");
            diagnostic(std::string("ui_pressed building ") + field);
            return finish("pressed", "");
        }
        case kUiPressShard: {
            void* portal = ui_screen(model, roots, kUiPortal);
            if (!portal) return finish("rejected", "not_on_portal");
            void* tab = model.get<void*>(portal, "_summonTab");
            void* entries = tab ? model.get<void*>(tab, "_shards") : nullptr;
            for (void* shard : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 16)) {
                if (!shard || property_int(model, shard, "_shardTypeId") != argument) continue;
                if (!roots.keep(shard) || (!press_command(model, shard, "OnClick") && !press_handler(model, shard, "OnClick")))
                    return finish("unavailable", "no_handler_OnClick");
                diagnostic("ui_pressed shard " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "shard_not_listed");
        }
        case kUiPressSummonOne: {
            void* portal = ui_screen(model, roots, kUiPortal);
            if (!portal) return finish("rejected", "not_on_portal");
            if (property_bool(model, portal, "_uiBlocked")) return finish("waiting", "portal_busy");
            void* tab = model.get<void*>(portal, "_summonTab");
            if (!tab || property_int(model, tab, "_selectedShardTypeId") != argument) return finish("rejected", "other_shard");
            if (!roots.keep(tab) || !press_command(model, tab, "SingleSummon")) return finish("unavailable", "no_command_SingleSummon");
            diagnostic("ui_pressed summon " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressMarketBuy: {
            void* market = ui_screen(model, roots, kUiMarket);
            if (!market) return finish("rejected", "not_on_market");
            void* entries = model.get<void*>(market, "_items");
            for (void* slot : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 32)) {
                void* item = slot ? model.get<void*>(slot, "_magicShopItem") : nullptr;
                if (!item || model.get<int>(item, "Id") != argument) continue;
                if (!roots.keep(slot) || !press_command(model, slot, "BuyItem")) return finish("unavailable", "no_command_BuyItem");
                diagnostic("ui_pressed market_buy " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "item_gone");
        }
        case kUiPressConfirmMarketBuy: {
            // Only the market's own purchase question: the button bound to its OnBuyItem.
            void* box = ui_screen(model, roots, kUiMessageBox);
            if (!box) return finish("rejected", "no_message_box");
            void* button = message_box_button(model, box, "OnBuyItem");
            if (!button || !roots.keep(button)) return finish("rejected", "not_a_market_purchase");
            if (!press_command(model, button, "OnClick")) return finish("unavailable", "no_command_OnClick");
            diagnostic("ui_pressed confirm_market_buy");
            return finish("pressed", "");
        }
        case kUiPressPrizeBuy: {
            // A market item that is not a champion opens the item window (live 2026-12-13: its
            // buttons Cancel and Get, Get buys at once). Only a purchase (PrizeAction 1) paid in
            // silver alone, at the price the market listed, with its one button besides Close.
            void* prize = ui_screen(model, roots, kUiPrizeInfo);
            if (!prize) return finish("rejected", "not_on_prize_info");
            void* current = model.has_field(prize, "<CurrentState>k__BackingField")
                                ? model.get<void*>(prize, "<CurrentState>k__BackingField") : nullptr;
            if (!current || model.get<int>(current, "PrizeAction") != 1) return finish("rejected", "not_a_purchase");
            void* price = model.get<void*>(current, "BuyPrice");
            double silver = 0;
            int kinds = 0;
            for (const auto& [type, value] : dictionary_slots(model, price ? model.get<void*>(price, "RawValues") : nullptr, 16)) {
                ++kinds;
                if (type != kResourceSilver) return finish("rejected", "not_silver");
                silver += *reinterpret_cast<double*>(value);
            }
            if (kinds != 1 || silver <= 0 || static_cast<long long>(silver + 0.5) != argument)
                return finish("rejected", "other_price");
            void* entries = model.get<void*>(prize, "_buttons");
            void* buy = nullptr;
            int others = 0;
            for (void* button : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 8)) {
                void* click = button && model.has_field(button, "_onClick") ? model.get<void*>(button, "_onClick") : nullptr;
                const MethodInfo* method = click && model.has_field(click, "method") ? model.get<const MethodInfo*>(click, "method") : nullptr;
                const char* name = method ? g_api.method_get_name(method) : nullptr;
                if (name && std::strcmp(name, "Close") == 0) continue;
                ++others;
                buy = button;
            }
            if (others != 1 || !buy || !roots.keep(buy)) return finish("rejected", "no_get_button");
            if (!press_command(model, buy, "OnClick")) return finish("unavailable", "no_command_OnClick");
            diagnostic("ui_pressed prize_buy " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressSummonLocation: {
            // The portal's "summon to" switch, as a tap on it (SummonToBathhouseContext.HandleClick).
            // The first switch to the Vault shows the game's notice (vaultConfirm).
            void* portal = ui_screen(model, roots, kUiPortal);
            if (!portal) return finish("rejected", "not_on_portal");
            if (property_bool(model, portal, "_uiBlocked")) return finish("waiting", "portal_busy");
            void* vault = model.get<void*>(portal, "_summonToBathhouse");
            if (!vault || !roots.keep(vault)) return finish("unavailable", "no_summon_location");
            const long long location = property_int(model, vault, "_buttonState");
            if (location == argument) return finish("rejected", "already_there");
            if (location != 1 && location != 2) return finish("rejected", "location_locked");
            if (!press_command(model, vault, "HandleClick") && !press_handler(model, vault, "HandleClick"))
                return finish("unavailable", "no_handler_HandleClick");
            diagnostic("ui_pressed summon_location " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressVaultConfirm: {
            void* notice = ui_screen(model, roots, kUiVaultConfirm);
            if (!notice) return finish("rejected", "not_on_vaultConfirm");
            if (!roots.keep(notice)
                || (!press_command(model, notice, "OnContinue") && !press_handler(model, notice, "OnContinue")))
                return finish("unavailable", "no_handler_OnContinue");
            diagnostic("ui_pressed vault_confirm");
            return finish("pressed", "");
        }
        case kUiPressMarketHeroBuy: {
            // A market champion opens its page, no question: its Get button
            // (HeroTypeInfoOverlayContext.TryBuyHero), only for the item asked for, for silver alone.
            void* info = ui_screen(model, roots, kUiHeroInfo);
            if (!info) return finish("rejected", "not_on_heroInfo");
            void* item = model.get<void*>(info, "_magicShopItem");
            if (!item || model.get<int>(item, "Id") != argument) return finish("rejected", "not_this_item");
            const ShopPrice price = shop_item_price(model, item);
            if (price.silver <= 0 || price.gems > 0 || price.other > 0) return finish("rejected", "not_silver");
            if (model.get<bool>(info, "_purchaseInProgress")) return finish("waiting", "purchase_running");
            if (!property_bool(model, info, "_isBuyButtonAvailable")) return finish("rejected", "no_buy_button");
            if (!roots.keep(info)
                || (!press_command(model, info, "TryBuyHero") && !press_handler(model, info, "TryBuyHero")))
                return finish("unavailable", "no_handler_TryBuyHero");
            diagnostic("ui_pressed market_hero_buy " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressHome: {
            // Straight to the village, as the game's own ways home do: the routing opens the
            // village (and its HUD) in place of the open dialogs. Screens only: nothing is sent.
            void* view_model = model.klass_anywhere("Client.ViewModel", "AppViewModel");
            void* routing = view_model ? model.invoke(model.method(view_model, "get_Routing", 0), nullptr) : nullptr;
            if (!routing) return finish("unavailable", "routing_unavailable");
            int key = kViewVillage;
            {
                ScopedInternalAction internal;
                model.invoke(model.method(model.object_class(routing), "Open", 2), routing, {&key, nullptr});
            }
            diagnostic("ui_pressed home");
            return finish("pressed", "");
        }
        case kUiPressTavernTab: {
            // A tavern tab: the tab group writes its index into the property (OnActiveTabTypeChanged).
            void* tavern = ui_screen(model, roots, kUiTavern);
            if (!tavern) return finish("rejected", "not_on_tavern");
            if (argument < 0 || argument > kTavernAscendTab) return finish("rejected", "bad_request");
            void* property = model.get<void*>(tavern, "_activeTabType");
            if (!property) return finish("unavailable", "no_tab_property");
            int value = argument;
            {
                ScopedInternalAction internal;
                model.invoke(model.method(model.object_class(property), "Set", 2), property, {&value, nullptr});
            }
            diagnostic("ui_pressed tavern_tab " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressOpenMixer: {
            void* tavern = ui_screen(model, roots, kUiTavern);
            if (!tavern) return finish("rejected", "not_on_tavern");
            if (property_int(model, tavern, "_activeTabType") != kTavernAscendTab) return finish("rejected", "not_on_ascend_tab");
            void* ascend = model.get<void*>(tavern, "_ascendTab");
            if (!ascend || !roots.keep(ascend)) return finish("unavailable", "no_ascend_tab");
            if (!property_bool(model, ascend, "_fuseFeatureIsAvailable")) return finish("rejected", "mixer_locked");
            if (!press_command(model, ascend, "OnFuseButtonClick") && !press_handler(model, ascend, "OnFuseButtonClick"))
                return finish("unavailable", "no_handler_OnFuseButtonClick");
            diagnostic("ui_pressed open_mixer");
            return finish("pressed", "");
        }
        case kUiPressMixerRecipe: {
            void* mixer = ui_screen(model, roots, kUiMixer);
            if (!mixer) return finish("rejected", "not_on_mixer");
            if (mixer_source(model, mixer) != kMixerPotions) return finish("rejected", "not_the_potion_mixer");
            void* entries = model.get<void*>(mixer, "_recipes");
            for (void* item : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 64)) {
                bool has = false;
                std::int32_t id = 0;
                if (!item || !read_nullable_int_field(item, "_resourceTypeId", has, id) || !has || id != argument) continue;
                if (!model.get<bool>(item, "_canBeSelected")) return finish("rejected", "recipe_unavailable");
                // The item's own click command (live 2026-12-13: "OnItemSelect"; a call of its private
                // OnSelect changed nothing). The item is the ingredient: its recipe makes the next grade.
                if (!roots.keep(item) || !press_command(model, item, "OnItemSelect"))
                    return finish("unavailable", "no_command_OnItemSelect");
                diagnostic("ui_pressed mixer_recipe " + std::to_string(argument));
                return finish("pressed", "");
            }
            return finish("rejected", "no_potion_recipe");
        }
        case kUiPressMixerOne: {
            // A recipe picked shows 0 mixes (live 2026-12-13); its + makes it one. Only from 0, only
            // on the recipe of the potion asked for.
            void* mixer = ui_screen(model, roots, kUiMixer);
            if (!mixer) return finish("rejected", "not_on_mixer");
            if (mixer_source(model, mixer) != kMixerPotions) return finish("rejected", "not_the_potion_mixer");
            void* recipe = model.get<void*>(mixer, "_selectedRecipe");
            if (!recipe || resources_first(model, model.get<void*>(recipe, "ResourcesOutput")) != argument)
                return finish("rejected", "other_potion");
            if (property_int(model, mixer, "_sliderCount") != 0) return finish("rejected", "not_zero");
            if (!roots.keep(mixer) || !press_command(model, mixer, "OnPlusButtonClick"))
                return finish("unavailable", "no_command_OnPlusButtonClick");
            diagnostic("ui_pressed mixer_one " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressMix: {
            // Mix: one of the potion asked for, paid in silver and potions only.
            void* mixer = ui_screen(model, roots, kUiMixer);
            if (!mixer) return finish("rejected", "not_on_mixer");
            if (mixer_source(model, mixer) != kMixerPotions) return finish("rejected", "not_the_potion_mixer");
            void* recipe = model.get<void*>(mixer, "_selectedRecipe");
            if (!recipe || resources_first(model, model.get<void*>(recipe, "ResourcesOutput")) != argument)
                return finish("rejected", "other_potion");
            // One mix (live 2026-12-13: the slider counts mixes, _selectedCount the ingredient potions).
            if (property_int(model, mixer, "_sliderCount") != 1) return finish("rejected", "not_one");
            void* price = model.get<void*>(recipe, "<Price>k__BackingField");
            for (const auto& [type, value] : dictionary_slots(model, price ? model.get<void*>(price, "RawValues") : nullptr, 16))
                if (type != kResourceSilver) return finish("rejected", "not_silver");
            void* material = model.get<void*>(recipe, "<Material>k__BackingField");
            for (const auto& [type, value] : dictionary_slots(model, material ? model.get<void*>(material, "RawValues") : nullptr, 16))
                if (type < 101 || type > 143) return finish("rejected", "material_not_potions");  // Orb_MagicLow .. Orb_ArcaneHigh
            if (!property_bool(model, mixer, "_isEnoughOrbs")) return finish("rejected", "not_enough_potions");
            if (!roots.keep(mixer)
                || (!press_command(model, mixer, "OnMixButtonClick") && !press_handler(model, mixer, "OnMixButtonClick")))
                return finish("unavailable", "no_handler_OnMixButtonClick");
            diagnostic("ui_pressed mix " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressTavernHero:
        case kUiPressTavernBrew:
        case kUiPressLevelUp:
        case kUiPressTavernDeselect:
        case kUiPressLevelUpDone: {
            // The tavern's Level Up tab, as a player levels a champion with XP brews only (the user's
            // rule of 2026-12-09): never a champion as material, never the XP Barrel.
            void* tavern = ui_screen(model, roots, kUiTavern);
            if (!tavern) return finish("rejected", "not_on_tavern");
            const long long tab = property_int(model, tavern, "_activeTabType");
            const bool ascending = tab == kTavernAscendTab
                && (action == kUiPressTavernHero || action == kUiPressTavernDeselect || action == kUiPressLevelUpDone);
            if (tab != kTavernLevelUpTab && !ascending) return finish("rejected", "not_on_level_up_tab");
            void* level_up = tavern_level_up(model, tavern);
            void* ascend = model.get<void*>(tavern, "_ascendTab");
            if (!(ascending ? ascend : level_up) || !roots.keep(ascending ? ascend : level_up))
                return finish("unavailable", "no_tavern_tab");
            void* main = tavern_main_hero(model, tavern);
            auto click = [&](void* target, const char* name, const std::string& what) {
                if (!target || !roots.keep(target)
                    || (!press_command(model, target, name) && !press_handler(model, target, name)))
                    return finish("unavailable", std::string("no_handler_") + name);
                diagnostic("ui_pressed " + what);
                finish("pressed", "");
            };
            if (action == kUiPressTavernDeselect) {
                if (!main) return finish("rejected", "no_champion_chosen");
                return click(model.get<void*>(tavern, "<MainSlot>k__BackingField"), "OnDeselectClicked", "tavern_deselect");
            }
            if (action == kUiPressLevelUpDone) {
                void* result = ascending ? model.get<void*>(ascend, "_successfulAscend") : model.get<void*>(level_up, "_successfulLevelUp");
                if (!result || !context_enabled(model, result)) return finish("rejected", "no_level_up_result");
                return click(result, "OnClick", ascending ? "ascend_done" : "level_up_done");
            }
            if (action == kUiPressTavernHero) {
                // A tile clicked with a champion chosen would become a material: only with none.
                if (main) return finish("rejected", model.get<int>(main, "Id") == argument ? "already_chosen" : "champion_chosen");
                for (void* item : tavern_items(model, tavern)) {
                    if (!item || tavern_item_type(model, item) != kTavernItemHero) continue;
                    void* hero = model.get<void*>(item, "<Hero>k__BackingField");
                    if (!hero || model.get<int>(hero, "Id") != argument) continue;
                    if (!ascending && hero_max_level(model, hero)) return finish("rejected", "hero_max_level");
                    return click(item, "OnItemClick", "tavern_hero " + std::to_string(argument));
                }
                return finish("rejected", "no_such_champion");
            }
            if (!main) return finish("rejected", "no_champion_chosen");
            if (hero_max_level(model, main)) return finish("rejected", "hero_max_level");
            if (model.get<bool>(level_up, "<LevelUpInProgress>k__BackingField")) return finish("rejected", "level_up_running");
            const TavernMaterials chosen = tavern_materials(model, tavern);
            if (chosen.heroes) return finish("rejected", "champion_as_material");
            if (chosen.other_items) return finish("rejected", "not_a_brew");
            const long long used = property_int(model, level_up, "_usedMaterialsCount");
            if (action == kUiPressTavernBrew) {
                if (argument < kBrewFirst || argument > kBrewLast) return finish("rejected", "not_a_brew");
                if (chosen.brews || used != 0) return finish("rejected", "materials_chosen");
                for (void* item : tavern_items(model, tavern)) {
                    if (!item || tavern_item_type(model, item) != kTavernItemBrew || tavern_item_brew(item) != argument) continue;
                    if (tavern_stack(model, item).first <= 0) return finish("rejected", "no_brews");
                    if (property_bool(model, item, "_isLocked")) return finish("rejected", "brew_locked");
                    return click(item, "OnItemClick", "tavern_brew " + std::to_string(argument));
                }
                return finish("rejected", "no_brews");
            }
            // Level Up: one XP brew and nothing else, for silver the account has. The brews chosen are
            // counted on their tiles: _usedMaterialsCount stays 0 with a brew chosen (2026-12-11, live).
            if (chosen.brews != 1) return finish("rejected", "not_one_brew");
            const long long price = property_int(model, level_up, "_levelUpPrice");
            long long silver = -1;
            {
                AccountRead account;
                silver = account_resource(model, account.user, kResourceSilver);
            }
            if (price < 0 || silver < 0) return finish("unavailable", "silver_unread");
            if (price > silver) return finish("rejected", "not_enough_silver");
            return click(level_up, "OnLevelUpButtonClick", "level_up price=" + std::to_string(price));
        }
        case kUiPressForgeSet:
        case kUiPressForgeRank:
        case kUiPressForgeBoosterSlot:
        case kUiPressForgeBooster:
        case kUiPressForgeBoosterOff:
        case kUiPressForgeBoostersBack:
        case kUiPressForgeCraft: {
            // The forge, as a player clicks it: a set, a star range, a booster slot, a booster in or
            // out, Craft (one piece; never the multiple or quick craft). Nothing while a craft runs.
            void* dialog = ui_screen(model, roots, kUiForge);
            if (!dialog) return finish("rejected", "not_on_forge");
            void* tab = forge_tab(model, dialog);
            if (!tab || !roots.keep(tab)) return finish("unavailable", "no_forge_tab");
            if (forge_busy(model, tab)) return finish("rejected", "craft_running");
            auto click = [&](void* item, const char* handler, const char* what) {
                if (!item || !roots.keep(item)) return finish("unavailable", "no_item");
                if (!press_command(model, item, handler) && !press_handler(model, item, handler))
                    return finish("unavailable", std::string("no_handler_") + handler);
                diagnostic(std::string("ui_pressed ") + what + " " + std::to_string(argument));
                return finish("pressed", "");
            };
            if (action == kUiPressForgeBoostersBack) return click(tab, "BoosterTabClosed", "forge_boosters_back");
            if (action == kUiPressForgeSet) {
                for (void* item : forge_sets(model, tab))
                    if (item && model.get<int>(item, "_setKindId") == argument) return click(item, "OnClick", "forge_set");
                return finish("rejected", "set_not_listed");
            }
            if (action == kUiPressForgeRank) {
                for (void* item : forge_ranks(model, tab))
                    if (item && model.get<int>(item, "_rankVariationId") == argument) return click(item, "OnClick", "forge_rank");
                return finish("rejected", "rank_not_listed");
            }
            if (action == kUiPressForgeBoosterSlot) {
                for (void* slot : forge_booster_slots(model, tab))
                    if (slot && model.get<int>(slot, "ForgeCharmTypeId") == argument) return click(slot, "OnClick", "forge_booster_slot");
                return finish("rejected", "slot_not_shown");
            }
            if (action == kUiPressForgeBooster || action == kUiPressForgeBoosterOff) {
                // One booster at most, and only one the account holds that the recipe takes.
                for (const auto& [item, type] : forge_boosters(model, tab)) {
                    if (model.get<int>(item, "_id") != argument) continue;
                    const bool selected = property_bool(model, item, "_isSelected");
                    if (action == kUiPressForgeBoosterOff)
                        return selected ? click(item, "Deselect", "forge_booster_off") : finish("rejected", "booster_not_chosen");
                    if (selected) return finish("rejected", "already_chosen");
                    if (property_bool(model, item, "_isBlocked")) return finish("rejected", "booster_blocked");
                    if (model.get<int>(item, "_count") <= 0) return finish("rejected", "no_boosters");
                    if (forge_boosters_chosen(model, tab) > 0) return finish("rejected", "boosters_chosen");
                    return click(item, "Use", "forge_booster");
                }
                return finish("rejected", "booster_not_listed");
            }
            // Craft: the recipe asked for is the one chosen, with exactly ids[2] boosters; paid in forge
            // materials and silver only, all held; room in the artifact storage. The Craft button's own
            // click (TryCraft) then: the game's checks and its questions run as for a player.
            void* button = ui_screen(model, roots, kUiForgeCraft);
            if (!button || !roots.keep(button)) return finish("rejected", "no_craft_button");
            if (argument <= 0 || forge_selected_recipe(model, tab) != argument) return finish("rejected", "other_recipe");
            const int boosters = forge_boosters_chosen(model, tab);
            if (boosters != option) return finish("rejected", boosters > option ? "boosters_chosen" : "booster_missing");
            std::string paid;
            {
                AccountRead account;
                if (!account.user) return finish("unavailable", "user_unavailable");
                const ForgeRecipe* found = nullptr;
                const std::vector<ForgeRecipe> recipes = forge_recipes(model);
                for (const ForgeRecipe& recipe : recipes)
                    if (recipe.id == argument) found = &recipe;
                if (!found) return finish("rejected", "no_such_recipe");
                const ForgePrice price = forge_price(model, account.user, found->price);
                if (!price.allowed) return finish("rejected", "not_forge_materials");
                if (!price.held) return finish("rejected", "not_enough_materials");
                if (!artifact_room(model, account.user)) return finish("rejected", "storage_full");
                paid = resources_json(model, found->price);
            }
            if (!press_command(model, button, "TryCraft") && !press_handler(model, button, "TryCraft"))
                return finish("unavailable", "no_handler_TryCraft");
            diagnostic("ui_pressed forge_craft " + std::to_string(argument) + " boosters=" + std::to_string(option)
                       + " price=" + paid);
            return finish("pressed", "");
        }
        case kUiPressAscendSlider:
        case kUiPressAscend: {
            // The tavern's Ascend tab: the step slider moved with its own -/+ steps (one step, or all the
            // way: the price then covers the whole ascension), and Ascend, paid in potions and silver only,
            // all held, the slider where the run put it.
            void* tavern = ui_screen(model, roots, kUiTavern);
            if (!tavern) return finish("rejected", "not_on_tavern");
            if (property_int(model, tavern, "_activeTabType") != kTavernAscendTab) return finish("rejected", "not_on_ascend_tab");
            void* ascend = model.get<void*>(tavern, "_ascendTab");
            void* slider = ascend ? model.get<void*>(ascend, "_slider") : nullptr;
            if (!ascend || !slider || !roots.keep(ascend) || !roots.keep(slider)) return finish("unavailable", "no_ascend_tab");
            if (!tavern_main_hero(model, tavern)) return finish("rejected", "no_champion_chosen");
            if (argument != 0 && argument != 1) return finish("rejected", "bad_request");
            auto at = [&] {
                const long long value = property_int(model, slider, "Value");
                return value == property_int(model, slider, argument ? "MaxValue" : "MinValue");
            };
            if (action == kUiPressAscendSlider) {
                for (int step = 0; step < 12 && !at(); ++step)
                    if (!press_handler(model, slider, argument ? "IncreaseByStep" : "DecreaseByStep"))
                        return finish("unavailable", "no_slider_step");
                if (!at()) return finish("rejected", "slider_stuck");
                diagnostic("ui_pressed ascend_slider " + std::to_string(argument));
                return finish("pressed", "");
            }
            if (!at()) return finish("rejected", "slider_elsewhere");
            if (!property_bool(model, ascend, "_canBeAscended")) return finish("rejected", "cannot_ascend");
            if (!ascend_price_payable(model, ascend)) return finish("rejected", "not_enough_potions");
            if (!press_command(model, ascend, "OnAscendButtonClick") && !press_handler(model, ascend, "OnAscendButtonClick"))
                return finish("unavailable", "no_handler_OnAscendButtonClick");
            diagnostic("ui_pressed ascend " + std::to_string(argument) + " required=" + ascend_required_json(model, ascend));
            return finish("pressed", "");
        }
        case kUiPressArtifactOpen: {
            // The Power Up screen of a piece no champion wears, as the piece's own Power Up button opens
            // it: the routing, on the client (nothing is sent). 0: the cheapest free piece of ids[2]
            // (kPieces*; ids[3]: a quest's target level), else the piece ids[1] as that kind allows.
            int id = argument;
            {
                AccountRead account;
                if (!account.user) return finish("unavailable", "user_unavailable");
                const ArtifactPool pool = artifact_pool(model, account.user);
                void* artifact = id ? artifact_by_id(model, pool, id) : cheapest_free_artifact(model, pool, account.user, option, option2);
                if (!artifact) {
                    int activated = 0, worn = 0, read_only = 0, maxed = 0, accessories = 0;
                    for (void* item : pool.items) {
                        if (!item) continue;
                        activated += model.get<bool>(item, "_isActivated") ? 1 : 0;
                        worn += std::binary_search(pool.worn.begin(), pool.worn.end(), model.get<int>(item, "_id")) ? 1 : 0;
                        read_only += model.get<bool>(item, "<ReadOnly>k__BackingField") ? 1 : 0;
                        maxed += model.get<int>(item, "_level") >= kArtifactMaxLevel ? 1 : 0;
                        accessories += artifact_is_accessory(model, item) ? 1 : 0;
                    }
                    const std::string detail = "pieces=" + std::to_string(pool.items.size()) + " cached=" + std::to_string(pool.cached) + " listed="
                               + std::to_string(pool.listed) + " updated=" + std::to_string(pool.updated) + " deleted="
                               + std::to_string(pool.deleted) + " worn_ids="
                               + std::to_string(pool.worn.size()) + " activated=" + std::to_string(activated) + " worn="
                               + std::to_string(worn) + " readOnly=" + std::to_string(read_only) + " maxed="
                               + std::to_string(maxed) + " accessories=" + std::to_string(accessories) + " kind="
                               + std::to_string(option) + " toward=" + std::to_string(option2);
                    diagnostic("artifact_pick_none " + detail);
                    output << ",\"detail\":\"" << json_escape(detail) << '"';  // in the answer: the log keeps it
                    return finish("rejected", id ? "no_such_artifact" : option == kPiecesJunk ? "no_junk_artifact" : "no_artifact");
                }
                if (!artifact_free(model, pool, artifact)) return finish("rejected", "artifact_worn");
                if (option == kPiecesJunk ? !artifact_junk(model, pool, account.user, artifact)
                                          : model.get<int>(artifact, "_level") >= kArtifactMaxLevel)
                    return finish("rejected", option == kPiecesJunk ? "not_junk" : "artifact_max_level");
                id = model.get<int>(artifact, "_id");
            }
            void* overlay = model.klass_anywhere("Client.ViewModel.Contextes.ArtifactsUpgrade", "ArtifactUpgradeOverlayContext");
            void* state = model.allocate(model.nested_class(overlay, "State"), true);
            if (!state || !roots.keep(state)) return finish("unavailable", "no_state");
            model.set<int>(state, "ArtifactId", id);
            model.set<int>(state, "SelectedTab", 0);  // ArtifactUpgradeTab.ArtifactPowerUp
            model.set<bool>(state, "LimitedMode", false);
            // An overlay, opened by the overlay manager as the piece's own Power Up button does: the
            // routing refuses it ("not registered in routing table", 2026-12-11 live).
            void* view_model = model.klass_anywhere("Client.ViewModel", "AppViewModel");
            void* overlays = view_model ? model.invoke(model.method(view_model, "get_Overlays", 0), nullptr) : nullptr;
            if (!overlays || !roots.keep(overlays)) return finish("unavailable", "overlays_unavailable");
            int key = kViewArtifactPowerUp;
            {
                ScopedInternalAction internal;
                model.invoke(model.method(model.object_class(overlays), "Open", 2), overlays, {&key, state});
            }
            diagnostic("ui_pressed artifact_open " + std::to_string(id));
            return finish("pressed", "");
        }
        case kUiPressArtifactPowerUp: {
            // One attempt (Power Up; never the run of attempts to a level or the instant upgrade for
            // gems), of the piece asked for: worn by no champion, below the top level, for silver held.
            void* overlay = ui_screen(model, roots, kUiArtifactUpgrade);
            if (!overlay) return finish("rejected", "not_on_artifactUpgrade");
            if (argument <= 0 || artifact_upgrade_id(model, overlay) != argument) return finish("rejected", "other_artifact");
            if (property_int(model, overlay, "_activeTab") != 0) return finish("rejected", "not_on_power_up_tab");
            if (artifact_upgrade_busy(model, overlay)) return finish("rejected", "upgrade_running");
            void* upgrade = model.get<void*>(overlay, "_upgradeContext");
            if (!upgrade || !roots.keep(upgrade)) return finish("unavailable", "no_upgrade_context");
            if (property_bool(model, upgrade, "_maxLevelIsReached")) return finish("rejected", "artifact_max_level");
            double price = 0;
            void* resources = artifact_upgrade_price(model, overlay);
            for (const auto& [type, value] : dictionary_slots(model, resources ? model.get<void*>(resources, "RawValues") : nullptr, 16)) {
                if (type != kResourceSilver) return finish("rejected", "not_silver");
                price += *reinterpret_cast<double*>(value);
            }
            if (price <= 0) return finish("unavailable", "price_unread");
            {
                AccountRead account;
                if (!account.user) return finish("unavailable", "user_unavailable");
                const ArtifactPool pool = artifact_pool(model, account.user);
                void* artifact = artifact_by_id(model, pool, argument);
                if (!artifact) return finish("rejected", "no_such_artifact");
                if (!artifact_free(model, pool, artifact)) return finish("rejected", "artifact_worn");
                if (model.get<int>(artifact, "_level") >= kArtifactMaxLevel) return finish("rejected", "artifact_max_level");
                const long long silver = account_resource(model, account.user, kResourceSilver);
                if (silver < 0) return finish("unavailable", "silver_unread");
                if (static_cast<double>(silver) < price) return finish("rejected", "not_enough_silver");
            }
            if (!press_command(model, upgrade, "OnPowerUpClick") && !press_handler(model, upgrade, "OnPowerUpClick"))
                return finish("unavailable", "no_handler_OnPowerUpClick");
            diagnostic("ui_pressed artifact_power_up " + std::to_string(argument) + " silver="
                       + std::to_string(static_cast<long long>(price)));
            return finish("pressed", "");
        }
        case kUiPressArtifactSell: {
            // Sell, on the piece's Power Up screen: only a junk piece (never upgraded, at most 3 stars and
            // Rare, worn by no champion, in no preset), the piece asked for.
            void* overlay = ui_screen(model, roots, kUiArtifactUpgrade);
            if (!overlay) return finish("rejected", "not_on_artifactUpgrade");
            if (argument <= 0 || artifact_upgrade_id(model, overlay) != argument) return finish("rejected", "other_artifact");
            if (artifact_upgrade_busy(model, overlay)) return finish("rejected", "upgrade_running");
            void* upgrade = model.get<void*>(overlay, "_upgradeContext");
            if (!upgrade || !roots.keep(upgrade)) return finish("unavailable", "no_upgrade_context");
            {
                AccountRead account;
                if (!account.user) return finish("unavailable", "user_unavailable");
                const ArtifactPool pool = artifact_pool(model, account.user);
                void* artifact = artifact_by_id(model, pool, argument);
                if (!artifact) return finish("rejected", "no_such_artifact");
                if (!artifact_junk(model, pool, account.user, artifact)) return finish("rejected", "not_junk");
            }
            if (!press_command(model, upgrade, "OnSellClick") && !press_handler(model, upgrade, "OnSellClick"))
                return finish("unavailable", "no_handler_OnSellClick");
            diagnostic("ui_pressed artifact_sell " + std::to_string(argument));
            return finish("pressed", "");
        }
        case kUiPressConfirmSell: {
            // Only the question of that sale: the one button bound to the Sell click's own callback
            // (a cancel button has none; two such buttons: not pressed).
            void* box = ui_screen(model, roots, kUiMessageBox);
            if (!box) return finish("rejected", "no_message_box");
            // 12.00: the shared sale question, only for the artifact asked for (ids[1]).
            const SaleQuestion sale = sale_question(model, box);
            if (sale.button) {
                if (argument <= 0 || sale.artifact != argument) return finish("rejected", "other_artifact");
                if (!roots.keep(sale.button)) return finish("rejected", "not_a_sale");
                if (!press_command(model, sale.button, "OnClick")) return finish("unavailable", "no_command_OnClick");
                diagnostic("ui_pressed confirm_sell " + std::to_string(argument));
                return finish("pressed", "");
            }
            void* button = message_box_button(model, box, "OnSellClick");
            if (!button || !roots.keep(button)) return finish("rejected", "not_a_sale");
            int matching = 0;
            void* entries = model.get<void*>(box, "_buttons");
            for (void* entry : managed_items(model, entries ? model.get<void*>(entries, "_list") : nullptr, 8))
                if (button_runs(model, entry, "OnSellClick")) ++matching;
            if (matching != 1) return finish("rejected", "ambiguous_sale_buttons");
            if (!press_command(model, button, "OnClick")) return finish("unavailable", "no_command_OnClick");
            diagnostic("ui_pressed confirm_sell");
            return finish("pressed", "");
        }
        case kUiPressClose:
            if (argument < 0 || argument >= kUiScreens) return finish("rejected", "bad_request");
            return press(argument, nullptr, "Close");
        default:
            return finish("rejected", "bad_request");
        }
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

void refresh_arena_opponents(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    const int mode = request.count >= 1 ? request.hero_ids[0] : 0;
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"arena_refresh\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"mode\":" << mode;
    auto finish = [&](const char* status, const std::string& reason) {
        output << ",\"status\":\"" << status << '"';
        if (!reason.empty()) output << ",\"reason\":\"" << json_escape(reason) << '"';
        output << '}';
        publish_shared_json(g_shared_state->team_data, output.str());
    };
    if (!roots.ready()) return finish("unavailable", "roots_unavailable");
    if (mode != kArenaClassic && mode != kArenaTag) return finish("rejected", "bad_request");
    ManagedRuntime model(GetModuleHandleW(L"GameAssembly.dll"), g_api.domain_get());
    const char* step = "battle_state";
    try {
        if (read_battle_activity(model).active()) return finish("rejected", "in_battle");
        step = "free";
        void* command_class = model.klass_anywhere("Client.Model.Gameplay.Battle.Commands",
                                                   mode == kArenaClassic ? "FreeRefreshArenaOpponentsCmd"
                                                                         : "FreeRefreshArena3x3OpponentsCmd");
        {
            void* user = nullptr;
            ScopedUserReadGuard guard{user};
            if (!g_app_model_read_user_method ||
                !safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) ||
                !user)
                return finish("unavailable", "user_unavailable");
            void* arena = arena_wrapper(model, user, mode);
            if (!arena) return finish("unavailable", "arena_unavailable");
            // The command's own test (static IsFree(wrapper)): the free refresh is due.
            void* due = model.invoke(model.method(command_class, "IsFree", 1), nullptr, {arena});
            if (!due || !model.unbox<bool>(due)) return finish("rejected", "not_free");
        }
        step = "refresh";
        void* command = model.allocate(command_class);
        model.invoke(model.method(command_class, ".ctor", 0), command);
        {
            ScopedInternalAction internal;
            model.call(command, "Execute");
        }
        diagnostic("arena_free_refresh mode=" + std::to_string(mode));
        finish("submitted", "");
    } catch (const std::exception& error) {
        finish("unavailable", std::string(step) + ": " + error.what());
    }
}

void capture_roster(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream head;
    head << "{\"schema\":1,\"type\":\"roster\",\"nonce\":" << request.nonce
         << ",\"observedAtTick\":" << GetTickCount64();
    TeamPreviewMethods& methods = team_preview_methods();
    void* user = nullptr;
    ScopedUserReadGuard guard{user};
    const bool acquired = roots.ready() && g_app_model_read_user_method &&
        safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) &&
        user;
    void* heroes = nullptr;
    void* dictionary = nullptr;
    const char* reason = !acquired ? "user_unavailable"
        : !methods.resolved || !methods.hero_by_id ? "methods_unavailable"
        : !safe_runtime_invoke_object(methods.get_heroes, user, &heroes) || !heroes ? "heroes_unavailable"
        : !raw_invoke(methods.hero_by_id, heroes, nullptr, &dictionary) || !dictionary ? "roster_unavailable"
        : nullptr;
    std::ostringstream output;
    output << head.str();
    std::size_t count = 0;
    if (!reason) {
        const IntObjectDictionaryItems items = read_int_object_dictionary(dictionary, kMaxRosterHeroes);
        if (!items.valid) {
            reason = "roster_unreadable";
        } else {
            output << ",\"status\":\"captured\",\"heroes\":[";
            for (std::size_t index = 0; index < items.count; ++index) {
                raid::capture::ScopedManagedRoots hero_roots(capture_root_api());
                void* hero = items.objects[index];
                if (!hero) continue;
                std::int32_t type_id = 0, grade = 0, level = 0, empower = 0;
                bool storage = false, bathhouse = false;
                safe_read_field(hero, "TypeId", nullptr, type_id);
                safe_read_field(hero, "Grade", nullptr, grade);
                safe_read_field(hero, "Level", nullptr, level);
                safe_read_field(hero, "EmpowerLevel", nullptr, empower);
                safe_read_field(hero, "InStorage", nullptr, storage);
                safe_read_field(hero, "InBathhouse", nullptr, bathhouse);
                if (type_id <= 0) continue;
                // HeroType.Rarity: 1 Common .. 6 Mythical.
                void* hero_type = nullptr;
                std::int32_t rarity = 0;
                if (methods.hero_get_type && safe_runtime_invoke_object(methods.hero_get_type, hero, &hero_type) &&
                    hero_type)
                    safe_read_field(hero_type, "Rarity", nullptr, rarity);
                output << (count ? "," : "") << "{\"i\":" << items.keys[index] << ",\"t\":" << type_id
                       << ",\"r\":" << rarity << ",\"g\":" << grade << ",\"l\":" << level << ",\"e\":" << empower;
                void* power = nullptr;
                void* power_parameters[1] = {hero};
                double power_value = 0.0;
                if (methods.hero_power && raw_invoke(methods.hero_power, heroes, power_parameters, &power) &&
                    raw_unbox_double(power, &power_value))
                    output << ",\"p\":" << static_cast<std::int64_t>(power_value);
                if (storage) output << ",\"s\":1";
                if (bathhouse) output << ",\"b\":1";
                output << '}';
                ++count;
            }
            output << "]}";
        }
    }
    std::string payload = reason
        ? head.str() + ",\"status\":\"unavailable\",\"reason\":\"" + reason + "\"}"
        : output.str();
    if (payload.size() >= sizeof(g_shared_state->team_data.data))
        payload = head.str() + ",\"status\":\"unavailable\",\"reason\":\"capacity_exceeded\"}";
    publish_shared_json(g_shared_state->team_data, payload);
    diagnostic("roster_" + std::string(reason ? std::string("unavailable reason=") + reason
                                              : "captured heroes=" + std::to_string(count)) +
               " bytes=" + std::to_string(payload.size()));
}

// Names, descriptions and cooldowns of these skill types from the static data
// (the bosses' skills, for labelling enemy actions in simulation reports),
// including hidden and passive ones. Read only.
void capture_skill_types(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    if (!roots.ready()) {
        publish_shared_json(g_shared_state->team_data,
            "{\"schema\":1,\"type\":\"skill_types\",\"nonce\":" + std::to_string(request.nonce) +
            ",\"status\":\"unavailable\",\"reason\":\"capture_gc_roots_unavailable\"}");
        return;
    }
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"skill_types\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64() << ",\"status\":\"captured\",\"skills\":[";
    std::ostringstream missing;
    bool first_skill = true;
    bool first_missing = true;
    std::size_t found = 0;
    const std::size_t count = (std::min)(static_cast<std::size_t>(request.count), kBonusRequestHeroes);
    for (std::size_t index = 0; index < count; ++index) {
        const std::int32_t type_id = request.hero_ids[index];
        void* skill_type = find_static_skill_type(type_id);
        if (skill_type && append_static_skill_json(output, skill_type, 0, 0, first_skill, true)) {
            ++found;
        } else if (type_id > 0) {
            missing << (first_missing ? "" : ",") << type_id;
            first_missing = false;
        }
    }
    output << "],\"missing\":[" << missing.str() << "]}";
    std::string payload = output.str();
    if (payload.size() >= sizeof(g_shared_state->team_data.data))
        payload = "{\"schema\":1,\"type\":\"skill_types\",\"nonce\":" + std::to_string(request.nonce) +
                  ",\"status\":\"unavailable\",\"reason\":\"capacity_exceeded\"}";
    publish_shared_json(g_shared_state->team_data, payload);
    diagnostic("skill_types_captured found=" + std::to_string(found) + " bytes=" +
               std::to_string(payload.size()));
}

// The current account's bonuses for the requested heroes (by hero id) and every
// area: what a battle adds to a saved team's own gear (tools/team_setups.py).
void capture_account_bonuses(const BonusRequest& request) {
    if (!g_shared_state) return;
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    std::ostringstream output;
    output << "{\"schema\":1,\"type\":\"account_bonuses\",\"nonce\":" << request.nonce
           << ",\"observedAtTick\":" << GetTickCount64();
    TeamPreviewMethods& methods = team_preview_methods();
    void* user = nullptr;
    ScopedUserReadGuard guard{user};
    const bool acquired = roots.ready() && g_app_model_read_user_method &&
        safe_runtime_invoke_nullable_int_none(g_app_model_read_user_method, refresh_app_model_instance(), &user) &&
        user;
    void* heroes = nullptr;
    const char* reason = !acquired ? "user_unavailable"
        : !methods.resolved ? "methods_unavailable"
        : !safe_runtime_invoke_object(methods.get_heroes, user, &heroes) || !heroes ? "heroes_unavailable"
        : nullptr;
    if (reason) {
        output << ",\"status\":\"unavailable\",\"reason\":\"" << reason << '"';
    } else {
        void* academy = nullptr;
        void* village = nullptr;
        if (methods.get_academy) safe_runtime_invoke_object(methods.get_academy, user, &academy);
        if (methods.get_village) safe_runtime_invoke_object(methods.get_village, user, &village);
        output << ",\"status\":\"captured\",\"heroes\":[";
        const std::size_t count = (std::min)(static_cast<std::size_t>(request.count), kBonusRequestHeroes);
        const bool by_type = (request.kind & 0xFF) == kRequestBonusesByType;
        for (std::size_t index = 0; index < count; ++index) {
            if (by_type) {
                // Bonuses depend on the hero type only, so heroes this account
                // does not own (an imported author's team) get them as well.
                const std::int32_t type_id = request.hero_ids[index];
                void* hero_type = type_id > 0 ? find_static_hero_type(type_id) : nullptr;
                output << (index ? "," : "") << "{\"typeId\":" << type_id;
                if (!hero_type) {
                    output << ",\"missing\":true}";
                    continue;
                }
                output << ",\"setup\":{";
                bool first_part = true;
                append_account_parts(output, first_part, methods, academy, village, hero_type);
                output << "}}";
                continue;
            }
            std::int32_t hero_id = request.hero_ids[index];
            void* hero = nullptr;
            void* parameters[1] = {&hero_id};
            output << (index ? "," : "") << "{\"heroId\":" << hero_id;
            if (hero_id <= 0 || !raw_invoke(methods.get_hero, heroes, parameters, &hero) || !hero) {
                output << ",\"missing\":true}";
                continue;
            }
            std::int32_t type_id = 0;
            safe_read_field(hero, "TypeId", nullptr, type_id);
            void* hero_type = nullptr;
            if (methods.hero_get_type) safe_runtime_invoke_object(methods.hero_get_type, hero, &hero_type);
            output << ",\"typeId\":" << type_id << ",\"setup\":{";
            bool first_part = true;
            append_account_parts(output, first_part, methods, academy, village, hero_type);
            output << "}}";
        }
        output << ']';
        append_observatory(output, methods, village);
    }
    output << '}';
    const std::string payload = output.str();
    if (payload.size() >= sizeof(g_shared_state->account_bonuses.data)) {
        publish_shared_json(g_shared_state->account_bonuses,
                            "{\"schema\":1,\"type\":\"account_bonuses\",\"nonce\":" + std::to_string(request.nonce) +
                            ",\"status\":\"unavailable\",\"reason\":\"capacity_exceeded\"}");
        return;
    }
    publish_shared_json(g_shared_state->account_bonuses, payload);
    diagnostic("account_bonuses_captured nonce=" + std::to_string(request.nonce) +
               (reason ? std::string(" reason=") + reason : std::string{}));
}

void capture_selection_state(void* self, const char* reason,
                             void* selection_user,
                             bool publish_unchanged) {
    const bool is_chimera = self && object_has_class_name(
        self, "HeroesSelectionChimeraDialogContext");
    const bool is_hydra = self && object_has_class_name(
        self, "HeroesSelectionHydraDialogContext");
    if (!is_chimera && !is_hydra) {
        return;
    }
    raid::capture::ScopedManagedRoots roots(capture_root_api());
    if (!roots.ready() || !roots.keep(self) || !roots.keep(selection_user)) return;
    void* acquired_selection_user = nullptr;
    ScopedUserReadGuard acquired_guard{acquired_selection_user};
    if (selection_user) {
        g_selection_user.store(selection_user, std::memory_order_release);
    } else if (safe_runtime_invoke_nullable_int_none(
                   g_app_model_read_user_method,
                   refresh_app_model_instance(),
                   &acquired_selection_user)) {
        // UserReadGuard is valid only for its acquisition scope.  HeroPicked
        // does not provide a guard and does not necessarily trigger Refresh,
        // so delayed selection capture must acquire a fresh one rather than
        // reusing the disposed guard from an earlier Refresh callback.
        selection_user = acquired_selection_user;
    }
    const MethodInfo* filled_method = is_hydra
        ? g_hydra_selection_filled_method
        : g_selection_filled_method;
    const MethodInfo* heroes_method = is_hydra
        ? g_hydra_selection_heroes_method
        : g_selection_heroes_method;
    const MethodInfo* hero_method = is_hydra
        ? g_hydra_selection_hero_method
        : g_selection_hero_method;
    const MethodInfo* area_method = is_hydra
        ? g_hydra_selection_area_method
        : g_selection_area_method;
    const MethodInfo* stage_method = is_hydra
        ? g_hydra_selection_stage_method
        : g_selection_stage_method;
    const MethodInfo* quick_method = is_hydra
        ? g_hydra_quick_battle_active_method
        : g_quick_battle_active_method;
    SelectionSnapshot snapshot{};
    snapshot.hydra = is_hydra;
    SelectionSnapshot previous{};
    AcquireSRWLockShared(&g_ui_state_lock);
    previous = g_selection_snapshot;
    ReleaseSRWLockShared(&g_ui_state_lock);
    void* heroes_array = nullptr;
    void* auto_checkbox = nullptr;
    void* quick_checkbox = nullptr;
    const bool filled_read = runtime_get_bool(
        filled_method, self, &snapshot.filled);
    const bool heroes_read = safe_runtime_invoke_object(
        heroes_method, self, &heroes_array);
    const IntArraySnapshot heroes = read_int_array(heroes_array);
    const bool area_read = runtime_get_int(
        area_method, self, &snapshot.area_id);
    const bool stage_read = runtime_get_int(
        stage_method, self, &snapshot.stage_id);
    const bool auto_object_read = safe_read_field(
        self, "_autoBattleCheckbox", nullptr, auto_checkbox);
    const bool quick_object_read = safe_read_field(
        self, "_quickBattleCheckbox", nullptr, quick_checkbox);
    const bool auto_read = auto_object_read && auto_checkbox &&
        runtime_get_bool(g_auto_battle_selected_method, auto_checkbox,
                         &snapshot.auto_battle);
    const bool quick_read = quick_object_read && quick_checkbox &&
        runtime_get_bool(quick_method, quick_checkbox,
                         &snapshot.quick_battle);
    snapshot.hero_count =
        (std::min)(heroes.count, snapshot.hero_ids.size());
    for (std::size_t index = 0; index < snapshot.hero_count; ++index) {
        snapshot.hero_ids[index] = heroes.values[index];
        if (selection_user) {
            resolve_selected_hero_type_id(
                self, selection_user, snapshot.hero_ids[index],
                hero_method,
                &snapshot.hero_type_ids[index]);
        }
        if (snapshot.hero_type_ids[index] <= 0) {
            for (std::size_t previous_index = 0;
                 previous_index < previous.hero_count; ++previous_index) {
                if (previous.hero_ids[previous_index] ==
                    snapshot.hero_ids[index]) {
                    snapshot.hero_type_ids[index] =
                        previous.hero_type_ids[previous_index];
                    break;
                }
            }
        }
    }
    if (selection_user && heroes_read && heroes.valid) {
        try {
            capture_team_preview(selection_user, snapshot);
        } catch (...) {
            // Preview is optional; leave the game's selection callback intact.
            try { diagnostic("team_preview_native_exception"); } catch (...) {}
        }
    }
    if (acquired_selection_user) {
        if (!safe_runtime_invoke_void(g_user_read_guard_dispose_method,
                                      acquired_selection_user)) {
            diagnostic("selection_user_guard_dispose_failed");
        }
        acquired_selection_user = nullptr;
        selection_user = nullptr;
    }
    snapshot.valid = filled_read && heroes_read && heroes.valid && area_read &&
                     stage_read && auto_read && quick_read;
    if (snapshot.valid) {
        for (std::size_t index = 0; index < snapshot.hero_count; ++index) {
            const bool has_hero = snapshot.hero_ids[index] > 0;
            const bool has_type = snapshot.hero_type_ids[index] > 0;
            if (has_hero != has_type) {
                snapshot.valid = false;
            }
            for (std::size_t previous = 0; previous < index; ++previous) {
                if (has_hero &&
                    snapshot.hero_ids[index] == snapshot.hero_ids[previous]) {
                    snapshot.valid = false;
                }
            }
        }
    }
    AcquireSRWLockExclusive(&g_ui_state_lock);
    g_selection_snapshot = snapshot;
    ReleaseSRWLockExclusive(&g_ui_state_lock);
    g_selection_context.store(self, std::memory_order_release);
    g_result_context.store(nullptr, std::memory_order_release);
    AcquireSRWLockExclusive(&g_result_confirmation_lock);
    g_result_confirmation.observe_selection();
    ReleaseSRWLockExclusive(&g_result_confirmation_lock);
    g_screen_state.store(kScreenTeamSelection, std::memory_order_release);
    if (!publish_unchanged && selection_snapshots_equal(snapshot, previous)) {
        return;
    }
    if (g_shared_state) {
        std::ostringstream catalog;
        catalog << "{\"type\":\"hero_catalog_state\",\"heroes\":";
        append_static_hero_catalog(catalog, snapshot.hero_type_ids,
                                   snapshot.hero_count);
        catalog << '}';
        publish_shared_json(g_shared_state->decision, catalog.str());
        publish_shared_json(g_shared_state->battle_ledger, "");
    }
    publish_lifecycle(reason ? reason : "team_selection_observed");
    diagnostic("team_selection_observed valid=" +
               std::to_string(snapshot.valid ? 1 : 0) +
               " filled=" + std::to_string(snapshot.filled ? 1 : 0) +
               " heroes=" + std::to_string(snapshot.hero_count) +
               " hero_types=" +
               std::to_string(std::count_if(
                   snapshot.hero_type_ids.begin(),
                   snapshot.hero_type_ids.begin() + snapshot.hero_count,
                   [](std::int32_t value) { return value > 0; })) +
               " auto=" + std::to_string(snapshot.auto_battle ? 1 : 0) +
               " quick=" + std::to_string(snapshot.quick_battle ? 1 : 0));
}

void capture_result_state(void* self, std::int64_t returned_damage) {
    const bool is_chimera = self && object_has_class_name(
        self, "BattleFinishAllianceChimeraDialogContext");
    const bool is_hydra = self && object_has_class_name(
        self, "BattleFinishAllianceHydraDialogContext");
    if (!is_chimera && !is_hydra) {
        return;
    }
    // TotalDamageDealt can be read independently of a visible result dialog.
    // Only a matching OnEnabled observation may publish a result screen.
    refresh_result_battle_completion();
    const auto confirmation = result_confirmation_snapshot();
    if (!confirmation.is_open(reinterpret_cast<std::uintptr_t>(self))) {
        // Preserve one ignored getter observation per battle, without flooding
        // the bounded history on repeated binding reads.
        if (confirmation.generation && g_ignored_result_generation.exchange(confirmation.generation) != confirmation.generation)
            publish_lifecycle("result_damage_read_without_open_dialog");
        return;
    }
    std::int64_t damage = returned_damage;
    std::int64_t stored_damage = 0;
    std::int64_t points = 0;
    std::int32_t completed = -1;
    if (safe_read_field(self, "Damage", nullptr, stored_damage) &&
        stored_damage >= 0) {
        damage = stored_damage;
    }
    safe_read_field(self, "CompetitionPoints", nullptr, points);
    if (damage <= 0) {
        damage = g_last_chimera_damage.load(std::memory_order_acquire);
    }
    if (points <= 0) {
        points = g_last_chimera_competition_points.load(
            std::memory_order_acquire);
    }
    if (is_chimera) {
        runtime_get_int(g_result_completed_challenges_method, self,
                        &completed);
    }
    std::array<std::int32_t, 256> completed_ids{};
    std::size_t completed_id_count = 0;
    if (is_chimera) {
        AcquireSRWLockShared(&g_completed_challenges_lock);
        completed_id_count = g_last_completed_challenge_count;
        std::copy_n(g_last_completed_challenge_ids.begin(),
                    completed_id_count, completed_ids.begin());
        ReleaseSRWLockShared(&g_completed_challenges_lock);
    }
    g_result_context.store(self, std::memory_order_release);
    g_selection_context.store(nullptr, std::memory_order_release);
    g_screen_state.store(kScreenResult, std::memory_order_release);
    if (g_shared_state) {
        std::ostringstream output;
        output << "{\"type\":\"battle_ledger\",\"pid\":"
               << GetCurrentProcessId()
               << ",\"bossMode\":\""
               << (is_hydra ? "hydra" : "chimera") << "\""
               << ",\"screen\":\"result\",\"damage\":" << damage
               << ",\"competitionPoints\":" << points
               << ",\"completedChallengeCount\":" << completed
               << ",\"completedChallengeIds\":[";
        for (std::size_t index = 0; index < completed_id_count; ++index) {
            if (index) {
                output << ',';
            }
            output << completed_ids[index];
        }
        output << ']'
               << ",\"disposition\":\"awaiting_user\""
               << ",\"resultSaved\":false,\"automaticRestart\":false"
               << ",\"battleGeneration\":" << confirmation.generation
               << ",\"resultOpenedAtTick\":" << confirmation.opened_tick
               << ",\"confirmed\":"
               << (confirmation.permits_restart(reinterpret_cast<std::uintptr_t>(self)) ? "true" : "false")
               << ",\"observedAtTick\":" << GetTickCount64();
        AcquireSRWLockShared(&g_result_confirmation_lock);
        output << ",\"terminalState\":" << g_terminal_battle_json;
        ReleaseSRWLockShared(&g_result_confirmation_lock);
        output << '}';
        publish_shared_json(g_shared_state->battle_ledger, output.str());
    }
    publish_lifecycle("result_screen_observed");
    diagnostic(std::string(is_hydra ? "hydra" : "chimera") +
               "_result_observed damage=" + std::to_string(damage) +
               " points=" + std::to_string(points) +
               " completed=" + std::to_string(completed));
}

void __fastcall hook_selection_on_enabled(void* self,
                                           const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_selection_on_enabled(self, method);
    g_selection_user.store(nullptr, std::memory_order_release);
    g_last_chimera_damage.store(0, std::memory_order_release);
    g_last_chimera_competition_points.store(0, std::memory_order_release);
    reset_hydra_damage_tracker();
    refresh_chimera_rotation_catalog(false);
    reset_team_preview_capture();
    capture_selection_state(self, "team_selection_enabled");
    if (g_game_window) {
        SetTimer(g_game_window, kSelectionCaptureTimerId,
                 kSelectionCaptureIntervalMs, nullptr);
    }
}

void __fastcall hook_selection_on_disabled(void* self,
                                            const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_selection_on_disabled(self, method);
    if (g_selection_context.load(std::memory_order_acquire) == self) {
        if (g_game_window) {
            KillTimer(g_game_window, kSelectionCaptureTimerId);
        }
        g_selection_context.store(nullptr, std::memory_order_release);
        g_selection_user.store(nullptr, std::memory_order_release);
        AcquireSRWLockExclusive(&g_ui_state_lock);
        g_selection_snapshot = {};
        ReleaseSRWLockExclusive(&g_ui_state_lock);
        if (g_screen_state.load(std::memory_order_acquire) ==
            kScreenTeamSelection) {
            g_screen_state.store(kScreenUnknown, std::memory_order_release);
        }
        publish_lifecycle("team_selection_disabled");
    }
}

void __fastcall hook_selection_refresh(void* self, void* user,
                                       const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_selection_refresh(self, user, method);
    capture_selection_state(self, "team_selection_refreshed", user);
    if (g_game_window) {
        SetTimer(g_game_window, kSelectionCaptureTimerId,
                 kSelectionCaptureIntervalMs, nullptr);
    }
}

void __fastcall hook_selection_start_battle_click(void* self,
                                                   const MethodInfo* method) {
    HookCallScope hook_call_scope;
    AcquireSRWLockExclusive(&g_ui_state_lock);
    g_last_started_selection = g_selection_snapshot;
    ReleaseSRWLockExclusive(&g_ui_state_lock);
    g_original_selection_start_battle_click(self, method);
}

void __fastcall hook_hydra_selection_on_enabled(void* self,
                                                 const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_hydra_selection_on_enabled(self, method);
    g_selection_user.store(nullptr, std::memory_order_release);
    g_last_chimera_damage.store(0, std::memory_order_release);
    g_last_chimera_competition_points.store(0, std::memory_order_release);
    reset_hydra_damage_tracker();
    reset_team_preview_capture();
    capture_selection_state(self, "hydra_team_selection_enabled");
    if (g_game_window) {
        SetTimer(g_game_window, kSelectionCaptureTimerId,
                 kSelectionCaptureIntervalMs, nullptr);
    }
}

void __fastcall hook_pve_selection_on_enabled(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_pve_selection_on_enabled(self, method);
    note_ui_screen(self);
    // Only the plain campaign and dungeon dialog: Faction Wars and Champion
    // Journey derive from it and are not the daily board's.
    if (!self || (!object_has_class_name(self, "HeroesSelectionPveDialogContext") &&
                  !object_has_class_name(self, "HeroesSelectionFractionWarsDialogContext"))) return;
    const std::uintptr_t root = capture_root_new(self);
    if (!root) return;
    const std::uintptr_t previous = g_pve_selection_root.exchange(root, std::memory_order_acq_rel);
    if (previous) capture_root_free(previous);
    g_pve_selection_generation.fetch_add(1, std::memory_order_acq_rel);
}

// The tracked screen kind of an object's class (-1: none), cached per class: the
// shared OnEnabled targets see every context. Game thread only.
std::atomic<void*> g_ui_screen_class[kUiScreens]{};  // each kind's class once seen

int ui_kind_of(void* self) {
    void* klass = nullptr;
    if (!self || !safe_read(self, 0, klass) || !klass) return -1;
    for (int kind = 0; kind < kUiScreens; ++kind)
        if (g_ui_screen_class[kind].load(std::memory_order_acquire) == klass) return kind;
    for (int kind = 0; kind < kUiScreens; ++kind) {
        if (!object_has_class_name(self, kUiScreenClasses[kind])) continue;
        void* empty = nullptr;
        g_ui_screen_class[kind].compare_exchange_strong(empty, klass, std::memory_order_acq_rel);
        return kind;
    }
    return -1;
}

void note_ui_screen(void* self) {
    if (!self) return;
    const int found = ui_kind_of(self);
    for (int kind = found; kind >= 0; kind = -1) {
        const std::uintptr_t root = capture_root_new(self);
        if (!root) return;
        if (const std::uintptr_t previous = g_ui_roots[kind].exchange(root, std::memory_order_acq_rel))
            capture_root_free(previous);
        g_ui_enabled_at[kind].store(GetTickCount64(), std::memory_order_release);
        return;
    }
}

template <int Slot>
void __fastcall hook_ui_on_enabled(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_ui_on_enabled[Slot](self, method);
    note_ui_screen(self);
}

template <std::size_t... Slots>
std::array<void*, sizeof...(Slots)> ui_detours(std::index_sequence<Slots...>) {
    return {reinterpret_cast<void*>(&hook_ui_on_enabled<static_cast<int>(Slots)>)...};
}

void remember_arena_selection(void* self, int mode) {
    const std::uintptr_t root = capture_root_new(self);
    if (!root) return;
    const std::uintptr_t previous = g_arena_selection_root.exchange(root, std::memory_order_acq_rel);
    if (previous) capture_root_free(previous);
    g_arena_selection_mode.store(mode, std::memory_order_release);
    g_arena_selection_generation.fetch_add(1, std::memory_order_acq_rel);
}

void __fastcall hook_selection_base_on_enabled(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_selection_base_on_enabled(self, method);
    note_ui_screen(self);
    // Shared by every team selection without an OnEnabled of its own: only Classic Arena's.
    if (self && object_has_class_name(self, "HeroesSelectionArenaDialogContext"))
        remember_arena_selection(self, kArenaClassic);
}

void __fastcall hook_arena3x3_selection_on_enabled(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_arena3x3_selection_on_enabled(self, method);
    note_ui_screen(self);
    if (self && object_has_class_name(self, "HeroesSelectionArena3x3DialogContext"))
        remember_arena_selection(self, kArenaTag);
}

void __fastcall hook_hydra_selection_on_disabled(void* self,
                                                  const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_hydra_selection_on_disabled(self, method);
    if (g_selection_context.load(std::memory_order_acquire) == self) {
        if (g_game_window) {
            KillTimer(g_game_window, kSelectionCaptureTimerId);
        }
        g_selection_context.store(nullptr, std::memory_order_release);
        g_selection_user.store(nullptr, std::memory_order_release);
        AcquireSRWLockExclusive(&g_ui_state_lock);
        g_selection_snapshot = {};
        ReleaseSRWLockExclusive(&g_ui_state_lock);
        if (g_screen_state.load(std::memory_order_acquire) ==
            kScreenTeamSelection) {
            g_screen_state.store(kScreenUnknown, std::memory_order_release);
        }
        publish_lifecycle("hydra_team_selection_disabled");
    }
}

void __fastcall hook_hydra_selection_refresh(void* self, void* user,
                                              const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_hydra_selection_refresh(self, user, method);
    capture_selection_state(self, "hydra_team_selection_refreshed", user);
    if (g_game_window) {
        SetTimer(g_game_window, kSelectionCaptureTimerId,
                 kSelectionCaptureIntervalMs, nullptr);
    }
}

void __fastcall hook_hydra_selection_start_battle_click(
    void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    // The selection timer may be up to 500 ms behind a final team edit.
    // Read the same UI state synchronously before retaining the start team.
    capture_selection_state(self, "hydra_team_selection_before_start", nullptr,
                            false);
    AcquireSRWLockExclusive(&g_ui_state_lock);
    g_last_started_selection = g_selection_snapshot;
    ReleaseSRWLockExclusive(&g_ui_state_lock);
    g_original_hydra_selection_start_battle_click(self, method);
}

template <std::size_t Slot>
void __fastcall hook_result_ui(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    const bool chimera = object_has_class_name(self, "BattleFinishAllianceChimeraDialogContext");
    const bool hydra = object_has_class_name(self, "BattleFinishAllianceHydraDialogContext");
    const bool watched = (chimera && g_result_ui_ready[0].load()) ||
                         (hydra && g_result_ui_ready[1].load());
    if constexpr (Slot % 2 == 1) {
        if (watched) {
            AcquireSRWLockExclusive(&g_result_confirmation_lock);
            if (g_result_confirmation.dialog == reinterpret_cast<std::uintptr_t>(self))
                g_result_confirmation.close_dialog();
            ReleaseSRWLockExclusive(&g_result_confirmation_lock);
            if (g_result_context.load() == self) {
                g_result_context.store(nullptr);
                if (g_screen_state.load() == kScreenResult) g_screen_state.store(kScreenUnknown);
                publish_lifecycle("result_dialog_disabled");
            }
        }
        g_original_result_ui[Slot](self, method);
    } else {
        // OnEnabled can return after nested UI callbacks have already entered
        // preparation or another battle. Preserve its entry identity.
        const auto callback_epoch = result_confirmation_snapshot().ui_epoch;
        g_original_result_ui[Slot](self, method);
        note_ui_screen(self);  // the result dialogs may share this OnEnabled
        if (watched) {
            AcquireSRWLockExclusive(&g_result_confirmation_lock);
            const bool accepted = g_result_confirmation.open_dialog(
                reinterpret_cast<std::uintptr_t>(self), GetTickCount64(), callback_epoch);
            ReleaseSRWLockExclusive(&g_result_confirmation_lock);
            if (accepted) capture_result_state(self, 0);
            else publish_lifecycle("stale_result_dialog_ignored");
        }
    }
}

std::int64_t __fastcall hook_result_total_damage(void* self,
                                                 const MethodInfo* method) {
    HookCallScope hook_call_scope;
    const std::int64_t damage = g_original_result_total_damage(self, method);
    capture_result_state(self, damage);
    return damage;
}

std::int64_t __fastcall hook_hydra_result_total_damage(
    void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    const std::int64_t damage =
        g_original_hydra_result_total_damage(self, method);
    capture_result_state(self, damage);
    return damage;
}

void __fastcall hook_hydra_damage_counter_change(
    void* self, std::int64_t value, std::int32_t head_id,
    const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_hydra_damage_counter_change(self, value, head_id, method);
    // HydraDamageCounter keeps Dictionary<int, long>[headId] at the greatest
    // value observed for that head and displays the sum. Mirror that exact
    // signal instead of tying battle damage to replaceable BattleHero objects.
    observe_hydra_ui_damage(head_id, value);
}

void __fastcall hook_on_enabled(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    // UI contexts can be reused across battles, so pointer changes alone do
    // not identify a new battle.
    begin_result_battle_generation();
    g_original_on_enabled(self, method);
    AcquireSRWLockExclusive(&g_completed_challenges_lock);
    g_last_completed_challenge_count = 0;
    ReleaseSRWLockExclusive(&g_completed_challenges_lock);
    if (g_game_window) {
        KillTimer(g_game_window, kSelectionCaptureTimerId);
    }
    capture_battle_context(self);
    g_selection_context.store(nullptr, std::memory_order_release);
    g_selection_user.store(nullptr, std::memory_order_release);
    g_result_context.store(nullptr, std::memory_order_release);
    g_screen_state.store(kScreenUnknown, std::memory_order_release);
    if (g_shared_state) {
        publish_shared_json(g_shared_state->decision, "");
        publish_shared_json(g_shared_state->battle_ledger, "");
    }
    publish_lifecycle("battle_context_enabled_unverified");
}

void __fastcall hook_on_disabled(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    refresh_result_battle_completion();
    g_original_on_disabled(self, method);
    if (g_battle_context.load(std::memory_order_acquire) == self) {
        g_battle_context.store(nullptr, std::memory_order_release);
        g_command_generator.store(nullptr, std::memory_order_release);
        g_battle_processor.store(nullptr, std::memory_order_release);
        g_battle_mode.store(nullptr, std::memory_order_release);
        g_battle_hud_context.store(nullptr, std::memory_order_release);
        clear_active_skill_data();
        clear_executed_turn();
        if (g_shared_state) {
            publish_shared_json(g_shared_state->decision, "");
        }
        if (g_screen_state.load() == kScreenBattle)
            g_screen_state.store(kScreenUnknown, std::memory_order_release);
        publish_lifecycle("battle_context_disabled");
        diagnostic("battle_context_cleared");
    }
}

void __fastcall hook_request_command(void* self, const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_request_command(self, method);
    capture_generator_state("request_command", self);
    g_command_generator.store(self, std::memory_order_release);
    if (!g_game_window ||
        !SetTimer(g_game_window, kDecisionCaptureTimerId, 75, nullptr)) {
        capture_decision_state(self);
    }
}

void __fastcall hook_push_active_skill_data(void* self, void* skill_data_list,
                                             const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_original_push_active_skill_data(self, skill_data_list, method);
    g_battle_hud_context.store(self, std::memory_order_release);
    void* mode = g_battle_mode.load(std::memory_order_acquire);
    const BattleRuntimeState runtime = read_battle_runtime_state(mode);
    if (runtime.valid && runtime.active_hero_valid) {
        const bool catalog_identity_changed =
            g_skill_catalog_active_hero_id.load(std::memory_order_acquire) !=
                runtime.active_hero_id ||
            g_skill_catalog_active_hero_type_id.load(
                std::memory_order_acquire) != runtime.active_hero_type_id ||
            g_skill_catalog_active_hero_form_index.load(
                std::memory_order_acquire) != runtime.active_hero_form_index ||
            g_skill_catalog_active_hero_skills_update_counter.load(
                std::memory_order_acquire) !=
                runtime.active_hero_skills_update_counter;
        if (catalog_identity_changed) {
            clear_active_skill_data();
        }
        remember_active_skill_data(skill_data_list);
        g_skill_catalog_active_hero_id.store(runtime.active_hero_id,
                                             std::memory_order_release);
        g_skill_catalog_active_hero_type_id.store(
            runtime.active_hero_type_id, std::memory_order_release);
        g_skill_catalog_active_hero_turn_count.store(
            runtime.active_hero_turn_count, std::memory_order_release);
        g_skill_catalog_active_hero_form_index.store(
            runtime.active_hero_form_index, std::memory_order_release);
        g_skill_catalog_active_hero_skills_update_counter.store(
            runtime.active_hero_skills_update_counter,
            std::memory_order_release);
    }
    diagnostic("active_skill_data_pushed count=" +
               std::to_string(active_skill_data_snapshot().count));
    void* generator = g_command_generator.load(std::memory_order_acquire);
    if (generator) {
        if (!g_game_window ||
            !SetTimer(g_game_window, kDecisionCaptureTimerId, 75, nullptr)) {
            capture_decision_state(generator);
        }
    }
}

void __fastcall hook_battle_hud_pause_click(void* self,
                                             const MethodInfo* method) {
    HookCallScope hook_call_scope;
    diagnostic("battle_hud_pause_clicked");
    if (g_takeover_state.load(std::memory_order_acquire) == 1 &&
        g_screen_state.load(std::memory_order_acquire) == kScreenBattle) {
        interrupt_takeover("game_pause_clicked",
                           "battle_hud_pause_button");
    }
    g_original_battle_hud_pause_click(self, method);
}

void __fastcall hook_select_skill(void* self, std::int32_t skill_id,
                                  const MethodInfo* method) {
    HookCallScope hook_call_scope;
    diagnostic("select_skill skill_id=" + std::to_string(skill_id));
    g_original_select_skill(self, skill_id, method);
    capture_generator_state("select_skill_state", self);
}

void __fastcall hook_select_target(void* self, std::int32_t actor_id,
                                   const MethodInfo* method) {
    HookCallScope hook_call_scope;
    diagnostic("select_target actor_id=" + std::to_string(actor_id));
    g_original_select_target(self, actor_id, method);
    capture_generator_state("select_target_state", self);
}

void __fastcall hook_mode_select_skill(void* self, void* skill_data,
                                       const MethodInfo* method) {
    HookCallScope hook_call_scope;
    std::ostringstream message;
    message << "ui_select_skill mode=" << self << " skill_data=" << skill_data;
    diagnostic(message.str());
    g_battle_mode.store(self, std::memory_order_release);
    remember_single_skill_data(skill_data);
    capture_mode_state("ui_select_skill_state", self);
    capture_skill_data("ui_select_skill_data_before", skill_data);
    g_original_mode_select_skill(self, skill_data, method);
    capture_skill_data("ui_select_skill_data_after", skill_data);
}

void __fastcall hook_context_select_target(void* self, std::int32_t hero_id,
                                           const MethodInfo* method) {
    HookCallScope hook_call_scope;
    diagnostic("ui_select_target hero_id=" + std::to_string(hero_id));
    capture_battle_context(self);
    g_original_context_select_target(self, hero_id, method);
}

void* __fastcall hook_get_acceptable_targets(void* self, void* skill_data,
                                             const MethodInfo* method) {
    HookCallScope hook_call_scope;
    g_battle_mode.store(self, std::memory_order_release);
    remember_single_skill_data(skill_data);
    void* result = g_original_get_acceptable_targets(self, skill_data, method);
    capture_skill_data("acceptable_targets_skill", skill_data);
    diagnostic_dictionary_keys("acceptable_target_ids", result);

    void* actors = nullptr;
    void* bosses = nullptr;
    safe_read(self, layout(kModeActors), actors);
    safe_read(self, layout(kModeBosses), bosses);
    diagnostic_dictionary_keys("actor_ui_ids", actors);
    diagnostic_dictionary_keys("boss_ui_ids", bosses);
    std::int32_t skill_type_id = 0;
    safe_read(skill_data, layout(kSkillTypeId), skill_type_id);
    diagnostic_actor_names("actor_name", actors, skill_type_id);
    diagnostic_actor_names("boss_name", bosses, skill_type_id);
    capture_battle_state(self, skill_data, result, actors, bosses);
    void* generator = nullptr;
    if (safe_read(self, layout(kModeGenerator), generator) && generator) {
        capture_decision_state(generator);
    }
    return result;
}

void __fastcall hook_create_manual_command(void* self, std::int32_t target_id,
                                           std::int32_t skill_id,
                                           const MethodInfo* method) {
    HookCallScope hook_call_scope;
    diagnostic("create_manual_command target_id=" + std::to_string(target_id) +
               " skill_id=" + std::to_string(skill_id));
    capture_generator_state("create_manual_command_state", self);
    g_original_create_manual_command(self, target_id, skill_id, method);
}

void* native_method_pointer(const MethodLocation& location) {
    if (!location.method) {
        return nullptr;
    }
    void* pointer = *reinterpret_cast<void* const*>(location.method);
    MEMORY_BASIC_INFORMATION memory{};
    if (!pointer || !VirtualQuery(pointer, &memory, sizeof(memory)) ||
        memory.State != MEM_COMMIT) {
        return nullptr;
    }
    const DWORD executable = PAGE_EXECUTE | PAGE_EXECUTE_READ |
                             PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY;
    return (memory.Protect & executable) ? pointer : nullptr;
}


bool install_result_ui_hooks(const std::array<MethodLocation, 4>& methods) {
    const std::array<void*, 4> replacements{
        reinterpret_cast<void*>(&hook_result_ui<0>), reinterpret_cast<void*>(&hook_result_ui<1>),
        reinterpret_cast<void*>(&hook_result_ui<2>), reinterpret_cast<void*>(&hook_result_ui<3>)};
    std::array<void*, 4> installed{};
    std::array<bool, 4> ready{};
    for (std::size_t i = 0; i < methods.size(); ++i) {
        if (!methods[i].method || methods[i].parameter_count != 0) continue;
        void* pointer = native_method_pointer(methods[i]);
        if (!pointer) continue;
        bool duplicate = false;
        for (std::size_t j = 0; j < i; ++j) {
            if (installed[j] == pointer) {
                duplicate = true;
                ready[i] = ready[j] && (i % 2 == j % 2);
                break;
            }
        }
        if (duplicate) continue;
        if (MH_CreateHook(pointer, replacements[i], reinterpret_cast<void**>(&g_original_result_ui[i])) != MH_OK)
            continue;
        installed[i] = pointer;
        ready[i] = MH_EnableHook(pointer) == MH_OK;
    }
    g_result_ui_ready[0].store(ready[0] && ready[1]);
    g_result_ui_ready[1].store(ready[2] && ready[3]);
    diagnostic("result_dialog_hooks chimera=" + std::to_string(g_result_ui_ready[0].load()) +
               " hydra=" + std::to_string(g_result_ui_ready[1].load()));
    return g_result_ui_ready[0].load();
}

MethodLocation find_method_by_name(Il2CppApi& api, Il2CppClass* klass,
                                   const char* wanted);

// All Raid clients of one Windows user share Vuplex's Chromium cache directory
// ({persistentDataPath}/Vuplex.WebView/chromium-cache), and Chromium lets only
// one browser process use a cache directory. Tournaments and Events are web
// pages, so while one client's browser runs, the other clients' pages time out
// and the game reports a connection error. The game never stops its browser
// for good (a warmed-up web view is kept alive), so Vuplex's documented fix for
// several instances is used instead: a cache directory per instance, set
// before the browser starts. Before the game creates a web view
// (WebViewPlugin.WarmUp / WebViewPlugin.Instantiate), the agent sets
// StandaloneWebView.CachePath to .../Vuplex.WebView/chromium-cache-<userId>.
// While a browser runs, Vuplex refuses the change ("already running"), which
// is expected. The game stops and restarts its browser now and then, and the
// restarted browser falls back to the shared directory unless the path is set
// again, so it is set before every web view the game creates.
using StaticVoidMethod = void(__fastcall*)(const MethodInfo*);
using InstantiateWebViewMethod =
    void*(__fastcall*)(void*, bool, bool, const MethodInfo*);
StaticVoidMethod g_original_web_view_warm_up{};
InstantiateWebViewMethod g_original_web_view_instantiate{};
const MethodInfo* g_set_web_cache_path_method{};
const MethodInfo* g_persistent_data_path_method{};
std::atomic<bool> g_web_cache_path_ready{};
std::string g_web_cache_root;  // persistentDataPath; game main thread only

bool raw_runtime_invoke_static(const MethodInfo* method, void** parameters,
                               void** managed_exception) {
    if (!method || !managed_exception) {
        return false;
    }
    *managed_exception = nullptr;
    __try {
        g_api.runtime_invoke(method, nullptr, parameters, managed_exception);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool create_directory_utf8(const std::string& path) {
    const int length =
        MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, nullptr, 0);
    if (length <= 0) {
        return false;
    }
    std::wstring wide(static_cast<std::size_t>(length), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, wide.data(), length);
    return CreateDirectoryW(wide.c_str(), nullptr) ||
           GetLastError() == ERROR_ALREADY_EXISTS;
}

// Runs on the game's main thread, right before the game creates a web view.
void apply_account_web_cache_path() {
    if (!g_web_cache_path_ready.load(std::memory_order_acquire)) {
        return;
    }
    const std::int64_t user_id =
        capture_account_user_id(refresh_app_model_instance());
    if (user_id <= 0) {
        diagnostic("web_cache_path_waiting reason=no_user");
        return;  // Try again before the next web view.
    }
    if (g_web_cache_root.empty()) {
        void* data_path = nullptr;
        if (raw_invoke(g_persistent_data_path_method, nullptr, nullptr, &data_path)) {
            g_web_cache_root = il2cpp_string_utf8(data_path);
        }
        if (g_web_cache_root.empty()) {
            diagnostic("web_cache_path_failed reason=no_data_path");
            return;
        }
    }
    const std::string folder = g_web_cache_root + "/Vuplex.WebView";
    const std::string path = folder + "/chromium-cache-" + std::to_string(user_id);
    if (!create_directory_utf8(folder) || !create_directory_utf8(path)) {
        diagnostic("web_cache_path_failed reason=create_directory error=" +
                   std::to_string(GetLastError()));
        return;
    }
    Il2CppString* managed_path = nullptr;
    if (!raw_new_string(path.c_str(), &managed_path)) {
        diagnostic("web_cache_path_failed reason=string");
        return;
    }
    void* parameters[1] = {managed_path};
    void* exception = nullptr;
    if (!raw_runtime_invoke_static(g_set_web_cache_path_method, parameters,
                                   &exception)) {
        diagnostic("web_cache_path_failed reason=native_exception");
        return;
    }
    if (exception) {
        std::array<char, 1024> message{};
        std::array<char, 2048> stack{};
        raw_format_runtime_exception(exception, message.data(),
                                     static_cast<int>(message.size()),
                                     stack.data(), static_cast<int>(stack.size()));
        if (std::strstr(message.data(), "already running")) {
            return;  // The running browser keeps its directory until it stops.
        }
        diagnostic(std::string("web_cache_path_failed message=\"") +
                   json_escape(message.data()) + "\"");
        return;
    }
    diagnostic("web_cache_path_set path=\"" + json_escape(path) + "\"");
}

void __fastcall hook_web_view_warm_up(const MethodInfo* method) {
    HookCallScope hook_call_scope;
    apply_account_web_cache_path();
    g_original_web_view_warm_up(method);
}

void* __fastcall hook_web_view_instantiate(void* root, bool open_links_externally,
                                           bool drag_within_page,
                                           const MethodInfo* method) {
    HookCallScope hook_call_scope;
    apply_account_web_cache_path();
    return g_original_web_view_instantiate(root, open_links_externally,
                                           drag_within_page, method);
}

bool hook_static_method(const MethodLocation& location, void* replacement,
                        void** original, const char* name) {
    void* pointer = native_method_pointer(location);
    if (!pointer) {
        diagnostic(std::string("web_cache_path_hook_missing method=") + name);
        return false;
    }
    const MH_STATUS create_status = MH_CreateHook(pointer, replacement, original);
    const MH_STATUS enable_status =
        create_status == MH_OK ? MH_EnableHook(pointer) : create_status;
    if (enable_status != MH_OK) {
        diagnostic(std::string("web_cache_path_hook_failed method=") + name +
                   " create=" + std::to_string(create_status) +
                   " enable=" + std::to_string(enable_status));
        return false;
    }
    return true;
}

bool install_web_cache_path_hooks(Il2CppApi& api) {
    const ClassLocation plugin =
        find_class_in_namespace(api, "Plarium.Plugins.WebView", "WebViewPlugin");
    const ClassLocation standalone =
        find_class_in_namespace(api, "Vuplex.WebView", "StandaloneWebView");
    const ClassLocation application =
        find_class_in_namespace(api, "UnityEngine", "Application");
    const MethodLocation warm_up =
        plugin.klass ? find_method_by_name(api, plugin.klass, "WarmUp")
                     : MethodLocation{};
    const MethodLocation instantiate =
        plugin.klass ? find_method_by_name(api, plugin.klass, "Instantiate")
                     : MethodLocation{};
    const MethodLocation set_cache_path =
        standalone.klass ? find_method_by_name(api, standalone.klass, "SetCachePath")
                         : MethodLocation{};
    const MethodLocation data_path =
        application.klass
            ? find_method_by_name(api, application.klass, "get_persistentDataPath")
            : MethodLocation{};
    if (warm_up.parameter_count != 0 || instantiate.parameter_count != 3 ||
        !set_cache_path.method || set_cache_path.parameter_count != 1 ||
        !data_path.method || data_path.parameter_count != 0) {
        diagnostic(std::string("web_cache_path_unavailable plugin=") +
                   (plugin.klass ? "1" : "0") + " standalone=" +
                   (standalone.klass ? "1" : "0") + " warm_up=" +
                   (warm_up.method ? "1" : "0") + " instantiate=" +
                   (instantiate.method ? "1" : "0") + " set=" +
                   (set_cache_path.method ? "1" : "0") + " data_path=" +
                   (data_path.method ? "1" : "0"));
        return false;
    }
    g_set_web_cache_path_method = set_cache_path.method;
    g_persistent_data_path_method = data_path.method;
    // Ready before the hooks go live: a web view may be created at any moment.
    g_web_cache_path_ready.store(true, std::memory_order_release);
    const bool warm_up_hooked = hook_static_method(
        warm_up, reinterpret_cast<void*>(&hook_web_view_warm_up),
        reinterpret_cast<void**>(&g_original_web_view_warm_up), "WarmUp");
    const bool instantiate_hooked = hook_static_method(
        instantiate, reinterpret_cast<void*>(&hook_web_view_instantiate),
        reinterpret_cast<void**>(&g_original_web_view_instantiate), "Instantiate");
    diagnostic(std::string("web_cache_path_hooks warm_up=") +
               (warm_up_hooked ? "1" : "0") + " instantiate=" +
               (instantiate_hooked ? "1" : "0"));
    return warm_up_hooked && instantiate_hooked;
}

bool install_capture_hooks(const MethodLocation& on_enabled,
                           const MethodLocation& on_disabled,
                           const MethodLocation& request_command,
                           const MethodLocation& select_skill,
                           const MethodLocation& select_target,
                           const MethodLocation& mode_select_skill,
                           const MethodLocation& push_active_skill_data,
                           const MethodLocation& battle_hud_pause_click,
                           const MethodLocation& context_select_target,
                           const MethodLocation& get_acceptable_targets,
                           const MethodLocation& create_manual_command,
                           const MethodLocation& selection_on_enabled,
                           const MethodLocation& selection_on_disabled,
                           const MethodLocation& selection_refresh,
                           const MethodLocation& selection_start_battle_click,
                           const MethodLocation& result_total_damage) {
    void* enabled_pointer = native_method_pointer(on_enabled);
    void* disabled_pointer = native_method_pointer(on_disabled);
    void* request_pointer = native_method_pointer(request_command);
    void* select_skill_pointer = native_method_pointer(select_skill);
    void* select_target_pointer = native_method_pointer(select_target);
    void* mode_select_skill_pointer = native_method_pointer(mode_select_skill);
    void* push_active_skill_data_pointer =
        native_method_pointer(push_active_skill_data);
    void* battle_hud_pause_click_pointer =
        native_method_pointer(battle_hud_pause_click);
    void* context_select_target_pointer = native_method_pointer(context_select_target);
    void* acceptable_targets_pointer = native_method_pointer(get_acceptable_targets);
    void* create_manual_pointer = native_method_pointer(create_manual_command);
    void* selection_enabled_pointer =
        native_method_pointer(selection_on_enabled);
    void* selection_disabled_pointer =
        native_method_pointer(selection_on_disabled);
    void* selection_refresh_pointer =
        native_method_pointer(selection_refresh);
    void* selection_start_pointer =
        native_method_pointer(selection_start_battle_click);
    void* result_total_damage_pointer =
        native_method_pointer(result_total_damage);
    if (!enabled_pointer || !disabled_pointer || !request_pointer ||
        !select_skill_pointer || !select_target_pointer ||
        !mode_select_skill_pointer || !push_active_skill_data_pointer ||
        !battle_hud_pause_click_pointer ||
        !context_select_target_pointer ||
        !acceptable_targets_pointer || !create_manual_pointer ||
        !selection_enabled_pointer || !selection_disabled_pointer ||
        !selection_refresh_pointer ||
        !selection_start_pointer || !result_total_damage_pointer) {
        diagnostic("hook_target_pointer_invalid");
        return false;
    }

    MH_STATUS status = MH_Initialize();
    if (status != MH_OK && status != MH_ERROR_ALREADY_INITIALIZED) {
        diagnostic("minhook_initialize_failed status=" + std::to_string(status));
        return false;
    }
    status = MH_CreateHook(enabled_pointer, &hook_on_enabled,
                           reinterpret_cast<void**>(&g_original_on_enabled));
    if (status != MH_OK) {
        diagnostic("hook_on_enabled_create_failed status=" + std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(disabled_pointer, &hook_on_disabled,
                           reinterpret_cast<void**>(&g_original_on_disabled));
    if (status != MH_OK) {
        diagnostic("hook_on_disabled_create_failed status=" + std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(request_pointer, &hook_request_command,
                           reinterpret_cast<void**>(&g_original_request_command));
    if (status != MH_OK) {
        diagnostic("hook_request_command_create_failed status=" + std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(select_skill_pointer, &hook_select_skill,
                           reinterpret_cast<void**>(&g_original_select_skill));
    if (status != MH_OK) {
        diagnostic("hook_select_skill_create_failed status=" + std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(select_target_pointer, &hook_select_target,
                           reinterpret_cast<void**>(&g_original_select_target));
    if (status != MH_OK) {
        diagnostic("hook_select_target_create_failed status=" + std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(mode_select_skill_pointer, &hook_mode_select_skill,
                           reinterpret_cast<void**>(&g_original_mode_select_skill));
    if (status != MH_OK) {
        diagnostic("hook_mode_select_skill_create_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        push_active_skill_data_pointer, &hook_push_active_skill_data,
        reinterpret_cast<void**>(&g_original_push_active_skill_data));
    if (status != MH_OK) {
        diagnostic("hook_push_active_skill_data_create_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        battle_hud_pause_click_pointer, &hook_battle_hud_pause_click,
        reinterpret_cast<void**>(&g_original_battle_hud_pause_click));
    if (status != MH_OK) {
        diagnostic("hook_battle_hud_pause_click_create_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(context_select_target_pointer, &hook_context_select_target,
                           reinterpret_cast<void**>(&g_original_context_select_target));
    if (status != MH_OK) {
        diagnostic("hook_context_select_target_create_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(create_manual_pointer, &hook_create_manual_command,
                           reinterpret_cast<void**>(&g_original_create_manual_command));
    if (status != MH_OK) {
        diagnostic("hook_create_manual_command_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(acceptable_targets_pointer, &hook_get_acceptable_targets,
                           reinterpret_cast<void**>(
                               &g_original_get_acceptable_targets));
    if (status != MH_OK) {
        diagnostic("hook_get_acceptable_targets_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        selection_enabled_pointer, &hook_selection_on_enabled,
        reinterpret_cast<void**>(&g_original_selection_on_enabled));
    if (status != MH_OK) {
        diagnostic("hook_selection_enabled_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        selection_disabled_pointer, &hook_selection_on_disabled,
        reinterpret_cast<void**>(&g_original_selection_on_disabled));
    if (status != MH_OK) {
        diagnostic("hook_selection_disabled_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        selection_refresh_pointer, &hook_selection_refresh,
        reinterpret_cast<void**>(&g_original_selection_refresh));
    if (status != MH_OK) {
        diagnostic("hook_selection_refresh_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        selection_start_pointer, &hook_selection_start_battle_click,
        reinterpret_cast<void**>(&g_original_selection_start_battle_click));
    if (status != MH_OK) {
        diagnostic("hook_selection_start_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    status = MH_CreateHook(
        result_total_damage_pointer, &hook_result_total_damage,
        reinterpret_cast<void**>(&g_original_result_total_damage));
    if (status != MH_OK) {
        diagnostic("hook_result_total_damage_failed status=" +
                   std::to_string(status));
        MH_Uninitialize();
        return false;
    }

    MH_QueueEnableHook(enabled_pointer);
    MH_QueueEnableHook(disabled_pointer);
    MH_QueueEnableHook(request_pointer);
    MH_QueueEnableHook(select_skill_pointer);
    MH_QueueEnableHook(select_target_pointer);
    MH_QueueEnableHook(mode_select_skill_pointer);
    MH_QueueEnableHook(push_active_skill_data_pointer);
    MH_QueueEnableHook(battle_hud_pause_click_pointer);
    MH_QueueEnableHook(context_select_target_pointer);
    MH_QueueEnableHook(acceptable_targets_pointer);
    MH_QueueEnableHook(create_manual_pointer);
    MH_QueueEnableHook(selection_enabled_pointer);
    MH_QueueEnableHook(selection_disabled_pointer);
    MH_QueueEnableHook(selection_refresh_pointer);
    MH_QueueEnableHook(selection_start_pointer);
    MH_QueueEnableHook(result_total_damage_pointer);
    status = MH_ApplyQueued();
    if (status != MH_OK) {
        diagnostic("hook_enable_failed status=" + std::to_string(status));
        MH_Uninitialize();
        return false;
    }
    g_hooks_installed.store(true, std::memory_order_release);
    diagnostic("capture_hooks_installed");
    return true;
}

bool install_hydra_selection_hooks(
    const MethodLocation& on_enabled,
    const MethodLocation& on_disabled,
    const MethodLocation& refresh,
    const MethodLocation& start_battle_click,
    const MethodLocation& result_total_damage,
    const MethodLocation& damage_counter_change) {
    void* enabled_pointer = native_method_pointer(on_enabled);
    void* disabled_pointer = native_method_pointer(on_disabled);
    void* refresh_pointer = native_method_pointer(refresh);
    void* start_pointer = native_method_pointer(start_battle_click);
    void* result_pointer = native_method_pointer(result_total_damage);
    void* damage_counter_pointer = native_method_pointer(damage_counter_change);
    if (!enabled_pointer || !disabled_pointer || !refresh_pointer) {
        diagnostic("hydra_selection_hook_target_missing");
        return false;
    }
    struct HookEntry {
        void* target;
        void* detour;
        void** original;
        const char* name;
    };
    const std::array<HookEntry, 6> hooks{{
        {enabled_pointer,
         reinterpret_cast<void*>(&hook_hydra_selection_on_enabled),
         reinterpret_cast<void**>(&g_original_hydra_selection_on_enabled),
         "enabled"},
        {disabled_pointer,
         reinterpret_cast<void*>(&hook_hydra_selection_on_disabled),
         reinterpret_cast<void**>(&g_original_hydra_selection_on_disabled),
         "disabled"},
        {refresh_pointer,
         reinterpret_cast<void*>(&hook_hydra_selection_refresh),
         reinterpret_cast<void**>(&g_original_hydra_selection_refresh),
         "refresh"},
        {start_pointer,
         reinterpret_cast<void*>(&hook_hydra_selection_start_battle_click),
         reinterpret_cast<void**>(
             &g_original_hydra_selection_start_battle_click),
         "start"},
        {result_pointer,
         reinterpret_cast<void*>(&hook_hydra_result_total_damage),
         reinterpret_cast<void**>(&g_original_hydra_result_total_damage),
         "result"},
        {damage_counter_pointer,
         reinterpret_cast<void*>(&hook_hydra_damage_counter_change),
         reinterpret_cast<void**>(&g_original_hydra_damage_counter_change),
         "damage_counter"},
    }};
    for (const HookEntry& hook : hooks) {
        if (!hook.target) {
            diagnostic(std::string("hydra_selection_optional_hook_missing name=") +
                       hook.name);
            continue;
        }
        const MH_STATUS create_status = MH_CreateHook(
            hook.target, hook.detour, hook.original);
        if (create_status != MH_OK) {
            diagnostic(std::string("hydra_selection_hook_create_failed name=") +
                       hook.name + " status=" +
                       std::to_string(create_status));
            return false;
        }
        const MH_STATUS enable_status = MH_EnableHook(hook.target);
        if (enable_status != MH_OK) {
            diagnostic(std::string("hydra_selection_hook_enable_failed name=") +
                       hook.name + " status=" +
                       std::to_string(enable_status));
            return false;
        }
        if (hook.target == damage_counter_pointer) {
            g_hydra_damage_counter_hook_installed.store(
                true, std::memory_order_release);
        }
    }
    diagnostic("hydra_selection_hooks_installed");
    return true;
}

// The daily board's battles need the campaign and dungeon team selection the
// game opens; without this hook they report themselves unavailable.
bool install_pve_selection_hook(const MethodLocation& on_enabled) {
    void* target = native_method_pointer(on_enabled);
    if (!target) {
        diagnostic("pve_selection_hook_target_missing");
        return false;
    }
    MH_STATUS status = MH_CreateHook(target, reinterpret_cast<void*>(&hook_pve_selection_on_enabled),
                                     reinterpret_cast<void**>(&g_original_pve_selection_on_enabled));
    if (status == MH_OK) status = MH_EnableHook(target);
    if (status != MH_OK) {
        diagnostic("pve_selection_hook_failed status=" + std::to_string(status));
        return false;
    }
    diagnostic("pve_selection_hook_installed");
    return true;
}

// The daily board's arena battles need the two arena team selections the game
// opens. Classic Arena's dialog has no OnEnabled of its own: the base class's is
// hooked and filtered by class. Without these hooks arena starts report waiting.
bool install_arena_selection_hook(const MethodLocation& on_enabled, void* detour, InstanceVoidMethod* original,
                                  const char* which) {
    void* target = native_method_pointer(on_enabled);
    if (!target) {
        diagnostic(std::string("arena_selection_hook_target_missing which=") + which);
        return false;
    }
    MH_STATUS status = MH_CreateHook(target, detour, reinterpret_cast<void**>(original));
    if (status == MH_OK) status = MH_EnableHook(target);
    if (status != MH_OK) {
        diagnostic(std::string("arena_selection_hook_failed which=") + which + " status=" + std::to_string(status));
        return false;
    }
    diagnostic(std::string("arena_selection_hook_installed which=") + which + " class=" + on_enabled.declaring_class);
    return true;
}

// The arena screens' OnEnabled (a class's own or the shared base one). A target
// one of the agent's earlier hooks already took is covered: those detours note
// screens too.
ClassLocation find_class_anywhere(Il2CppApi& api, const char* wanted);

bool install_ui_screen_hooks(Il2CppApi& api) {
    const auto detours = ui_detours(std::make_index_sequence<kUiScreens>{});
    std::vector<void*> taken;
    bool all = true;
    for (int kind = 0; kind < kUiScreens; ++kind) {
        const MethodLocation location =
            find_method_by_name(api, find_class_anywhere(api, kUiScreenClasses[kind]).klass, "OnEnabled");
        void* target = location.method && location.parameter_count == 0 ? native_method_pointer(location) : nullptr;
        if (!target) {
            diagnostic(std::string("ui_screen_hook_target_missing which=") + kUiScreenClasses[kind]);
            all = false;
            continue;
        }
        if (std::find(taken.begin(), taken.end(), target) != taken.end()) continue;
        MH_STATUS status = MH_CreateHook(target, detours[kind], reinterpret_cast<void**>(&g_original_ui_on_enabled[kind]));
        if (status == MH_ERROR_ALREADY_CREATED) {
            taken.push_back(target);
            diagnostic(std::string("ui_screen_hook_shared which=") + kUiScreenClasses[kind] + " class=" + location.declaring_class);
            continue;
        }
        if (status == MH_OK) status = MH_EnableHook(target);
        if (status != MH_OK) {
            diagnostic(std::string("ui_screen_hook_failed which=") + kUiScreenClasses[kind] + " status=" + std::to_string(status));
            all = false;
            continue;
        }
        taken.push_back(target);
        diagnostic(std::string("ui_screen_hook_installed which=") + kUiScreenClasses[kind] + " class=" + location.declaring_class);
    }
    return all;
}

// The game-thread half of RaidChimeraAgentUnload, run from the agent's window
// procedure: afterwards nothing in the game calls into the agent. Runs only as
// the outermost agent window procedure frame, and only when the agent's window
// procedure is still the window's current one (restoring it under another
// subclass would leave that subclass calling freed code).
//   1 done, 2 busy (nested frame, try again), 3 another subclass above the agent,
//   4 hooks could not be disabled, 5 window procedure not restored
LRESULT unload_on_game_thread(HWND window) {
    if (g_window_proc_depth.load(std::memory_order_acquire) != 1) return 2;
    if (GetWindowLongPtrW(window, GWLP_WNDPROC) != reinterpret_cast<LONG_PTR>(&agent_window_proc)) return 3;
    if (g_hooks_installed.exchange(false, std::memory_order_acq_rel)) {
        const MH_STATUS status = MH_DisableHook(MH_ALL_HOOKS);
        diagnostic("agent_unload_hooks_disabled status=" + std::to_string(status));
        if (status != MH_OK && status != MH_ERROR_DISABLED) {
            g_hooks_installed.store(true, std::memory_order_release);
            return 4;
        }
    }
    set_agent_state(kAgentStateShuttingDown);
    end_takeover(0, "agent_unloading");
    g_web_cache_path_ready.store(false, std::memory_order_release);
    if (!remove_window_dispatch()) return 5;
    if (const std::uintptr_t root = g_pve_selection_root.exchange(0, std::memory_order_acq_rel)) capture_root_free(root);
    if (const std::uintptr_t root = g_arena_selection_root.exchange(0, std::memory_order_acq_rel)) capture_root_free(root);
    for (auto& screen : g_ui_roots)
        if (const std::uintptr_t root = screen.exchange(0, std::memory_order_acq_rel)) capture_root_free(root);
    diagnostic("agent_unload_game_thread_done");
    return 1;
}

bool is_raid_process() {
    std::array<wchar_t, 32768> path{};
    const DWORD length = GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
    if (!length || length >= path.size()) {
        return false;
    }
    const wchar_t* file_name = std::wcsrchr(path.data(), L'\\');
    file_name = file_name ? file_name + 1 : path.data();
    return _wcsicmp(file_name, L"Raid.exe") == 0;
}

const Il2CppImage* find_image(Il2CppApi& api, const char* wanted) {
    Il2CppDomain* domain = api.domain_get();
    if (!domain) {
        return nullptr;
    }

    std::size_t count = 0;
    const Il2CppAssembly** assemblies = api.domain_get_assemblies(domain, &count);
    for (std::size_t index = 0; assemblies && index < count; ++index) {
        const Il2CppImage* image = api.assembly_get_image(assemblies[index]);
        const char* name = image ? api.image_get_name(image) : nullptr;
        if (name && std::strcmp(name, wanted) == 0) {
            return image;
        }
    }
    return nullptr;
}

ClassLocation find_class_anywhere(Il2CppApi& api, const char* wanted) {
    Il2CppDomain* domain = api.domain_get();
    if (!domain) {
        return {};
    }
    std::size_t assembly_count = 0;
    const Il2CppAssembly** assemblies =
        api.domain_get_assemblies(domain, &assembly_count);
    for (std::size_t assembly_index = 0;
         assemblies && assembly_index < assembly_count; ++assembly_index) {
        const Il2CppImage* image = api.assembly_get_image(assemblies[assembly_index]);
        if (!image) {
            continue;
        }
        const char* image_name = api.image_get_name(image);
        const std::size_t class_count = api.image_get_class_count(image);
        for (std::size_t class_index = 0; class_index < class_count; ++class_index) {
            Il2CppClass* klass = api.image_get_class(image, class_index);
            const char* class_name = klass ? api.class_get_name(klass) : nullptr;
            if (class_name && std::strcmp(class_name, wanted) == 0) {
                const char* name_space = api.class_get_namespace(klass);
                return {klass, image_name ? image_name : "", name_space ? name_space : ""};
            }
        }
    }
    return {};
}

ClassLocation find_class_in_namespace(Il2CppApi& api, const char* wanted_namespace,
                                      const char* wanted_name) {
    Il2CppDomain* domain = api.domain_get();
    if (!domain) {
        return {};
    }
    std::size_t assembly_count = 0;
    const Il2CppAssembly** assemblies =
        api.domain_get_assemblies(domain, &assembly_count);
    for (std::size_t assembly_index = 0;
         assemblies && assembly_index < assembly_count; ++assembly_index) {
        const Il2CppImage* image = api.assembly_get_image(assemblies[assembly_index]);
        if (!image) {
            continue;
        }
        Il2CppClass* klass =
            api.class_from_name(image, wanted_namespace, wanted_name);
        if (klass) {
            const char* image_name = api.image_get_name(image);
            return {klass, image_name ? image_name : "", wanted_namespace};
        }
    }
    return {};
}

MethodLocation find_method_by_name(Il2CppApi& api, Il2CppClass* klass,
                                   const char* wanted) {
    for (int depth = 0; klass && depth < 32; ++depth) {
        void* iterator = nullptr;
        while (const MethodInfo* method = api.class_get_methods(klass, &iterator)) {
            const char* name = api.method_get_name(method);
            if (name && std::strcmp(name, wanted) == 0) {
                const char* class_name = api.class_get_name(klass);
                return {method, api.method_get_param_count(method),
                        class_name ? class_name : ""};
            }
        }
        klass = api.class_get_parent(klass);
    }
    return {};
}

void append_bool(std::ostringstream& output, const char* key, bool value, bool comma = true) {
    output << '\"' << key << "\":" << (value ? "true" : "false");
    if (comma) {
        output << ',';
    }
}

std::string json_escape(const std::string& value) {
    std::string escaped;
    constexpr char hex[] = "0123456789abcdef";
    for (const unsigned char character : value) {
        switch (character) {
        case '\\':
            escaped += "\\\\";
            break;
        case '"':
            escaped += "\\\"";
            break;
        case '\b':
            escaped += "\\b";
            break;
        case '\f':
            escaped += "\\f";
            break;
        case '\n':
            escaped += "\\n";
            break;
        case '\r':
            escaped += "\\r";
            break;
        case '\t':
            escaped += "\\t";
            break;
        default:
            if (character < 0x20) {
                escaped += "\\u00";
                escaped.push_back(hex[character >> 4]);
                escaped.push_back(hex[character & 0x0f]);
            } else {
                escaped.push_back(static_cast<char>(character));
            }
            break;
        }
    }
    return escaped;
}

void append_class_location(std::ostringstream& output, const char* key,
                           const ClassLocation& location, bool comma = true) {
    output << '\"' << key << "\":{\"found\":"
           << (location.klass ? "true" : "false")
           << ",\"image\":\"" << json_escape(location.image)
           << "\",\"namespace\":\"" << json_escape(location.name_space) << "\"}";
    if (comma) {
        output << ',';
    }
}

void append_method_location(std::ostringstream& output, const char* key,
                            const MethodLocation& location, bool comma = true) {
    output << '\"' << key << "\":{\"found\":"
           << (location.method ? "true" : "false")
           << ",\"parameterCount\":" << location.parameter_count
           << ",\"declaringClass\":\"" << json_escape(location.declaring_class)
           << "\"}";
    if (comma) {
        output << ',';
    }
}

void append_class_members(std::ostringstream& output, Il2CppApi& api,
                          const ClassLocation& location) {
    output << '[';
    Il2CppClass* klass = location.klass;
    for (int depth = 0; klass && depth < 4; ++depth) {
        if (depth) {
            output << ',';
        }
        const char* class_name = api.class_get_name(klass);
        output << "{\"class\":\"" << json_escape(class_name ? class_name : "")
               << "\",\"methods\":[";

        bool first = true;
        void* method_iterator = nullptr;
        int method_count = 0;
        while (method_count < 256) {
            const MethodInfo* method = api.class_get_methods(klass, &method_iterator);
            if (!method) {
                break;
            }
            const char* method_name = api.method_get_name(method);
            if (!first) {
                output << ',';
            }
            first = false;
            const std::uint32_t parameter_count = api.method_get_param_count(method);
            char* return_type_name =
                api.type_get_name(api.method_get_return_type(method));
            output << "{\"name\":\"" << json_escape(method_name ? method_name : "")
                   << "\",\"parameterCount\":" << parameter_count
                   << ",\"returnType\":\""
                   << json_escape(return_type_name ? return_type_name : "")
                   << "\",\"parameters\":[";
            if (return_type_name) {
                api.free(return_type_name);
            }
            for (std::uint32_t parameter_index = 0;
                 parameter_index < parameter_count; ++parameter_index) {
                if (parameter_index) {
                    output << ',';
                }
                const char* parameter_name =
                    api.method_get_param_name(method, parameter_index);
                char* parameter_type_name =
                    api.type_get_name(api.method_get_param(method, parameter_index));
                output << "{\"name\":\""
                       << json_escape(parameter_name ? parameter_name : "")
                       << "\",\"type\":\""
                       << json_escape(parameter_type_name ? parameter_type_name : "")
                       << "\"}";
                if (parameter_type_name) {
                    api.free(parameter_type_name);
                }
            }
            output << "]}";
            ++method_count;
        }

        output << "],\"fields\":[";
        first = true;
        void* field_iterator = nullptr;
        int field_count = 0;
        while (field_count < 256) {
            FieldInfo* field = api.class_get_fields(klass, &field_iterator);
            if (!field) {
                break;
            }
            const char* field_name = api.field_get_name(field);
            char* field_type_name = api.type_get_name(api.field_get_type(field));
            if (!first) {
                output << ',';
            }
            first = false;
            output << "{\"name\":\"" << json_escape(field_name ? field_name : "")
                   << "\",\"offset\":" << api.field_get_offset(field)
                   << ",\"type\":\""
                   << json_escape(field_type_name ? field_type_name : "") << "\"}";
            if (field_type_name) {
                api.free(field_type_name);
            }
            ++field_count;
        }

        output << "],\"properties\":[";
        first = true;
        void* property_iterator = nullptr;
        int property_count = 0;
        while (property_count < 128) {
            const PropertyInfo* property =
                api.class_get_properties(klass, &property_iterator);
            if (!property) {
                break;
            }
            const char* property_name = api.property_get_name(property);
            const MethodInfo* getter = api.property_get_get_method(property);
            if (!first) {
                output << ',';
            }
            first = false;
            output << "{\"name\":\""
                   << json_escape(property_name ? property_name : "")
                   << "\",\"hasGetter\":" << (getter ? "true" : "false") << '}';
            ++property_count;
        }
        output << "]}";
        klass = api.class_get_parent(klass);
    }
    output << ']';
}

struct AccountIdentity {
    bool app_model_ready{};
    bool user_wrapper_ready{};
    bool user_ready{};
    bool social_data_ready{};
    std::int64_t user_id{};
    std::string account_name;
};

AccountIdentity read_account_identity(void* app_model_instance) {
    AccountIdentity identity{};
    void* user_wrapper = nullptr;
    void* user = nullptr;
    void* social_data = nullptr;
    void* game_data = nullptr;
    void* game_settings = nullptr;
    identity.app_model_ready = app_model_instance != nullptr;
    identity.user_wrapper_ready =
        identity.app_model_ready &&
        safe_read_field(app_model_instance, "_userWrapper", nullptr,
                        user_wrapper) &&
        user_wrapper;
    identity.user_ready =
        identity.user_wrapper_ready &&
        safe_read_field(user_wrapper, "User", nullptr, user) && user;
    if (identity.user_ready) {
        safe_read_field(user, "Id", nullptr, identity.user_id);
        identity.social_data_ready =
            safe_read_field(user, "SocialData", nullptr, social_data) &&
            social_data;
        if (safe_read_field(user, "GameData", nullptr, game_data) && game_data) {
            safe_read_field(game_data, "UserGameSettings", nullptr,
                            game_settings);
        }
    }
    if (game_settings) {
        void* name = nullptr;
        safe_read_field(game_settings, "Name", nullptr, name);
        identity.account_name = il2cpp_string_utf8(name);
    }
    return identity;
}

void append_account_model_snapshot(std::ostringstream& output,
                                   void* app_model_instance) {
    const AccountIdentity identity = read_account_identity(app_model_instance);
    output << "{\"appModelReady\":"
           << (identity.app_model_ready ? "true" : "false")
           << ",\"userWrapperReady\":"
           << (identity.user_wrapper_ready ? "true" : "false")
           << ",\"userReady\":" << (identity.user_ready ? "true" : "false")
           << ",\"userId\":";
    if (identity.user_id > 0) {
        output << identity.user_id;
    } else {
        output << "null";
    }
    output << ",\"socialDataReady\":"
           << (identity.social_data_ready ? "true" : "false")
           << ",\"accountName\":\""
           << json_escape(identity.account_name) << "\"}";
}

void log_account_identity(void* app_model_instance) {
    void* latest_app_model = refresh_app_model_instance();
    if (latest_app_model) {
        app_model_instance = latest_app_model;
    }
    const AccountIdentity identity = read_account_identity(app_model_instance);
    std::ostringstream output;
    output << "{\"type\":\"account_state\",\"pid\":"
           << GetCurrentProcessId() << ",\"userId\":";
    if (identity.user_id > 0) {
        output << identity.user_id;
    } else {
        output << "null";
    }
    output << ",\"accountName\":\""
           << json_escape(identity.account_name) << "\"}";
    if (g_shared_state) {
        publish_shared_json(g_shared_state->account, output.str());
    }
    diagnostic("account_state_published user_id_available=" +
               std::to_string(identity.user_id > 0 ? 1 : 0));
}

bool validate_takeover_account() {
    const std::uint64_t expected_user_id =
        g_takeover_user_id.load(std::memory_order_acquire);
    void* app_model_instance = refresh_app_model_instance();
    const AccountIdentity current = read_account_identity(app_model_instance);
    if (!expected_user_id || current.user_id <= 0 ||
        static_cast<std::uint64_t>(current.user_id) != expected_user_id) {
        log_account_identity(app_model_instance);
        interrupt_takeover("account_changed", "account_guard");
        diagnostic("account_guard_rejected expected_user_id=" +
                   std::to_string(expected_user_id) + " actual_user_id=" +
                   std::to_string(current.user_id));
        return false;
    }
    return true;
}

bool is_account_name_field(const char* field_name) {
    if (!field_name) {
        return false;
    }
    constexpr std::array<const char*, 12> candidates = {
        "Name", "UserName", "Username", "DisplayName", "Nickname", "NickName",
        "PlayerName", "SocialName", "<Name>k__BackingField",
        "<UserName>k__BackingField", "<DisplayName>k__BackingField",
        "<PlayerName>k__BackingField"};
    for (const char* candidate : candidates) {
        if (std::strcmp(field_name, candidate) == 0) {
            return true;
        }
    }
    return false;
}

void append_account_name_source(std::ostringstream& output, Il2CppApi& api,
                                const char* source, void* object,
                                bool& first_source) {
    if (!object) {
        return;
    }
    Il2CppClass* klass = nullptr;
    if (!safe_read(object, 0, klass) || !klass) {
        return;
    }
    std::ostringstream fields;
    bool first_field = true;
    for (int depth = 0; klass && depth < 6; ++depth) {
        void* iterator = nullptr;
        while (FieldInfo* field = api.class_get_fields(klass, &iterator)) {
            const char* field_name = api.field_get_name(field);
            char* type_name = api.type_get_name(api.field_get_type(field));
            const std::int32_t offset = api.field_get_offset(field);
            const bool selected =
                offset >= 16 && is_account_name_field(field_name) && type_name &&
                std::strcmp(type_name, "System.String") == 0;
            if (selected) {
                void* value = nullptr;
                safe_read(object, static_cast<std::size_t>(offset), value);
                if (!first_field) {
                    fields << ',';
                }
                first_field = false;
                fields << "{\"field\":\"" << json_escape(field_name)
                       << "\",\"value\":\""
                       << json_escape(il2cpp_string_utf8(value)) << "\"}";
            }
            if (type_name) {
                api.free(type_name);
            }
        }
        klass = api.class_get_parent(klass);
    }
    if (first_field) {
        return;
    }
    if (!first_source) {
        output << ',';
    }
    first_source = false;
    output << "{\"source\":\"" << json_escape(source) << "\",\"fields\":["
           << fields.str() << "]}";
}

void append_account_name_candidates(std::ostringstream& output, Il2CppApi& api,
                                    void* app_model_instance) {
    void* user_wrapper = nullptr;
    void* user = nullptr;
    void* game_data = nullptr;
    void* account_data = nullptr;
    void* raid_show_data = nullptr;
    void* game_settings = nullptr;
    void* account_wrapper = nullptr;
    void* shared_account_data = nullptr;
    if (app_model_instance) {
        safe_read_field(app_model_instance, "_userWrapper", nullptr,
                        user_wrapper);
    }
    if (user_wrapper) {
        safe_read_field(user_wrapper, "User", nullptr, user);
        safe_read_field(user_wrapper, "Account", nullptr, account_wrapper);
    }
    if (user) {
        safe_read_field(user, "GameData", nullptr, game_data);
    }
    if (game_data) {
        safe_read_field(game_data, "UserGameSettings", nullptr, game_settings);
        safe_read_field(game_data, "Account", nullptr, account_data);
        safe_read_field(game_data, "RaidShowData", nullptr, raid_show_data);
    }
    if (account_wrapper) {
        safe_read_field(account_wrapper, "AccountData", nullptr,
                        shared_account_data);
    }

    output << '[';
    bool first_source = true;
    append_account_name_source(output, api, "UserGameData.UserGameSettings",
                               game_settings, first_source);
    append_account_name_source(output, api, "UserGameData.Account",
                               account_data, first_source);
    append_account_name_source(output, api, "UserGameData.RaidShowData",
                               raid_show_data, first_source);
    append_account_name_source(output, api, "AccountWrapper.AccountData",
                               shared_account_data, first_source);
    output << ']';
}

void append_localizer_field_references(std::ostringstream& output,
                                       Il2CppApi& api) {
    output << '[';
    Il2CppDomain* domain = api.domain_get();
    std::size_t assembly_count = 0;
    const Il2CppAssembly** assemblies =
        domain ? api.domain_get_assemblies(domain, &assembly_count) : nullptr;
    bool first = true;
    std::size_t match_count = 0;
    for (std::size_t assembly_index = 0;
         assemblies && assembly_index < assembly_count && match_count < 256;
         ++assembly_index) {
        const Il2CppImage* image = api.assembly_get_image(assemblies[assembly_index]);
        if (!image) {
            continue;
        }
        const char* image_name = api.image_get_name(image);
        const std::size_t class_count = api.image_get_class_count(image);
        for (std::size_t class_index = 0;
             class_index < class_count && match_count < 256; ++class_index) {
            Il2CppClass* klass = api.image_get_class(image, class_index);
            if (!klass) {
                continue;
            }
            void* field_iterator = nullptr;
            while (FieldInfo* field = api.class_get_fields(klass, &field_iterator)) {
                char* field_type_name = api.type_get_name(api.field_get_type(field));
                const bool is_match = field_type_name &&
                    (std::strstr(field_type_name, "ILocalizerService") ||
                     std::strcmp(field_type_name,
                                 "Client.Model.Common.Localization.Localizer") == 0);
                if (!is_match) {
                    if (field_type_name) {
                        api.free(field_type_name);
                    }
                    continue;
                }

                const std::uint32_t flags = api.field_get_flags(field);
                constexpr std::uint32_t kFieldAttributeStatic = 0x0010;
                const bool is_static = (flags & kFieldAttributeStatic) != 0;
                void* static_value = nullptr;
                if (is_static) {
                    safe_static_field_value(field, static_value);
                }
                const char* class_name = api.class_get_name(klass);
                const char* name_space = api.class_get_namespace(klass);
                const char* field_name = api.field_get_name(field);
                if (!first) {
                    output << ',';
                }
                first = false;
                output << "{\"image\":\""
                       << json_escape(image_name ? image_name : "")
                       << "\",\"namespace\":\""
                       << json_escape(name_space ? name_space : "")
                       << "\",\"class\":\""
                       << json_escape(class_name ? class_name : "")
                       << "\",\"field\":\""
                       << json_escape(field_name ? field_name : "")
                       << "\",\"fieldType\":\""
                       << json_escape(field_type_name)
                       << "\",\"offset\":" << api.field_get_offset(field)
                       << ",\"flags\":" << flags
                       << ",\"static\":" << (is_static ? "true" : "false")
                       << ",\"staticValue\":"
                       << reinterpret_cast<std::uintptr_t>(static_value) << '}';
                api.free(field_type_name);
                ++match_count;
                if (match_count >= 256) {
                    break;
                }
            }
        }
    }
    output << ']';
}

void append_type_references(std::ostringstream& output, Il2CppApi& api,
                            const char* needle) {
    output << '[';
    Il2CppDomain* domain = api.domain_get();
    std::size_t assembly_count = 0;
    const Il2CppAssembly** assemblies =
        domain ? api.domain_get_assemblies(domain, &assembly_count) : nullptr;
    bool first = true;
    std::size_t match_count = 0;
    auto append_match = [&](const Il2CppImage* image, Il2CppClass* klass,
                            const char* kind, const char* member,
                            const char* type_name) {
        if (!first) {
            output << ',';
        }
        first = false;
        const char* image_name = api.image_get_name(image);
        const char* class_name = api.class_get_name(klass);
        const char* name_space = api.class_get_namespace(klass);
        output << "{\"image\":\""
               << json_escape(image_name ? image_name : "")
               << "\",\"namespace\":\""
               << json_escape(name_space ? name_space : "")
               << "\",\"class\":\""
               << json_escape(class_name ? class_name : "")
               << "\",\"kind\":\"" << kind
               << "\",\"member\":\""
               << json_escape(member ? member : "")
               << "\",\"type\":\""
               << json_escape(type_name ? type_name : "") << "\"}";
        ++match_count;
    };

    for (std::size_t assembly_index = 0;
         assemblies && assembly_index < assembly_count && match_count < 256;
         ++assembly_index) {
        const Il2CppImage* image = api.assembly_get_image(assemblies[assembly_index]);
        if (!image) {
            continue;
        }
        const std::size_t class_count = api.image_get_class_count(image);
        for (std::size_t class_index = 0;
             class_index < class_count && match_count < 256; ++class_index) {
            Il2CppClass* klass = api.image_get_class(image, class_index);
            if (!klass) {
                continue;
            }
            void* field_iterator = nullptr;
            while (FieldInfo* field = api.class_get_fields(klass, &field_iterator)) {
                char* type_name = api.type_get_name(api.field_get_type(field));
                if (type_name && std::strstr(type_name, needle)) {
                    append_match(image, klass, "field", api.field_get_name(field),
                                 type_name);
                }
                if (type_name) {
                    api.free(type_name);
                }
                if (match_count >= 256) {
                    break;
                }
            }
            void* method_iterator = nullptr;
            while (match_count < 256) {
                const MethodInfo* method =
                    api.class_get_methods(klass, &method_iterator);
                if (!method) {
                    break;
                }
                const char* method_name = api.method_get_name(method);
                char* return_type =
                    api.type_get_name(api.method_get_return_type(method));
                if (return_type && std::strstr(return_type, needle)) {
                    append_match(image, klass, "return", method_name,
                                 return_type);
                }
                if (return_type) {
                    api.free(return_type);
                }
                const std::uint32_t parameter_count =
                    api.method_get_param_count(method);
                for (std::uint32_t parameter_index = 0;
                     parameter_index < parameter_count && match_count < 256;
                     ++parameter_index) {
                    char* parameter_type = api.type_get_name(
                        api.method_get_param(method, parameter_index));
                    if (parameter_type && std::strstr(parameter_type, needle)) {
                        append_match(image, klass, "parameter", method_name,
                                     parameter_type);
                    }
                    if (parameter_type) {
                        api.free(parameter_type);
                    }
                }
            }
        }
    }
    output << ']';
}

bool is_account_name_member(const char* name) {
    if (!name) {
        return false;
    }
    constexpr std::array<const char*, 27> candidates = {
        "Name", "UserName", "Username", "DisplayName", "Nickname", "NickName",
        "PlayerName", "<Name>k__BackingField", "<UserName>k__BackingField",
        "<Username>k__BackingField", "<DisplayName>k__BackingField",
        "<Nickname>k__BackingField", "<NickName>k__BackingField",
        "<PlayerName>k__BackingField", "get_Name", "get_UserName",
        "get_Username", "get_DisplayName", "get_Nickname", "get_NickName",
        "get_PlayerName", "set_Name", "set_UserName", "set_Username",
        "set_DisplayName", "set_Nickname", "set_PlayerName"};
    for (const char* candidate : candidates) {
        if (std::strcmp(name, candidate) == 0) {
            return true;
        }
    }
    return false;
}

void append_account_name_member_references(std::ostringstream& output,
                                           Il2CppApi& api) {
    output << '[';
    Il2CppDomain* domain = api.domain_get();
    std::size_t assembly_count = 0;
    const Il2CppAssembly** assemblies =
        domain ? api.domain_get_assemblies(domain, &assembly_count) : nullptr;
    bool first = true;
    std::size_t match_count = 0;
    auto append_match = [&](const Il2CppImage* image, Il2CppClass* klass,
                            const char* kind, const char* member,
                            const char* type_name) {
        if (!first) {
            output << ',';
        }
        first = false;
        const char* image_name = api.image_get_name(image);
        const char* class_name = api.class_get_name(klass);
        const char* name_space = api.class_get_namespace(klass);
        output << "{\"image\":\""
               << json_escape(image_name ? image_name : "")
               << "\",\"namespace\":\""
               << json_escape(name_space ? name_space : "")
               << "\",\"class\":\""
               << json_escape(class_name ? class_name : "")
               << "\",\"kind\":\"" << kind << "\",\"member\":\""
               << json_escape(member ? member : "") << "\",\"type\":\""
               << json_escape(type_name ? type_name : "") << "\"}";
        ++match_count;
    };
    for (std::size_t assembly_index = 0;
         assemblies && assembly_index < assembly_count && match_count < 512;
         ++assembly_index) {
        const Il2CppImage* image = api.assembly_get_image(assemblies[assembly_index]);
        if (!image) {
            continue;
        }
        const std::size_t class_count = api.image_get_class_count(image);
        for (std::size_t class_index = 0;
             class_index < class_count && match_count < 512; ++class_index) {
            Il2CppClass* klass = api.image_get_class(image, class_index);
            if (!klass) {
                continue;
            }
            void* field_iterator = nullptr;
            while (FieldInfo* field = api.class_get_fields(klass, &field_iterator)) {
                const char* field_name = api.field_get_name(field);
                if (!is_account_name_member(field_name)) {
                    continue;
                }
                char* type_name = api.type_get_name(api.field_get_type(field));
                append_match(image, klass, "field", field_name, type_name);
                if (type_name) {
                    api.free(type_name);
                }
                if (match_count >= 512) {
                    break;
                }
            }
            void* method_iterator = nullptr;
            while (match_count < 512) {
                const MethodInfo* method =
                    api.class_get_methods(klass, &method_iterator);
                if (!method) {
                    break;
                }
                const char* method_name = api.method_get_name(method);
                if (!is_account_name_member(method_name)) {
                    continue;
                }
                char* return_type =
                    api.type_get_name(api.method_get_return_type(method));
                append_match(image, klass, "method", method_name, return_type);
                if (return_type) {
                    api.free(return_type);
                }
            }
        }
    }
    output << ']';
}

void* read_service_locator_localizer(Il2CppApi& api,
                                     const ClassLocation& service_locator) {
    if (!service_locator.klass) {
        return nullptr;
    }
    void* iterator = nullptr;
    while (FieldInfo* field = api.class_get_fields(service_locator.klass, &iterator)) {
        const char* name = api.field_get_name(field);
        if (name && std::strcmp(name, "<Localizer>k__BackingField") == 0) {
            g_localizer_static_field = field;
            void* value = nullptr;
            return safe_static_field_value(field, value) ? value : nullptr;
        }
    }
    return nullptr;
}

void append_localization_test(std::ostringstream& output, Il2CppApi& api,
                              const ClassLocation& localizer,
                              const ClassLocation& service_locator,
                              const char* key) {
    void* instance = read_service_locator_localizer(api, service_locator);
    const MethodInfo* method = localizer.klass
        ? api.class_get_method_from_name(localizer.klass, "Localize", 2)
        : nullptr;
    output << "{\"key\":\"" << json_escape(key ? key : "")
           << "\",\"instance\":" << reinterpret_cast<std::uintptr_t>(instance)
           << ",\"methodFound\":" << (method ? "true" : "false")
           << ",\"results\":[";
    bool first = true;
    for (std::int32_t priority = 0;
         instance && method && key && priority < 8; ++priority) {
        Il2CppString* managed_key = api.string_new(key);
        void* parameters[2] = {managed_key, &priority};
        void* exception = nullptr;
        void* result = api.runtime_invoke(method, instance, parameters, &exception);
        if (!first) {
            output << ',';
        }
        first = false;
        output << "{\"priority\":" << priority
               << ",\"exception\":"
               << reinterpret_cast<std::uintptr_t>(exception)
               << ",\"text\":\""
               << json_escape(exception ? "" : il2cpp_string_utf8(result))
               << "\"}";
    }
    output << "]}";
}

void publish(const std::string& payload) {
    OutputDebugStringA(payload.c_str());
    diagnostic("publish_wait_pipe");
    const std::wstring pipe_name =
        LR"(\\.\pipe\RaidChimeraPrototype-)" +
        std::to_wstring(GetCurrentProcessId());
    if (!WaitNamedPipeW(pipe_name.c_str(), 1000)) {
        diagnostic("publish_wait_pipe_failed error=" + std::to_string(GetLastError()));
        return;
    }

    HANDLE pipe = CreateFileW(pipe_name.c_str(), GENERIC_WRITE, 0, nullptr,
                              OPEN_EXISTING, 0, nullptr);
    if (pipe == INVALID_HANDLE_VALUE) {
        diagnostic("publish_open_pipe_failed error=" + std::to_string(GetLastError()));
        return;
    }

    DWORD written = 0;
    WriteFile(pipe, payload.data(), static_cast<DWORD>(payload.size()), &written, nullptr);
    CloseHandle(pipe);
    diagnostic("publish_complete bytes=" + std::to_string(written));
}

DWORD WINAPI probe_thread(void*) {
    if (initialize_shared_state()) {
        end_takeover(0, "agent_initialized");
    }
    diagnostic("probe_thread_started");
    HMODULE game_assembly = nullptr;
    for (int attempt = 0; attempt < 600 && !game_assembly; ++attempt) {
        game_assembly = GetModuleHandleW(L"GameAssembly.dll");
        if (!game_assembly) {
            Sleep(100);
        }
    }

    Il2CppApi& api = g_api;
    if (!game_assembly || !api.load(game_assembly)) {
        set_agent_state(kAgentStateFailed);
        diagnostic("il2cpp_exports_missing");
        publish(R"({"type":"probe","ok":false,"reason":"il2cpp_exports_missing"})");
        return 0;
    }
    diagnostic("il2cpp_exports_resolved");

    Il2CppDomain* domain = nullptr;
    for (int attempt = 0; attempt < 600 && !domain; ++attempt) {
        domain = api.domain_get();
        if (!domain) {
            Sleep(100);
        }
    }
    if (!domain) {
        set_agent_state(kAgentStateFailed);
        diagnostic("il2cpp_domain_unavailable");
        publish(R"({"type":"probe","ok":false,"reason":"domain_unavailable"})");
        return 0;
    }
    diagnostic("il2cpp_domain_ready");

    void* attached_thread = api.thread_attach(domain);
    diagnostic(attached_thread ? "il2cpp_thread_attached" : "il2cpp_thread_attach_failed");

    const ClassLocation battle_processor = find_class_anywhere(api, "BattleProcessor");
    const ClassLocation battle_context = find_class_anywhere(api, "ClientBattleViewContext");
    const ClassLocation command_generator = find_class_anywhere(api, "ClientCommandGenerator");
    const ClassLocation client_battle_mode = find_class_anywhere(api, "ClientBattleMode");
    const ClassLocation live_battle_mode = find_class_anywhere(api, "ClientLiveBattleMode");
    {
        const ClassLocation skill_data_class =
            find_class_in_namespace(api, "Client.ViewModel.Contextes.BattleHUD", "SkillData");
        const ClassLocation auto_battle_checkbox = find_class_anywhere(api, "AutoBattleCheckboxContext");
        const std::pair<const char*, Il2CppClass*> layout_classes[] = {
            {"ClientBattleMode", client_battle_mode.klass},
            {"ClientCommandGenerator", command_generator.klass},
            {"SkillData", skill_data_class.klass},
            {"ClientBattleViewContext", battle_context.klass},
            {"AutoBattleCheckboxContext", auto_battle_checkbox.klass},
        };
        resolve_layout(layout_classes, sizeof(layout_classes) / sizeof(layout_classes[0]));
        diagnostic("layout " + layout_json());
        publish_lifecycle("layout_checked");  // the controller reads the layout from the lifecycle state
    }
    const ClassLocation challenge_context = find_class_anywhere(api, "ChimeraChallengeContext");
    const ClassLocation static_alliance_data =
        find_class_anywhere(api, "StaticAllianceData");
    const ClassLocation chimera_challenge_type =
        find_class_anywhere(api, "ChimeraChallengeType");
    const ClassLocation chimera_challenge_rewards =
        find_class_anywhere(api, "ChimeraChallengeRewards");
    const ClassLocation chimera_challenge_type_container =
        find_class_anywhere(api, "ChimeraChallengeTypeContainer");
    const ClassLocation chimera_challenge_name_combiner =
        find_class_anywhere(api, "ChimeraChallengeNameCombiner");
    const ClassLocation chimera_challenges_overlay =
        find_class_anywhere(api, "ChimeraChallengesOverlayContext");
    const ClassLocation challenges_by_chimera_form =
        find_class_anywhere(api, "ChallengesByChimeraChallengeFormContext");
    const ClassLocation challenges_by_chimera_part =
        find_class_anywhere(api, "ChallengesByChimeraChallengePartContext");
    const ClassLocation chimera_challenge_dialog =
        find_class_anywhere(api, "ChimeraChallengeDialogContext");
    const ClassLocation chimera_challenge_form_context =
        find_class_anywhere(api, "ChimeraChallengeFormContext");
    const ClassLocation chimera_challenge_extensions =
        find_class_anywhere(api, "ChimeraChallengeExtensions");
    const ClassLocation chimera_extensions = find_class_in_namespace(
        api, "SharedModel.Meta.Alliances.Chimera.Extensions",
        "ChimeraExtensions");
    const ClassLocation alliance_chimeras_wrapper = find_class_in_namespace(
        api, "Client.Model.Gameplay.Alliance",
        "AllianceChimerasWrapperReadOnly");
    const ClassLocation shared_model_time = find_class_in_namespace(
        api, "SharedModel.Common.Time", "SharedModelTime");
    const ClassLocation alliance_chimera_type =
        find_class_anywhere(api, "AllianceChimeraType");
    const ClassLocation flexible_reward =
        find_class_anywhere(api, "FlexibleReward");
    const ClassLocation flexible_reward_info =
        find_class_anywhere(api, "FlexibleRewardInfo");
    const ClassLocation flexible_reward_type =
        find_class_anywhere(api, "FlexibleRewardType");
    const ClassLocation alliance_chimera_difficulty = find_class_in_namespace(
        api, "SharedModel.Meta.Alliances.Chimera.Enums",
        "AllianceChimeraDifficulty");
    const ClassLocation chimera_challenge_part = find_class_in_namespace(
        api, "SharedModel.Meta.Alliances.Chimera.Enums",
        "ChimeraChallengePart");
    const ClassLocation chimera_challenge_difficulty = find_class_in_namespace(
        api, "SharedModel.Meta.Alliances.Chimera.Enums",
        "ChimeraChallengeDifficulty");
    const ClassLocation status_effect_type_id = find_class_in_namespace(
        api, "SharedModel.Battle.Effects", "StatusEffectTypeId");
    const ClassLocation resource_type_id = find_class_in_namespace(
        api, "SharedModel.Meta.Account", "ResourceTypeId");
    const ClassLocation battle_statistics = find_class_in_namespace(
        api, "SharedModel.Battle.Core", "BattleStatistics");
    const ClassLocation chimera_multiplier_statistics =
        find_class_anywhere(api, "ChimeraMultiplierStatistics");
    const ClassLocation long_fixed =
        find_class_anywhere(api, "LongFixed");
    const ClassLocation finish_battle_info =
        find_class_anywhere(api, "FinishBattleInfo");
    const ClassLocation resources = find_class_in_namespace(
        api, "SharedModel.Meta.Account", "Resources");
    const ClassLocation user_prize =
        find_class_anywhere(api, "UserPrize");
    const ClassLocation heroes_selection_chimera =
        find_class_anywhere(api, "HeroesSelectionChimeraDialogContext");
    const ClassLocation heroes_selection_hydra =
        find_class_anywhere(api, "HeroesSelectionHydraDialogContext");
    const ClassLocation auto_battle_checkbox =
        find_class_anywhere(api, "AutoBattleCheckboxContext");
    const ClassLocation chimera_quick_battle_checkbox =
        find_class_anywhere(api, "ChimeraQuickBattleCheckboxContext");
    const ClassLocation hydra_quick_battle_checkbox =
        find_class_anywhere(api, "HydraQuickBattleCheckboxContext");
    const ClassLocation hydra_damage_counter = find_class_in_namespace(
        api, "ECS.View.BattleView", "HydraDamageCounter");
    const ClassLocation bool_property =
        find_class_anywhere(api, "BoolProperty");
    const ClassLocation battle_finish_alliance_chimera =
        find_class_anywhere(api, "BattleFinishAllianceChimeraDialogContext");
    const ClassLocation battle_finish_alliance_hydra =
        find_class_anywhere(api, "BattleFinishAllianceHydraDialogContext");
    const ClassLocation battle_finish_alliance_boss =
        find_class_anywhere(api, "BattleFinishAllianceBossDialogContext");
    const ClassLocation alliance_chimera_challenge =
        find_class_anywhere(api, "AllianceChimeraChallengeContext");
    const ClassLocation chimera_challenge_reward =
        find_class_anywhere(api, "ChimeraChallengeRewardContext");
    const ClassLocation completed_challenges_tooltip =
        find_class_anywhere(api, "ChimeraCompletedChallengesTooltipContext");
    const ClassLocation battle_result =
        find_class_anywhere(api, "BattleResult");
    const ClassLocation chimera_form = find_class_anywhere(api, "ChimeraForm");
    const ClassLocation alliance_hydra_type =
        find_class_anywhere(api, "AllianceHydraType");
    const ClassLocation alliance_hydra_difficulty =
        find_class_anywhere(api, "AllianceHydraDifficulty");
    const ClassLocation hydra_head = find_class_anywhere(api, "HydraHead");
    const ClassLocation hydra_neck = find_class_anywhere(api, "HydraNeck");
    const ClassLocation digestion_info =
        find_class_anywhere(api, "DigestionInfo");
    const ClassLocation skill_data = find_class_in_namespace(
        api, "Client.ViewModel.Contextes.BattleHUD", "SkillData");
    const ClassLocation skill_avatar =
        find_class_anywhere(api, "SkillAvatarWithCooldownContext");
    const ClassLocation skill_context = find_class_in_namespace(
        api, "Client.ViewModel.Contextes.BattleHUD", "SkillContext");
    const ClassLocation battle_hud_context = find_class_in_namespace(
        api, "ECS.ViewModel", "BattleHUDContext");
    const ClassLocation hud_state = find_class_in_namespace(
        api, "ECS.ViewModel.BattleHUDContext", "State");
    const ClassLocation actor_ui =
        find_class_anywhere(api, "BattleActorUIContext");
    const ClassLocation actor_with_skills_ui =
        find_class_anywhere(api, "BattleActorUIWithSkillsContext");
    const ClassLocation localizer = find_class_in_namespace(
        api, "Client.Model.Common.Localization", "Localizer");
    const ClassLocation localizer_service = find_class_in_namespace(
        api, "Client.App.Services", "ILocalizerService");
    const ClassLocation service_locator = find_class_in_namespace(
        api, "Client.App.Services", "ServiceLocator");
    const ClassLocation localized_text = find_class_in_namespace(
        api, "Client.Model.Common.Localization", "LocalizedText");
    const ClassLocation localize_utils = find_class_in_namespace(
        api, "Client.ViewModel.Utils", "LocalizeUtils");
    const ClassLocation hero_type = find_class_in_namespace(
        api, "SharedModel.Meta.Heroes", "HeroType");
    const ClassLocation shared_ltext_key = find_class_in_namespace(
        api, "SharedModel.Common.Localization", "SharedLTextKey");
    const ClassLocation skill_type = find_class_in_namespace(
        api, "SharedModel.Meta.Skills", "SkillType");
    const ClassLocation localization_storage = find_class_in_namespace(
        api, "Client.App.Services", "LocalizationStorage");
    const ClassLocation app_model = find_class_in_namespace(
        api, "Client.Model", "AppModel");
    const ClassLocation user_model = find_class_in_namespace(
        api, "Client.Model.Gameplay.User", "User");
    const ClassLocation user_wrapper = find_class_in_namespace(
        api, "Client.Model.Guard", "UserWrapper");
    const ClassLocation user_read_guard = find_class_in_namespace(
        api, "Client.Model.Guard", "UserReadGuard");
    const ClassLocation user_session = find_class_in_namespace(
        api, "Client.Model.Common", "UserSession");
    const ClassLocation user_social_data = find_class_in_namespace(
        api, "Client.Model.Gameplay.Social.Data", "UserSocialData");
    const ClassLocation social_wrapper = find_class_in_namespace(
        api, "Client.Model.Gameplay.Social", "SocialWrapper");
    const ClassLocation user_game_data = find_class_in_namespace(
        api, "Client.Model.Gameplay.User.Data", "UserGameData");
    const ClassLocation account_wrapper = find_class_in_namespace(
        api, "Client.Model.Gameplay.Account", "AccountWrapper");
    const ClassLocation updatable_user_account = find_class_in_namespace(
        api, "Client.Model.Gameplay.Account.Data", "UpdatableUserAccount");
    const ClassLocation shared_user_account = find_class_in_namespace(
        api, "SharedModel.Meta.Account", "UserAccount");
    const ClassLocation updatable_raid_show = find_class_in_namespace(
        api, "Client.Model.Gameplay.RaidShow.Data",
        "UpdatableUserRaidShowData");
    const ClassLocation updatable_game_settings = find_class_in_namespace(
        api, "Client.Model.Gameplay.GameSettings.Data",
        "UpdatableUserGameSettings");
    const ClassLocation shared_game_settings = find_class_in_namespace(
        api, "SharedModel.Meta.Settings", "UserGameSettings");
    const ClassLocation client_static_data = find_class_in_namespace(
        api, "SharedModel.Meta", "ClientStaticData");
    const ClassLocation static_hero_data = find_class_in_namespace(
        api, "SharedModel.Meta.Heroes", "StaticHeroData");
    const ClassLocation static_skill_data = find_class_in_namespace(
        api, "SharedModel.Meta.Skills", "StaticSkillData");
    const ClassLocation chimera_component =
        find_class_anywhere(api, "ChimeraComponent");
    const ClassLocation chimera_difficulty_component =
        find_class_anywhere(api, "ChimeraDifficultyComponent");
    const ClassLocation chimera_hp_state =
        find_class_anywhere(api, "ChimeraHpState");
    const ClassLocation chimera_turn =
        find_class_anywhere(api, "ChimeraTurn");
    const ClassLocation chimera_challenge_turn =
        find_class_anywhere(api, "ChimeraChallengeTurn");
    const ClassLocation battle_context_model = find_class_in_namespace(
        api, "SharedModel.Battle.Core", "BattleContext");
    const ClassLocation battle_state = find_class_in_namespace(
        api, "SharedModel.Battle.Core.State", "BattleState");
    const ClassLocation battle_state_snapshot = find_class_in_namespace(
        api, "SharedModel.Battle.Core.State", "BattleStateSnapshot");
    const ClassLocation hydra_extensions = find_class_in_namespace(
        api, "SharedModel.Battle.Extensions", "HydraExtensions");
    const ClassLocation battle_hero_snapshot = find_class_in_namespace(
        api, "SharedModel.Battle.Core.State", "BattleHeroSnapshot");
    const ClassLocation team_id = find_class_in_namespace(
        api, "SharedModel.Battle.Core.State", "TeamId");
    const ClassLocation battle_hero = find_class_in_namespace(
        api, "SharedModel.Battle.Core.Hero", "BattleHero");
    const ClassLocation battle_team = find_class_in_namespace(
        api, "SharedModel.Battle.Core.Hero", "BattleTeam");
    const ClassLocation fixed_number = find_class_in_namespace(
        api, "Plarium.Common.Numerics", "Fixed");
    const ClassLocation applied_effect = find_class_in_namespace(
        api, "SharedModel.Battle.Core.Skill", "AppliedEffect");
    const ClassLocation battle_skill = find_class_in_namespace(
        api, "SharedModel.Battle.Core.Skill", "BattleSkill");
    const ClassLocation hero_state = find_class_in_namespace(
        api, "SharedModel.Battle.Core.Hero", "HeroState");
    const ClassLocation hero_form = find_class_in_namespace(
        api, "SharedModel.Meta.Heroes", "HeroForm");
    const ClassLocation challenge = find_class_in_namespace(
        api, "SharedModel.Battle.Core.Hero", "Challenge");
    const ClassLocation effect_type = find_class_in_namespace(
        api, "SharedModel.Battle.Effects", "EffectType");
    const ClassLocation static_effect_data = find_class_in_namespace(
        api, "SharedModel.Battle.Effects", "StaticEffectData");
    const ClassLocation effect_kind_id = find_class_in_namespace(
        api, "SharedModel.Battle.Effects", "EffectKindId");
    g_alliance_chimera_difficulty_class =
        alliance_chimera_difficulty.klass;
    g_effect_kind_id_class = effect_kind_id.klass;
    g_chimera_form_class = chimera_form.klass;
    g_chimera_challenge_part_class = chimera_challenge_part.klass;
    g_chimera_challenge_difficulty_class =
        chimera_challenge_difficulty.klass;
    g_status_effect_type_id_class = status_effect_type_id.klass;
    g_flexible_reward_type_class = flexible_reward_type.klass;
    g_resource_type_id_class = resource_type_id.klass;
    const MethodLocation app_model_instance_method =
        find_method_by_name(api, app_model.klass, "get_Instance");
    const MethodLocation app_model_static_data_method =
        find_method_by_name(api, app_model.klass, "get_StaticData");
    const MethodLocation app_model_read_user_method =
        find_method_by_name(api, app_model.klass, "ReadUser");
    const MethodLocation user_read_guard_dispose_method =
        find_method_by_name(api, user_read_guard.klass, "Dispose");
    g_shared_model_utc_now_method =
        find_method_by_name(api, shared_model_time.klass, "get_UtcNow").method;
    g_chimera_settings_method =
        find_method_by_name(api, alliance_chimeras_wrapper.klass,
                            "get_Settings").method;
    g_chimera_dynamic_data_method =
        find_method_by_name(api, alliance_chimeras_wrapper.klass,
                            "get_DynamicData").method;
    g_chimera_prize_offset_method =
        find_method_by_name(api, chimera_extensions.klass,
                            "GetPrizeOffset").method;
    g_app_model_instance_method = app_model_instance_method.method;
    g_app_model_static_data_method = app_model_static_data_method.method;
    void* app_model_instance = nullptr;
    void* static_data_instance = nullptr;
    if (safe_runtime_invoke_object(app_model_instance_method.method, nullptr,
                                   &app_model_instance)) {
        safe_runtime_invoke_object(app_model_static_data_method.method,
                                   app_model_instance,
                                   &static_data_instance);
    }
    g_app_model_instance.store(app_model_instance, std::memory_order_release);
    g_app_model_read_user_method = app_model_read_user_method.method;
    g_user_read_guard_dispose_method =
        user_read_guard_dispose_method.method;
    g_static_data.store(static_data_instance, std::memory_order_release);
    diagnostic(std::string("static_data_ready app_model=") +
               std::to_string(reinterpret_cast<std::uintptr_t>(
                   app_model_instance)) +
               " static_data=" +
               std::to_string(reinterpret_cast<std::uintptr_t>(
                   static_data_instance)));
    void* localizer_instance =
        read_service_locator_localizer(api, service_locator);
    g_localizer.store(localizer_instance, std::memory_order_release);
    g_localize_method = localizer.klass
        ? api.class_get_method_from_name(localizer.klass, "Localize", 2)
        : nullptr;
    diagnostic(std::string("localizer_ready instance=") +
               std::to_string(reinterpret_cast<std::uintptr_t>(
                   localizer_instance)) +
               " method=" + (g_localize_method ? "1" : "0"));
    refresh_chimera_rotation_catalog(true);
    const MethodLocation create_manual_command =
        find_method_by_name(api, command_generator.klass, "CreateCmdManually");
    MethodLocation waiting_for_manual =
        find_method_by_name(api, command_generator.klass, "get_IsWaitingForManualCommand");
    if (!waiting_for_manual.method) {
        waiting_for_manual =
            find_method_by_name(api, command_generator.klass, "IsWaitingForManualCommand");
    }
    const MethodLocation on_enabled =
        find_method_by_name(api, battle_context.klass, "OnEnabled");
    const MethodLocation on_disabled =
        find_method_by_name(api, battle_context.klass, "OnDisabled");
    const MethodLocation request_command =
        find_method_by_name(api, command_generator.klass, "RequestCommand");
    const MethodLocation select_skill =
        find_method_by_name(api, command_generator.klass, "SelectSkill");
    const MethodLocation select_target =
        find_method_by_name(api, command_generator.klass, "SelectTargetManually");
    const MethodLocation mode_select_skill =
        find_method_by_name(api, client_battle_mode.klass, "SelectSkill");
    const MethodLocation push_active_skill_data = find_method_by_name(
        api, battle_hud_context.klass, "PushActiveSkillData");
    const MethodLocation battle_hud_pause_click = find_method_by_name(
        api, battle_hud_context.klass, "OnPauseClick");
    const MethodLocation get_acceptable_targets =
        find_method_by_name(api, client_battle_mode.klass,
                            "GetAcceptableTargets");
    const MethodLocation context_select_target =
        find_method_by_name(api, battle_context.klass, "OnTargetActorSelectedInView");
    const MethodLocation area_type =
        find_method_by_name(api, battle_context.klass, "get_AreaTypeId");
    const MethodLocation region_type =
        find_method_by_name(api, battle_context.klass, "get_RegionTypeId");
    const MethodLocation chimera_enabled =
        find_method_by_name(api, battle_context.klass, "ChimeraCompetitionEnabled");
    const MethodLocation enemy_boss_current = find_method_by_name(
        api, battle_context.klass, "EnemyTeamHasBossOnCurrentRound");
    const MethodLocation execute_cancel_chimera = find_method_by_name(
        api, battle_context.klass, "ExecuteCancelChimeraBattleCmd");
    const MethodLocation cancel_chimera = find_method_by_name(
        api, battle_context.klass, "CancelChimeraBattle");
    const MethodLocation execute_cancel_hydra = find_method_by_name(
        api, battle_context.klass, "ExecuteCancelHydraBattleCmd");
    const MethodLocation cancel_hydra = find_method_by_name(
        api, battle_context.klass, "CancelHydraBattle");
    const MethodLocation heroes_selection_on_enabled = find_method_by_name(
        api, heroes_selection_chimera.klass, "OnEnabled");
    const MethodLocation heroes_selection_on_disabled = find_method_by_name(
        api, heroes_selection_chimera.klass, "OnDisabled");
    const MethodLocation heroes_selection_refresh = find_method_by_name(
        api, heroes_selection_chimera.klass, "Refresh");
    const MethodLocation heroes_selection_start_battle_click =
        find_method_by_name(api, heroes_selection_chimera.klass,
                            "StartBattleClick");
    const MethodLocation heroes_selection_filled = find_method_by_name(
        api, heroes_selection_chimera.klass, "FilledHeroesSelection");
    const MethodLocation heroes_selection_heroes = find_method_by_name(
        api, heroes_selection_chimera.klass, "HeroesForBattle");
    const MethodLocation heroes_selection_area = find_method_by_name(
        api, heroes_selection_chimera.klass, "get_AreaTypeId");
    const MethodLocation heroes_selection_stage = find_method_by_name(
        api, heroes_selection_chimera.klass, "get_StageId");
    const MethodLocation auto_battle_selected = find_method_by_name(
        api, auto_battle_checkbox.klass, "get_AutoBattleSelected");
    const MethodLocation quick_battle_active = find_method_by_name(
        api, chimera_quick_battle_checkbox.klass, "get_Active");
    const MethodLocation heroes_selection_start_battle = find_method_by_name(
        api, heroes_selection_chimera.klass, "StartBattle");
    const MethodLocation heroes_selection_hero_picked = find_method_by_name(
        api, heroes_selection_chimera.klass, "HeroPicked");
    const MethodLocation heroes_selection_hero = find_method_by_name(
        api, heroes_selection_chimera.klass, "Hero");
    const MethodLocation hydra_selection_on_enabled = find_method_by_name(
        api, heroes_selection_hydra.klass, "OnEnabled");
    const MethodLocation hydra_selection_on_disabled = find_method_by_name(
        api, heroes_selection_hydra.klass, "OnDisabled");
    const MethodLocation hydra_selection_refresh = find_method_by_name(
        api, heroes_selection_hydra.klass, "Refresh");
    const MethodLocation hydra_selection_start_battle_click =
        find_method_by_name(api, heroes_selection_hydra.klass,
                            "StartBattleClick");
    const MethodLocation hydra_selection_filled = find_method_by_name(
        api, heroes_selection_hydra.klass, "FilledHeroesSelection");
    const MethodLocation hydra_selection_heroes = find_method_by_name(
        api, heroes_selection_hydra.klass, "HeroesForBattle");
    const MethodLocation hydra_selection_area = find_method_by_name(
        api, heroes_selection_hydra.klass, "get_AreaTypeId");
    const MethodLocation hydra_selection_stage = find_method_by_name(
        api, heroes_selection_hydra.klass, "get_StageId");
    const MethodLocation hydra_selection_hero = find_method_by_name(
        api, heroes_selection_hydra.klass, "Hero");
    const MethodLocation hydra_quick_battle_active = find_method_by_name(
        api, hydra_quick_battle_checkbox.klass, "get_Active");
    const MethodLocation hydra_damage_counter_change = find_method_by_name(
        api, hydra_damage_counter.klass, "ChangeValueForHead");
    const MethodLocation battle_finish_on_enabled = find_method_by_name(
        api, battle_finish_alliance_chimera.klass, "OnEnabled");
    const MethodLocation battle_finish_save_result = find_method_by_name(
        api, battle_finish_alliance_chimera.klass, "OnSaveResultPressed");
    const MethodLocation battle_finish_restart_pressed =
        find_method_by_name(
            api, battle_finish_alliance_chimera.klass,
            "OnRestartPressed");
    const MethodLocation battle_finish_total_damage = find_method_by_name(
        api, battle_finish_alliance_chimera.klass, "TotalDamageDealt");
    const MethodLocation hydra_finish_total_damage = find_method_by_name(
        api, battle_finish_alliance_hydra.klass, "TotalDamageDealt");
    const MethodLocation hydra_finish_restart_pressed = find_method_by_name(
        api, battle_finish_alliance_hydra.klass, "OnRestartPressed");
    const MethodLocation battle_finish_completed_challenges =
        find_method_by_name(api, battle_finish_alliance_chimera.klass,
                            "CompletedChallenges");
    g_create_manual_method = create_manual_command.method;
    g_acceptable_targets_method = get_acceptable_targets.method;
    g_area_type_method = area_type.method;
    g_region_type_method = region_type.method;
    g_chimera_enabled_method = chimera_enabled.method;
    g_enemy_boss_current_method = enemy_boss_current.method;
    g_selection_filled_method = heroes_selection_filled.method;
    g_selection_heroes_method = heroes_selection_heroes.method;
    g_selection_hero_method = heroes_selection_hero.method;
    g_selection_area_method = heroes_selection_area.method;
    g_selection_stage_method = heroes_selection_stage.method;
    g_selection_start_battle_click_method =
        heroes_selection_start_battle_click.method;
    g_selection_hero_picked_method = heroes_selection_hero_picked.method;
    g_auto_battle_selected_method = auto_battle_selected.method;
    g_quick_battle_active_method = quick_battle_active.method;
    g_hydra_selection_filled_method = hydra_selection_filled.method;
    g_hydra_selection_heroes_method = hydra_selection_heroes.method;
    g_hydra_selection_hero_method = hydra_selection_hero.method;
    g_hydra_selection_area_method = hydra_selection_area.method;
    g_hydra_selection_stage_method = hydra_selection_stage.method;
    g_hydra_quick_battle_active_method = hydra_quick_battle_active.method;
    g_hydra_selection_start_battle_click_method =
        hydra_selection_start_battle_click.method;
    g_result_completed_challenges_method =
        battle_finish_completed_challenges.method;
    g_execute_cancel_chimera_method = execute_cancel_chimera.method;
    g_cancel_chimera_method = cancel_chimera.method;
    g_execute_cancel_hydra_method = execute_cancel_hydra.method;
    g_cancel_hydra_method = cancel_hydra.method;
    g_hydra_total_damage_method =
        find_hydra_total_damage_method(hydra_extensions.klass);
    if (g_hydra_total_damage_method) {
        char* return_type = api.type_get_name(
            api.method_get_return_type(g_hydra_total_damage_method));
        g_hydra_total_damage_whole = return_type &&
            std::strcmp(return_type, "System.Int64") == 0;
        if (return_type) {
            api.free(return_type);
        }
    }
    g_hydra_result_restart_pressed_method =
        hydra_finish_restart_pressed.method;
    g_chimera_result_restart_pressed_method =
        battle_finish_restart_pressed.parameter_count == 0
        ? battle_finish_restart_pressed.method
        : nullptr;
    const bool hooks_installed =
        install_capture_hooks(on_enabled, on_disabled, request_command,
                              select_skill, select_target, mode_select_skill,
                              push_active_skill_data,
                              battle_hud_pause_click,
                              context_select_target, get_acceptable_targets,
                              create_manual_command,
                              heroes_selection_on_enabled,
                              heroes_selection_on_disabled,
                              heroes_selection_refresh,
                              heroes_selection_start_battle_click,
                              battle_finish_total_damage);
    const bool hydra_selection_hooks_installed = hooks_installed &&
        install_hydra_selection_hooks(
            hydra_selection_on_enabled, hydra_selection_on_disabled,
            hydra_selection_refresh, hydra_selection_start_battle_click,
            hydra_finish_total_damage, hydra_damage_counter_change);
    const bool pve_selection_hook_installed = hooks_installed &&
        install_pve_selection_hook(find_method_by_name(
            api, find_class_anywhere(api, "HeroesSelectionPveDialogContext").klass, "OnEnabled"));
    const bool arena_selection_hooks_installed = hooks_installed &&
        install_arena_selection_hook(
            find_method_by_name(api, find_class_anywhere(api, "HeroesSelectionArenaDialogContext").klass, "OnEnabled"),
            reinterpret_cast<void*>(&hook_selection_base_on_enabled), &g_original_selection_base_on_enabled,
            "classic") &&
        install_arena_selection_hook(
            find_method_by_name(api, find_class_anywhere(api, "HeroesSelectionArena3x3DialogContext").klass, "OnEnabled"),
            reinterpret_cast<void*>(&hook_arena3x3_selection_on_enabled), &g_original_arena3x3_selection_on_enabled,
            "tag");
    if (hooks_installed) install_result_ui_hooks({battle_finish_on_enabled,
        find_method_by_name(api, battle_finish_alliance_chimera.klass, "OnDisabled"),
        find_method_by_name(api, battle_finish_alliance_hydra.klass, "OnEnabled"),
        find_method_by_name(api, battle_finish_alliance_hydra.klass, "OnDisabled")});
    const bool web_cache_path_installed =
        hooks_installed && install_web_cache_path_hooks(api);
    // Last of all: the screen tracking hooks shared OnEnabled targets (the result
    // dialogs' base one among them). Taken first, they kept the Hydra and Chimera
    // result hooks from installing (2026-12-09); installed last, they leave every
    // target another hook needs to it and only share it (those detours note screens).
    const bool ui_screen_hooks_installed = hooks_installed && install_ui_screen_hooks(api);
    g_get_area_type = reinterpret_cast<InstanceIntGetter>(native_method_pointer(area_type));
    g_get_region_type =
        reinterpret_cast<InstanceIntGetter>(native_method_pointer(region_type));
    g_get_chimera_enabled = reinterpret_cast<InstanceBoolGetter>(
        native_method_pointer(chimera_enabled));
    g_get_enemy_boss_current = reinterpret_cast<InstanceBoolGetter>(
        native_method_pointer(enemy_boss_current));
    const bool window_dispatch_installed = install_window_dispatch();

    std::ostringstream output;
    output << R"({"type":"probe","ok":true,"observeOnly":true,)";
    append_bool(output, "battleProcessor", battle_processor.klass);
    append_bool(output, "clientBattleViewContext", battle_context.klass);
    append_bool(output, "clientCommandGenerator", command_generator.klass);
    append_bool(output, "chimeraChallengeContext", challenge_context.klass);
    append_bool(output, "chimeraForm", chimera_form.klass);
    append_bool(output, "createCmdManually", create_manual_command.method);
    append_bool(output, "waitingForManualCommand", waiting_for_manual.method);
    append_bool(output, "captureHooksInstalled", hooks_installed);
    append_bool(output, "pveSelectionHookInstalled", pve_selection_hook_installed);
    append_bool(output, "arenaSelectionHooksInstalled", arena_selection_hooks_installed);
    append_bool(output, "uiScreenHooksInstalled", ui_screen_hooks_installed);
    append_bool(output, "hydraSelectionHooksInstalled",
                hydra_selection_hooks_installed);
    append_bool(output, "hydraDamageCounterHookInstalled",
                g_hydra_damage_counter_hook_installed.load(
                    std::memory_order_acquire));
    append_bool(output, "hydraDamageMetric",
                g_hydra_total_damage_method != nullptr);
    append_bool(output, "hydraResultRegroupButton",
                g_hydra_result_restart_pressed_method != nullptr);
    append_bool(output, "chimeraResultRegroupButton",
                g_chimera_result_restart_pressed_method != nullptr);
    append_bool(output, "windowDispatcherInstalled", window_dispatch_installed);
    append_bool(output, "webViewCachePerAccount", web_cache_path_installed);
    output << "\"layout\":" << layout_json() << ',';
    output << "\"resolvedClasses\":{";
    append_class_location(output, "BattleProcessor", battle_processor);
    append_class_location(output, "ClientBattleViewContext", battle_context);
    append_class_location(output, "ClientCommandGenerator", command_generator);
    append_class_location(output, "ClientBattleMode", client_battle_mode);
    append_class_location(output, "ClientLiveBattleMode", live_battle_mode);
    append_class_location(output, "ChimeraChallengeContext", challenge_context);
    append_class_location(output, "StaticAllianceData", static_alliance_data);
    append_class_location(output, "ChimeraChallengeType",
                          chimera_challenge_type);
    append_class_location(output, "ChimeraChallengeRewards",
                          chimera_challenge_rewards);
    append_class_location(output, "ChimeraChallengeTypeContainer",
                          chimera_challenge_type_container);
    append_class_location(output, "ChimeraChallengeNameCombiner",
                          chimera_challenge_name_combiner);
    append_class_location(output, "ChimeraChallengesOverlayContext",
                          chimera_challenges_overlay);
    append_class_location(output, "ChallengesByChimeraChallengeFormContext",
                          challenges_by_chimera_form);
    append_class_location(output, "ChallengesByChimeraChallengePartContext",
                          challenges_by_chimera_part);
    append_class_location(output, "ChimeraChallengeDialogContext",
                          chimera_challenge_dialog);
    append_class_location(output, "ChimeraChallengeFormContext",
                          chimera_challenge_form_context);
    append_class_location(output, "ChimeraChallengeExtensions",
                          chimera_challenge_extensions);
    append_class_location(output, "AllianceChimeraType",
                          alliance_chimera_type);
    append_class_location(output, "FlexibleReward", flexible_reward);
    append_class_location(output, "FlexibleRewardInfo",
                          flexible_reward_info);
    append_class_location(output, "FlexibleRewardType",
                          flexible_reward_type);
    append_class_location(output, "AllianceChimeraDifficulty",
                          alliance_chimera_difficulty);
    append_class_location(output, "ChimeraChallengePart",
                          chimera_challenge_part);
    append_class_location(output, "ChimeraChallengeDifficulty",
                          chimera_challenge_difficulty);
    append_class_location(output, "StatusEffectTypeId",
                          status_effect_type_id);
    append_class_location(output, "ResourceTypeId", resource_type_id);
    append_class_location(output, "BattleStatistics", battle_statistics);
    append_class_location(output, "ChimeraMultiplierStatistics",
                          chimera_multiplier_statistics);
    append_class_location(output, "LongFixed", long_fixed);
    append_class_location(output, "FinishBattleInfo", finish_battle_info);
    append_class_location(output, "Resources", resources);
    append_class_location(output, "UserPrize", user_prize);
    append_class_location(output, "HeroesSelectionChimeraDialogContext",
                          heroes_selection_chimera);
    append_class_location(output, "HeroesSelectionHydraDialogContext",
                          heroes_selection_hydra);
    append_class_location(output, "AutoBattleCheckboxContext",
                          auto_battle_checkbox);
    append_class_location(output, "ChimeraQuickBattleCheckboxContext",
                          chimera_quick_battle_checkbox);
    append_class_location(output, "HydraQuickBattleCheckboxContext",
                          hydra_quick_battle_checkbox);
    append_class_location(output, "HydraDamageCounter",
                          hydra_damage_counter);
    append_class_location(output, "BoolProperty", bool_property);
    append_class_location(output, "BattleFinishAllianceChimeraDialogContext",
                          battle_finish_alliance_chimera);
    append_class_location(output, "BattleFinishAllianceHydraDialogContext",
                          battle_finish_alliance_hydra);
    append_class_location(output, "BattleFinishAllianceBossDialogContext",
                          battle_finish_alliance_boss);
    append_class_location(output, "AllianceChimeraChallengeContext",
                          alliance_chimera_challenge);
    append_class_location(output, "ChimeraChallengeRewardContext",
                          chimera_challenge_reward);
    append_class_location(output, "ChimeraCompletedChallengesTooltipContext",
                          completed_challenges_tooltip);
    append_class_location(output, "BattleResult", battle_result);
    append_class_location(output, "ChimeraForm", chimera_form);
    append_class_location(output, "AllianceHydraType",
                          alliance_hydra_type);
    append_class_location(output, "AllianceHydraDifficulty",
                          alliance_hydra_difficulty);
    append_class_location(output, "HydraHead", hydra_head);
    append_class_location(output, "HydraNeck", hydra_neck);
    append_class_location(output, "DigestionInfo", digestion_info);
    append_class_location(output, "SkillData", skill_data);
    append_class_location(output, "SkillAvatarWithCooldownContext",
                          skill_avatar);
    append_class_location(output, "SkillContext", skill_context);
    append_class_location(output, "BattleHUDContext", battle_hud_context);
    append_class_location(output, "BattleHUDState", hud_state);
    append_class_location(output, "BattleActorUIContext", actor_ui);
    append_class_location(output, "BattleActorUIWithSkillsContext",
                          actor_with_skills_ui);
    append_class_location(output, "Localizer", localizer);
    append_class_location(output, "ILocalizerService", localizer_service);
    append_class_location(output, "ServiceLocator", service_locator);
    append_class_location(output, "LocalizedText", localized_text);
    append_class_location(output, "LocalizeUtils", localize_utils);
    append_class_location(output, "HeroType", hero_type);
    append_class_location(output, "SharedLTextKey", shared_ltext_key);
    append_class_location(output, "SkillType", skill_type);
    append_class_location(output, "LocalizationStorage", localization_storage,
                          true);
    append_class_location(output, "AppModel", app_model);
    append_class_location(output, "User", user_model);
    append_class_location(output, "UserWrapper", user_wrapper);
    append_class_location(output, "UserReadGuard", user_read_guard);
    append_class_location(output, "UserSession", user_session);
    append_class_location(output, "UserSocialData", user_social_data);
    append_class_location(output, "SocialWrapper", social_wrapper);
    append_class_location(output, "UserGameData", user_game_data);
    append_class_location(output, "AccountWrapper", account_wrapper);
    append_class_location(output, "UpdatableUserAccount",
                          updatable_user_account);
    append_class_location(output, "SharedUserAccount", shared_user_account);
    append_class_location(output, "UpdatableUserRaidShowData",
                          updatable_raid_show);
    append_class_location(output, "UpdatableUserGameSettings",
                          updatable_game_settings);
    append_class_location(output, "SharedUserGameSettings",
                          shared_game_settings);
    append_class_location(output, "ClientStaticData", client_static_data,
                          true);
    append_class_location(output, "StaticHeroData", static_hero_data);
    append_class_location(output, "StaticSkillData", static_skill_data,
                          true);
    append_class_location(output, "ChimeraComponent", chimera_component);
    append_class_location(output, "ChimeraDifficultyComponent",
                          chimera_difficulty_component);
    append_class_location(output, "ChimeraHpState", chimera_hp_state);
    append_class_location(output, "ChimeraTurn", chimera_turn);
    append_class_location(output, "ChimeraChallengeTurn",
                          chimera_challenge_turn);
    append_class_location(output, "BattleContextModel", battle_context_model);
    append_class_location(output, "BattleState", battle_state);
    append_class_location(output, "BattleStateSnapshot",
                          battle_state_snapshot);
    append_class_location(output, "HydraExtensions", hydra_extensions);
    append_class_location(output, "BattleHeroSnapshot",
                          battle_hero_snapshot);
    append_class_location(output, "TeamId", team_id);
    append_class_location(output, "BattleHero", battle_hero);
    append_class_location(output, "BattleTeam", battle_team);
    append_class_location(output, "Fixed", fixed_number);
    append_class_location(output, "AppliedEffect", applied_effect);
    append_class_location(output, "BattleSkill", battle_skill);
    append_class_location(output, "HeroState", hero_state);
    append_class_location(output, "HeroForm", hero_form);
    append_class_location(output, "Challenge", challenge);
    append_class_location(output, "EffectType", effect_type);
    append_class_location(output, "StaticEffectData", static_effect_data);
    append_class_location(output, "EffectKindId", effect_kind_id, false);
    output << "},\"resolvedMethods\":{";
    append_method_location(output, "CreateCmdManually", create_manual_command);
    append_method_location(output, "IsWaitingForManualCommand", waiting_for_manual);
    append_method_location(output, "SelectSkill", select_skill);
    append_method_location(output, "SelectTargetManually", select_target);
    append_method_location(output, "ClientBattleMode.SelectSkill", mode_select_skill);
    append_method_location(output, "PushActiveSkillData",
                           push_active_skill_data);
    append_method_location(output, "BattleHUDContext.OnPauseClick",
                           battle_hud_pause_click);
    append_method_location(output, "GetAcceptableTargets",
                           get_acceptable_targets);
    append_method_location(output, "OnTargetActorSelectedInView", context_select_target,
                           true);
    append_method_location(output, "get_AreaTypeId", area_type);
    append_method_location(output, "get_RegionTypeId", region_type);
    append_method_location(output, "ChimeraCompetitionEnabled", chimera_enabled);
    append_method_location(output, "EnemyTeamHasBossOnCurrentRound",
                           enemy_boss_current, false);
    output << ',';
    append_method_location(output, "ExecuteCancelChimeraBattleCmd",
                           execute_cancel_chimera);
    append_method_location(output, "CancelChimeraBattle", cancel_chimera);
    append_method_location(output, "ExecuteCancelHydraBattleCmd",
                           execute_cancel_hydra);
    append_method_location(output, "CancelHydraBattle", cancel_hydra);
    append_method_location(output, "HeroesSelectionChimera.OnEnabled",
                           heroes_selection_on_enabled);
    append_method_location(output, "HeroesSelectionChimera.Refresh",
                           heroes_selection_refresh);
    append_method_location(output, "HeroesSelectionChimera.Hero",
                           heroes_selection_hero);
    append_method_location(output, "HeroesSelectionChimera.StartBattle",
                           heroes_selection_start_battle);
    append_method_location(output, "BattleFinishAllianceChimera.OnEnabled",
                           battle_finish_on_enabled);
    append_method_location(output, "BattleFinishAllianceChimera.OnSaveResultPressed",
                           battle_finish_save_result);
    append_method_location(
        output, "BattleFinishAllianceChimera.OnRestartPressed",
        battle_finish_restart_pressed, false);
    output << ',';
    append_method_location(output, "BattleFinishAllianceHydra.OnRestartPressed",
                           hydra_finish_restart_pressed, false);
    output << ',';
    append_method_location(output, "HydraDamageCounter.ChangeValueForHead",
                           hydra_damage_counter_change, false);
    output << "},\"memberInventory\":{\"ClientCommandGenerator\":";
    append_class_members(output, api, command_generator);
    output << ",\"ChimeraChallengeContext\":";
    append_class_members(output, api, challenge_context);
    output << ",\"StaticAllianceData\":";
    append_class_members(output, api, static_alliance_data);
    output << ",\"ChimeraChallengeType\":";
    append_class_members(output, api, chimera_challenge_type);
    output << ",\"ChimeraChallengeRewards\":";
    append_class_members(output, api, chimera_challenge_rewards);
    output << ",\"ChimeraChallengeTypeContainer\":";
    append_class_members(output, api, chimera_challenge_type_container);
    output << ",\"ChimeraChallengeNameCombiner\":";
    append_class_members(output, api, chimera_challenge_name_combiner);
    output << ",\"ChimeraChallengesOverlayContext\":";
    append_class_members(output, api, chimera_challenges_overlay);
    output << ",\"ChallengesByChimeraChallengeFormContext\":";
    append_class_members(output, api, challenges_by_chimera_form);
    output << ",\"ChallengesByChimeraChallengePartContext\":";
    append_class_members(output, api, challenges_by_chimera_part);
    output << ",\"ChimeraChallengeDialogContext\":";
    append_class_members(output, api, chimera_challenge_dialog);
    output << ",\"ChimeraChallengeFormContext\":";
    append_class_members(output, api, chimera_challenge_form_context);
    output << ",\"ChimeraChallengeExtensions\":";
    append_class_members(output, api, chimera_challenge_extensions);
    output << ",\"AllianceChimeraType\":";
    append_class_members(output, api, alliance_chimera_type);
    output << ",\"FlexibleReward\":";
    append_class_members(output, api, flexible_reward);
    output << ",\"FlexibleRewardInfo\":";
    append_class_members(output, api, flexible_reward_info);
    output << ",\"FlexibleRewardType\":";
    append_class_members(output, api, flexible_reward_type);
    output << ",\"AllianceChimeraDifficulty\":";
    append_class_members(output, api, alliance_chimera_difficulty);
    output << ",\"ChimeraChallengePart\":";
    append_class_members(output, api, chimera_challenge_part);
    output << ",\"ChimeraChallengeDifficulty\":";
    append_class_members(output, api, chimera_challenge_difficulty);
    output << ",\"StatusEffectTypeId\":";
    append_class_members(output, api, status_effect_type_id);
    output << ",\"ResourceTypeId\":";
    append_class_members(output, api, resource_type_id);
    output << ",\"BattleStatistics\":";
    append_class_members(output, api, battle_statistics);
    output << ",\"ChimeraMultiplierStatistics\":";
    append_class_members(output, api, chimera_multiplier_statistics);
    output << ",\"LongFixed\":";
    append_class_members(output, api, long_fixed);
    output << ",\"FinishBattleInfo\":";
    append_class_members(output, api, finish_battle_info);
    output << ",\"Resources\":";
    append_class_members(output, api, resources);
    output << ",\"UserPrize\":";
    append_class_members(output, api, user_prize);
    output << ",\"ClientBattleViewContext\":";
    append_class_members(output, api, battle_context);
    output << ",\"ClientLiveBattleMode\":";
    append_class_members(output, api, live_battle_mode);
    output << ",\"SkillData\":";
    append_class_members(output, api, skill_data);
    output << ",\"SkillAvatarWithCooldownContext\":";
    append_class_members(output, api, skill_avatar);
    output << ",\"SkillContext\":";
    append_class_members(output, api, skill_context);
    output << ",\"BattleHUDContext\":";
    append_class_members(output, api, battle_hud_context);
    output << ",\"BattleHUDState\":";
    append_class_members(output, api, hud_state);
    output << ",\"BattleActorUIContext\":";
    append_class_members(output, api, actor_ui);
    output << ",\"BattleActorUIWithSkillsContext\":";
    append_class_members(output, api, actor_with_skills_ui);
    output << ",\"Localizer\":";
    append_class_members(output, api, localizer);
    output << ",\"ILocalizerService\":";
    append_class_members(output, api, localizer_service);
    output << ",\"LocalizedText\":";
    append_class_members(output, api, localized_text);
    output << ",\"LocalizeUtils\":";
    append_class_members(output, api, localize_utils);
    output << ",\"HeroType\":";
    append_class_members(output, api, hero_type);
    output << ",\"SharedLTextKey\":";
    append_class_members(output, api, shared_ltext_key);
    output << ",\"SkillType\":";
    append_class_members(output, api, skill_type);
    output << ",\"LocalizationStorage\":";
    append_class_members(output, api, localization_storage);
    output << ",\"ServiceLocator\":";
    append_class_members(output, api, service_locator);
    output << ",\"AppModel\":";
    append_class_members(output, api, app_model);
    output << ",\"User\":";
    append_class_members(output, api, user_model);
    output << ",\"UserWrapper\":";
    append_class_members(output, api, user_wrapper);
    output << ",\"UserReadGuard\":";
    append_class_members(output, api, user_read_guard);
    output << ",\"UserSession\":";
    append_class_members(output, api, user_session);
    output << ",\"UserSocialData\":";
    append_class_members(output, api, user_social_data);
    output << ",\"SocialWrapper\":";
    append_class_members(output, api, social_wrapper);
    output << ",\"UserGameData\":";
    append_class_members(output, api, user_game_data);
    output << ",\"AccountWrapper\":";
    append_class_members(output, api, account_wrapper);
    output << ",\"UpdatableUserAccount\":";
    append_class_members(output, api, updatable_user_account);
    output << ",\"SharedUserAccount\":";
    append_class_members(output, api, shared_user_account);
    output << ",\"UpdatableUserRaidShowData\":";
    append_class_members(output, api, updatable_raid_show);
    output << ",\"UpdatableUserGameSettings\":";
    append_class_members(output, api, updatable_game_settings);
    output << ",\"SharedUserGameSettings\":";
    append_class_members(output, api, shared_game_settings);
    output << ",\"ClientStaticData\":";
    append_class_members(output, api, client_static_data);
    output << ",\"StaticHeroData\":";
    append_class_members(output, api, static_hero_data);
    output << ",\"StaticSkillData\":";
    append_class_members(output, api, static_skill_data);
    output << ",\"BattleProcessor\":";
    append_class_members(output, api, battle_processor);
    output << ",\"ChimeraComponent\":";
    append_class_members(output, api, chimera_component);
    output << ",\"ChimeraDifficultyComponent\":";
    append_class_members(output, api, chimera_difficulty_component);
    output << ",\"ChimeraHpState\":";
    append_class_members(output, api, chimera_hp_state);
    output << ",\"ChimeraTurn\":";
    append_class_members(output, api, chimera_turn);
    output << ",\"ChimeraChallengeTurn\":";
    append_class_members(output, api, chimera_challenge_turn);
    output << ",\"BattleContextModel\":";
    append_class_members(output, api, battle_context_model);
    output << ",\"BattleState\":";
    append_class_members(output, api, battle_state);
    output << ",\"BattleStateSnapshot\":";
    append_class_members(output, api, battle_state_snapshot);
    output << ",\"HydraExtensions\":";
    append_class_members(output, api, hydra_extensions);
    output << ",\"BattleHeroSnapshot\":";
    append_class_members(output, api, battle_hero_snapshot);
    output << ",\"TeamId\":";
    append_class_members(output, api, team_id);
    output << ",\"BattleHero\":";
    append_class_members(output, api, battle_hero);
    output << ",\"BattleTeam\":";
    append_class_members(output, api, battle_team);
    output << ",\"Fixed\":";
    append_class_members(output, api, fixed_number);
    output << ",\"AppliedEffect\":";
    append_class_members(output, api, applied_effect);
    output << ",\"BattleSkill\":";
    append_class_members(output, api, battle_skill);
    output << ",\"HeroState\":";
    append_class_members(output, api, hero_state);
    output << ",\"HeroForm\":";
    append_class_members(output, api, hero_form);
    output << ",\"Challenge\":";
    append_class_members(output, api, challenge);
    output << ",\"ChimeraForm\":";
    append_class_members(output, api, chimera_form);
    output << ",\"EffectType\":";
    append_class_members(output, api, effect_type);
    output << ",\"StaticEffectData\":";
    append_class_members(output, api, static_effect_data);
    output << ",\"EffectKindId\":";
    append_class_members(output, api, effect_kind_id);
    output << ",\"HeroesSelectionChimeraDialogContext\":";
    append_class_members(output, api, heroes_selection_chimera);
    output << ",\"AutoBattleCheckboxContext\":";
    append_class_members(output, api, auto_battle_checkbox);
    output << ",\"ChimeraQuickBattleCheckboxContext\":";
    append_class_members(output, api, chimera_quick_battle_checkbox);
    output << ",\"BoolProperty\":";
    append_class_members(output, api, bool_property);
    output << ",\"BattleFinishAllianceChimeraDialogContext\":";
    append_class_members(output, api, battle_finish_alliance_chimera);
    output << ",\"BattleFinishAllianceHydraDialogContext\":";
    append_class_members(output, api, battle_finish_alliance_hydra);
    output << ",\"BattleFinishAllianceBossDialogContext\":";
    append_class_members(output, api, battle_finish_alliance_boss);
    output << ",\"AllianceChimeraChallengeContext\":";
    append_class_members(output, api, alliance_chimera_challenge);
    output << ",\"ChimeraChallengeRewardContext\":";
    append_class_members(output, api, chimera_challenge_reward);
    output << ",\"ChimeraCompletedChallengesTooltipContext\":";
    append_class_members(output, api, completed_challenges_tooltip);
    output << ",\"BattleResult\":";
    append_class_members(output, api, battle_result);
    output << '}';
    output << ",\"localizerFieldReferences\":";
    append_localizer_field_references(output, api);
    output << ",\"chimeraFormReferences\":";
    append_type_references(output, api, "ChimeraForm");
    output << ",\"skillDataReferences\":";
    append_type_references(output, api, "SkillData");
    output << ",\"skillContextReferences\":";
    append_type_references(output, api, "SkillContext");
    output << ",\"accountNameMemberReferences\":";
    append_account_name_member_references(output, api);
    output << ",\"localizationTest\":";
    append_localization_test(output, api, localizer, service_locator,
                             "Skill 47102 name");
    const ResolvedText probe_hero_name = resolve_static_hero_name(4716);
    const ResolvedText probe_skill_name = resolve_static_skill_name(47102);
    const ResolvedText probe_boss_name = resolve_static_hero_name(26866);
    std::int32_t probe_prize_offset = 0;
    try_get_current_chimera_prize_offset(probe_prize_offset);
    output << ",\"staticChimeraCatalog\":";
    append_static_chimera_catalog(
        output, alliance_chimera_difficulty.klass, chimera_form.klass,
        chimera_challenge_part.klass, chimera_challenge_difficulty.klass,
        status_effect_type_id.klass, flexible_reward_type.klass,
        resource_type_id.klass, probe_prize_offset);
    output << ",\"heroCatalog\":";
    append_all_static_hero_catalog(output);
    output << ",\"staticNameTest\":{\"hero4716\":{\"key\":\""
           << json_escape(probe_hero_name.key) << "\",\"name\":\""
           << json_escape(probe_hero_name.display)
           << "\"},\"skill47102\":{\"key\":\""
           << json_escape(probe_skill_name.key) << "\",\"name\":\""
           << json_escape(probe_skill_name.display)
           << "\"},\"boss26866\":{\"key\":\""
           << json_escape(probe_boss_name.key) << "\",\"name\":\""
           << json_escape(probe_boss_name.display) << "\"}}";
    output << ",\"accountModelSnapshot\":";
    append_account_model_snapshot(output, app_model_instance);
    output << ",\"accountNameCandidates\":";
    append_account_name_candidates(output, api, app_model_instance);
    output << '}';
    diagnostic("type_probe_complete");
    log_account_identity(app_model_instance);
    set_agent_state(kAgentStateReady,
                    hooks_installed && window_dispatch_installed);
    publish(output.str());

    if (attached_thread) {
        api.thread_detach(attached_thread);
    }
    return 0;
}

}  // namespace

void release_agent_globals();

extern "C" __declspec(dllexport) DWORD WINAPI
RaidChimeraAgentQueueCommand(LPVOID parameter) {
    if (!is_raid_process() || !parameter ||
        !g_shared_state ||
        g_shared_state->ready_state != kAgentStateReady ||
        !g_shared_state->hooks_ready ||
        !g_window_dispatch_installed.load(std::memory_order_acquire) ||
        !g_game_window || !g_command_message) {
        return 3;
    }

    QueueCommandRequest request{};
    if (!safe_read(parameter, 0, request) || request.magic != kCommandMagic ||
        request.version != kCommandVersion || !request.session_id ||
        !request.generator || !request.mode ||
        !request.skill_data || request.target_id < 0 || request.skill_id < 0 ||
        request.skill_id > 20 || request.verified_skill_type_id <= 0 ||
        request.expected_round == INT_MIN ||
        request.expected_turn == INT_MIN ||
        request.expected_player_turn_count == INT_MIN ||
        request.expected_active_hero_id < 0 ||
        request.expected_active_hero_turn_count == INT_MIN ||
        request.expected_active_hero_form_index == INT_MIN) {
        return 2;
    }
    if (g_takeover_state.load(std::memory_order_acquire) != 1 ||
        g_takeover_session.load(std::memory_order_acquire) !=
            request.session_id) {
        return 6;
    }

    AcquireSRWLockExclusive(&g_command_lock);
    if (g_command_pending.load(std::memory_order_acquire)) {
        ReleaseSRWLockExclusive(&g_command_lock);
        return 4;
    }
    g_pending_command = request;
    g_command_pending.store(true, std::memory_order_release);
    ReleaseSRWLockExclusive(&g_command_lock);

    if (!PostMessageW(g_game_window, g_command_message, 0, 0)) {
        g_command_pending.store(false, std::memory_order_release);
        diagnostic("command_post_failed error=" +
                   std::to_string(GetLastError()));
        return 5;
    }
    diagnostic("command_queued nonce=" + std::to_string(request.nonce) +
               " execute=" +
               std::to_string((request.flags & kCommandFlagExecute) ? 1 : 0));
    return 1;
}

DWORD queue_bonus_request(const BonusRequest& request,
                         decltype(&PostMessageW) post_message) {
    AcquireSRWLockExclusive(&g_bonus_lock);
    if (g_bonus_pending.load(std::memory_order_acquire) ||
        g_bonus_processing.load(std::memory_order_acquire)) {
        ReleaseSRWLockExclusive(&g_bonus_lock);
        return 4;
    }
    g_pending_bonus = request;
    g_bonus_pending.store(true, std::memory_order_release);
    // Dispatch cannot consume this request before posting succeeds, and a
    // failed post cannot retract a later request with a different nonce.
    if (!post_message(g_game_window, g_command_message, 0, 0)) {
        const DWORD error = GetLastError();
        g_bonus_pending.store(false, std::memory_order_release);
        ReleaseSRWLockExclusive(&g_bonus_lock);
        diagnostic("bonus_request_post_failed error=" + std::to_string(error));
        return 5;
    }
    ReleaseSRWLockExclusive(&g_bonus_lock);
    return 1;
}

// Read only: queue the current account's bonuses for up to eight heroes
// (answered by capture_account_bonuses on the game thread).
extern "C" __declspec(dllexport) DWORD WINAPI
RaidChimeraAgentQueueBonusRequest(LPVOID parameter) {
    if (!is_raid_process() || !parameter || !g_shared_state ||
        g_shared_state->ready_state != kAgentStateReady ||
        !g_shared_state->hooks_ready ||
        !g_window_dispatch_installed.load(std::memory_order_acquire) ||
        !g_game_window || !g_command_message) {
        return 3;
    }
    BonusRequest request{};
    if (!safe_read(parameter, 0, request) || request.magic != kBonusRequestMagic ||
        request.version != kBonusRequestVersion || !request.nonce ||
        request.count == 0 || request.count > kBonusRequestHeroes) {
        return 2;
    }
    return queue_bonus_request(request, PostMessageW);
}

extern "C" __declspec(dllexport) DWORD WINAPI
RaidChimeraAgentQueueLifecycleCommand(LPVOID parameter) {
    if (!is_raid_process() || !parameter || !g_shared_state ||
        g_shared_state->ready_state != kAgentStateReady ||
        !g_shared_state->hooks_ready ||
        !g_window_dispatch_installed.load(std::memory_order_acquire) ||
        !g_game_window || !g_command_message) {
        return 3;
    }
    LifecycleCommandRequest request{};
    if (!safe_read(parameter, 0, request) ||
        request.magic != kLifecycleCommandMagic ||
        request.version != kLifecycleCommandVersion || !request.session_id ||
        (request.action != kLifecycleStartBattle &&
         request.action != kLifecycleFreeRegroup &&
         request.action != kLifecyclePrepareFreeRegroup &&
         request.action != kLifecycleRefreshTeamSelection &&
         request.action != kLifecycleSelectHeroes &&
         request.action != kLifecycleRestartHydraResult &&
         request.action != kLifecycleRestartChimeraResult) ||
         !request.context ||
         !request.nonce) {
        return 2;
    }
    if (request.action == kLifecycleSelectHeroes &&
        request.hero_count != request.hero_ids.size()) {
        return 2;
    }
    if (g_takeover_state.load(std::memory_order_acquire) != 1 ||
        g_takeover_session.load(std::memory_order_acquire) !=
            request.session_id) {
        return 6;
    }
    AcquireSRWLockExclusive(&g_lifecycle_command_lock);
    if (g_lifecycle_command_pending.load(std::memory_order_acquire)) {
        ReleaseSRWLockExclusive(&g_lifecycle_command_lock);
        return 4;
    }
    g_pending_lifecycle_command = request;
    g_lifecycle_command_pending.store(true, std::memory_order_release);
    ReleaseSRWLockExclusive(&g_lifecycle_command_lock);
    if (!PostMessageW(g_game_window, g_command_message, 0, 0)) {
        g_lifecycle_command_pending.store(false, std::memory_order_release);
        diagnostic("lifecycle_command_post_failed error=" +
                   std::to_string(GetLastError()));
        return 5;
    }
    diagnostic("lifecycle_command_queued action=" +
               std::to_string(request.action) +
               " nonce=" + std::to_string(request.nonce));
    return 1;
}

extern "C" __declspec(dllexport) DWORD WINAPI
RaidChimeraAgentSetTakeover(LPVOID parameter) {
    if (!is_raid_process() || !parameter || !g_shared_state ||
        g_shared_state->ready_state != kAgentStateReady) {
        return 3;
    }
    TakeoverControlRequest request{};
    if (!safe_read(parameter, 0, request) ||
        request.magic != kControlMagic ||
        request.version != kControlVersion || !request.session_id) {
        return 2;
    }
    if (request.action == kControlBeginTakeover) {
        const std::uint64_t expected_user_id =
            static_cast<std::uint64_t>(request.nonce) |
            (static_cast<std::uint64_t>(request.reserved) << 32U);
        if ((request.flags & kControlFlagExpectedUser) == 0 ||
            !expected_user_id) {
            return 2;
        }
        LONG boss_mode = kTakeoverBossModeUnknown;
        if (request.flags & kControlFlagBossModeExplicit) {
            boss_mode = (request.flags & kControlFlagBossModeHydra)
                ? kTakeoverBossModeHydra
                : kTakeoverBossModeChimera;
        }
        const LONG state = g_takeover_state.load(std::memory_order_acquire);
        const std::uint64_t active_session =
            g_takeover_session.load(std::memory_order_acquire);
        if (state == 1 && active_session != request.session_id) {
            return 4;
        }
        begin_takeover(request.session_id, expected_user_id, boss_mode);
        return 1;
    }
    if (request.action == kControlEndTakeover) {
        end_takeover(request.session_id, "controller_disarmed");
        return 1;
    }
    return 2;
}

extern "C" __declspec(dllexport) DWORD WINAPI
RaidChimeraAgentSeedBattleContext(LPVOID parameter) {
    if (!is_raid_process() || !parameter || !g_shared_state ||
        g_shared_state->ready_state != kAgentStateReady ||
        !g_shared_state->hooks_ready) {
        return 3;
    }
    void* mode = nullptr;
    void* processor = nullptr;
    void* generator = nullptr;
    if (!object_has_class_name(parameter, "ClientBattleViewContext") ||
        !safe_read(parameter, layout(kContextMode), mode) || !mode ||
        !object_derives_from(mode, "ClientBattleMode") ||
        !safe_read(mode, layout(kModeProcessor), processor) || !processor ||
        !safe_read(mode, layout(kModeGenerator), generator) || !generator) {
        return 2;
    }
    capture_battle_context(parameter);
    g_selection_context.store(nullptr, std::memory_order_release);
    g_result_context.store(nullptr, std::memory_order_release);
    g_screen_state.store(kScreenUnknown, std::memory_order_release);
    if (g_shared_state) {
        publish_shared_json(g_shared_state->decision, "");
        publish_shared_json(g_shared_state->battle_ledger, "");
    }
    publish_lifecycle("battle_context_seeded_unverified");
    if (!g_game_window ||
        !SetTimer(g_game_window, kDecisionCaptureTimerId, 75, nullptr)) {
        diagnostic("battle_context_seed_decision_timer_failed");
        return 4;
    }
    return 1;
}

extern "C" __declspec(dllexport) DWORD WINAPI
RaidChimeraAgentSeedSelectionContext(LPVOID parameter) {
    if (!is_raid_process() || !parameter || !g_shared_state ||
        g_shared_state->ready_state != kAgentStateReady ||
        !g_shared_state->hooks_ready) {
        return 3;
    }
    if (!object_has_class_name(parameter,
                               "HeroesSelectionChimeraDialogContext") &&
        !object_has_class_name(parameter,
                               "HeroesSelectionHydraDialogContext")) {
        return 2;
    }
    g_battle_context.store(nullptr, std::memory_order_release);
    g_battle_mode.store(nullptr, std::memory_order_release);
    g_result_context.store(nullptr, std::memory_order_release);
    g_selection_user.store(nullptr, std::memory_order_release);
    void* attached_thread = nullptr;
    const bool attached_here = !g_api.thread_current();
    if (attached_here) {
        attached_thread = g_api.thread_attach(g_api.domain_get());
        if (!attached_thread) {
            return 4;
        }
    }
    capture_selection_state(parameter, "team_selection_context_recovered");
    if (g_game_window) {
        SetTimer(g_game_window, kSelectionCaptureTimerId,
                 kSelectionCaptureIntervalMs, nullptr);
    }
    SelectionSnapshot selection{};
    AcquireSRWLockShared(&g_ui_state_lock);
    selection = g_selection_snapshot;
    ReleaseSRWLockShared(&g_ui_state_lock);
    if (attached_here) {
        g_api.thread_detach(attached_thread);
    }
    return selection.valid ? 1 : 5;
}

// Unloads the agent from a running game so a newer one can be loaded without a
// restart. Called on a thread of its own by the tool, which frees the DLL only
// after this returns 1. The game thread removes the hooks, timers and window
// procedure (unload_on_game_thread); this thread then waits until no detour is
// still running anywhere before MinHook frees its trampolines.
//   1 unloaded, 2 game thread busy (try again), 3 another window subclass above
//   the agent's, 4 hooks not disabled, 5 window procedure not restored, 6 agent
//   not running normally, 7 game thread did not answer, 8 detours still running
//   (the DLL must stay loaded)
extern "C" __declspec(dllexport) DWORD WINAPI RaidChimeraAgentUnload(LPVOID) {
    if (!is_raid_process()) return 6;
    HWND window = g_game_window;
    if (!g_window_dispatch_installed.load(std::memory_order_acquire) || !window || !g_command_message) return 6;
    DWORD_PTR answer = 0;
    if (!SendMessageTimeoutW(window, g_command_message, kUnloadWparam, 0, SMTO_NORMAL | SMTO_ABORTIFHUNG, 10000,
                             &answer))
        return 7;
    if (answer != 1) return static_cast<DWORD>(answer);
    const ULONGLONG deadline = GetTickCount64() + 5000;
    while (g_hook_calls.load(std::memory_order_acquire) > 0 && GetTickCount64() < deadline) Sleep(10);
    if (g_hook_calls.load(std::memory_order_acquire) > 0) {
        diagnostic("agent_unload_detours_busy count=" + std::to_string(g_hook_calls.load()));
        return 8;
    }
    Sleep(100);  // the last detours' epilogues
    diagnostic("agent_unload_uninitialize status=" + std::to_string(MH_Uninitialize()));
    release_agent_globals();
    return 1;
}

extern "C" __declspec(dllexport) DWORD WINAPI RaidChimeraAgentShutdown(LPVOID) {
    set_agent_state(kAgentStateShuttingDown);
    end_takeover(0, "agent_shutting_down");
    if (!remove_window_dispatch()) {
        return 0;
    }
    g_web_cache_path_ready.store(false, std::memory_order_release);
    if (g_hooks_installed.exchange(false, std::memory_order_acq_rel)) {
        const MH_STATUS disable_status = MH_DisableHook(MH_ALL_HOOKS);
        const MH_STATUS uninitialize_status = MH_Uninitialize();
        diagnostic("capture_hooks_removed disable=" + std::to_string(disable_status) +
                   " uninitialize=" + std::to_string(uninitialize_status));
    }
    release_agent_globals();
    return 1;
}

// What the agent holds besides hooks and its window procedure: cleared before its DLL is freed.
void release_agent_globals() {
    g_battle_context.store(nullptr, std::memory_order_release);
    g_command_generator.store(nullptr, std::memory_order_release);
    g_battle_processor.store(nullptr, std::memory_order_release);
    g_selection_context.store(nullptr, std::memory_order_release);
    g_selection_user.store(nullptr, std::memory_order_release);
    g_app_model_instance.store(nullptr, std::memory_order_release);
    g_app_model_instance_method = nullptr;
    g_app_model_static_data_method = nullptr;
    g_app_model_read_user_method = nullptr;
    g_user_read_guard_dispose_method = nullptr;
    g_result_context.store(nullptr, std::memory_order_release);
    g_lifecycle_command_pending.store(false, std::memory_order_release);
    g_screen_state.store(kScreenUnknown, std::memory_order_release);
    g_create_manual_method = nullptr;
    g_acceptable_targets_method = nullptr;
    g_area_type_method = nullptr;
    g_region_type_method = nullptr;
    g_chimera_enabled_method = nullptr;
    g_enemy_boss_current_method = nullptr;
    g_execute_cancel_chimera_method = nullptr;
    g_cancel_chimera_method = nullptr;
    g_execute_cancel_hydra_method = nullptr;
    g_cancel_hydra_method = nullptr;
    g_chimera_result_restart_pressed_method = nullptr;
    g_hydra_result_restart_pressed_method = nullptr;
    g_set_web_cache_path_method = nullptr;
    g_persistent_data_path_method = nullptr;
    g_selection_hero_method = nullptr;
    g_get_area_type = nullptr;
    g_get_region_type = nullptr;
    g_get_chimera_enabled = nullptr;
    g_get_enemy_boss_current = nullptr;
    g_localizer.store(nullptr, std::memory_order_release);
    g_localizer_static_field = nullptr;
    g_localize_method = nullptr;
    g_static_data.store(nullptr, std::memory_order_release);
    AcquireSRWLockExclusive(&g_chimera_catalog_lock);
    for (std::string& catalog : g_chimera_catalog_by_difficulty) {
        catalog.clear();
    }
    g_chimera_rotation_identity_json.clear();
    g_chimera_rotation_fingerprint.clear();
    ReleaseSRWLockExclusive(&g_chimera_catalog_lock);
    AcquireSRWLockExclusive(&g_ui_state_lock);
    g_selection_snapshot = {};
    g_last_started_selection = {};
    ReleaseSRWLockExclusive(&g_ui_state_lock);
    clear_executed_turn();
    if (g_shared_state) {
        UnmapViewOfFile(g_shared_state);
        g_shared_state = nullptr;
    }
    if (g_shared_state_mapping) {
        CloseHandle(g_shared_state_mapping);
        g_shared_state_mapping = nullptr;
    }
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        if (!is_raid_process()) {
            return TRUE;
        }
        diagnostic("dll_process_attach");
        HANDLE thread = CreateThread(nullptr, 0, probe_thread, nullptr, 0, nullptr);
        if (thread) {
            CloseHandle(thread);
        }
    }
    return TRUE;
}
