import { api } from './api.js'

const pad = (n) => String(n).padStart(2, '0')

/** Local date and time, e.g. 2026-12-18 14:05:09; for file names, with dashes only. */
export function stamp(date, forFile = false) {
  const day = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  const time = `${pad(date.getHours())}${forFile ? '-' : ':'}${pad(date.getMinutes())}`
  return forFile ? `${day}_${time}` : `${day} ${time}:${pad(date.getSeconds())}`
}

// Cameras count scan times from startedAt, so their rows get a real date and time; videos do not
const at = (v, seconds) => (v.startedAt ? stamp(new Date(v.startedAt + seconds * 1000)) : '')

const COLUMNS = {
  screen: (v) => v.screen ?? '',
  feed: (v) => v.feed ?? '',
  license_number: (v) => v.plate,
  vehicle_type: (v) => v.type ?? '',
  confidence: (v) => v.score?.toFixed(2) ?? '',
  readings: (v) => v.reads,
  first_seen_time: (v) => at(v, v.firstSeen),
  last_seen_time: (v) => at(v, v.lastSeen),
  first_seen_seconds: (v) => v.firstSeen.toFixed(1),
  last_seen_seconds: (v) => v.lastSeen.toFixed(1),
  source: (v) => ({ 'AI accepted': 'ai_reviewed', 'OCR confirmed': 'ocr_confirmed',
    'Manually entered': 'manual' })[v.reviewed] ?? 'ocr',
}

/** The detected vehicles as CSV text, in the order they appeared. */
export function plateCsv(vehicles) {
  const when = (v) => (v.startedAt ?? 0) + v.firstSeen * 1000
  const rows = [...vehicles]
    .sort((a, b) => when(a) - when(b))
    .map((vehicle) => Object.values(COLUMNS).map((value) => value(vehicle)))
  const cell = (value) => (/[",\r\n]/.test(String(value)) ? `"${String(value).replace(/"/g, '""')}"` : value)
  return [Object.keys(COLUMNS), ...rows].map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n'
}

/** Download the vehicles as a CSV file. */
export function downloadCsv(vehicles, name = `plates-${stamp(new Date(), true)}.csv`) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([plateCsv(vehicles)], { type: 'text/csv' }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

/** Save the vehicles as a CSV file in the server's exports/ folder. Returns the saved path. */
export async function saveCsv(vehicles, name) {
  const response = await api(`/api/exports?name=${encodeURIComponent(name)}`, {
    method: 'POST', headers: { 'content-type': 'text/csv' }, body: plateCsv(vehicles),
  })
  if (!response.ok) throw new Error(`The server could not save ${name} (${response.status}).`)
  return (await response.json()).file
}
