import { useCallback, useEffect, useRef, useState } from 'react'
import { NEUTRAL } from './adjust.js'
import { api } from './api.js'
import { downloadCsv, saveCsv, stamp } from './downloadCsv.js'
import Icon from './icons.jsx'
import Screen, { camLabel, clock } from './Screen.jsx'
import { compact, describe, display, example, isValid } from './plateFormat.js'
import { countdown, hhmm, loadShifts, nextEnd, storeShifts } from './shifts.js'

const MAX_SCREENS = 16
const PRESETS = [1, 2, 4, 6, 9, 12, 16]
const STORAGE = 'plate-scanner-layout'
const REVIEW_BELOW = 0.85 // readings less confident than this are offered for review

const screenOf = (key) => key.split(':')[0]

const blank = (id) => ({ id, source: 'video', video: '', deviceId: '', gray: false, report: true, speed: 0.5, zoom: 1, adjust: NEUTRAL, zoneEnabled: false })

/** Screen count and per-screen settings, kept between visits. */
function loadLayout() {
  const fallback = { count: 4, configs: Array.from({ length: MAX_SCREENS }, (_, i) => blank(i)) }
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE))
    if (!saved) return fallback
    return {
      count: Math.min(MAX_SCREENS, Math.max(1, Number(saved.count) || 4)),
      configs: fallback.configs.map((config, i) => ({ ...config, ...saved.configs?.[i], id: i })),
    }
  } catch {
    return fallback
  }
}

function useCameras(refreshKey) {
  const [cameras, setCameras] = useState([])
  useEffect(() => {
    const devices = navigator.mediaDevices
    if (!devices) return
    // Labels stay hidden until the user has granted access, hence the refresh key
    const refresh = () =>
      devices.enumerateDevices().then((all) => setCameras(all.filter((d) => d.kind === 'videoinput' && d.deviceId)))
    refresh()
    devices.addEventListener('devicechange', refresh)
    return () => devices.removeEventListener('devicechange', refresh)
  }, [refreshKey])
  return cameras
}

/** The videos in videos/ on the server. Checks again while playback copies are being prepared. */
function useVideos() {
  const [videos, setVideos] = useState(null)
  useEffect(() => {
    let timer
    let stopped = false
    const load = () => api('/api/videos')
      .then((response) => response.json())
      .then((list) => {
        if (stopped) return
        setVideos(list)
        if (list.some((video) => !video.ready)) timer = setTimeout(load, 15000)
      })
      .catch(() => !stopped && (timer = setTimeout(load, 5000)))
    load()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [])
  return videos
}

function useClock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

function Confidence({ score, reviewed }) {
  if (reviewed) return <span className="verdict" title={reviewed}>{reviewed}</span>
  const percent = Math.round((score ?? 0) * 100)
  const level = percent >= 95 ? 'high' : percent >= REVIEW_BELOW * 100 ? 'mid' : 'low'
  return (
    <span className={`confidence ${level}`} title={`OCR confidence ${percent}%`}>
      <span className="bar"><span style={{ width: `${percent}%` }} /></span>{percent}%
    </span>
  )
}

function PlateRow({ vehicle, plates }) {
  return (
    <li className="card">
      <img src={vehicle.crop} alt="" />
      <div className="card-body">
        <div className="card-top">
          <span className="plate">{display(vehicle.plate, plates)}</span>
          <Confidence score={vehicle.score} reviewed={vehicle.reviewed} />
        </div>
        <p className="meta">
          <span className="chip" title={vehicle.feed}>{camLabel(Number(screenOf(vehicle.key)))}</span>
          <span className="type">{vehicle.type ?? 'Vehicle'}</span>
          <span>{clock(vehicle.lastSeen)}</span>
          <span>{vehicle.reads}× read</span>
        </p>
      </div>
    </li>
  )
}

function ReviewRow({ id, item, answer, recent, plates, accept: acceptNow, remove: removeNow }) {
  const [edit, setEdit] = useState(null)
  // Slide the card out before it leaves the list
  const [leaving, setLeaving] = useState(false)
  const leave = (done) => {
    if (leaving) return
    setLeaving(true)
    setTimeout(done, 220)
  }
  const accept = (plate) => leave(() => acceptNow(plate))
  const remove = () => leave(removeNow)
  const reading = item.plate || answer
  const value = compact(edit ?? reading ?? '') // stored without spaces or dashes
  const valid = isValid(value, plates)
  // Only the same screen: two cameras may well see the same vehicle
  const duplicate = recent.some((v) => v.key !== id && screenOf(v.key) === screenOf(id) && v.plate === value)
  const problem = !valid ? `Use ${describe(plates)}` : duplicate ? 'Already recorded on this screen' : ''
  const save = () => !problem && accept(value)
  return (
    <li className={`card review${item.reason ? ' invalid-card' : ''}${leaving ? ' leaving' : ''}`}>
      <button className="card-delete ghost icon" onClick={remove} title="Remove from review" aria-label="Remove from review">
        <Icon name="close" size={13} />
      </button>
      <a href={item.crop} download={`plate-${item.time}.jpg`} title="Download snapshot">
        <img src={item.crop} alt={`Plate at ${clock(item.time)}`} />
      </a>
      <div className="card-body">
        <div className="card-top">
          {reading ? <span className="plate">{display(reading, plates)}</span> : <span className="plate unknown">? ? ? ?</span>}
          {item.plate && <Confidence score={item.score} />}
        </div>
        <p className="meta">
          <span className="chip" title={item.feed}>{camLabel(Number(screenOf(id)))}</span>
          <span>{clock(item.time)}</span>
          {answer === null && <span className="warn">AI: no valid plate</span>}
          {answer && <span className="ok">{answer === item.plate ? 'AI agrees' : `AI: ${display(answer, plates)}`}</span>}
          {duplicate && <span className="warn">Already recorded</span>}
        </p>
        {item.reason && <p className="invalid-reason">{item.reason}</p>}
        {edit !== null && <>
          <input autoFocus aria-label="Correct plate" placeholder={plates.templates[0] ? example(plates.templates[0]) : 'Plate'} value={edit} maxLength={16}
            onChange={(e) => setEdit(e.target.value.toUpperCase())}
            onKeyDown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') { e.stopPropagation(); setEdit(null) } }} />
          {edit.trim() && problem && <span className="field-hint">{problem}</span>}
        </>}
        <div className="card-actions">
          {edit !== null
            ? <button className="small primary" onClick={save} disabled={!!problem} title={problem || 'Save this plate'}>Save</button>
            : valid && !duplicate && <button className="small primary" onClick={() => accept(value)}>
              {item.plate ? 'Keep OCR' : 'Accept AI'}
            </button>}
          {edit === null && answer && item.plate && answer !== item.plate &&
            !recent.some((v) => screenOf(v.key) === screenOf(id) && v.plate === answer) &&
            <button className="small" onClick={() => accept(answer)}>Use AI</button>}
          <button className="small ghost" onClick={() => setEdit(edit === null ? reading ?? '' : null)}>
            {edit === null ? 'Edit' : 'Cancel'}
          </button>
        </div>
      </div>
    </li>
  )
}

function ShiftPanel({ shifts, setShifts, now, plates, saving, lastSave, error, endShift }) {
  const [adding, setAdding] = useState('')
  const started = new Date(shifts.startedAt)
  const end = nextEnd(started, shifts.ends)
  const setEnds = (ends) => setShifts((old) => ({ ...old, ends: [...new Set(ends)].sort() }))
  function add() {
    if (/^\d\d:\d\d$/.test(adding)) setEnds([...shifts.ends, adding])
    setAdding('')
  }
  return (
    <section className="panel shift">
      <div className="panel-head">
        <h2><Icon name="clock" size={14} /> Shift</h2>
        <label className={`pill-toggle${shifts.auto ? ' on' : ''}`} title="Save the plates as CSV at each shift end">
          <input type="checkbox" checked={shifts.auto}
            onChange={(e) => setShifts((old) => ({ ...old, auto: e.target.checked, startedAt: e.target.checked ? Date.now() : old.startedAt }))} />
          Auto-save
        </label>
      </div>
      <div className="shift-now">
        <div><span className="dim">Started</span> <strong>{started.toDateString() === now.toDateString()
          ? hhmm(started) : `${started.toLocaleDateString([], { day: 'numeric', month: 'short' })} ${hhmm(started)}`}</strong></div>
        <div><span className="dim">Plates</span> <strong>{plates}</strong></div>
        <div className="wide">
          {shifts.auto && end ? <><span className="dim">Ends</span> <strong>{hhmm(end)}</strong>
            <span className="dim"> · in {countdown(end - now)}</span></>
            : <span className="dim">{shifts.auto ? 'Add a shift end time below.' : 'Auto-save is off.'}</span>}
        </div>
      </div>
      <div className="shift-ends" aria-label="Shift end times">
        {shifts.ends.map((time) => (
          <span key={time} className="chip">{time}
            <button className="ghost" onClick={() => setEnds(shifts.ends.filter((t) => t !== time))}
              aria-label={`Remove ${time}`} title="Remove"><Icon name="close" size={11} /></button>
          </span>
        ))}
        <span className="add-end">
          <input type="time" value={adding} aria-label="New shift end" onChange={(e) => setAdding(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && add()} />
          <button className="small" onClick={add} disabled={!adding}>Add</button>
        </span>
      </div>
      <label className="field">
        <span>At shift end</span>
        <select value={shifts.after} onChange={(e) => setShifts((old) => ({ ...old, after: e.target.value }))}>
          <option value="continue">Save CSV, keep scanning</option>
          <option value="stop">Save CSV, stop all screens</option>
        </select>
      </label>
      <button onClick={() => endShift(new Date())} disabled={saving}>
        <Icon name="download" size={14} /> {saving ? 'Saving…' : 'End shift now'}
      </button>
      {error && <p className="error inline" role="alert">{error}</p>}
      {lastSave && <p className="hint small saved" key={lastSave.file} title={lastSave.file}>
        Saved {lastSave.count} plate{lastSave.count === 1 ? '' : 's'} at {hhmm(lastSave.at)}<br />{lastSave.file}</p>}
    </section>
  )
}

/** Signed-in user in the topbar: Settings and Sign out. */
function UserMenu({ user, onSignOut, onOpenSettings }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const close = (e) => !ref.current?.contains(e.target) && setOpen(false)
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    addEventListener('pointerdown', close)
    addEventListener('keydown', onKey)
    return () => {
      removeEventListener('pointerdown', close)
      removeEventListener('keydown', onKey)
    }
  }, [open])
  return (
    <div className="user-menu" ref={ref}>
      <button className="ghost icon" onClick={onOpenSettings} title="Settings" aria-label="Settings"><Icon name="settings" /></button>
      <button className="user-chip" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="menu">
        <span className="avatar" aria-hidden="true">{user.username[0].toUpperCase()}</span>
        <span className="user-name">{user.username}</span>
      </button>
      {open && (
        <div className="menu" role="menu">
          <div className="menu-head">
            <strong>{user.username}</strong>
            <span className={`role ${user.role}`}>{user.role}</span>
          </div>
          <button role="menuitem" onClick={() => { setOpen(false); onOpenSettings() }}><Icon name="settings" size={15} /> Settings</button>
          <button role="menuitem" onClick={onSignOut}><Icon name="logout" size={15} /> Sign out</button>
        </div>
      )}
    </div>
  )
}

/** A topbar figure; bump: a key that changes with the figure, to replay its change animation. */
function Stat({ label, value, tone, bump = value }) {
  return (
    <div className={`stat${tone ? ` ${tone}` : ''}`}>
      <span className="stat-value" key={bump}>{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  )
}

export default function App({ user, plates: formats, onSignOut, onOpenSettings }) {
  const [layout, setLayout] = useState(loadLayout)
  const { count, configs } = layout
  const videos = useVideos()
  const now = useClock()
  const [reports, setReports] = useState({})
  const [command, setCommand] = useState({ action: null, n: 0 })
  const [leftOpen, setLeftOpen] = useState(true)
  const [rightOpen, setRightOpen] = useState(true)
  const [tab, setTab] = useState('plates')
  const [search, setSearch] = useState('')
  const [answers, setAnswers] = useState({})
  const [accepted, setAccepted] = useState({})
  const [removed, setRemoved] = useState({})
  const [checking, setChecking] = useState('')
  const [verifyError, setVerifyError] = useState('')
  const [shifts, setShifts] = useState(loadShifts)
  const [saving, setSaving] = useState(false)
  const [lastSave, setLastSave] = useState(null)
  const [shiftError, setShiftError] = useState('')
  const ending = useRef(false)

  useEffect(() => storeShifts(shifts), [shifts])

  const running = Object.values(reports).filter((report) => report.busy).length
  const scanRate = Object.values(reports).reduce((sum, report) => sum + (report.fps || 0), 0)
  const cameras = useCameras(running)

  useEffect(() => localStorage.setItem(STORAGE, JSON.stringify(layout)), [layout])

  // Give screens without a usable video one of the videos, in turn
  useEffect(() => {
    if (!videos?.length) return
    const names = videos.map((video) => video.name)
    setLayout((old) => {
      let changed = false
      const next = old.configs.map((config, i) => {
        if (config.source === 'camera' || names.includes(config.video)) return config
        changed = true
        return { ...config, video: names[i % names.length] }
      })
      return changed ? { ...old, configs: next } : old
    })
  }, [videos])


  const setCount = (value) =>
    setLayout((old) => ({ ...old, count: Math.min(MAX_SCREENS, Math.max(1, Math.round(Number(value)) || 1)) }))

  const onChange = useCallback((id, patch) =>
    setLayout((old) => ({ ...old, configs: old.configs.map((c) => (c.id === id ? { ...c, ...patch } : c)) })), [])

  const onReport = useCallback((id, report) => setReports((old) => {
    const next = { ...old }
    if (report) next[id] = report
    else delete next[id]
    return next
  }), [])

  // A new run on a screen replaces its earlier results, including reviews of them
  const onStart = useCallback((id) => {
    const keep = (old) => Object.fromEntries(Object.entries(old).filter(([key]) => screenOf(key) !== String(id)))
    setAnswers(keep)
    setAccepted(keep)
    setRemoved(keep)
  }, [])


  function spreadVideos() {
    if (!videos?.length) return
    setLayout((old) => ({
      ...old,
      configs: old.configs.map((config, i) => (reports[config.id]?.busy ? config
        : { ...config, source: 'video', video: videos[i % videos.length].name })),
    }))
  }

  const reporting = Object.entries(reports).filter(([id]) => Number(id) < count && configs[id]?.report)

  const plates = {}
  for (const [id, { vehicles, screen, feed, startedAt }] of reporting) {
    for (const vehicle of Object.values(vehicles)) {
      plates[`${id}:${vehicle.id}`] = { ...vehicle, key: `${id}:${vehicle.id}`, screen, feed, startedAt }
    }
  }
  for (const [key, vehicle] of Object.entries(accepted)) {
    if (reporting.some(([id]) => id === screenOf(key))) plates[key] = vehicle
  }
  const recent = Object.values(plates).sort((a, b) => b.lastSeen - a.lastSeen)
  const invalid = reporting.flatMap(([id, report]) => Object.values(report.invalidPlates ?? {}).map((item) => ({
    ...item, key: `${id}:invalid-${item.id}`, screen: report.screen, feed: report.feed,
    startedAt: report.startedAt, time: item.lastSeen,
  }))).filter((item) => !accepted[item.key] && !removed[item.key]).sort((a, b) => b.lastSeen - a.lastSeen)
  const query = search.toUpperCase().replace(/\s/g, '')
  const shownPlates = query ? recent.filter((v) => v.plate.includes(query)) : recent
  const shownInvalid = query ? invalid.filter((v) => v.plate.includes(query)) : invalid
  const trackedVehicles = Object.values(reports).reduce((total, report) => total + (report.vehicleCount ?? 0), 0)

  // Snapshots wait for review until their screen stops
  const unresolved = []
  let waiting = 0
  for (const [id, { vehicles, captures, busy, screen, feed, startedAt }] of reporting) {
    if (busy) {
      waiting += Object.keys(captures).length
      continue
    }
    for (const [captureId, item] of Object.entries(captures)) {
      const key = `${id}:ai-${captureId}`
      if (!accepted[key] && !removed[key]) unresolved.push([key, { ...item, screen, feed, startedAt }])
    }
    for (const vehicle of Object.values(vehicles)) {
      const key = `${id}:${vehicle.id}`
      if (!accepted[key] && !removed[key] && !vehicle.reviewed && vehicle.score < REVIEW_BELOW) {
        unresolved.push([key, { ...vehicle, time: vehicle.lastSeen, screen, feed, startedAt }])
      }
    }
  }
  const pending = unresolved.filter(([id]) => !(id in answers))

  async function verify() {
    setVerifyError('')
    try {
      for (const [index, [id, item]] of pending.entries()) {
        setChecking(`Checking ${index + 1} of ${pending.length}…`)
        const body = await (await fetch(item.crop)).blob()
        const response = await api('/api/verify', { method: 'POST', body, headers: { 'content-type': 'image/jpeg' } })
        if (!response.ok) throw new Error()
        const { plate } = await response.json()
        setAnswers((old) => ({ ...old, [id]: plate }))
      }
    } catch {
      setVerifyError('Verification failed. Check the scanner and local vision model, then retry.')
    } finally {
      setChecking('')
    }
  }

  function accept(key, item, plate) {
    const reviewed = plate === item.plate ? 'OCR confirmed'
      : plate === answers[key] ? 'AI accepted' : 'Manually entered'
    setAccepted((old) => ({ ...old, [key]: {
      ...item, id: key, key, plate, reviewed, score: plate === item.plate ? item.score : null,
      reads: item.reads ?? 0, firstSeen: item.firstSeen ?? item.time, lastSeen: item.time,
    } }))
  }

  /** Save this shift's plates as CSV in exports/, then start the next shift (or stop, per the setting). */
  async function endShift(end) {
    if (ending.current) return
    ending.current = true
    const items = recent
    const from = new Date(shifts.startedAt)
    const name = `shift_${stamp(from, true)}_to_${stamp(end, true)}.csv`
    const worth = items.length > 0 || running > 0 // no empty files for shifts nobody scanned
    // Clear first, so plates read while the file is saved count towards the new shift
    setCommand((c) => ({ action: shifts.after === 'stop' ? 'end-shift' : 'new-shift', n: c.n + 1 }))
    setAnswers({})
    setAccepted({})
    setRemoved({})
    setShifts((old) => ({ ...old, startedAt: end.getTime() }))
    setShiftError('')
    try {
      if (!worth) return
      setSaving(true)
      try {
        const file = await saveCsv(items, name)
        setLastSave({ file, count: items.length, at: end })
      } catch (e) {
        downloadCsv(items, name)
        setShiftError(`${e.message} Downloaded it instead.`)
      }
    } finally {
      setSaving(false)
      ending.current = false
    }
  }

  // Shift ends; checked every second while the page is open (about once a minute in a background tab)
  useEffect(() => {
    if (!shifts.auto) return
    const end = nextEnd(new Date(shifts.startedAt), shifts.ends)
    // Long past, e.g. the page was closed: the shift ends now rather than at a time already gone
    if (end && now >= end) endShift(now - end < 120000 ? end : now)
  }, [now]) // eslint-disable-line react-hooks/exhaustive-deps

  const shown = configs.slice(0, count)
  const columns = Math.ceil(Math.sqrt(count))
  const rows = Math.ceil(count / columns)

  return (
    <div className={`console${leftOpen ? '' : ' no-left'}${rightOpen ? '' : ' no-right'}`}>
      <header className="topbar">
        <button className="ghost icon" onClick={() => setLeftOpen(!leftOpen)}
          title={leftOpen ? 'Hide controls' : 'Show controls'} aria-label="Toggle controls"><Icon name="panelLeft" /></button>
        <div className="brand">
          <span className="logo" aria-hidden="true">AB12</span>
          <div>
            <h1>Plate Scanner</h1>
            <p>Automatic number plate recognition</p>
          </div>
        </div>
        <div className="stats-bar">
          <Stat label="Screens live" value={<>{running}<span className="dim">/{count}</span></>} bump={`${running}/${count}`}
            tone={running ? 'live' : ''} />
          <Stat label="Vehicles" value={trackedVehicles} />
          <Stat label="Valid plates" value={recent.length} tone="live" />
          <Stat label="Invalid formats" value={invalid.length} tone={invalid.length ? 'warn' : ''} />
          <Stat label="To review" value={unresolved.length + waiting} tone={unresolved.length ? 'warn' : ''} />
          <Stat label="Scans / s" value={scanRate.toFixed(1)} bump="steady" />
        </div>
        <time className="clock" dateTime={now.toISOString()}>
          {now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
          <span>{now.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })}</span>
        </time>
        <button className="ghost icon" onClick={() => setRightOpen(!rightOpen)}
          title={rightOpen ? 'Hide plates' : 'Show plates'} aria-label="Toggle plates"><Icon name="panelRight" /></button>
        <UserMenu user={user} onSignOut={onSignOut} onOpenSettings={onOpenSettings} />
      </header>

      <aside className="side left" aria-label="Controls">
        <section className="panel">
          <h2><Icon name="grid" size={14} /> Video wall</h2>
          <div className="count-row">
            <button onClick={() => setCount(count - 1)} disabled={count <= 1} aria-label="Fewer screens">−</button>
            <label>
              <input type="number" min={1} max={MAX_SCREENS} value={count} aria-label="Number of screens"
                onChange={(e) => e.target.value !== '' && setCount(e.target.value)} />
              <span>screens</span>
            </label>
            <button onClick={() => setCount(count + 1)} disabled={count >= MAX_SCREENS} aria-label="More screens">+</button>
          </div>
          <div className="segmented">
            {PRESETS.map((value) => (
              <button key={value} className={value === count ? 'on' : ''} onClick={() => setCount(value)}>{value}</button>
            ))}
          </div>
          <div className="pair">
            <button className="primary" onClick={() => setCommand((c) => ({ action: 'start', n: c.n + 1 }))}>
              <Icon name="play" size={14} /> Start all
            </button>
            <button onClick={() => setCommand((c) => ({ action: 'stop', n: c.n + 1 }))} disabled={!running}>
              <Icon name="stop" size={13} /> Stop all
            </button>
          </div>
        </section>

        <ShiftPanel shifts={shifts} setShifts={setShifts} now={now} plates={recent.length} saving={saving}
          lastSave={lastSave} error={shiftError} endShift={endShift} />

        <section className="panel">
          <div className="panel-head">
            <h2><Icon name="film" size={14} /> Sources</h2>
            <button className="ghost small" onClick={spreadVideos} disabled={!videos?.length}
              title="Give each idle screen a video, in order"><Icon name="shuffle" size={14} /> Spread</button>
          </div>
          {videos === null ? <p className="hint">Loading…</p>
            : videos.length === 0 ? <p className="hint">Put video files in the videos/ folder, then reload.</p>
              : <ul className="sources">
                {videos.map((video) => {
                  const on = shown.filter((c) => c.source !== 'camera' && c.video === video.name).map((c) => c.id + 1)
                  return (
                    <li key={video.name}>
                      <span className={`dot${video.ready ? ' ready' : ''}`}
                        title={video.ready ? 'Ready' : 'Preparing a playback copy; plays the full-size original meanwhile'} />
                      <span className="name">{video.name}</span>
                      {on.length > 0 && <span className="on">{on.map((n) => `C${n}`).join(' ')}</span>}
                    </li>
                  )
                })}
              </ul>}
          <p className="hint small">Cameras: choose one from a screen's source menu.</p>
        </section>

        <section className="panel tips">
          <h2><Icon name="sun" size={14} /> Difficult light</h2>
          <p className="hint">Use a screen's <Icon name="sun" size={12} /> button for glare, shade or dusk.
            Presets and sliders change what the scanner reads, not only the view.</p>
        </section>
      </aside>

      <main className="wall"
        style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }}>
        {shown.map((config, index) => (
          <Screen key={config.id} index={index} config={config} videos={videos ?? []} cameras={cameras}
            command={command}
            onChange={onChange} onReport={onReport} onStart={onStart} />
        ))}
      </main>

      <aside className="side right" aria-label="Plates">
        <div className="results-heading"><span className="eyebrow">DETECTION RESULTS</span><strong>Plate activity</strong>
          <p>Confirmed reads, format exceptions, and review.</p></div>
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'plates'} onClick={() => setTab('plates')}>
            Valid <span className="badge" key={recent.length}>{recent.length}</span>
          </button>
          <button role="tab" aria-selected={tab === 'invalid'} onClick={() => setTab('invalid')}>
            Invalid <span className={`badge${invalid.length ? ' rejected' : ''}`}>{invalid.length}</span>
          </button>
          <button role="tab" aria-selected={tab === 'review'} onClick={() => setTab('review')}>
            Review <span key={unresolved.length} className={`badge${unresolved.length ? ' alert' : ''}`}>{unresolved.length}</span>
          </button>
        </div>

        <div className="tab-pane" key={tab}>
        {tab === 'plates' ? <>
          <div className="toolbar">
            <label className="search">
              <Icon name="search" size={15} />
              <input type="search" placeholder="Find a plate" value={search} aria-label="Find a plate"
                onChange={(e) => setSearch(e.target.value)} />
            </label>
            <button onClick={() => downloadCsv(recent)} disabled={!recent.length} title="Download CSV">
              <Icon name="download" size={15} /> CSV
            </button>
          </div>
          {shownPlates.length === 0
            ? <div className="empty">
              <span className="plate ghost-plate">AB12 CDE</span>
              <p>{query ? 'No plate matches.' : 'Plates appear here as they are read, from screens with Report on.'}</p>
            </div>
            : <ul className="feed">{shownPlates.map((vehicle) => <PlateRow key={vehicle.key} vehicle={vehicle} plates={formats} />)}</ul>}
        </> : tab === 'invalid' ? <>
          <div className="invalid-summary"><span className="exception-icon">!</span><div><strong>Outside accepted formats</strong>
            <p>Readable plates that do not match your settings. These are excluded from valid-plate reports.</p></div></div>
          <div className="toolbar"><label className="search"><Icon name="search" size={15} />
            <input type="search" placeholder="Find an invalid plate" aria-label="Find an invalid plate" value={search}
              onChange={(e) => setSearch(e.target.value)} /></label></div>
          <p className="format-guide">Accepted: {describe(formats)}. Correct a misread with Edit.</p>
          {shownInvalid.length === 0 ? <div className="empty"><span className="exception-empty">!</span>
            <p>{query ? 'No invalid plate matches.' : 'No confirmed format exceptions.'}</p>
            <span className="hint">Uncertain readings remain in Review.</span></div>
            : <ul className="feed">{shownInvalid.map((item) => <ReviewRow key={item.key} id={item.key} item={item}
              answer={undefined} recent={recent} plates={formats}
              accept={(plate) => accept(item.key, item, plate)} remove={() => setRemoved((old) => ({ ...old, [item.key]: true }))} />)}</ul>}
        </> : <>
          <div className="toolbar">
            <p className="hint">
              {waiting > 0 ? `${waiting} snapshot${waiting > 1 ? 's' : ''} wait for their screen to stop.`
                : 'Unread and low-confidence plates.'}
            </p>
            {(pending.length > 0 || checking) &&
              <button className="primary" disabled={!!checking} onClick={verify}>
                <Icon name="spark" size={14} /> {checking || 'Verify with AI'}
              </button>}
          </div>
          {verifyError && <p role="alert" className="error">{verifyError}</p>}
          {unresolved.length === 0
            ? <div className="empty"><p>Nothing to review.</p></div>
            : <ul className="feed">{unresolved.map(([id, item]) => (
              <ReviewRow key={id} id={id} item={item} answer={answers[id]} recent={recent} plates={formats}
                accept={(plate) => accept(id, item, plate)}
                remove={() => setRemoved((old) => ({ ...old, [id]: true }))} />
            ))}</ul>}
        </>}
        </div>
      </aside>
    </div>
  )
}
