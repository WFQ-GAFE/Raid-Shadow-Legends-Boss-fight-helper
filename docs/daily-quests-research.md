# 每日任务与高级任务：可自动化清单（研究，游戏 11.95）

来源：离线引擎新增的只读模式 `raid_offline_probe.exe static-data <bundle> "QuestData,l10n:quest"`，用游戏自己的反序列化读取当前静态数据（11.95.0），没有接触运行中的游戏。任务名取自游戏中文文本。

## 结论

- **每日任务**是 18 个模板（编号 1100xx–1103xx），数量 `{0}` 和要求 `{1}` 由服务器按玩家分配，静态数据里只有模板。
- **高级任务**从 49 个任务的池子（编号 5362001–5369005）里每天抽取；进度里程碑 50/100/150/250 步给奖励。
- 通用 PvE 选人界面（`HeroesSelectionPveDialogContext`，战役和副本共用）就能完成每日任务中的全部战斗类，以及高级任务中的少数几个。
- 高级任务的大部分战斗在其他模式：恶魔爵士、阵营之战、末日之塔、诅咒之城，各有自己的选人界面。

## 用户决定（2026-12-07）

- 每日任务里花资源的也自动做，按用户给的一套规则执行，规则在工具里可以自定义。
- 六头蛇、奇美拉钥匙类高级任务不自动做（钥匙是重要资源）。
- 高级任务里的锻造、出售、天赋等需要做选择的任务不自动做。
- 竞技场全部跳过。（2026-12-08 改为：经典竞技场和竞技场车轮战的战斗任务按工具里的竞技场规则自动打，见下文。）

## 花资源任务的默认规则（用户给定，2026-12-07，工具里可改）

| 任务 | 规则 |
|---|---|
| 召唤{0}名斗士 | 只用神秘碎片；召唤不了（没有碎片等）就跳过，做下一个任务，并提示原因 |
| 升华一名斗士{0}次 | 选最低一级的斗士，升华一级 |
| 在酒馆中升级斗士等级{0}次 | 目标：稀有度最低、星级最低、等级还能升的斗士；用对应的最低级经验酒桶 |
| 在市场中购买一件物品 | 买神秘碎片；没有就买最便宜的物品（不用宝石） |
| 尝试升级神器/配饰{0}次、升级{0}件神器至{1}级 | 每次升级配饰：找等级最低的配饰，一级一级尝试升级，直到任务完成 |
| 升级斗士技能{0}次、升阶一名斗士至{1}阶 | 用户没见过这两个任务出现在每日任务里；先不做，出现时跳过并提示 |

通用保护：绝不花宝石；已锁定的斗士和装备不动，穿在身上的装备不动；每次实际花的资源写进运行日志。

## 玩家任务数据（游戏代码，11.95）

- 每日/每周/每月任务：`PeriodicQuestWrapperReadOnly.PeriodicData`（`UserQuestDataPeriodic`），领取 `ClaimPeriodicQuestRewardCmd(questId)`；刷新 `RefreshPeriodicQuestsCmd`。
- 高级任务：`UserQuestAdvancedDailyData`；领取 `ClaimQuestRewardCmd(questId, prototypeId)`；全部领取按钮 `QuestClaimAllButtonContext.OnClick`（`CollectAllQuestsRewardsCmd`）。
- 静态数据里的任务点数过滤（`PointFiltersByPrototypeId`）包括 SkillUpHero、RankUpHero，说明这两类属于周期任务系统，可能出现在每周/每月而不是每日；第 1 步读到玩家实际任务后会记下出现过的模板。

## 每日任务（18）

| 编号 | 任务 | 分类 | 第一版 |
|---|---|---|---|
| 110102 | 赢得{0}场关卡战斗 | 战役，通用 PvE | 代打 |
| 110103 | 击败关卡首领{0}次 | 战役首领关，通用 PvE | 代打 |
| 110104 | 击败副本首领{0}次 | 副本，通用 PvE（消耗副本钥匙/体力） | 代打 |
| 110202 | 使用{0}能量 | 打战役/副本时顺带完成 | 代打 |
| 110201 | 从商店中收集一个免费碎片 | 免费领取，不花资源 | 可做（第二批） |
| 110300 | 完成所有已有任务 | 领取后自动完成 | 领取 |
| 110301 | 领取完成全部{0}任务的奖励{1}次 | 领取 | 领取 |
| 110100 / 110101 | 经典竞技场战斗/胜利 | 竞技场 | 按竞技场规则自动（2026-12-08） |
| 110000 | 召唤{0}名斗士 | 花碎片 | 按用户规则自动 |
| 110001 / 110006 | 升华斗士 | 花材料 | 按用户规则自动 |
| 110002 | 升级斗士技能 | 花技能书 | 按用户规则自动 |
| 110003 / 110004 | 酒馆升级、升阶斗士 | 花资源、选斗士 | 按用户规则自动 |
| 110200 | 在市场中购买一件物品 | 花银币 | 按用户规则自动 |
| 110203 / 110204 | 升级神器/配饰 | 花银币、选装备 | 按用户规则自动 |

## 高级任务池（49）

| 分类 | 任务 | 第一版 |
|---|---|---|
| 通用 PvE（副本） | 5362003 通关副本赢得 3 件神器/配饰；5369001 沙魔墓穴 15+ ×3；5369004 幽灵将军树林 15+ ×3 | 代打 |
| 已有的 Boss 模式 | 5363004 / 5369000 使用 1 把六头蛇钥匙；5363005 / 5369003 使用 1 把奇美拉钥匙 | 不自动（用户决定） |
| 恶魔爵士（公会 Boss） | 5362001 用 2 把钥匙；5363000 存活 20 回合；5363001 总伤害 800 万；5363002 施放 50 个减益；5363003 队伍含稀有斗士 | 第二批（单独的选人界面，后几项带队伍/战斗条件） |
| 阵营之战 | 5362002 用 12 把墓穴钥匙；5364000 不损失斗士通关 3 关；5364001 击败首领；5364002 队伍含稀有斗士；5367002 赢得 30 件材料 | 第二批 |
| 末日之塔 | 5362005 用 5 把银钥匙 | 第二批 |
| 诅咒之城 / 阴冷森林 / 堡垒 | 5368000；5368001；5369005（“堡垒钥匙”所属模式待查） | 第二批 |
| 竞技场 | 5362004 车轮战 5 场、5367003 经典竞技场赢 30 件材料：按竞技场规则自动；5365000–5365007（指定阵营/属性的队伍、挑战更强的队伍）：需手动；5365008、5369002 在线竞技场：不自动 | 见左 |
| 花资源 | 5364003 雕文；5366000 天赋；5366001 药水；5366002 配饰升级；5366003 出售装备；5366004 装备升华；5367000/5367001/5367004/5367005/5367006 锻造 | 需手动 |

## 竞技场规则（用户给定，2026-12-08，工具里可改）

- 经典竞技场和竞技场车轮战都一样：优先打斗士少的队伍，其次战力低的；输过一次的对手不再打，换下一个。
- 工具里每个竞技场可以单独开关、调整两个条件的先后和开关、输几场后换人（1–5）、没有合适的对手时用几次免费刷新（0–3，默认 1，必要时等它冷却）。
- 2026-12-09 加：战力比我方队伍高的对手不打（默认开）；刷新用完后只剩更强的对手时，停下（默认）或打其中战力最低的。规则在「日常」工具栏的「设置」里。
- 战力：列表显示的是对手队伍的 `TeamSetup.CombatPower`（车轮战三队相加，`CurrentOpponentContext.Set`、`Arena3x3BattleOpponentItemContext.Set`）；`ArenaOpponent.TotalPower` 是对手整个账号的战力，不能用。我方战力取选人界面队伍的 `TeamPower`（经典 `MySquad`，车轮战 `_userSquads._heroesSquads` 三队相加）。比对手弱时代理用界面自己的返回（`DialogContext.Close` → `Routing.OpenPrevious`）关掉选人界面。
- 保护：只用免费刷新，从不用宝石刷新或买代币；代币不够就停；自动战斗没勾选、没有防御、白金段位排名阶段未确认、车轮战段位更新中、第一次快速战斗未确认都会停下并说明原因。
- 游戏代码（11.95）：经典竞技场列表的开始按钮 `CurrentOpponentContext.OnStartClick` → `Routing.Open(1011, HeroesSelectionArenaDialogContext+State{Opponent})`；车轮战 `Arena3x3BattleOpponentItemContext.OpenHeroesSelectionDialog` → `Routing.Open(1110, ArenaOpponent)`；开战 `StartBattle(Int32[])`；免费刷新 `FreeRefreshArenaOpponentsCmd` / `FreeRefreshArena3x3OpponentsCmd`（`IsFree` 检查）；对手结果 `ArenaOpponentStatus` 2 = 已打赢（游戏禁用开始按钮），1 = 输了。

## 像玩家一样一步步操作（用户要求，2026-12-09）

- 用户担心直接跳进战斗、节奏太快会触发封号：每一步都走游戏界面上的按钮，等画面完全显示、停顿一会儿再进行下一步。
- 游戏的按钮按名字绑定到界面对象的命令（`Context.TryGetCommand(name)` → 委托 `Invoke`），代理执行同一条命令，等于点击。
- 竞技场（第一段，代理 2026120902）：结算画面 → 「继续」（经典 `OnContinueClick`：第 1 次翻到积分页 `DialogState` 0→1，第 2 次关闭回列表；车轮战结果页、奖励页各 `Close`）→ 列表（经典 `ArenaDialogContext._battle._opponents`，条目 `CurrentOpponentContext` 命令 `OnStartClick`、属性 `Playable`；车轮战 `Arena3x3BattleTabContext._opponents`，条目命令 `StartBattle`）→ 选人界面命令 `StartBattle`（属性 `BattleButtonEnabled`）。不在这些画面时，按竞技场地图入口的做法打开列表（`ArenaMapItemContext.OnClick` = `Routing.Open(1051 | 1107)`）。
- 节奏：结算每页 3–6 秒、列表 1.5–3.5 秒、选人 2–4 秒（随机）。副本/关卡暂时只加了同样的停顿。
- 界面编号（ViewKey）：主城 1032、战斗菜单 1022、竞技场地图 1108、经典竞技场 1051、车轮战 1107、选人 1011/1110/1006/1008、战斗加载 1012、结算 1014（经典）、1112 + 1111（车轮战）、1013（关卡）、1063（副本）。主城「战斗」按钮命令 `WorldMapClick`（BattleMapButtonContext）。
- 第二段（代理 2026120903，`tools/daily_ui.py`）：请求 15 ui_state（跟踪的界面、关卡列表里的关卡、地图难度、PvE 结算按钮是否还被动画挡住）、16 ui_press（一个按钮）。路径：主城 `VillageHUDContext._battleMap`「WorldMapClick」→ 战斗菜单 `_adventure` / `_dungeon` / `_arenas`「OnClick」→ 竞技场地图 `_arena1x1` / `_arena3x3`「OnClick」；副本地图各入口（`_setRegionTypeId` 对应地区）「OnClick」→ 关卡列表 `Stages`（条目 `_stage.Id`）「OnClick」；战役地图 `_region1..12`（`_regionType`）「OnClick」；难度 `_selectedDifficulty` = 难度-1 后按「OnDifficultyChanged」（战役在地图 HUD，副本在关卡列表）；PvE 结算 `OnRestartPressed`（同一关再次挑战）/ `OnWorldPressed` / `OnLobbyPressed`，等 `IsButtonsBlocked` 为假；返回按钮「Close」（车轮战列表关外层 `Arena3x3DialogContext`，地图关它的 HUD）。PvE 选人的「开始」也改成按钮命令 `StartBattle`。不认识的界面就停下，提示先回主城。
- 每个任务旁边的接管勾选框（用户要求，默认全部接管）：`config/daily-rules.json` 的 `quests`（按任务原型 id，false = 不接管）；运行中每个任务开始前重新读取。
- 游戏会把部分操作上报服务器（`LogClientActionCmd`），但主要是社交、教程、商店类点击，打开竞技场列表只在白金段位时请求 `GetPlatinumLeagueUsersIdsCmd`。

## 资源任务（2026-12-09 开始，按用户规则，工具里可改）

- 第一批（代理 2026120910，`tools/daily_resources.py`）：召唤（110000）和市场购买（110200）。规则在「设置」→「资源任务规则」：召唤可用哪些碎片及顺序（默认只用神秘碎片），市场先买神秘碎片否则最便宜的（只用银币，绝不用宝石）。每次花费写日志 `daily_resource_spend`。
- 游戏代码：主城 `VillageContext._portal/_market/_tavern/_forge`（BuildingContext「OnClick」）；传送门 `PortalDialogContext._summonTab`（SummonTabContext：碎片 `_shards` 条目 ShardItemContext `_shardTypeId/_count`「OnClick」选中，`_selectedShardTypeId`，「SingleSummon」= `ShardExtensions.TrySummon`），斗士数 `_heroesCount/_totalHeroesSlotsCount`，动画中 `_uiBlocked`；召唤结果 `PortalHeroInfoDialogContext`（Close）。市场 `MarketContext._items`（MarketSlotContext `_magicShopItem`：Id、TypeId 1 = 神秘碎片、Price.RawValues 银币 2 / 宝石 4；「BuyItem」先弹 MessageBoxContext 确认，确认按钮按其 `_onClick` 委托的方法名（含 OnBuyItem）认出，再 `BuyMagicShopItemCmd`）。ShardTypeId：神秘 1、远古 3、神圣 5、虚空 6。
- 待做：神器/配饰升级（ArtifactsUpgrade）、酒馆升级（TavernBuildingContext、HeroesDevelopmentDialog）、升华。

## 阵营之战和战斗规则（用户要求，2026-12-09，代理 2026120912）

- 阵营之战任务 5362002（用 12 把钥匙）、5364000（不损失斗士通关 3 关）、5364001（击败首领）、5367002（赢 30 件材料）自动打；5364002（队伍含稀有斗士）需手动。
- 默认：钥匙最多的墓穴里打过的最后一关；打首领的任务打最后一个打过（胜率够）的首领关；超级突袭「能用的最高倍数」（按钥匙数取 3/2/1 倍）；难度自动（墓穴打过困难就打困难）；输了重试 1 次。关卡和副本：超级突袭默认关闭（可改），胜率至少 90%，输了重试 1 次。
- 设置按账号各一份：`config/accounts/<玩家 ID>/daily-rules.json`（没有时沿用旧的 `config/daily-rules.json`）。
- 游戏代码：墓穴地区 501–517，钥匙资源编号与地区相同（FractionWarKey_*）；战斗菜单 `_fractionWars`「OnClick」→ `FractionWarsMapContext._fractionRegions`（条目 `_region.Id`「OnClick」）→ `FractionWarsDialogContext`（RegionDialogContext，`Stages`）→ `HeroesSelectionFractionWarsDialogContext`（继承副本选人）→ `BattleFinishFractionWarsDialogContext`（继承副本结算）。难度在地图顶栏 `FractionWarsHUDContext._dropdown._selectedDifficulty`（1 普通、2 困难）。超级突袭：开战请求 ids[2] = BattleMultiplier（1 无、2 双倍、3 三倍），代理写进选人界面的 Multiplier。

## 对实现的影响

- 第一版只需要一个通用 PvE 选人界面，就能覆盖每日任务的全部战斗类（4 个），外加 3 个副本类高级任务。
- 每日的具体任务和数量来自服务器，要从游戏运行时的玩家数据读取，静态数据只能把编号翻译成名称和分类。
- 游戏的“前往”跳转（`QuestTransition`，例如 `CampaignHeroesSelectionTransition`、`DungeonHeroesSelectionTransition`）负责把人带到对应选人界面；具体跳到哪一关需要实测确认。
- 游戏已更新到 11.95：1.1.7 测试包是在 11.90 上核对的，开始实测前要先用新版本重放一场六头蛇和一场奇美拉。
