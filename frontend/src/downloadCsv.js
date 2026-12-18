const COLUMNS = {
  screen: (v) => v.screen ?? '',
  feed: (v) => v.feed ?? '',
  license_number: (v) => v.plate,
  vehicle_type: (v) => v.type ?? '',
  confidence: (v) => v.score?.toFixed(2) ?? '',
  readings: (v) => v.reads,
  first_seen_seconds: (v) => v.firstSeen.toFixed(1),
  last_seen_seconds: (v) => v.lastSeen.toFixed(1),
  source: (v) => ({ 'AI accepted': 'ai_reviewed', 'OCR confirmed': 'ocr_confirmed',
    'Manually entered': 'manual' })[v.reviewed] ?? 'ocr',
}

/** Save the detected vehicles as a CSV file, in the order they appeared. */
export function downloadCsv(vehicles) {
  const rows = [...vehicles]
    .sort((a, b) => a.firstSeen - b.firstSeen)
    .map((vehicle) => Object.values(COLUMNS).map((value) => value(vehicle)))
  const cell = (value) => (/[",\r\n]/.test(String(value)) ? `"${String(value).replace(/"/g, '""')}"` : value)
  const csv = [Object.keys(COLUMNS), ...rows].map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n'

  const now = new Date()
  const stamp = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace(/[T:]/g, '-')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
  link.download = `plates-${stamp}.csv`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
