import { useEffect, useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Monitor, Play, UserPlus, X } from 'lucide-react'
import { backendText, hasMessage, useI18n } from './i18n'

type Client = { pid: number; userId?: number; accountName?: string; label: string; error?: string }
type Queue = { running: boolean; stopping?: boolean; name?: string; completed: string[]; skipped: string[]; limited?: string[]; status: string; error?: string; total?: number }

export function Launcher({ request, refresh, disabled, clients, current }: {
  request: <T>(url: string, init?: RequestInit) => Promise<T>
  refresh: () => Promise<void>
  disabled: boolean
  clients: Client[]
  current?: number
}) {
  const { t } = useI18n()
  const [working, setBusy] = useState(false)
  const [open, setOpen] = useState(false)
  const [queue, setQueue] = useState<Queue>()
  const [available, setAvailable] = useState<{ names: string[]; online: string[]; cached?: boolean }>()
  const [names, setNames] = useState<string[]>([])
  const [approve, setApprove] = useState(false)
  const busy = Boolean(working || queue?.running)
  const statusKey = 'launch.' + queue?.status
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (!open || working) return
    let active = true
    let timer = 0
    async function poll() {
      try {
        const state = await request<Queue>('/api/launcher', { method: 'POST', body: JSON.stringify({ action: 'queueStatus' }) })
        if (!active) return
        setQueue(state)
        if (state.running) timer = window.setTimeout(poll, 1500)
      } catch (e) { if (active) setMessage(backendText(String(e))) }
    }
    void poll()
    return () => { active = false; window.clearTimeout(timer) }
  }, [open, working, request])
  async function batch(action: 'accounts' | 'queue' | 'queueStop') {
    if (action === 'queue' && !approve) { setApprove(true); return }
    setBusy(true)
    setMessage('')
    try {
      const init = { method: 'POST', body: JSON.stringify({ action, names, confirmed: approve }) }
      if (action === 'accounts') {
        setAvailable(undefined)
        setNames([])
        setAvailable(await request('/api/launcher', init))
      } else {
        setQueue(await request<Queue>('/api/launcher', init))
        setAvailable(undefined)
        setNames([])
      }
    } catch (e) { setMessage(backendText(e instanceof Error ? e.message : String(e))) }
    finally { setBusy(false); setApprove(false) }
  }
  async function focus(client: Client) {
    try {
      await request('/api/launcher', { method: 'POST', body: JSON.stringify({ action: 'focus', pid: client.pid, user: client.userId }) })
      setMessage('')
    } catch (e) { setMessage(backendText(e instanceof Error ? e.message : String(e))) }
  }
  async function action(kind: 'open' | 'raid') {
    setApprove(false)
    setBusy(true)
    setMessage('')
    try {
      await request('/api/launcher', { method: 'POST', body: JSON.stringify({ action: kind }) })
      setMessage(t('launch.sent'))
    } catch (e) {
      setMessage(backendText(e instanceof Error ? e.message : String(e)))
    } finally { setBusy(false) }
  }
  return <Dialog.Root onOpenChange={value => { setOpen(value); setApprove(false); setMessage('') }}>
    <Dialog.Trigger className="icon-button" disabled={disabled} title={t('launch.title')} aria-label={t('launch.title')}><UserPlus size={18} /></Dialog.Trigger>
    <Dialog.Portal>
      <Dialog.Overlay className="dialog-overlay" />
      <Dialog.Content className="dialog-content launch-dialog">
        <div className="dialog-heading"><div><Dialog.Title>{t('launch.title')}</Dialog.Title>
          <Dialog.Description>{t('launch.hint')}</Dialog.Description></div>
          <Dialog.Close className="icon-button" aria-label={t('app.close')}><X size={18} /></Dialog.Close></div>
        {!!clients.length && <div className="launch-clients">{clients.map(client => (
          <div key={client.pid} className="launch-client">
            <span className={client.pid === current && !client.error ? 'status-dot online' : 'status-dot'} />
            <strong>{client.accountName || backendText(client.label)}</strong>
            {client.error && <small className="launch-warning" title={backendText(client.error)}>{t('launch.limited')}</small>}
            <button className="button ghost" disabled={busy || !client.userId} onClick={() => void focus(client)}><Monitor size={15} />{t('launch.focus')}</button>
          </div>
        ))}</div>}
        <section>
          <h3>{t('launch.queue')}</h3>
          <p>{t('launch.queueHint')}</p>
          {available?.cached && <p className="launch-warning">{t('launch.cached')}</p>}
          {queue?.status && <p role="status">{hasMessage(statusKey) ? t(statusKey) : ''} {queue.name} · {queue.completed.length + queue.skipped.length}/{queue.total}
            {queue.error && !queue.stopping && queue.status !== 'cancelled' && <span className="launch-warning"> {backendText(queue.error)}</span>}</p>}
          {!!queue?.limited?.length && <p className="launch-warning">{queue.limited.join(', ')} · {t('launch.limited')}</p>}
          {available && !queue?.running && <div className="launch-options">{available.names.map((name, i) => {
            const online = available.online.includes(name) || clients.some(c => c.accountName?.toLowerCase() === name.toLowerCase())
            return <label key={name}><input type="checkbox" disabled={online || busy} checked={names.includes(name)}
              onChange={e => { setApprove(false); setNames(e.target.checked ? [...names, name] : names.filter(n => n !== name)) }} />
              <span>{name}</span><small>{online ? t('launch.online') : i === 0 ? t('launch.active') : ''}</small></label>
          })}</div>}
          {approve && <p className="launch-warning">{names.join(' → ')}<br />{t('launch.warning')}</p>}
          <div className="launch-actions">
            {queue?.running ? <button className="button ghost" disabled={working || queue.stopping} onClick={() => void batch('queueStop')}>{t('daily.stop')}</button> : <>
              <button className="button ghost" disabled={busy} onClick={() => void batch('accounts')}>{t('launch.read')}</button>
              {!!names.length && <button className="button primary" disabled={busy} onClick={() => void batch('queue')}>{t(approve ? 'launch.go' : 'launch.next')} ({names.length})</button>}
            </>}
          </div>
        </section>
        <div className="launch-actions">
          <button className="button primary" disabled={busy} onClick={() => void action('raid')}><Play size={16} />{t('launch.raid')}</button>
          <button className="button ghost" disabled={busy} onClick={() => void action('open')}>{t('launch.open')}</button>
        </div>
        {message && <p role="status">{message}</p>}
        <Dialog.Close className="button ghost" disabled={busy || disabled} onClick={() => void refresh()}>{t('app.refreshAccounts')}</Dialog.Close>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
