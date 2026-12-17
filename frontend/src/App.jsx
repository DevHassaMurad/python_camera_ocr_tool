import { useEffect, useMemo, useRef, useState } from 'react'
import { downloadCsv } from './downloadCsv.js'
import { useScanner } from './useScanner.js'

const SPEEDS = [0.25, 0.5, 1, 1.5, 2]

const clock = (seconds) =>
  `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`

const spaced = (plate) => `${plate.slice(0, 4)} ${plate.slice(4)}`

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

function PlateRow({ vehicle }) {
  return (
    <li className="row">
      <img src={vehicle.crop} alt="" />
      <div>
        <span className="plate">{spaced(vehicle.plate)}</span>
        <p>
          <span className="type">{vehicle.type ?? 'Type unknown'}</span>
          <span>{clock(vehicle.lastSeen)}</span>
          <span>{vehicle.reviewed || `OCR ${Math.round(vehicle.score * 100)}%`}</span>
        </p>
      </div>
    </li>
  )
}

function ReviewRow({ item, answer, recent, accept }) {
  const [edit, setEdit] = useState(null)
  const reading = item.plate || answer
  const value = (edit ?? reading ?? '').toUpperCase().replace(/\s/g, '')
  const valid = /^[A-Z]{2}[0-9]{2}[A-Z]{3}$/.test(value)
  const duplicate = recent.some((v) => v.id !== item.id && v.plate === value)
  return (
    <li className="row review">
      <a href={item.crop} download={`plate-${item.time}.jpg`} title="Download snapshot">
        <img src={item.crop} alt={`Plate at ${clock(item.time)}`} />
      </a>
      <div>
        {reading ? <span className="plate">{spaced(reading)}</span> : <strong>No OCR result</strong>}
        <p>{clock(item.time)} {item.plate && `· OCR ${Math.round(item.score * 100)}%`}</p>
        {answer === null && <p>AI returned no valid plate</p>}
        {answer && <p>{answer === item.plate ? 'AI agrees' : `AI suggested ${spaced(answer)}`}</p>}
        {edit !== null && <input autoFocus aria-label="Correct plate" placeholder="AB12 CDE"
          value={edit} maxLength={8} onChange={(e) => setEdit(e.target.value.toUpperCase())} />}
        {duplicate && <p>Already recorded</p>}
        {valid && !duplicate && <button onClick={() => accept(value)}>
          {edit !== null ? 'Save' : item.plate ? 'Keep OCR' : 'Accept AI'}
        </button>}
        {edit === null && answer && item.plate && answer !== item.plate &&
          !recent.some((v) => v.plate === answer) && <button onClick={() => accept(answer)}>Use AI</button>}
        <button onClick={() => setEdit(edit === null ? reading ?? '' : null)}>
          {edit === null ? 'Edit' : 'Cancel'}
        </button>
      </div>
    </li>
  )
}

export default function App() {
  const canvasRef = useRef(null)
  const [speed, setSpeed] = useState(1)
  const [gray, setGray] = useState(false)
  const { status, error, vehicles, captures, progress, start, stop, setPaused } =
    useScanner(canvasRef, { speed, gray })
  const [answers, setAnswers] = useState({})
  const [accepted, setAccepted] = useState({})
  const [checking, setChecking] = useState('')
  const [verifyError, setVerifyError] = useState('')
  const [source, setSource] = useState('sample')
  const [deviceId, setDeviceId] = useState('')
  const cameras = useCameras(status)

  const recent = useMemo(
    () => Object.values({ ...vehicles, ...accepted }).sort((a, b) => b.lastSeen - a.lastSeen),
    [vehicles, accepted],
  )
  const live = status === 'running' || status === 'paused'
  const busy = live || status === 'connecting'
  const hasPicture = progress.fps > 0 || progress.time > 0
  const unresolved = Object.entries(captures)
    .map(([id, item]) => [`ai-${id}`, item])
    .filter(([id]) => !accepted[id])
  if (!busy) {
    for (const vehicle of recent) {
      if (!vehicle.reviewed && vehicle.score < 0.5) {
        unresolved.push([String(vehicle.id), { ...vehicle, time: vehicle.lastSeen }])
      }
    }
  }
  const pending = unresolved.filter(([id]) => !answers[id])

  async function verify() {
    setVerifyError('')
    try {
      for (const [index, [id, item]] of pending.entries()) {
        setChecking(`Checking ${index + 1} of ${pending.length}…`)
        const body = await (await fetch(item.crop)).blob()
        const response = await fetch('/api/verify', { method: 'POST', body })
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

  function accept(id, item, plate) {
    const reviewed = plate === item.plate ? 'OCR confirmed'
      : plate === answers[id] ? 'AI accepted' : 'Manually entered'
    setAccepted((old) => ({ ...old, [id]: {
      ...item, id, plate, reviewed, score: plate === item.plate ? item.score : null,
      reads: item.reads ?? 0, firstSeen: item.firstSeen ?? item.time, lastSeen: item.time,
    } }))
  }

  function begin() {
    setAnswers({})
    setAccepted({})
    setVerifyError('')
    start({ source, deviceId })
  }

  return (
    <div className="app">
      <header>
        <h1>Plate Scanner</h1>
        <p>Reads UK-format plates (AB12 CDE)</p>
      </header>

      <main>
        <section className="viewer" aria-label="Video">
          <div className="stage">
            <canvas ref={canvasRef} hidden={!hasPicture} />
            {!hasPicture && (
              <p className="hint">
                {busy
                  ? 'Starting…'
                  : source === 'sample'
                    ? 'Start the sample video to watch plates being tracked.'
                    : 'Start the camera and point it at a number plate.'}
              </p>
            )}
          </div>

          {progress.duration > 0 && (
            <progress value={progress.time} max={progress.duration} aria-label="Video position" />
          )}
          {error && <p className="error" role="alert">{error}</p>}

          {source === 'sample' && speed > 0.5 && (
            <p className="hint">At this speed some vehicles pass before their plate can be read. Use 0.5x or slower to catch nearly all of them.</p>
          )}

          <div className="controls">
            <fieldset className="switch" disabled={busy}>
              <legend>Source</legend>
              {[['sample', 'Sample video'], ['camera', 'Camera']].map(([value, text]) => (
                <label key={value}>
                  <input type="radio" name="source" checked={source === value} onChange={() => setSource(value)} />
                  <span>{text}</span>
                </label>
              ))}
            </fieldset>

            {source === 'sample' ? (
              <label className="field">
                Speed
                <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
                  {SPEEDS.map((value) => <option key={value} value={value}>{value}x</option>)}
                </select>
              </label>
            ) : (
              <label className="field">
                Camera
                <select value={deviceId} disabled={busy} onChange={(e) => setDeviceId(e.target.value)}>
                  <option value="">Default camera</option>
                  {cameras.map((camera, i) => (
                    <option key={camera.deviceId} value={camera.deviceId}>{camera.label || `Camera ${i + 1}`}</option>
                  ))}
                </select>
              </label>
            )}

            <label className="check">
              <input type="checkbox" checked={gray} onChange={(e) => setGray(e.target.checked)} />
              Grayscale
            </label>

            <div className="actions">
              {hasPicture && (
                <span className="stats">
                  {clock(progress.time)}
                  {progress.duration > 0 && ` / ${clock(progress.duration)}`}
                  {status === 'running' && `, ${progress.fps.toFixed(1)} scans/s`}
                </span>
              )}
              {live && (
                <button onClick={() => setPaused(status === 'running')}>
                  {status === 'running' ? 'Pause' : 'Resume'}
                </button>
              )}
              {busy
                ? <button onClick={stop}>Stop</button>
                : <button className="primary" disabled={!!checking} onClick={begin}>
                    {source === 'sample' ? 'Play sample' : 'Start camera'}
                  </button>}
            </div>
          </div>
        </section>

        <section className="recent" aria-label="Recent plates">
          {unresolved.length > 0 && <>
            <div className="recent-head">
              <h2>Needs review <span>{unresolved.length}</span></h2>
              {!busy && (pending.length > 0 || checking) &&
                <button className="primary" disabled={!!checking} onClick={verify}>
                  {checking || (pending.every(([id]) => id in answers) ? 'Retry with AI' : 'Verify with AI')}
                </button>}
            </div>
            {busy ? <p className="hint">Snapshots saved for review after the scan.</p> : <>
              {verifyError && <p role="alert" className="hint">{verifyError}</p>}
              <ul>{unresolved.map(([id, item]) => (
                <ReviewRow key={id} item={item} answer={answers[id]} recent={recent}
                  accept={(plate) => accept(id, item, plate)} />
              ))}</ul>
            </>}
          </>}
          <div className="recent-head">
            <h2>Recent plates <span>{recent.length}</span></h2>
            {recent.length > 0 && !busy && <button onClick={() => downloadCsv(recent)}>Download CSV</button>}
          </div>
          {recent.length === 0
            ? <p className="hint">Each vehicle appears here once, as soon as its plate is read.</p>
            : <ul>{recent.map((vehicle) => <PlateRow key={vehicle.id} vehicle={vehicle} />)}</ul>}
        </section>
      </main>
    </div>
  )
}
