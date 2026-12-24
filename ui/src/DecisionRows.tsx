import { backendText, tr, type MessageKey } from './i18n'

const conditions: Record<string, MessageKey> = {
  activeHeroTypeId: 'app.actingChampion', activeHeroFormIndex: 'ui.heroForm', activeHeroIsTransformed: 'ui.heroForm',
  form: 'app.chimeraForm', nextForm: 'ui.formNext', conditionTree: 'app.conditionLogic',
  effectConditions: 'app.effectState', skillCooldownConditions: 'app.skillCooldown',
  chimeraTurnAtLeast: 'app.bossTurnAtLeast', chimeraTurnAtMost: 'app.bossTurnAtMost',
  turnAtLeast: 'rules.battleTurn', turnAtMost: 'rules.battleTurn',
  turnsUntilFormChangeAtMost: 'rules.turnsToFormChange', turnsUntilFormChangeAtLeast: 'rules.turnsToFormChange',
  currentDamageAtLeast: 'app.currentDamage', currentDamageBelow: 'app.currentDamage',
  activeHeroHpPctBelow: 'rules.actingHeroHp', bossHpPctBelow: 'rules.bossHp',
}

function checkLabel(key: unknown) {
  if (typeof key !== 'string') return tr('decision.condition')
  if (Object.hasOwn(conditions, key)) return tr(conditions[key])
  if (/Trials(All|Any)$/.test(key)) return tr('ui.trialState')
  return key
}

export function DecisionRows({ rows }: { rows: unknown }) {
  if (!Array.isArray(rows)) return null
  return <div className="decision-rows">{rows.filter((row) => row && typeof row === 'object').map((row, index) => {
    const reserved = row.reason === 'skill_reserved_for_trial_rule' || row.outcome === 'reserved_for_trial'
    const checks = Array.isArray(row.conditions) ? row.conditions.filter((check: unknown) => check && typeof check === 'object') : []
    const owners = Array.isArray(row.reservedByRules) ? row.reservedByRules.filter((name: unknown) => typeof name === 'string') : []
    const name = typeof row.name === 'string' ? row.name : typeof row.rule === 'string' ? row.rule : tr('decision.rule')
    return <article key={index}>
      <strong data-i18n-skip>{typeof row.index === 'number' ? `${row.index}. ` : ''}{backendText(name, undefined, false)}</strong>
      <span>{reserved ? tr('decision.skillReservedForTrialRules') : row.outcome === 'selected' ? tr('decision.selected') : row.outcome === 'unavailable' ? tr('decision.conditionsMatchButTheSkill') : tr('decision.conditionsNotMet')}</span>
      <small data-i18n-skip>{reserved ? owners.map((owner: string) => backendText(owner, undefined, false)).join(' · ') : checks.map((check: { passed?: unknown; key?: unknown }, i: number) =>
        <span key={i} title={String(check.key ?? '')}>{i > 0 && ' · '}{check.passed === true ? '✓' : '×'} {checkLabel(check.key)}</span>)}</small>
    </article>
  })}</div>
}
