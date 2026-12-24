import { useCallback, useEffect, useRef, useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { CalendarDays, RefreshCw, Repeat, Trophy, X } from 'lucide-react'
import { backendText, hasMessage, useI18n } from './i18n'
import { countdown, phaseOf, scheduleOrder, type Schedule } from './tournamentTime'
import { Reward, prizeImage } from './Reward'

type Item = { category: string; label: string; id: number; quantity: number; gameName?: string }
type Tournament = Schedule & {
  id: number; solo: boolean; name: string; kind: string; points: number | null; rank: number | null
  milestones: { points: number; taken: boolean; items: Item[] }[]
  positions: { first: number; last: number; items: Item[]; required: number | null; special: Item[] }[]
}
type Board = { readAt: number; events: Tournament[] }
type Props = {
  pid?: number; user?: number; account?: string; disabled: boolean; activity?: string; normal?: boolean
  request: <T>(url: string, init?: RequestInit) => Promise<T>
}

const readable = (text: string) => text.replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2')

function Prizes({ items }: { items: Item[] }) {
  const { locale, t } = useI18n()
  if (!items.length) return <small>{t('tournament.missing')}</small>
  return <span className="tour-prizes">{items.map((item, i) => {
    const key = 'tournament.item.' + (item.label || item.category)
    const resource = 'reward.resource.' + item.label
    const name = item.gameName || (hasMessage(key) ? t(key) : hasMessage(resource) ? t(resource) : readable(item.label || item.category))
    const hint = [item.label, item.id ? '#' + item.id : ''].filter(Boolean).join(' · ')
    const rarity = item.label.match(/(Rare|Epic|Legendary|Mythical)$/)?.[1]?.toLowerCase()
    return <Reward key={i} compact hint={hint} src={prizeImage(item.category, item.id, item.label)}
      rarity={rarity} name={name} count={'×' + item.quantity.toLocaleString(locale)} />
  })}</span>
}

type Job = { mode?: 'normal' | 'score'; id?: number | null; solo?: boolean; status?: string; running: boolean; stopping?: boolean; target?: number; points?: number; battles?: number; limit?: number | null; spent?: number; bottles?: number; stage?: number }
type Controls = { blocked: boolean; start: (options: object) => void }
const supported = (event: Tournament) => !['ClanBoss', 'ArenaPoints', 'Arena3X3Points', 'HeroAcquire', 'HeroSoul', 'EventDungeon'].includes(event.kind.replace(/TurnAttack$/, ''))
const eventKey = (event: Tournament) => `${event.solo}:${event.id}:${event.end}`

export function ScoreForm({ event, start, blocked, normal, options, scoring, onScoring }: Controls & {
  event?: Tournament; normal?: boolean; options?: Tournament[]; scoring?: boolean; onScoring?: (yes: boolean) => void
}) {
  const { t } = useI18n()
  const [selected, setSelected] = useState('')
  const bound = normal ? scoring ? options?.find(row => eventKey(row) === selected) : undefined : event
  const goals = bound?.milestones.filter(m => m.points > (bound.points ?? 0)) ?? []
  const [target, setTarget] = useState(String(goals[0]?.points ?? ''))
  const [limit, setLimit] = useState('')
  const [regen, setRegen] = useState(false)
  const [inbox, setInbox] = useState('0')
  const [gems, setGems] = useState('0')
  const [confirm, setConfirm] = useState(false)
  const validTarget = (normal && !scoring) || Boolean(bound && /^\d+$/.test(target) && +target > (bound.points ?? 0) && +target <= 1e9)
  const valid = validTarget && [inbox, gems].every(v => /^\d+$/.test(v)) &&
    (!limit || (/^\d+$/.test(limit) && +limit > 0 && +limit <= 1000)) && +gems <= 4000 && +gems % 40 === 0 && +inbox <= 100
  return <form className="score-form" onChange={() => setConfirm(false)} onSubmit={e => {
    e.preventDefault()
    if (!valid || blocked) return
    if ((+gems || +inbox) && !confirm) { setConfirm(true); return }
    setConfirm(false)
    const goal = bound ? { mode: 'score', id: bound.id, solo: bound.solo, end: bound.end, target: +target } : { mode: 'normal' }
    start({ ...goal, limit: limit ? +limit : null, regen, gems: +gems, inbox: +inbox, confirmed: confirm })
  }}>
    {!normal && <h3>{t('score.name')}</h3>}
    <p>{t(normal ? 'score.normalHint' : 'score.hint')}</p>
    {normal && <label className="battle-goal-toggle"><input type="checkbox" checked={!!scoring} onChange={e => {
      setSelected(''); setTarget(''); setConfirm(false); onScoring?.(e.target.checked)
    }} />{t('score.addGoal')}</label>}
    {normal && scoring && <select className="battle-event" aria-label={t('score.addGoal')} value={bound ? selected : ''} onChange={e => {
      setSelected(e.target.value)
      const choice = options?.find(row => eventKey(row) === e.target.value)
      setTarget(String(choice?.milestones.find(m => m.points > (choice.points ?? 0))?.points ?? ''))
    }}>
      <option value="">{t(options?.length ? 'score.choose' : 'score.noGoals')}</option>
      {options?.map(row => {
        const kind = row.kind.replace(/TurnAttack$/, '')
        const key = 'tournament.kind.' + kind
        const title = hasMessage(key) ? t(key) : row.name || readable(row.kind)
        return <option key={eventKey(row)} value={eventKey(row)}>{title} · #{row.id} · {t('tournament.score')} {row.points}</option>
      })}
    </select>}
    <div className="score-fields">
      {bound && <label>{t('score.target')}<input type="number" required min={(bound.points ?? 0) + 1} max={1e9} value={target} onChange={e => setTarget(e.target.value)} /></label>}
      <label>{t('score.max')}<input type="number" placeholder={t('score.unlimited')} min={1} max={1000} value={limit} onChange={e => setLimit(e.target.value)} /></label>
      <label>{t('score.inbox')}<input type="number" min={0} max={100} value={inbox} onChange={e => setInbox(e.target.value)} /></label>
      <label>{t('score.gems')}<input type="number" min={0} max={4000} step={40} value={gems} onChange={e => setGems(e.target.value)} /></label>
    </div>
    <div className="score-actions">
      {goals.slice(0, 3).map(row => <button type="button" className="button ghost" key={row.points} onClick={() => { setConfirm(false); setTarget(String(row.points)) }}>{row.points.toLocaleString()}</button>)}
      <label><input type="checkbox" checked={regen} onChange={e => setRegen(e.target.checked)} />{t('score.regen')}</label>
      <button type="submit" className="button primary" disabled={blocked || !valid}>{t(confirm ? 'score.confirm' : normal ? 'score.play' : 'score.start')}</button>
    </div>
    <small>{t('score.policy')}</small>
    {confirm && <p role="alert">{t('score.cost', { inbox, gems })}</p>}
  </form>
}

function Details({ event, now, start, blocked }: { event: Tournament; now: number } & Controls) {
  const { locale, t } = useI18n()
  const phase = phaseOf(event, now)
  const remaining = countdown(event, now)
  const turn = event.kind.endsWith('TurnAttack')
  const kind = event.kind.replace(/TurnAttack$/, '')
  const key = 'tournament.kind.' + kind
  const boss = hasMessage(key) ? t(key) : readable(kind)
  const category = event.solo ? t('tournament.events') : t('tournament.title')
  const title = (boss && turn ? t('tournament.turn', { boss }) : boss) || event.name || category
  const { points, rank, milestones, positions } = event
  const next = points === null ? undefined : milestones.find(row => row.points > points)
  const shortfall = (count: number) => t(phase === 'reward' || phase === 'closed' ? 'tournament.miss' : 'tournament.left', { count })
  const date = (value: number | null) => value ? new Date(value).toLocaleString(locale, {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }) : '—'
  const percent = points !== null && next ? points / next.points * 100 : points !== null && milestones.length ? 100 : 0
  return <details className={'tour-card tour-' + phase + (event.solo ? ' tour-solo' : '')}>
    <summary>
      <div className="tour-name" title={event.name || title}>
        {event.solo ? <CalendarDays size={17} /> : <Trophy size={17} />}
        <strong>{title}</strong><small>{category} · {t(`tournament.${phase}`)}</small>
      </div>
      <div><small>{t('tournament.score')}</small><b>{points?.toLocaleString(locale) ?? '—'}</b></div>
      {!event.solo && <div><small>{t('tournament.rank')}</small><b>{rank ? '#' + rank : '—'}</b></div>}
      <div className="tour-next"><small>{t('tournament.next')}{next && ' · ' + next.points.toLocaleString(locale)}</small>
        {next && next.items.length > 0 && phase === 'active' && <Prizes items={next.items} />}
        <strong>{points === null || !milestones.length ? '—' : next ? shortfall(next.points - points) : t('tournament.all')}</strong>
        {milestones.length > 0 && points !== null && <div className="tour-meter"><i style={{ width: percent + '%' }} /></div>}
      </div>
      <div className="tour-clock"><strong>{remaining ? t(remaining.days ? 'tournament.remaining' : 'tournament.short', remaining) : '—'}</strong>
        <small>{phase === 'upcoming' ? date(event.start) : phase === 'entry' ? date(event.entryEnd) : phase === 'active' ? date(event.end) : event.claimEnd ? t('tournament.claim') + ' · ' + date(event.claimEnd) : '—'}</small>
      </div>
    </summary>
    <div className="tour-dates">
      <div><small>#{event.id}</small>{event.name || title}</div>
      <div><small>{t('tournament.start')}</small>{date(event.start)}</div>
      {!event.solo && !event.end && <div><small>{t('tournament.entry')}</small>{date(event.entryEnd)}</div>}
      <div><small>{t('tournament.end')}</small>{date(event.end)}</div>
      <div><small>{t('tournament.claim')}</small>{date(event.claimEnd)}</div>
    </div>
    {phase === 'active' && points !== null && supported(event) &&
      <ScoreForm event={event} start={start} blocked={blocked} />}
    <div className="tour-tiers">
      <section><h3>{t('tournament.goals')}</h3>
        {!milestones.length && <small>{t('tournament.missing')}</small>}
        {milestones.map((row, index) => <div className={'tour-row' + (row === next ? ' next' : '')} key={index}>
          <b>{row.points.toLocaleString(locale)}</b>
          <Prizes items={row.items} />
          <small className={row.taken || (points !== null && points >= row.points) ? 'reached' : ''}>
            {row.taken ? t('tournament.taken') : points === null ? '—' : points >= row.points ? t('tournament.earned') : shortfall(row.points - points)}
          </small>
        </div>)}
      </section>
      {!event.solo && <section><h3>{t('tournament.places')}</h3>
        {!positions.length && <small>{t('tournament.missing')}</small>}
        {positions.map(row => {
          const current = rank !== null && rank >= row.first && rank <= row.last
          return <div key={row.first} className={'tour-row' + (current ? ' next' : '')}>
            <b>#{row.first}{row.last !== row.first && '–' + row.last}</b>
            <div>{(row.items.length > 0 || !row.special.length) && <Prizes items={row.items} />}
              {row.required !== null && <small>{t('tournament.require', { count: row.required })}</small>}
              {!!row.special.length && <Prizes items={row.special} />}</div>
            {current && <small className="reached">{t('tournament.current')}</small>}
          </div>
        })}
      </section>}
    </div>
    {event.solo ? (!milestones.length || points === null) && <p>{t('tournament.eventHint')}</p>
      : (!rank || !milestones.length || !positions.length) && <p>{t('tournament.hint')}</p>}
  </details>
}

export function Tournaments({ pid, user, account, request, disabled, activity, normal = false }: Props) {
  const { t, locale } = useI18n()
  const [open, setOpen] = useState(false)
  const [scoring, setScoring] = useState(false)
  const wantsBoard = !normal || scoring
  const [filter, setFilter] = useState<'allEvents' | 'title' | 'events'>('allEvents')
  const [busy, setBusy] = useState(false)
  const [board, setBoard] = useState<Board>()
  const [error, setError] = useState('')
  const [now, setNow] = useState(Date.now)
  const pending = useRef<AbortController | null>(null)
  const [job, setJob] = useState<Job>()
  const [sending, setSending] = useState(false)
  const [jobError, setJobError] = useState('')
  const serial = useRef(0)
  const refresh = useCallback(async () => {
    if (!pid || !user || pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    try {
      const result = await request<Board>(`/api/tournaments?pid=${pid}&user=${user}`, { signal: controller.signal })
      if (controller.signal.aborted) return
      setBoard(result)
      setError('')
      setNow(Date.now())
    } catch (e) {
      if (!controller.signal.aborted) {
        setBoard(undefined)
        setError(e instanceof Error ? e.message : '')
      }
    } finally {
      if (pending.current === controller) {
        pending.current = null
        setBusy(false)
      }
    }
  }, [pid, user, request])
  useEffect(() => {
    if (!open || !wantsBoard) return
    void refresh()
    const tick = window.setInterval(() => setNow(Date.now()), 1000)
    const poll = window.setInterval(() => { if (!document.hidden) void refresh() }, 60000)
    const visible = () => { if (!document.hidden) void refresh() }
    document.addEventListener('visibilitychange', visible)
    return () => {
      window.clearInterval(tick)
      window.clearInterval(poll)
      document.removeEventListener('visibilitychange', visible)
      pending.current?.abort()
      pending.current = null
    }
  }, [open, refresh, wantsBoard])
  const send = useCallback(async (action: string, options = {}) => {
    const seq = ++serial.current
    if (action !== 'status') setSending(true)
    try {
      const next = await request<Job>('/api/score-run', { method: 'POST', body: JSON.stringify({ pid, user, action, ...options }) })
      if (seq !== serial.current) return
      setJob(next)
      setJobError('')
      if (next.id && !next.running && wantsBoard) void refresh()
    } catch (e) {
      if (seq === serial.current) setJobError(backendText(e instanceof Error ? e.message : String(e)))
    } finally { if (action !== 'status') setSending(false) }
  }, [pid, user, request, refresh, wantsBoard])
  useEffect(() => {
    if (!open || sending) return
    void send('status')
    if (!job?.running && activity !== 'score' && activity !== 'normal') return
    const timer = window.setInterval(() => void send('status'), 2000)
    return () => window.clearInterval(timer)
  }, [open, activity, job?.running, sending, send])
  const rows = board?.events ?? []
  const current = rows.find(row => row.id === job?.id && row.solo === job?.solo)
  const statusKey = 'score.' + job?.status
  const filtered = (key: typeof filter) => rows.filter(row => key === 'allEvents' || row.solo === (key === 'events'))
  const visible = filtered(filter).sort((a, b) => scheduleOrder(a, b, now))
  const heading = t(normal ? 'score.normal' : 'tournament.board')
  const active = normal ? activity === 'normal' || activity === 'score' : activity === 'score'
  return <Dialog.Root open={open} onOpenChange={value => { setOpen(value); setBoard(undefined); setError(''); setJobError(''); setScoring(false); setFilter('allEvents') }}>
    <Dialog.Trigger className="tour-trigger" disabled={disabled || !pid || !user}
      title={pid && user ? heading : t('app.selectADetectedGameAccount')} aria-label={heading}>
      <span className="mode-icon">{normal ? <Repeat size={19} /> : <Trophy size={19} />}</span><span><strong>{t(normal ? 'score.tab' : 'tournament.tab')}</strong></span>{active && <i className="status-dot online" />}
    </Dialog.Trigger>
    <Dialog.Portal>
      <Dialog.Overlay className="dialog-overlay" />
      <Dialog.Content className={`dialog-content tour-dialog${normal ? ' normal-dialog' : ''}`}>
        <div className="dialog-heading">
          <div><Dialog.Title>{heading}</Dialog.Title>
            <Dialog.Description>{account}{wantsBoard && ' · ' + t('tournament.local')}{wantsBoard && board && ' · ' + t('tournament.updated', { time: new Date(board.readAt).toLocaleTimeString(locale) })}</Dialog.Description>
          </div>
          {wantsBoard && <button type="button" className="button ghost" disabled={busy} onClick={() => void refresh()}><RefreshCw size={15} className={busy ? 'spin' : ''} />{t('daily.refresh')}</button>}
          <Dialog.Close className="icon-button" aria-label={t('app.close')}><X size={18} /></Dialog.Close>
        </div>
        {!normal && <div className="tour-filters" role="group" aria-label={t('tournament.board')}>
          {(['allEvents', 'title', 'events'] as const).map(key =>
            <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {key === 'title' && <Trophy size={14} />}{key === 'events' && <CalendarDays size={14} />}
              {t(`tournament.${key}`)}{board && <span>{filtered(key).length}</span>}
            </button>)}
        </div>}
        <div className="score-notice">
          {job?.status && <div className="score-actions" role="status">
            <div><strong>{job.id ? current?.name || '#' + job.id : t('score.normal')} · {hasMessage(statusKey) ? t(statusKey) : job.status}</strong>
              <small>{job.id && <>{job.points ?? '—'} / {job.target} · </>}{t('score.summary', { battles: job.battles ?? 0, limit: job.limit ?? '∞', bottles: job.bottles ?? 0, spent: job.spent ?? 0 })}</small></div>
            {job.running && <button className="button ghost" disabled={sending || job.stopping} onClick={() => void send('stop')}>{t('daily.stop')}</button>}
          </div>}
          {jobError && <p role="alert">{jobError}</p>}
        </div>
        <div className="tour-list" key={filter}>
          {wantsBoard && error && <p role="alert">{backendText(error)}</p>}
          {wantsBoard && !board && !error && <p role="status">{t('tournament.loading')}</p>}
          {normal && <ScoreForm normal options={rows.filter(row => supported(row) && phaseOf(row, now) === 'active' && row.points !== null)}
            scoring={scoring} onScoring={setScoring} blocked={Boolean(sending || job?.running || activity || (scoring && busy))}
            start={options => void send('start', options)} />}
          {!normal && board && !visible.length && <p>{t('tournament.empty')}</p>}
          {!normal && visible.map(event => <Details key={eventKey(event)} event={event} now={now}
            blocked={Boolean(sending || job?.running || activity)} start={options => void send('start', options)} />)}
        </div>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
