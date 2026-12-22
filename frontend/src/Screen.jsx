import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { NEUTRAL, PRESETS, SLIDERS, canvasFilter, isNeutral } from './adjust.js'
import Icon from './icons.jsx'
import { useScanner } from './useScanner.js'
import { DEFAULT_ZONE } from './scanZone.js'

const SPEEDS = [0.25, 0.5, 1, 1.5, 2]
const ZOOMS = [0.5, 1, 1.5, 2, 3]

export const clock = (seconds) =>
  `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`

/** What a screen shows, in words: a video's file name or a camera's label. */
export function feedName(config, cameras) {
  if (config.source !== 'camera') return config.video || 'No video'
  const index = cameras.findIndex((camera) => camera.deviceId === config.deviceId)
  return index < 0 ? 'Default camera' : cameras[index].label || `Camera ${index + 1}`
}

export const camLabel = (index) => `CAM ${String(index + 1).padStart(2, '0')}`

const BADGES = { connecting: 'Connecting', running: 'Live', paused: 'Paused', ended: 'Ended' }

function Toggle({ label, checked, onChange, title }) {
  return (
    <label className={`pill-toggle${checked ? ' on' : ''}`} title={title}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}

function AdjustPanel({ adjust, onChange, onClose }) {
  const active = PRESETS.find((preset) =>
    Object.entries(preset.values).every(([key, value]) => (adjust[key] ?? NEUTRAL[key]) === value))
  return (
    <div className="adjust" role="dialog" aria-label="Picture adjustments"
      onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <div className="adjust-head">
        <strong><Icon name="sun" size={15} /> Picture</strong>
        <span className="hint">Applied to scanning</span>
        <button className="ghost icon" onClick={onClose} aria-label="Close"><Icon name="close" size={15} /></button>
      </div>
      <div className="presets-row">
        {PRESETS.map((preset) => (
          <button key={preset.name} title={preset.hint} className={active === preset ? 'chip on' : 'chip'}
            onClick={() => onChange({ ...NEUTRAL, ...preset.values })}>{preset.name}</button>
        ))}
      </div>
      {SLIDERS.map(([key, label]) => (
        <label key={key} className="slider">
          <span>{label}</span>
          <input type="range" min={-1} max={1} step={0.05} value={adjust[key] ?? 0}
            onChange={(e) => onChange({ ...adjust, [key]: Number(e.target.value) })}
            onDoubleClick={() => onChange({ ...adjust, [key]: 0 })} />
          <output>{(adjust[key] ?? 0) > 0 && '+'}{Math.round((adjust[key] ?? 0) * 100)}</output>
        </label>
      ))}
      <div className="adjust-foot">
        <Toggle label="Auto light" checked={!!adjust.auto} onChange={(auto) => onChange({ ...adjust, auto })}
          title="Even out bright and shaded areas (local contrast)" />
        <button className="ghost" onClick={() => onChange(NEUTRAL)} disabled={isNeutral(adjust)}>
          <Icon name="reset" size={14} /> Reset
        </button>
      </div>
    </div>
  )
}

function ZonePanel({ id, zone, enabled, onToggle, onChange, onClose }) {
  const dialogRef = useRef(null)
  useEffect(() => {
    const dialog = dialogRef.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  const [left, top, right, bottom] = zone
  const sliders = [
    ['Left', left, 0, right - 0.05, (v) => [v, top, right, bottom]],
    ['Top', top, 0, bottom - 0.05, (v) => [left, v, right, bottom]],
    ['Right', right, left + 0.05, 1, (v) => [left, top, v, bottom]],
    ['Bottom', bottom, top + 0.05, 1, (v) => [left, top, right, v]],
  ]
  return <dialog id={id} ref={dialogRef} className="zone-dialog" aria-label="Scan area settings"
    onCancel={(e) => { e.preventDefault(); onClose() }}
    onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
    <div className="adjust zone-panel"
    onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
    <div className="adjust-head"><strong>Scan area</strong><span className="spacer" />
      <button className="ghost icon" aria-label="Close scan area" onClick={onClose}><Icon name="close" size={15} /></button>
    </div>
    <div className="scan-mode" role="group" aria-label="Scan mode">
      <button aria-pressed={!enabled} onClick={() => onToggle(false)}>Full frame</button>
      <button aria-pressed={enabled} onClick={() => onToggle(true)}>Zone only</button>
    </div>
    <p className="hint">{enabled ? 'Scanning begins when the bottom-center of a vehicle enters the blue area.'
      : 'Read plates anywhere in the frame. Switch to Zone only to limit the scan area.'}</p>
    {enabled && <>
      {sliders.map(([name, value, min, max, update]) => <label className="slider" key={name}>
        <span>{name}</span><input type="range" step="1" min={Math.round(min * 100)} max={Math.round(max * 100)}
          value={Math.round(value * 100)} onChange={(e) => onChange(update(Number(e.target.value) / 100))} />
        <output>{Math.round(value * 100)}%</output>
      </label>)}
      <button className="ghost small" onClick={() => onChange([...DEFAULT_ZONE])}>Reset area</button>
    </>}
    <div className="zone-note">Area and mode are saved for this screen.</div>
  </div></dialog>
}

/**
 * One screen of the video wall: its own video or camera, scanner session and settings.
 * Results go up through onReport, so the side panel can combine the screens' reports.
 */
export default function Screen({ index, config, videos, cameras, command,
  onChange, onReport, onStart }) {
  const canvasRef = useRef(null)
  const [adjusting, setAdjusting] = useState(false)
  const [editingZone, setEditingZone] = useState(false)
  const zone = config.zone ?? DEFAULT_ZONE
  const activeZone = config.zoneEnabled ? zone : null
  const zoom = ZOOMS.includes(Number(config.zoom ?? 1)) ? Number(config.zoom ?? 1) : 1
  const speed = SPEEDS.includes(Number(config.speed)) ? Number(config.speed) : 1
  const adjust = config.adjust ?? NEUTRAL
  const filter = useMemo(() => canvasFilter(config.id, adjust, config.gray), [config.id, adjust, config.gray])
  useEffect(() => () => document.getElementById(`adjust-${config.id}`)?.remove(), [config.id])

  const { status, error, vehicles, captures, invalidPlates, vehicleCount, progress, startedAt, start, stop, setPaused, reset } =
    useScanner(canvasRef, { speed, gray: config.gray, adjust, filter, zone: activeZone, zoom })
  const live = status === 'running' || status === 'paused'
  const busy = live || status === 'connecting'
  const hasPicture = !!progress.hasFrame || progress.fps > 0 || progress.time > 0
  const label = camLabel(index)
  const feed = feedName(config, cameras)
  const canStart = config.source === 'camera' || videos.some((video) => video.name === config.video)
  const plates = Object.keys(vehicles).length
  const fps = status === 'running' ? progress.fps : 0

  useEffect(() => {
    onReport(config.id, { vehicles, captures, invalidPlates, vehicleCount, busy, screen: label, feed, fps, startedAt })
  }, [onReport, config.id, vehicles, captures, invalidPlates, vehicleCount, busy, label, feed, fps, startedAt])
  useEffect(() => () => onReport(config.id, null), [onReport, config.id])

  function begin() {
    if (!canStart || busy) return
    onStart(config.id)
    start({ source: config.source, deviceId: config.deviceId, videoName: config.video })
  }

  // Commands for all screens from the side panel and the shift schedule
  const seen = useRef(command.n)
  useEffect(() => {
    if (command.n === seen.current) return
    seen.current = command.n
    if (command.action === 'start') begin()
    else if (command.action === 'stop') busy && stop()
    else if (command.action === 'new-shift') reset() // keeps scanning
    else if (command.action === 'end-shift') {
      if (busy) stop()
      reset()
    }
  }, [command]) // eslint-disable-line react-hooks/exhaustive-deps

  function clickStage() {
    if (editingZone) return setEditingZone(false)
    if (adjusting) return setAdjusting(false)
    if (live) setPaused(status === 'running')
    else if (!busy) begin()
  }

  function chooseSource(value) {
    const [source, ...rest] = value.split(':')
    const id = rest.join(':')
    onChange(config.id, source === 'camera' ? { source, deviceId: id } : { source, video: id })
  }

  const hint = !canStart ? 'Choose a video for this screen' : hasPicture ? 'Click to scan again' : 'Click to start'

  return (
    <article className={`screen ${status}`} aria-label={label} style={{ '--i': index }}>
      <div className="screen-stage" role="button" tabIndex={0} onClick={clickStage}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), clickStage())}
        title={live ? (status === 'running' ? 'Click to pause' : 'Click to resume') : busy ? '' : hint}>
        <canvas ref={canvasRef} hidden={!hasPicture} />

        <div className="osd top" onClick={(e) => e.stopPropagation()}>
          <span className="cam-label">{label}</span>
          <span className={`source-icon${config.source === 'camera' ? ' camera' : ''}`}>
            <Icon name={config.source === 'camera' ? 'camera' : 'film'} size={14} />
          </span>
          <select className="source" aria-label={`${label} source`} disabled={busy}
            value={config.source === 'camera' ? `camera:${config.deviceId}` : `video:${config.video}`}
            onChange={(e) => chooseSource(e.target.value)}>
            <optgroup label="Videos">
              {!canStart && config.source !== 'camera' && <option value={`video:${config.video}`}>Choose a video…</option>}
              {videos.map((video) => <option key={video.name} value={`video:${video.name}`}>{video.name}</option>)}
            </optgroup>
            <optgroup label="Cameras">
              <option value="camera:">Default camera</option>
              {cameras.map((camera, i) => (
                <option key={camera.deviceId} value={`camera:${camera.deviceId}`}>{camera.label || `Camera ${i + 1}`}</option>
              ))}
            </optgroup>
          </select>
          <span className="spacer" />
          {BADGES[status] && <span className={`status ${status}`}>{BADGES[status]}</span>}
        </div>

        <div className="feed-overview" onClick={(e) => e.stopPropagation()}>
          <span className={`mode-badge${activeZone ? ' zone' : ''}`}>{activeZone ? 'ZONE SCAN' : 'FULL FRAME'}</span>
          <span title="Unique tracked vehicles in the selected scan area; lost tracks may count again">Vehicles <b>{vehicleCount}</b></span>
          <span className="valid-total">Valid <b>{plates}</b></span>
          <span className="invalid-total">Invalid <b>{Object.keys(invalidPlates).length}</b></span>
        </div>

        {!hasPicture && (
          <div className="screen-empty">
            {busy ? <span className="spinner" aria-hidden="true" />
              : <span className={`play-ring${canStart ? '' : ' muted'}`} aria-hidden="true"><Icon name="play" size={22} /></span>}
            <strong>{busy ? 'Connecting…' : hint}</strong>
            {!busy && canStart && <span>{feed}</span>}
          </div>
        )}
        {hasPicture && !busy && <div className="osd-center"><Icon name="play" size={14} /> {hint}</div>}
        {status === 'paused' && <div className="osd-center"><Icon name="pause" size={14} /> Paused</div>}
        {error && <p className="screen-error" role="alert" onClick={(e) => e.stopPropagation()}>{error}</p>}
        {adjusting && <AdjustPanel adjust={adjust} onClose={() => setAdjusting(false)}
          onChange={(next) => onChange(config.id, { adjust: next })} />}
        {editingZone && createPortal(<ZonePanel id={`scan-area-${config.id}`} zone={zone} enabled={!!config.zoneEnabled}
          onToggle={(zoneEnabled) => onChange(config.id, { zoneEnabled })}
          onChange={(next) => onChange(config.id, { zone: next })} onClose={() => setEditingZone(false)} />, document.body)}
        {progress.duration > 0 && (
          <div className="timeline" aria-hidden="true"><span style={{ width: `${(progress.time / progress.duration) * 100}%` }} /></div>
        )}
      </div>

      <div className="screen-controls">
        <div className="screen-actions">
        {busy ? <>
          <button className="ctl" disabled={!live} onClick={() => setPaused(status === 'running')}
            title={status === 'paused' ? 'Resume' : 'Pause'} aria-label={status === 'paused' ? 'Resume' : 'Pause'}>
            <Icon name={status === 'paused' ? 'play' : 'pause'} size={15} />
          </button>
          <button className="ctl" onClick={stop} title="Stop" aria-label="Stop"><Icon name="stop" size={14} /></button>
        </> : (
          <button className="ctl primary" disabled={!canStart} onClick={begin} title="Start" aria-label="Start">
            <Icon name="play" size={15} />
          </button>
        )}
        <select className="mode-select" aria-label={`${label} scan mode`} value={config.zoneEnabled ? 'zone' : 'full'}
          onChange={(e) => onChange(config.id, { zoneEnabled: e.target.value === 'zone' })}>
          <option value="full">Full frame</option><option value="zone">Zone scan</option>
        </select>
        <button className={`area-button${editingZone ? ' pressed' : ''}`} aria-expanded={editingZone}
          aria-label={`${label} configure scan area`} aria-haspopup="dialog" aria-controls={`scan-area-${config.id}`}
          onClick={() => { setEditingZone(!editingZone); setAdjusting(false) }} title="Configure scan area">
          <Icon name="area" size={15} /><span>Area</span>
        </button>
        </div>
        <div className="screen-view-controls">
        <Toggle label="Gray" checked={config.gray} onChange={(gray) => onChange(config.id, { gray })}
          title="Scan and show this screen in grayscale" />
        <Toggle label="Report" checked={config.report} onChange={(report) => onChange(config.id, { report })}
          title="Include this screen's plates in the report" />
        <button className={`ctl${isNeutral(adjust) ? '' : ' accent'}${adjusting ? ' pressed' : ''}`}
          onClick={() => { setAdjusting(!adjusting); setEditingZone(false) }} title="Brightness, contrast, shadows, highlights"
          aria-label="Picture adjustments" aria-expanded={adjusting}>
          <Icon name="sun" size={15} />
        </button>
        <label className="view-field"><span>Zoom</span>
          <select className="zoom" aria-label={`${label} zoom`} value={zoom}
            title="Display zoom. Vehicle detection still uses the full source frame."
            onChange={(e) => onChange(config.id, { zoom: Number(e.target.value) })}>
            {ZOOMS.map((value) => <option key={value} value={value}>{value}×</option>)}
          </select>
        </label>
        {config.source !== 'camera' && <label className="view-field"><span>Speed</span>
          <select className="speed" aria-label={`${label} speed`} value={speed}
            title="Recorded-video speed: 0.25× is quarter speed, 0.5× is half speed, 1× is original speed."
            onChange={(e) => onChange(config.id, { speed: Number(e.target.value) })}>
            {SPEEDS.map((value) => <option key={value} value={value}>{value}×</option>)}
          </select>
        </label>}
        </div>
        <div className="screen-info">
        <span className="spacer" />
        <span className="stats">
          {hasPicture && clock(progress.time)}
          {hasPicture && progress.duration > 0 && <span className="dim"> / {clock(progress.duration)}</span>}
          {status === 'running' && <span className="dim"> · {progress.fps.toFixed(1)} fps</span>}
        </span>
        <span className="count" key={plates} title="Plates read on this screen">{plates}</span>
        </div>
      </div>
    </article>
  )
}
