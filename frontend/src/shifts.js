const STORAGE = 'plate-scanner-shifts'

export const DEFAULT_SHIFTS = { auto: true, ends: ['06:00', '14:00', '22:00'], after: 'continue' }

/** Shift settings and the current shift's start, kept between visits. */
export function loadShifts() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE)) ?? {}
    const ends = Array.isArray(saved.ends) ? saved.ends.filter((t) => /^\d\d:\d\d$/.test(t)) : DEFAULT_SHIFTS.ends
    return {
      ...DEFAULT_SHIFTS, ...saved, ends,
      startedAt: Number.isFinite(saved.startedAt) ? saved.startedAt : Date.now(),
    }
  } catch {
    return { ...DEFAULT_SHIFTS, startedAt: Date.now() }
  }
}

export const storeShifts = (shifts) => localStorage.setItem(STORAGE, JSON.stringify(shifts))

/** The first shift end after a moment, or null without shift ends. */
export function nextEnd(from, ends) {
  let best = null
  for (const end of ends) {
    const [hours, minutes] = end.split(':').map(Number)
    for (const days of [0, 1]) {
      const candidate = new Date(from.getFullYear(), from.getMonth(), from.getDate() + days, hours, minutes)
      if (candidate > from && (!best || candidate < best)) best = candidate
    }
  }
  return best
}

export const hhmm = (date) => date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })

export function countdown(ms) {
  const minutes = Math.max(0, Math.ceil(ms / 60000))
  return minutes >= 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes} min`
}
