import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { ArrowDown, ArrowUp, CalendarCheck, ChevronDown, CirclePlay, RefreshCw, Settings, Sparkles, Square, Swords, X } from 'lucide-react'
import { activeLanguage, hasMessage, tr, type MessageKey } from './i18n'

export type QuestRow = {
  questId: number
  prototypeId: number
  name: string
  done: number | null
  required: number | null
  status: 'open' | 'claimable' | 'claimed'
  plan: 'battle' | 'arena' | 'rule' | 'claim' | 'later' | 'excluded' | 'manual'
  auto?: boolean  // the daily run plays it (its takeover box shows)
}

// The arena rules the user sets (tools/daily_rules.py): how opponents are picked, per arena.
export type ArenaCriterion = { key: 'fewestHeroes' | 'lowestPower'; on: boolean }
export type ArenaFallback = 'stop' | 'weakest'
export type ArenaRule = {
  enabled: boolean; order: ArenaCriterion[]; skipStronger: boolean; tries: number; freeRefreshes: number; fallback: ArenaFallback
  // Every token of the day played, quest or not (on unless unticked).
  allTokens?: boolean
}
export type ArenaMode = 'classic' | 'tag'
// quests: by quest prototype, false for a quest the run does not take over (every quest is by default).
export type DailyResourceRules = {
  summon: { enabled: boolean; shards: number[] }
  market: { enabled: boolean; mysteryFirst: boolean }
  mix?: { enabled: boolean; potion: number }  // the potion mixer (default 143, Superior Arcane)
  levelUp?: { enabled: boolean }  // the tavern's Level Up: XP brews only, the lowest champion
  artifact?: { enabled: boolean }  // Power Up attempts: the cheapest piece no champion wears
  accessory?: { enabled: boolean }  // the same, accessories only
  artifactLevel?: { enabled: boolean }  // the same, artifacts up to a quest's level
  sell?: { enabled: boolean }  // junk pieces only
  ascend?: { enabled: boolean }  // the tavern's ascension, champions of at most Rare
  fullAscend?: { enabled: boolean }
  forgeSet?: { enabled: boolean }  // the forge: the set's lowest star range, no booster
  forgeBooster?: { enabled: boolean }  // the forge: one piece with exactly one booster
}
// Resource rules with an on/off only, listed together under "Others" (their rule as the tooltip).
const OTHER_RESOURCES = ['levelUp', 'artifact', 'accessory', 'artifactLevel', 'sell', 'ascend', 'fullAscend', 'forgeSet', 'forgeBooster'] as const
// Potions a mix makes (daily_rules.POTIONS): Greater and Superior of Magic, Force, Spirit, Void, Arcane.
const POTIONS = [143, 142, 103, 102, 113, 112, 123, 122, 133, 132]
// Super Raid doubles at most; only Faction Wars goes up to x3 (the user, 2026-12-18).
type SuperRaid = 'off' | 'x2' | 'x3'
// A difficulty: that one first, the other when it has nothing (hard: Hard where beaten, else Normal).
type Difficulty = 'hard' | 'normal'
export type BattleRule = { superRaid: SuperRaid; retries: number }  // retries -1: no limit
// allKeys (2026-12-14): every key of the crypts open today, in the background.
export type FactionWarsRule = BattleRule & { enabled: boolean; difficulty: Difficulty; allKeys?: boolean }
// Doom Tower (2026-12-12): every silver key of the day in the background; bosses: the bosses whose
// floors come first, in the player's order (2026-12-17; none: any boss).
export type DoomTowerRule = { enabled: boolean; bosses: number[]; difficulty: Difficulty; superRaid: SuperRaid; retries: number }
export type TowerBoss = { id: number; name: string }
// Doom Tower's gold keys (2026-12-12): the background auto climb, early in the run.
export type TowerClimbRule = { enabled: boolean; savedBossTeam?: boolean; order: Difficulty; failures: number; afterFailures: 'stop' | 'switch' }
// Another pass of the run when quests were cut short (2026-12-15, tools/daily_rerun.py).
export type RerunRule = { enabled: boolean; rounds: number; energyMinutes: number }
export type DailyRules = {
  schema: number; arena: Record<ArenaMode, ArenaRule>; quests?: Record<string, boolean>; resources?: DailyResourceRules
  battles?: BattleRule; factionWars?: FactionWarsRule; ironTwins?: IronTwinsRule; doomTower?: DoomTowerRule
  doomTowerClimb?: TowerClimbRule; rerun?: RerunRule; modes?: ModesRule
}
// Cursed City and the Grim Forest (2026-12-18): what is left of their daily resources spent too.
// cityKeys: the day's Cursed City keys on new stages; cityLosses: losses on one stage before the next.
export type ModesRule = { forestEnergy: boolean; cityKeys: boolean; cityLosses: number }
// The Iron Twins' fortress (2026-12-17): every fortress key of the day, in the background.
export type IronTwinsRule = BattleRule & { enabled: boolean }
const TAKE_OVER_PLANS: QuestRow['plan'][] = ['battle', 'arena']
const ARENAS: ArenaMode[] = ['classic', 'tag']
const TRIES = [1, 2, 3, 4, 5]
const FREE_REFRESHES = [0, 1, 2, 3]
const FALLBACKS: ArenaFallback[] = ['stop', 'weakest']

export type DailyBoard = {
  status: 'captured' | 'unavailable'
  reason?: string
  daily?: QuestRow[]
  weekly?: QuestRow[]
  monthly?: QuestRow[]
  advanced?: QuestRow[]
  advancedCompleted?: number | null
  readAt?: string
  partial?: string
}

export type DailyStep = {
  step: 'claim' | 'battle' | 'arena' | 'resource' | 'tower' | 'towerClimb' | 'crypts' | 'ironTwins' | 'rerun'
  phase?: 'first' | 'after' | 'last'
  status: 'submitted' | 'nothing' | 'unavailable' | 'running' | 'waiting' | 'done' | 'skipped' | 'failed'
  count?: number
  reason?: string
  questId?: number | string  // a quest; "tokens-classic", "spend-forestEnergy": a line of its own
  name?: string
  stageName?: string
  done?: number
  required?: number
  mode?: ArenaMode
  // The arena tokens' own line (every token played, no quest): its battles in done.
  tokens?: boolean
  // A mode's daily resource spent beyond its quest: the forest's energy, the main boss keys.
  spend?: 'forestEnergy' | 'cityKeys'
  target?: { heroes: number; power: number; ours?: number }
  wins?: number
  losses?: number
  seconds?: number
  // A claim: the quests claimed (the board's quest ids).
  questIds?: number[]
  // Doom Tower: battles started and won, keys used, the running background battle (n of total);
  // the climb's lost battles.
  battles?: number
  won?: number
  lost?: number
  opened?: number  // the forest: slots that are no battle opened for energy
  keys?: number
  bossFloor?: string
  bossActive?: boolean
  pendingRetry?: boolean
  recovering?: boolean
  current?: number
  away?: boolean
  total?: number
  // The rerun line: the pass after the first one (n of the rule's rounds), when it starts.
  round?: number
  rounds?: number
  at?: string
}
export type DailyRun = { running: boolean; stopping?: boolean; resumable?: boolean; steps: DailyStep[]; board?: DailyBoard; error?: string }

const POLL_MS = 2000

function reasonText(reason?: string) {
  if (!reason) return ''
  const key = `daily.reason.${reason}`
  if (hasMessage(key)) return tr(key)
  if (reason.startsWith('not_on_')) return tr('daily.reason.screen_changed')
  if (/^no_.*_on_/.test(reason)) return tr('daily.reason.view_loading')
  return reason
}

function stepLabel(step: DailyStep) {
  if (step.step === 'claim') return tr('daily.step.claim')
  if (step.step === 'rerun') return tr('daily.step.rerun')
  if (step.step === 'arena' && step.tokens && step.mode) return `${tr('daily.step.arenaTokens')} · ${tr(`daily.arena.${step.mode}`)}`
  if (step.step === 'arena' && !step.name) return tr('daily.step.arena')
  if (step.step === 'resource' && !step.name) return tr('daily.step.resource')
  if (step.step === 'tower') return step.stageName ? `${tr('daily.step.tower')} · ${step.stageName}` : tr('daily.step.tower')
  if (step.step === 'towerClimb') return step.stageName ? `${tr('daily.step.towerClimb')} · ${step.stageName}` : tr('daily.step.towerClimb')
  if (step.step === 'crypts') return step.stageName ? `${tr('daily.step.crypts')} · ${step.stageName}` : tr('daily.step.crypts')
  // The stage's name says Iron Twins already: the short label before it.
  if (step.step === 'ironTwins') return step.stageName ? `${tr('daily.step.fortressKeys')} · ${step.stageName}` : tr('daily.step.ironTwins')
  if (step.step === 'battle' && step.spend) {
    const label = tr(`daily.step.${step.spend}` as MessageKey)
    return step.stageName ? `${label} · ${step.stageName}` : label
  }
  if (!step.name) return tr('daily.step.battle')
  if (step.step === 'arena' && step.mode) return `${step.name} · ${tr(`daily.arena.${step.mode}`)}`
  return step.stageName ? `${step.name} · ${step.stageName}` : step.name
}

function stepText(step: DailyStep) {
  if (step.status === 'running' && step.away) return tr('daily.backgroundAway')
  const reason = reasonText(step.reason)
  const count = typeof step.required === 'number' ? ' · ' + (step.done ?? 0) + '/' + step.required : ''
  if (step.pendingRetry) return [tr('daily.pendingRetry') + count, reason].filter(Boolean).join(' · ')
  if (step.recovering && step.status === 'running') return tr('daily.recovering') + count
  if (step.step === 'claim') {
    if (step.status === 'submitted') return tr('daily.result.claimed', { count: step.count ?? 0 })
    if (step.status === 'nothing') return tr('daily.result.nothing')
    return tr('daily.result.failed', { reason })
  }
  if (step.step === 'rerun') {
    const round = step.round ?? 0
    const rounds = step.rounds ?? 0
    if (step.status === 'waiting') {
      const why = hasMessage(`daily.rerun.why.${step.reason}`) ? tr(`daily.rerun.why.${step.reason}` as MessageKey) : reason
      return tr('daily.rerun.waiting', { round, rounds, why, at: step.at ?? '' })
    }
    if (step.status === 'running') return tr('daily.rerun.running', { round, rounds })
    if (step.status === 'done') return tr('daily.rerun.done', { round })
    if (step.reason === 'rounds_used') return tr('daily.rerun.roundsUsed', { rounds })
    return tr('daily.battle.skipped', { reason })
  }
  const progress = typeof step.required === 'number' ? `${step.done ?? 0}/${step.required}` : ''
  if (step.step === 'resource' && step.status === 'nothing') return tr('daily.resource.nothing')
  if (step.step === 'tower') {
    if (step.status === 'running') return tr('daily.tower.running', { current: step.current ?? 0, total: step.total ?? 0 })
    if (step.status === 'done') {
      const done = tr('daily.tower.done', { battles: step.battles ?? 0, won: step.won ?? 0, keys: step.keys ?? 0 })
      return reason ? `${done} · ${reason}` : done
    }
  }
  if (step.step === 'crypts') {
    if (step.status === 'running') return tr('daily.tower.running', { current: step.current ?? 0, total: step.total ?? 0 })
    if (step.status === 'done') {
      const done = tr('daily.crypts.done', { battles: step.battles ?? 0, won: step.won ?? 0, keys: step.keys ?? 0 })
      return reason ? `${done} · ${reason}` : done
    }
  }
  if (step.step === 'battle' && step.spend) {
    // The forest: its battles, and the slots that are no battle opened for energy (chests, empty slots).
    const played = [step.battles || !step.opened ? tr('daily.spend.played', { battles: step.battles ?? 0, won: step.won ?? 0 }) : '',
      step.opened ? tr('daily.spend.opened', { count: step.opened }) : ''].filter(Boolean).join(' · ')
    if (step.status === 'running' || step.status === 'done') return played
    if (step.status === 'skipped' || step.status === 'failed') {
      return [step.battles || step.opened ? played : '', reason].filter(Boolean).join(' · ')
    }
  }
  if (step.step === 'ironTwins') {
    if (step.status === 'running') return tr('daily.tower.running', { current: step.current ?? 0, total: step.total ?? 0 })
    // Battles played, then the energy ran short: what was done, and why it stopped.
    if (step.status === 'done' || ((step.status === 'failed' || step.status === 'skipped') && step.battles)) {
      const done = tr('daily.ironTwins.done', { battles: step.battles ?? 0, won: step.won ?? 0, keys: step.keys ?? 0 })
      return reason ? `${done} · ${reason}` : done
    }
  }
  if (step.step === 'towerClimb') {
    if (step.bossActive && step.status === 'running') return tr('daily.climb.fightingBoss')
    const boss = step.bossFloor && step.reason === 'boss_floor_first' ? tr('daily.climb.bossFirst', { floor: step.bossFloor }) : ''
    if (step.status === 'running') {
      const running = tr('daily.climb.running', { current: step.current ?? 0, total: step.total ?? 0 })
      return boss ? `${running} · ${boss}` : running
    }
    if (step.status === 'done' || step.battles) {
      const done = tr('daily.climb.done', { won: step.won ?? 0, lost: step.lost ?? 0, keys: step.keys ?? 0 })
      return [done, step.reason === 'boss_floor_first' ? '' : reason, boss].filter(Boolean).join(' · ')
    }
    if (step.status === 'skipped' && boss) return tr('daily.climb.bossOnly', { floor: step.bossFloor ?? '' })
  }
  if (step.step === 'arena' && step.tokens) {
    const played = { battles: step.done ?? 0, wins: step.wins ?? 0, losses: step.losses ?? 0 }
    if (step.status === 'running' && step.target) {
      return tr('daily.arena.tokensRunning', { ...played, heroes: step.target.heroes, power: step.target.power.toLocaleString() })
    }
    if (step.status === 'done') return tr('daily.arena.tokensDone', played)
    if (step.status === 'skipped' || step.status === 'failed') return [tr('daily.arena.tokensDone', played), reason].join(' · ')
  }
  if (step.step === 'arena') {
    if (step.status === 'nothing') return tr('daily.arena.nothing')
    if (step.status === 'waiting') return tr('daily.arena.waiting', { minutes: Math.max(1, Math.ceil((step.seconds ?? 0) / 60)) })
    if (step.status === 'running' && step.target) {
      const facts = { progress, heroes: step.target.heroes, power: step.target.power.toLocaleString() }
      return step.target.ours
        ? tr('daily.arena.runningVs', { ...facts, ours: step.target.ours.toLocaleString() })
        : tr('daily.arena.running', facts)
    }
    if (step.status === 'done') return tr('daily.arena.done', { progress, wins: step.wins ?? 0, losses: step.losses ?? 0 })
  }
  if (step.status === 'nothing') return tr('daily.battle.nothing')
  if (step.status === 'unavailable') return tr('daily.battle.unavailable', { reason })
  if (step.status === 'running') return tr('daily.battle.running', { progress })
  if (step.status === 'done') return tr('daily.battle.done', { progress })
  if (step.status === 'skipped') return tr('daily.battle.skipped', { reason })
  return tr('daily.battle.failed', { reason, progress })
}

// The run list with each claim on its quest's line (the user's wish, 2026-12-12): a quest whose reward
// was claimed reads "… · reward claimed"; a claim that also took quests the run did not play (finished
// earlier or on the way) names them, right after the quest it followed.
type StepRow = { step: DailyStep; text: string; names?: boolean }
function arrangeSteps(steps: DailyStep[], board: DailyBoard | null): StepRow[] {
  const questNames = new Map<number, string>()
  for (const rows of [board?.daily, board?.weekly, board?.monthly, board?.advanced]) {
    for (const row of rows ?? []) if (typeof row.questId === 'number') questNames.set(row.questId, row.name)
  }
  const played = new Set<number>()
  const claimed = new Set<number>()
  for (const step of steps) {
    if (step.step !== 'claim' && typeof step.questId === 'number') played.add(step.questId)
    if (step.step === 'claim' && step.status === 'submitted') for (const id of step.questIds ?? []) claimed.add(id)
  }
  const claimRow = (step: DailyStep): StepRow | null => {
    if (step.status !== 'submitted' || !step.questIds) return { step, text: stepText(step) }
    const others = step.questIds.filter((id) => !played.has(id))
    if (others.length === 0) return null  // shown on the quests' own lines
    const names = others.map((id) => questNames.get(id) ?? `#${id}`)
    return { step, text: tr('daily.result.claimedQuests', { names: new Intl.ListFormat(activeLanguage(), { type: 'conjunction' }).format(names) }), names: true }
  }
  const after = new Map<number, DailyStep[]>()
  for (const step of steps) {
    if (step.step === 'claim' && step.phase === 'after' && typeof step.questId === 'number' && played.has(step.questId)) {
      after.set(step.questId, [...(after.get(step.questId) ?? []), step])
    }
  }
  const rows: StepRow[] = []
  for (const step of steps) {
    if (step.step === 'claim') {
      if (step.phase === 'after' && typeof step.questId === 'number' && played.has(step.questId)) continue
      const row = claimRow(step)
      if (row) rows.push(row)
      continue
    }
    const text = stepText(step)
    const id = typeof step.questId === 'number' ? step.questId : null
    rows.push({ step, text: id !== null && claimed.has(id) ? `${text} · ${tr('daily.result.rewardClaimed')}` : text })
    if (id === null) continue
    for (const claim of after.get(id) ?? []) {
      const row = claimRow(claim)
      if (row) rows.push(row)
    }
    after.delete(id)
  }
  return rows
}

function stepTone(step: DailyStep) {
  if (step.pendingRetry) return 'active'
  if (step.reason === 'boss_defeat') return 'quiet'
  if (step.status === 'submitted' || step.status === 'done') return 'good'
  if (step.status === 'running' || step.status === 'waiting') return 'active'
  if (step.status === 'unavailable' || step.status === 'failed') return 'bad'
  return 'quiet'
}

function QuestList({ title, icon, rows, rules, onTakeOver }: {
  title: string; icon: React.ReactNode; rows: QuestRow[]
  rules: DailyRules | null; onTakeOver: (row: QuestRow, on: boolean) => void
}) {
  return (
    <section className="card daily-quest-card">
      <div className="section-heading"><span>{icon}{title}</span><em>{rows.filter((row) => row.status !== 'open').length}/{rows.length}</em></div>
      {rows.length === 0 ? <p className="muted">{tr('daily.empty')}</p> : (
        <ul className="daily-quest-list">
          {rows.map((row) => {
            const ratio = row.required ? Math.min(1, (row.done ?? 0) / row.required) : row.status === 'open' ? 0 : 1
            const takeable = row.auto ?? TAKE_OVER_PLANS.includes(row.plan)
            const on = takeable && rules?.quests?.[String(row.prototypeId)] !== false
            return (
              <li key={row.questId} className={`daily-quest ${row.status}${takeable && !on ? ' off' : ''}`}>
                <div className="daily-quest-main">
                  {takeable
                    ? <input type="checkbox" className="daily-take-over" checked={on} disabled={!rules}
                        title={tr('daily.takeOver')} aria-label={tr('daily.takeOver')}
                        onChange={(event) => onTakeOver(row, event.target.checked)} />
                    : <span className="daily-take-over" aria-hidden="true" />}
                  <strong title={row.name} data-i18n-skip>{row.name}</strong>
                  <span className={`daily-plan ${row.plan}`}>{tr(`daily.plan.${row.plan}` as MessageKey)}</span>
                </div>
                <div className="daily-quest-progress">
                  <span className="cell-bar"><span style={{ width: `${ratio * 100}%` }} /></span>
                  <em>{row.required ? `${row.done ?? 0}/${row.required}` : ''}</em>
                  <span className={`daily-status ${row.status}`}>{tr(`daily.status.${row.status}` as MessageKey)}</span>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function ArenaRuleEditor({ mode, rule, onChange }: { mode: ArenaMode; rule: ArenaRule; onChange: (rule: ArenaRule) => void }) {
  const move = (index: number, delta: number) => {
    const order = [...rule.order]
    const [item] = order.splice(index, 1)
    order.splice(index + delta, 0, item)
    onChange({ ...rule, order })
  }
  return (
    <RuleCard title={tr(`daily.arena.${mode}`)} enabled={rule.enabled} onEnabled={(enabled) => onChange({ ...rule, enabled })}>
      <span className="arena-rule-label">{tr('daily.arena.order')}</span>
      <ol className="arena-criteria">
        {rule.order.map((criterion, index) => (
          <li key={criterion.key} className={criterion.on ? '' : 'off'}>
            <span className="skill-rank">{index + 1}</span>
            <label>
              <input type="checkbox" checked={criterion.on}
                onChange={(event) => onChange({ ...rule, order: rule.order.map((item) => item.key === criterion.key ? { ...item, on: event.target.checked } : item) })} />
              {tr(`daily.arena.criterion.${criterion.key}`)}
            </label>
            <span className="skill-policy-actions">
              <button type="button" title={tr('app.raisePriority')} aria-label={tr('app.raisePriority')} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={14} /></button>
              <button type="button" title={tr('app.lowerPriority')} aria-label={tr('app.lowerPriority')} disabled={index === rule.order.length - 1} onClick={() => move(index, 1)}><ArrowDown size={14} /></button>
            </span>
          </li>
        ))}
      </ol>
      <Check checked={rule.allTokens !== false} label={tr('daily.arena.allTokens')} onChange={(allTokens) => onChange({ ...rule, allTokens })} />
      <Choice label={tr('daily.arena.tries')} value={rule.tries} options={TRIES}
        text={(count) => tr('daily.arena.triesOption', { count })} onChange={(tries) => onChange({ ...rule, tries })} />
      <Choice label={tr('daily.arena.refreshes')} value={rule.freeRefreshes} options={FREE_REFRESHES}
        text={(count) => count === 0 ? tr('daily.arena.noRefresh') : tr('daily.arena.refreshOption', { count })}
        onChange={(freeRefreshes) => onChange({ ...rule, freeRefreshes })} />
      <Check checked={rule.skipStronger} label={tr('daily.arena.skipStronger')} onChange={(skipStronger) => onChange({ ...rule, skipStronger })} />
      {/* What follows when only stronger opponents are left: only with the skip on. */}
      {rule.skipStronger && (
        <Choice label={tr('daily.arena.whenStronger')} value={rule.fallback} options={FALLBACKS}
          text={(fallback) => tr(`daily.arena.fallback.${fallback}`)} onChange={(fallback) => onChange({ ...rule, fallback })} />
      )}
    </RuleCard>
  )
}

// The arena rules, saved as soon as they change; the next arena step of a run uses them.
function ArenaRules({ rules, error, onChange }: {
  rules: DailyRules | null; error: string; onChange: (rules: DailyRules) => void
}) {
  const change = (mode: ArenaMode, rule: ArenaRule) => {
    if (rules) onChange({ ...rules, arena: { ...rules.arena, [mode]: rule } })
  }
  if (!rules) return error ? <p className="simulation-warning">{error}</p> : <p className="muted">{tr('daily.loading')}</p>
  return (
    <details className="daily-rules-section" open>
      <summary className="section-heading"><span><Swords size={18} />{tr('daily.arena.title')}</span></summary>
      <div className="arena-rules">
        {ARENAS.map((mode) => <ArenaRuleEditor key={mode} mode={mode} rule={rules.arena[mode]} onChange={(rule) => change(mode, rule)} />)}
      </div>
    </details>
  )
}

// The settings' building blocks: a card (its title, or a title with its on/off box), a choice, a check.
function RuleCard({ title, enabled, onEnabled, tall, children }: {
  title: string; enabled?: boolean; onEnabled?: (enabled: boolean) => void; tall?: boolean; children?: ReactNode
}) {
  const [expanded, setExpanded] = useState(true)
  return (
    <div className={`arena-rule${enabled === false ? ' off' : ''}${tall && expanded ? ' tall' : ''}`}>
      <div className="daily-card-heading">
        {enabled !== undefined && onEnabled && <input type="checkbox" aria-label={title} checked={enabled} onChange={(event) => onEnabled(event.target.checked)} />}
        <button type="button" className="arena-rule-title" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
          {title}<ChevronDown size={15} />
        </button>
      </div>
      {expanded && children}
    </div>
  )
}

function Choice<T extends string | number>({ label, value, options, text, onChange }: {
  label: string; value: T; options: readonly T[]; text: (value: T) => string; onChange: (value: T) => void
}) {
  return (
    <label className="arena-rule-setting">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange((typeof value === 'number' ? Number(event.target.value) : event.target.value) as T)}>
        {options.map((option) => <option key={option} value={option}>{text(option)}</option>)}
      </select>
    </label>
  )
}

function Check({ checked, label, hint, onChange }: { checked: boolean; label: string; hint?: string; onChange: (checked: boolean) => void }) {
  return (
    <label className="arena-rule-check" title={hint}>
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>{label}</span>
    </label>
  )
}

// The battle rules (tools/daily_rules.py "battles", "factionWars", "ironTwins", "doomTower",
// "doomTowerClimb", "modes"), saved as soon as they change.
const SUPER_RAIDS: SuperRaid[] = ['off', 'x2']
const FW_SUPER_RAIDS: SuperRaid[] = ['off', 'x2', 'x3']
const RETRIES = [0, 1, 2, 3, 4, 5, -1]  // -1: no limit
const DIFFICULTIES: Difficulty[] = ['hard', 'normal']
const superRaidText = (value: SuperRaid) => tr(`daily.battles.superRaid.${value}` as MessageKey)
const timesText = (count: number) => tr('daily.battles.retriesOption', { count })

function BattleSettings<T extends BattleRule>({ rule, raids = SUPER_RAIDS, onChange }: {
  rule: T; raids?: SuperRaid[]; onChange: (rule: T) => void
}) {
  return (
    <>
      <Choice label={tr('daily.battles.superRaid')} value={rule.superRaid} options={raids} text={superRaidText}
        onChange={(superRaid) => onChange({ ...rule, superRaid })} />
      <Choice label={tr('daily.battles.retries')} value={rule.retries} options={RETRIES}
        text={(count) => count < 0 ? tr('daily.battles.retriesUnlimited') : timesText(count)}
        onChange={(retries) => onChange({ ...rule, retries })} />
    </>
  )
}

function DifficultyChoice({ value, onChange }: { value: Difficulty; onChange: (value: Difficulty) => void }) {
  return <Choice label={tr('daily.battles.difficulty')} value={value} options={DIFFICULTIES}
    text={(option) => tr(`daily.battles.difficulty.${option}` as MessageKey)} onChange={onChange} />
}

// A Doom Tower boss's portrait from the game (its first letter while the game's picture is missing).
function TowerBossIcon({ boss }: { boss: TowerBoss }) {
  const [missing, setMissing] = useState(false)
  useEffect(() => setMissing(false), [boss.id])
  return <span className="sim-icon xs">{missing
    ? <b>{(boss.name || '?').slice(0, 1)}</b>
    : <img src={`/api/asset/hero/${boss.id}`} alt="" loading="lazy" draggable={false} onError={() => setMissing(true)} />}</span>
}

const TOWER_RETRIES = [0, 1, 2, 3, 4, 5]
const CITY_LOSSES = [1, 2, 3, 4, 5]
// Doom Tower (tools/daily_rules.py "doomTower"): every silver key of the day in the background.
function TowerRule({ rules, bosses, onChange }: { rules: DailyRules; bosses: TowerBoss[]; onChange: (rules: DailyRules) => void }) {
  const tower = rules.doomTower
  if (!tower) return null
  const set = (next: Partial<DoomTowerRule>) => onChange({ ...rules, doomTower: { ...tower, ...next } })
  // The chosen bosses in their order, then the others (off); a boss saved but not offered stays chosen.
  const chosen = tower.bosses ?? []
  const named = (id: number) => bosses.find((boss) => boss.id === id) ?? { id, name: '' }
  const rows = [...chosen.map((id) => ({ boss: named(id), on: true })),
    ...bosses.filter((boss) => !chosen.includes(boss.id)).map((boss) => ({ boss, on: false }))]
  const toggle = (id: number, on: boolean) => set({ bosses: on ? [...chosen, id] : chosen.filter((value) => value !== id) })
  const move = (index: number, delta: number) => {
    const next = [...chosen]
    const [item] = next.splice(index, 1)
    next.splice(index + delta, 0, item)
    set({ bosses: next })
  }
  return (
    <RuleCard title={tr('daily.tower.title')} enabled={tower.enabled} onEnabled={(enabled) => set({ enabled })} tall>
      <DifficultyChoice value={tower.difficulty} onChange={(difficulty) => set({ difficulty })} />
      <Choice label={tr('daily.battles.superRaid')} value={tower.superRaid} options={SUPER_RAIDS} text={superRaidText}
        onChange={(superRaid) => set({ superRaid })} />
      <Choice label={tr('daily.battles.retries')} value={tower.retries} options={TOWER_RETRIES} text={timesText}
        onChange={(retries) => set({ retries })} />
      <span className="arena-rule-label">{tr('daily.tower.boss')}</span>
      <ol className="arena-criteria tower-bosses" aria-label={tr('daily.tower.boss')}>
        {rows.map(({ boss, on }, index) => (
          <li key={boss.id} className={on ? '' : 'off'}>
            <span className="skill-rank">{on ? index + 1 : ''}</span>
            <label>
              <input type="checkbox" checked={on} onChange={(event) => toggle(boss.id, event.target.checked)} />
              <TowerBossIcon boss={boss} /><span data-i18n-skip>{boss.name || `#${boss.id}`}</span>
            </label>
            <span className="skill-policy-actions">
              <button type="button" title={tr('app.raisePriority')} aria-label={tr('app.raisePriority')} disabled={!on || index === 0} onClick={() => move(index, -1)}><ArrowUp size={14} /></button>
              <button type="button" title={tr('app.lowerPriority')} aria-label={tr('app.lowerPriority')} disabled={!on || index >= chosen.length - 1} onClick={() => move(index, 1)}><ArrowDown size={14} /></button>
            </span>
          </li>
        ))}
      </ol>
    </RuleCard>
  )
}

const CLIMB_FAILURES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
const CLIMB_AFTER: TowerClimbRule['afterFailures'][] = ['switch', 'stop']
// Doom Tower's gold keys (tools/daily_rules.py "doomTowerClimb"): the background auto climb.
function TowerClimbRule({ rules, onChange }: { rules: DailyRules; onChange: (rules: DailyRules) => void }) {
  const climb = rules.doomTowerClimb
  if (!climb) return null
  const set = (next: Partial<TowerClimbRule>) => onChange({ ...rules, doomTowerClimb: { ...climb, ...next } })
  return (
    <RuleCard title={tr('daily.climb.title')} enabled={climb.enabled} onEnabled={(enabled) => set({ enabled })}>
      <DifficultyChoice value={climb.order} onChange={(order) => set({ order })} />
      <Check checked={climb.savedBossTeam !== false} label={tr('daily.climb.savedBossTeam')}
        onChange={(savedBossTeam) => set({ savedBossTeam })} />
      <Choice label={tr('daily.climb.failures')} value={climb.failures} options={CLIMB_FAILURES} text={timesText}
        onChange={(failures) => set({ failures })} />
      <Choice label={tr('daily.climb.afterFailures')} value={climb.afterFailures ?? 'switch'} options={CLIMB_AFTER}
        text={(value) => tr(`daily.climb.afterFailures.${value}` as MessageKey)} onChange={(afterFailures) => set({ afterFailures })} />
    </RuleCard>
  )
}

function BattleRules({ rules, bosses, onChange }: { rules: DailyRules | null; bosses: TowerBoss[]; onChange: (rules: DailyRules) => void }) {
  if (!rules?.battles || !rules.factionWars) return null
  const factionWars = rules.factionWars
  const setWars = (next: Partial<FactionWarsRule>) => onChange({ ...rules, factionWars: { ...factionWars, ...next } })
  const { ironTwins, modes } = rules
  return (
    <details className="daily-rules-section" open>
      <summary className="section-heading"><span><Swords size={18} />{tr('daily.battles.title')}</span></summary>
      <div className="arena-rules">
        {/* Two columns: the tall boss list on the right, the other cards down the left in the run's
            order (gold climb before the silver keys). */}
        <RuleCard title={tr('daily.battles.pve')}>
          <BattleSettings rule={rules.battles} onChange={(battles) => onChange({ ...rules, battles })} />
        </RuleCard>
        <TowerRule rules={rules} bosses={bosses} onChange={onChange} />
        <RuleCard title={tr('daily.battles.factionWars')} enabled={factionWars.enabled} onEnabled={(enabled) => setWars({ enabled })}>
          <DifficultyChoice value={factionWars.difficulty} onChange={(difficulty) => setWars({ difficulty })} />
          <BattleSettings rule={factionWars} raids={FW_SUPER_RAIDS} onChange={(next) => onChange({ ...rules, factionWars: next })} />
          <Check checked={factionWars.allKeys !== false} label={tr('daily.battles.allKeys')} onChange={(allKeys) => setWars({ allKeys })} />
        </RuleCard>
        {ironTwins && (
          <RuleCard title={tr('daily.ironTwins.title')} enabled={ironTwins.enabled}
            onEnabled={(enabled) => onChange({ ...rules, ironTwins: { ...ironTwins, enabled } })}>
            <BattleSettings rule={ironTwins} onChange={(next) => onChange({ ...rules, ironTwins: next })} />
          </RuleCard>
        )}
        {modes && (
          <RuleCard title={tr('daily.modes.title')}>
            <Check checked={modes.cityKeys} label={tr('daily.modes.cityKeys')} onChange={(cityKeys) => onChange({ ...rules, modes: { ...modes, cityKeys } })} />
            {modes.cityKeys && (
              <Choice label={tr('daily.modes.cityLosses')} value={modes.cityLosses ?? 2} options={CITY_LOSSES} text={timesText}
                onChange={(cityLosses) => onChange({ ...rules, modes: { ...modes, cityLosses } })} />
            )}
            <Check checked={modes.forestEnergy} label={tr('daily.modes.forestEnergy')} onChange={(forestEnergy) => onChange({ ...rules, modes: { ...modes, forestEnergy } })} />
          </RuleCard>
        )}
        <TowerClimbRule rules={rules} onChange={onChange} />
      </div>
    </details>
  )
}

const RERUN_ROUNDS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
const RERUN_MINUTES = [5, 10, 15, 20, 30, 45, 60]
// Another pass of the run when quests were cut short (tools/daily_rules.py "rerun").
function RerunRules({ rules, onChange }: { rules: DailyRules | null; onChange: (rules: DailyRules) => void }) {
  const rerun = rules?.rerun
  if (!rules || !rerun) return null
  const set = (next: Partial<RerunRule>) => onChange({ ...rules, rerun: { ...rerun, ...next } })
  return (
    <details className="daily-rules-section" open>
      <summary className="section-heading"><span><RefreshCw size={18} />{tr('daily.rerun.section')}</span></summary>
      <div className="arena-rules">
        <RuleCard title={tr('daily.rerun.title')} enabled={rerun.enabled} onEnabled={(enabled) => set({ enabled })}>
          <Choice label={tr('daily.rerun.rounds')} value={rerun.rounds} options={RERUN_ROUNDS}
            text={(count) => tr('daily.rerun.roundsOption', { count })} onChange={(rounds) => set({ rounds })} />
          <Choice label={tr('daily.rerun.energyMinutes')} value={rerun.energyMinutes}
            options={[...new Set([...RERUN_MINUTES, rerun.energyMinutes])].sort((a, b) => a - b)}
            text={(count) => tr('daily.rerun.minutesOption', { count })} onChange={(energyMinutes) => set({ energyMinutes })} />
        </RuleCard>
      </div>
    </details>
  )
}

// The resource quests' rules (tools/daily_rules.py "resources"), saved as soon as they change.
const SHARD_TYPES = [1, 3, 6, 5]  // Mystery, Ancient, Void, Sacred: the portal's order
function ResourceRules({ rules, onChange }: { rules: DailyRules | null; onChange: (rules: DailyRules) => void }) {
  if (!rules?.resources) return null
  const resources = rules.resources
  const set = (next: DailyResourceRules) => onChange({ ...rules, resources: next })
  const { summon, market, mix } = resources
  // The allowed shards in their order, then the others (off).
  const rows = [...summon.shards.map((shard) => ({ shard, on: true })),
    ...SHARD_TYPES.filter((shard) => !summon.shards.includes(shard)).map((shard) => ({ shard, on: false }))]
  const toggle = (shard: number, on: boolean) => set({ ...resources, summon: { ...summon,
    shards: on ? [...summon.shards, shard] : summon.shards.filter((value) => value !== shard) } })
  const move = (index: number, delta: number) => {
    const shards = [...summon.shards]
    const [item] = shards.splice(index, 1)
    shards.splice(index + delta, 0, item)
    set({ ...resources, summon: { ...summon, shards } })
  }
  return (
    <details className="daily-rules-section" open>
      <summary className="section-heading"><span><Sparkles size={18} />{tr('daily.resources.title')}</span></summary>
      <div className="arena-rules">
        <RuleCard title={tr('daily.resources.summon')} enabled={summon.enabled}
          onEnabled={(enabled) => set({ ...resources, summon: { ...summon, enabled } })}>
          <span className="arena-rule-label">{tr('daily.resources.shards')}</span>
          <ol className="arena-criteria">
            {rows.map(({ shard, on }, index) => (
              <li key={shard} className={on ? '' : 'off'}>
                <span className="skill-rank">{on ? index + 1 : ''}</span>
                <label>
                  <input type="checkbox" checked={on} onChange={(event) => toggle(shard, event.target.checked)} />
                  {tr(`daily.resources.shard.${shard}` as MessageKey)}
                </label>
                <span className="skill-policy-actions">
                  <button type="button" title={tr('app.raisePriority')} aria-label={tr('app.raisePriority')} disabled={!on || index === 0} onClick={() => move(index, -1)}><ArrowUp size={14} /></button>
                  <button type="button" title={tr('app.lowerPriority')} aria-label={tr('app.lowerPriority')} disabled={!on || index >= summon.shards.length - 1} onClick={() => move(index, 1)}><ArrowDown size={14} /></button>
                </span>
              </li>
            ))}
          </ol>
        </RuleCard>
        {/* Beside the shard list (about its height); the market and the mixer, both short, below. */}
        <RuleCard title={tr('daily.resources.others')}>
          {OTHER_RESOURCES.map((kind) => {
            const rule = resources[kind]
            return rule ? (
              <Check key={kind} checked={rule.enabled} label={tr(`daily.resources.${kind}` as MessageKey)}
                hint={tr(`daily.resources.${kind}Rule` as MessageKey)} onChange={(enabled) => set({ ...resources, [kind]: { enabled } })} />
            ) : null
          })}
        </RuleCard>
        <RuleCard title={tr('daily.resources.market')} enabled={market.enabled}
          onEnabled={(enabled) => set({ ...resources, market: { ...market, enabled } })}>
          <Check checked={market.mysteryFirst} label={tr('daily.resources.mysteryFirst')}
            onChange={(mysteryFirst) => set({ ...resources, market: { ...market, mysteryFirst } })} />
        </RuleCard>
        {mix && (
          <RuleCard title={tr('daily.resources.mix')} enabled={mix.enabled} onEnabled={(enabled) => set({ ...resources, mix: { ...mix, enabled } })}>
            <Choice label={tr('daily.resources.mixPotion')} value={mix.potion} options={POTIONS}
              text={(potion) => tr(`daily.resources.potion.${potion}` as MessageKey)} onChange={(potion) => set({ ...resources, mix: { ...mix, potion } })} />
          </RuleCard>
        )}
      </div>
    </details>
  )
}

// The daily settings, apart from the board: opened from the toolbar's Settings button.
function DailySettings({ open, onOpenChange, rules, bosses, error, onChange }: {
  open: boolean
  onOpenChange: (open: boolean) => void
  rules: DailyRules | null; bosses: TowerBoss[]; error: string; onChange: (rules: DailyRules) => void
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="dialog-overlay" />
        <Dialog.Content className="dialog-content daily-settings-dialog">
          <div className="dialog-heading">
            <span><Dialog.Title>{tr('daily.settings.title')}</Dialog.Title><Dialog.Description>{tr('daily.settings.description')}</Dialog.Description></span>
            <Dialog.Close className="icon-button" aria-label={tr('app.close')}><X size={19} /></Dialog.Close>
          </div>
          <div className="daily-settings-body">
            {rules && error && <p className="simulation-warning" role="alert">{error}</p>}
            <BattleRules rules={rules} bosses={bosses} onChange={onChange} />
            <ArenaRules rules={rules} error={error} onChange={onChange} />
            <ResourceRules rules={rules} onChange={onChange} />
            <RerunRules rules={rules} onChange={onChange} />
          </div>
          <div className="dialog-footer actions-only"><div><Dialog.Close className="button primary">{tr('daily.settings.done')}</Dialog.Close></div></div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

// The daily board: today's daily and advanced quests of the selected account, what the tool does
// with each, and the one-click Start (claim, battles, arena, claim again) as it runs.
export function DailyQuests({ pid, user, returnDaily, fetchBoard, runDaily, fetchRun, stopDaily, fetchRules, saveRules }: {
  pid: number | null
  user?: number
  returnDaily: (pid: number, user: number) => Promise<DailyRun>
  fetchBoard: (pid: number) => Promise<DailyBoard>
  runDaily: (pid: number, restart?: boolean) => Promise<DailyRun>
  fetchRun: (pid: number) => Promise<DailyRun>
  stopDaily: (pid: number) => Promise<DailyRun>
  fetchRules: (pid: number) => Promise<{ rules: DailyRules; towerBosses?: TowerBoss[] }>
  saveRules: (pid: number, rules: DailyRules) => Promise<{ rules: DailyRules }>
}) {
  const [board, setBoard] = useState<DailyBoard | null>(null)
  const [loading, setLoading] = useState(false)
  const [run, setRun] = useState<DailyRun | null>(null)
  const [error, setError] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [rules, setRules] = useState<DailyRules | null>(null)
  const [towerBosses, setTowerBosses] = useState<TowerBoss[]>([])
  const [rulesError, setRulesError] = useState('')
  const latestRules = useRef(0)
  // The selected account's own rules.
  useEffect(() => {
    setRules(null)
    if (pid === null) return
    let alive = true
    fetchRules(pid).then((answer) => { if (alive) { setRules(answer.rules); setTowerBosses(answer.towerBosses ?? []) } },
      (reason) => { if (alive) setRulesError(reason instanceof Error ? reason.message : String(reason)) })
    return () => { alive = false }
  }, [fetchRules, pid])
  // Saved as soon as it changes; a run asks again before each quest and each arena.
  const changeRules = (next: DailyRules) => {
    if (pid === null) return
    const request = ++latestRules.current
    setRules(next)
    setRulesError('')
    saveRules(pid, next).then((answer) => { if (request === latestRules.current) setRules(answer.rules) },
      (reason) => { if (request === latestRules.current) setRulesError(reason instanceof Error ? reason.message : String(reason)) })
  }
  const takeOver = (row: QuestRow, on: boolean) => {
    if (rules) changeRules({ ...rules, quests: { ...(rules.quests ?? {}), [String(row.prototypeId)]: on } })
  }
  const timer = useRef<number | null>(null)
  const running = run?.running ?? false

  const refresh = useCallback(async () => {
    if (pid === null) return
    setLoading(true)
    setError('')
    try {
      setBoard(await fetchBoard(pid))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setLoading(false)
    }
  }, [pid, fetchBoard])

  const follow = useCallback((next: DailyRun) => {
    setRun(next)
    if (next.board) setBoard(next.board)
    if (next.error) setError(next.error)
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = null
    if (next.running && pid !== null) {
      timer.current = window.setTimeout(() => {
        fetchRun(pid).then(follow, (reason) => setError(reason instanceof Error ? reason.message : String(reason)))
      }, POLL_MS)
    }
  }, [pid, fetchRun])

  // A run keeps going when the page is left; coming back shows it.
  useEffect(() => {
    setRun(null)
    if (pid === null) return
    let alive = true
    fetchRun(pid).then((current) => {
      if (!alive) return
      if (current.running || current.resumable || current.steps.length > 0) follow(current)
      if (!current.running) void refresh()
    }, () => { if (alive) void refresh() })
    return () => {
      alive = false
      if (timer.current !== null) window.clearTimeout(timer.current)
      timer.current = null
    }
  }, [pid, fetchRun, follow, refresh])

  const start = async (restart = false) => {
    if (pid === null) return
    setError('')
    try {
      follow(await runDaily(pid, restart))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }
  const stop = async () => {
    if (pid === null) return
    try {
      follow(await stopDaily(pid))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }
  const resumeScreen = async () => {
    if (!pid || !user) return
    try {
      follow(await returnDaily(pid, user))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  if (pid === null) return <main className="workspace daily-workspace"><p className="muted">{tr('daily.needGame')}</p></main>
  const status = running
    ? (run?.stopping ? tr('daily.stopping') : tr('daily.running'))
    : board?.readAt ? tr('daily.readAt', { time: board.readAt }) : loading ? tr('daily.loading') : ''
  return (
    <main className="workspace daily-workspace">
      <div className="daily-toolbar">
        <span className="muted">{status}</span>
        <div className="daily-actions">
          <button type="button" className="button ghost" onClick={() => setSettingsOpen(true)}><Settings size={15} />{tr('daily.settings')}</button>
          <button type="button" className="button ghost" onClick={() => void refresh()} disabled={loading || running}><RefreshCw size={15} className={loading ? 'spin' : ''} />{tr('daily.refresh')}</button>
          {!running && run?.resumable && <button className="button ghost" disabled={loading || board?.status !== 'captured'} onClick={() => void start(true)}>{tr('daily.restart')}</button>}
          {running && !run?.stopping && run?.steps.some(step => step.status === 'running' && step.away) &&
            <button className="button primary" disabled={!user} onClick={() => void resumeScreen()}>{tr('daily.returnScreen')}</button>}
          {running
            ? <button type="button" className="button ghost" onClick={() => void stop()} disabled={run?.stopping}><Square size={14} />{tr('daily.stop')}</button>
            : <button type="button" className="button primary" onClick={() => void start()} disabled={loading || board?.status !== 'captured'}><CirclePlay size={15} />{tr(run?.resumable ? 'daily.resume' : 'daily.start')}</button>}
        </div>
      </div>
      {run && run.steps.length > 0 && (
        <ul className="daily-steps">
          {arrangeSteps(run.steps, board).map(({ step, text, names }, index) => (
            <li key={`${step.step}-${step.phase ?? ''}-${step.questId ?? index}`} className={`daily-step ${stepTone(step)}`}>
              <span className="daily-step-label" data-i18n-skip={step.step !== 'claim' && step.name ? true : undefined}>{stepLabel(step)}</span>
              <span className="daily-step-state" data-i18n-skip={names ? true : undefined}>{text}</span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="simulation-warning">{error}</p>}
      {board?.status === 'unavailable' && <p className="simulation-warning">{tr('daily.unavailable', { reason: board.reason ?? '' })}</p>}
      {board?.status === 'captured' && <div className="daily-columns">
        <QuestList title={tr('daily.daily')} icon={<CalendarCheck size={18} />} rows={board.daily ?? []}
          rules={rules} onTakeOver={takeOver} />
        <QuestList title={typeof board.advancedCompleted === 'number' && board.advancedCompleted >= 0
          ? tr('daily.advancedWithCount', { count: board.advancedCompleted }) : tr('daily.advanced')}
          icon={<Sparkles size={18} />} rows={board.advanced ?? []} rules={rules} onTakeOver={takeOver} />
      </div>}
      <DailySettings open={settingsOpen} onOpenChange={setSettingsOpen} rules={rules} bosses={towerBosses} error={rulesError} onChange={changeRules} />
    </main>
  )
}
