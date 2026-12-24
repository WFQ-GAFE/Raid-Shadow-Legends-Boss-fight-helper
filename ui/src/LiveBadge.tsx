import { MapPin, Wifi, WifiOff } from 'lucide-react'
import { tr } from './i18n'

// The network guard per game client: a battle result or request failing on the network and being
// answered, or its recovery (shown for ten minutes). Times are seconds since 1970.
export type NetworkState = { state: 'retrying' | 'recovered'; tries?: number; since?: number; at?: number }

// After the account's name in the account picker, while it retries.
export const networkPickerText = (state?: NetworkState) => state?.state === 'retrying' ? ` · ${tr('app.network.picker')}` : ''

const clockTime = (seconds?: number) => seconds ? new Date(seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''

// The area is the only persistent text. Keep network details on the icon.
export function LiveBadge({ error, area, network }: { error: string; area: string; network?: NetworkState }) {
  if (error) {
    const label = tr('app.disconnectedShowingTheLastReceived')
    return <div className="live-badge offline" role="img" aria-label={label} title={`${label} · ${error}`}><WifiOff size={16} /></div>
  }
  if (!area && !network) return null
  const retrying = network?.state === 'retrying'
  const Icon = !network ? MapPin : retrying ? WifiOff : Wifi
  const info = !network ? '' : retrying
    ? network.tries ? tr('app.network.retryCount', { tries: network.tries }) : tr('app.network.retrying')
    : tr('app.network.recovered', { time: clockTime(network.at) })
  const label = [area, info].filter(Boolean).join(' · ')
  return <div className={`live-badge${network ? ' net-' + network.state : ''}`} role="status" title={label} aria-label={label}>
    <Icon size={16} />{area && <span>{area}</span>}
  </div>
}
