export type Schedule = {start: number | null; started: number | null; end: number | null; entryEnd: number | null; claimEnd: number | null}

export function phaseOf(event: Schedule, now: number) {
  if (event.claimEnd && event.claimEnd <= now) return 'closed'
  if (event.start && event.start > now) return 'upcoming'
  if (event.end) return now < event.end ? 'active' : 'reward'
  if (!event.started && event.start && event.entryEnd && now < event.entryEnd) return 'entry'
  return 'unknown'
}

function deadline(event: Schedule, now: number) {
  switch (phaseOf(event, now)) {
    case 'upcoming': return event.start
    case 'active': return event.end
    case 'entry': return event.entryEnd
    case 'reward': return event.claimEnd
    default: return null
  }
}

export function countdown(event: Schedule, now: number) {
  const until = deadline(event, now)
  if (!until || until <= now) return null
  const seconds = Math.ceil((until - now) / 1000)
  const clock = [3600, 60, 1].map((unit, i) => String(Math.floor(seconds / unit) % (i ? 60 : 24)).padStart(2, '0')).join(':')
  return { days: Math.floor(seconds / 86400), clock }
}

export function scheduleOrder(a: Schedule, b: Schedule, now: number) {
  const priority = { active: 0, entry: 1, upcoming: 2, reward: 3, unknown: 4, closed: 5 }
  return priority[phaseOf(a, now)] - priority[phaseOf(b, now)] ||
    (deadline(a, now) ?? Number.MAX_SAFE_INTEGER) - (deadline(b, now) ?? Number.MAX_SAFE_INTEGER)
}
