import { useEffect, useMemo, useRef, useState } from 'react'
import { NEUTRAL, PRESETS, SLIDERS, canvasFilter, isNeutral } from './adjust.js'
import Icon from './icons.jsx'
import { useScanner } from './useScanner.js'

const SPEEDS = [0.25, 0.5, 1, 1.5, 2]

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

/**
 * One screen of the video wall: its own video or camera, scanner session and settings.
 * Results go up through onReport, so the side panel can combine the screens' reports.
 */
export default function Screen({ index, config, videos, cameras, command, focused,
  onChange, onReport, onStart, onFocus }) {
  const canvasRef = useRef(null)
  const [adjusting, setAdjusting] = useState(false)
  const adjust = config.adjust ?? NEUTRAL
  const filter = useMemo(() => canvasFilter(config.id, adjust, config.gray), [config.id, adjust, config.gray])
  useEffect(() => () => document.getElementById(`adjust-${config.id}`)?.remove(), [config.id])

  const { status, error, vehicles, captures, progress, startedAt, start, stop, setPaused, reset } =
    useScanner(canvasRef, { speed: config.speed, gray: config.gray, adjust, filter })
  const live = status === 'running' || status === 'paused'
  const busy = live || status === 'connecting'
  const hasPicture = progress.fps > 0 || progress.time > 0
  const label = camLabel(index)
  const feed = feedName(config, cameras)
  const canStart = config.source === 'camera' || videos.some((video) => video.name === config.video)
  const plates = Object.keys(vehicles).length
  const fps = status === 'running' ? progress.fps : 0

  useEffect(() => {
    onReport(config.id, { vehicles, captures, busy, screen: label, feed, fps, startedAt })
  }, [onReport, config.id, vehicles, captures, busy, label, feed, fps, startedAt])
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
    <article className={`screen ${status}${focused ? ' is-focused' : ''}`} aria-label={label} style={{ '--i': index }}>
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
          <button className="osd-button" onClick={() => onFocus(config.id)}
            title={focused ? 'Back to the wall (Esc)' : 'Expand'} aria-label={focused ? 'Back to the wall' : 'Expand'}>
            <Icon name={focused ? 'collapse' : 'expand'} size={15} />
          </button>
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
        {progress.duration > 0 && (
          <div className="timeline" aria-hidden="true"><span style={{ width: `${(progress.time / progress.duration) * 100}%` }} /></div>
        )}
      </div>

      <div className="screen-controls">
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
        <span className="divider" />
        <Toggle label="Gray" checked={config.gray} onChange={(gray) => onChange(config.id, { gray })}
          title="Scan and show this screen in grayscale" />
        <Toggle label="Report" checked={config.report} onChange={(report) => onChange(config.id, { report })}
          title="Include this screen's plates in the report" />
        <button className={`ctl${isNeutral(adjust) ? '' : ' accent'}${adjusting ? ' pressed' : ''}`}
          onClick={() => setAdjusting(!adjusting)} title="Brightness, contrast, shadows, highlights"
          aria-label="Picture adjustments" aria-expanded={adjusting}>
          <Icon name="sun" size={15} />
        </button>
        {config.source !== 'camera' && (
          <select className="speed" aria-label={`${label} speed`} value={config.speed}
            title="Playback speed. Slower catches more plates."
            onChange={(e) => onChange(config.id, { speed: Number(e.target.value) })}>
            {SPEEDS.map((value) => <option key={value} value={value}>{value}×</option>)}
          </select>
        )}
        <span className="spacer" />
        <span className="stats">
          {hasPicture && clock(progress.time)}
          {hasPicture && progress.duration > 0 && <span className="dim"> / {clock(progress.duration)}</span>}
          {status === 'running' && <span className="dim"> · {progress.fps.toFixed(1)} fps</span>}
        </span>
        <span className="count" key={plates} title="Plates read on this screen">{plates}</span>
      </div>
    </article>
  )
}
