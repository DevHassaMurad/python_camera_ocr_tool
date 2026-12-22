import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { drawFrame } from './drawFrame.js'
import { applyPlaybackSpeed } from './playback.js'

const CAMERA_WIDTH = 1280

const CAMERA_ERRORS = {
  NotAllowedError: 'Camera access is blocked. Allow it in the browser’s site settings, then start again.',
  NotFoundError: 'No camera found. Connect one, then start again.',
  NotReadableError: 'The camera is in use by another app. Close that app, then start again.',
  OverconstrainedError: 'That camera is no longer available. Choose another one.',
}

const FRAME = 1 / 30

const mix = (a, b, t) => a.map((value, i) => value + (b[i] - value) * t)

/** Boxes at a moment between two scans: matching tracks glide, the rest show near their own scan. */
function between(a, b, t) {
  const merge = (from, to) => {
    const later = new Map(to.filter((item) => item.track !== null).map((item) => [item.track, item]))
    const result = []
    for (const item of from) {
      const match = later.get(item.track)
      if (match) {
        later.delete(item.track)
        result.push({ ...match, box: mix(item.box, match.box, t) })
      } else if (t < 0.5) result.push(item)
    }
    if (t >= 0.5) result.push(...later.values(), ...to.filter((item) => item.track === null))
    return result
  }
  return { vehicles: merge(a.vehicles, b.vehicles), plates: merge(a.plates, b.plates) }
}

/**
 * Runs scanning sessions against the server and paints the result on the canvas.
 *
 * Video playback follows the speed dropdown independently of scanning. The server scans
 * slightly ahead while matching tracks are interpolated for display. Camera frames show once scanned.
 *
 * status: idle | connecting | running | paused | ended
 */
export function useScanner(canvasRef, { speed, gray, adjust, filter, zone, zoom = 1 }) {
  const [status, setStatus] = useState('idle')
  const [error, setError] = useState(null)
  const [vehicles, setVehicles] = useState({})
  const [captures, setCaptures] = useState({})
  const [invalidPlates, setInvalidPlates] = useState({})
  const [vehicleCount, setVehicleCount] = useState(0)
  const [progress, setProgress] = useState({ time: 0, duration: 0, fps: 0 })
  // Wall-clock time (ms) at which a camera's scan times count from; null for videos
  const [startedAt, setStartedAt] = useState(null)
  const session = useRef(null)
  const settings = useRef({ speed, gray, adjust, filter, zone, zoom })

  const applyChanges = useCallback((scans) => {
    if (scans.length) setVehicleCount(scans.at(-1).vehicleCount ?? 0)
    const news = scans.filter((scan) => !scan.applied &&
      (scan.changed.length || scan.removed.length || scan.invalidChanged?.length || scan.invalidRemoved?.length || Object.keys(scan.captures ?? {}).length))
    scans.forEach((scan) => (scan.applied = true))
    if (!news.length) return
    setInvalidPlates((previous) => {
      const next = { ...previous }
      for (const scan of news) {
        scan.invalidRemoved?.forEach((id) => delete next[id])
        scan.invalidChanged?.forEach((item) => (next[item.id] = item))
      }
      return next
    })
    setCaptures((previous) => {
      const next = { ...previous }
      for (const scan of news) {
        for (const [id, item] of Object.entries(scan.captures ?? {})) {
          if (item) next[id] = item
          else delete next[id]
        }
      }
      return next
    })
    setVehicles((previous) => {
      const next = { ...previous }
      for (const { removed, changed } of news) {
        removed.forEach((id) => delete next[id])
        changed.forEach((vehicle) => (next[vehicle.id] = vehicle))
      }
      return next
    })
  }, [])

  const close = useCallback(() => {
    const me = session.current
    session.current = null
    if (!me) return
    applyChanges(me.scans) // keep results that were scanned but not shown yet
    me.socket?.close()
    me.stream?.getTracks().forEach((track) => track.stop())
    if (me.video) {
      me.video.pause()
      me.video.srcObject = null
      me.video.removeAttribute('src')
      me.video.load()
    }
  }, [applyChanges])

  useEffect(() => close, [close])

  // Speed, grayscale and picture adjustments can change while scanning
  useEffect(() => {
    settings.current = { speed, gray, adjust, filter, zone, zoom }
    const me = session.current
    if (!me) return
    if (me.video && !me.stream) applyPlaybackSpeed(me.video, speed)
    if (me.socket?.readyState === WebSocket.OPEN) me.socket.send(JSON.stringify({ gray, adjust, zone }))
    me.paint?.()
  }, [speed, gray, adjust, filter, zone, zoom])

  const start = useCallback(async ({ source, deviceId, videoName }) => {
    close()
    const me = { paused: false, scans: [], busy: false, fps: 0, lastReply: 0 }
    session.current = me
    const active = () => session.current === me
    const fail = (message) => {
      if (!active()) return
      close()
      setError(message)
      setStatus('idle')
    }

    setError(null)
    setInvalidPlates({})
    setVehicleCount(0)
    setVehicles({})
    setCaptures({})
    setProgress({ time: 0, duration: 0, fps: 0 })
    setStartedAt(null)
    setStatus('connecting')

    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true

    if (source === 'camera') {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 1920 }, ...(deviceId && { deviceId: { exact: deviceId } }) },
        })
        if (!active()) return stream.getTracks().forEach((track) => track.stop())
        me.stream = stream
        me.video = video
        stream.getVideoTracks()[0].onended = () => fail('The camera was disconnected.')
        video.srcObject = stream
        await video.play()
      } catch (e) {
        return fail(CAMERA_ERRORS[e.name] ?? `Could not start the camera: ${e.message}`)
      }
    } else {
      me.video = video
      video.onratechange = () => {
        if (active()) applyPlaybackSpeed(video, settings.current.speed)
      }
      applyPlaybackSpeed(video, settings.current.speed)
      video.preload = 'auto'
      video.src = `/video/${encodeURIComponent(videoName)}`
      try {
        await new Promise((resolve, reject) => {
          video.onloadeddata = resolve
          video.onerror = reject
        })
      } catch {
        return fail(`Could not load ${videoName}. Check that server.py is running and the file is in videos/.`)
      }
      applyPlaybackSpeed(video, settings.current.speed)
    }
    if (!active()) return

    // The scanner checks the sign-in once, when it connects: make sure it is current
    await api('/api/auth/me')
    if (!active()) return

    const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
    const query = source === 'camera' ? '' : `?video=${encodeURIComponent(videoName)}`
    const socket = new WebSocket(`${scheme}://${location.host}/ws${query}`)
    me.socket = socket
    // One scan in flight at a time, so a slow scanner never builds up a backlog
    const request = (message) => {
      me.busy = true
      me.askedAt = performance.now()
      socket.send(message)
    }
    const ready = () => active() && !me.busy && !me.paused && socket.readyState === WebSocket.OPEN

    if (source === 'camera') startCamera()
    else startSample()

    function startCamera() {
      let sent
      let shown
      me.paint = () => shown && canvasRef.current && drawFrame(canvasRef.current, shown.image, shown.scan, settings.current.filter, settings.current.zone, settings.current.zoom)
      me.pump = () => {
        if (!ready()) return
        const scale = Math.min(1, CAMERA_WIDTH / video.videoWidth)
        sent = document.createElement('canvas')
        sent.width = Math.round(video.videoWidth * scale)
        sent.height = Math.round(video.videoHeight * scale)
        sent.getContext('2d').drawImage(video, 0, 0, sent.width, sent.height)
        me.busy = true
        sent.toBlob((blob) => active() && socket.readyState === WebSocket.OPEN && request(blob), 'image/jpeg', 0.9)
      }
      me.onScan = (scan) => {
        shown = { image: sent, scan }
        me.scans = [scan]
        applyChanges(me.scans)
        me.paint()
        setProgress({ time: scan.time, duration: 0, fps: me.fps, hasFrame: true })
      }
    }

    function startSample() {
      let asked = -1 // position of the latest requested scan
      let delay = 0.4 // typical seconds per scan
      let playing = false
      // Boxes glide towards the next scan, so that one must be finished before it is shown
      const lead = () => Math.max(2.5 * delay * settings.current.speed, 2 * FRAME)

      me.paint = (time = video.currentTime) => {
        if (!canvasRef.current || !me.scans.length) return
        while (me.scans.length > 1 && me.scans[1].time <= time) {
          applyChanges([me.scans[0]])
          me.scans.shift()
        }
        const [a, b] = me.scans
        if (a.time <= time) applyChanges([a])
        const boxes = b ? between(a, b, Math.max(0, (time - a.time) / (b.time - a.time))) : a
        drawFrame(canvasRef.current, video, boxes, settings.current.filter, settings.current.zone, settings.current.zoom)
      }

      me.pump = () => {
        if (!ready()) return
        const goal = video.currentTime + lead()
        let next = 0
        if (asked >= 0) {
          if (playing && asked >= goal) return // far enough ahead
          next = Math.max(asked + FRAME, playing ? goal : asked + delay * settings.current.speed)
        }
        if (next >= video.duration) return
        asked = next
        request(JSON.stringify({ scan: next }))
      }

      me.onScan = (scan) => {
        if (me.scans.length) delay = delay * 0.7 + ((performance.now() - me.askedAt) / 1000) * 0.3
        me.scans.push(scan)
        if (!playing) {
          me.paint()
          if (scan.time >= lead()) {
            playing = true
            me.play()
          }
        }
      }

      me.play = () => {
        if (playing && !me.paused) {
          applyPlaybackSpeed(video, settings.current.speed)
          video.play().catch((e) => e.name !== 'AbortError' && fail(`Could not play the video: ${e.message}`))
        }
      }

      const onFrame = (_, { mediaTime }) => {
        if (!active()) return
        me.paint(mediaTime)
        me.pump()
        video.requestVideoFrameCallback(onFrame)
      }
      video.requestVideoFrameCallback(onFrame)
      video.ontimeupdate = () => {
        if (!active()) return
        setProgress({ time: video.currentTime, duration: video.duration, fps: me.fps, hasFrame: true })
        me.pump() // video frames are not reported while the tab is hidden
      }
      video.onended = () => {
        if (!active()) return
        close()
        setStatus('ended')
      }
    }

    socket.onopen = () => {
      if (!active()) return
      socket.send(JSON.stringify({ gray: settings.current.gray, adjust: settings.current.adjust, zone: settings.current.zone }))
      // The server counts camera scan times from about now
      if (source === 'camera') setStartedAt(Date.now())
      setStatus('running')
      me.pump()
    }

    socket.onmessage = ({ data }) => {
      if (!active()) return
      const scan = JSON.parse(data)
      if (scan.reset) {
        me.dropping = false
        return
      }
      me.busy = false
      // A scan finished before a reset still holds the old results
      if (me.dropping) return me.pump()
      const now = performance.now()
      if (me.lastReply) {
        const fps = 1000 / (now - me.lastReply)
        me.fps = me.fps ? me.fps * 0.85 + fps * 0.15 : fps
      }
      me.lastReply = now
      if (!scan.skipped) me.onScan(scan)
      me.pump()
    }

    socket.onclose = ({ code }) => fail(code === 4401 ? 'Your sign-in expired. Sign in again, then start this screen.'
      : 'Lost the connection to the scanner. Check that server.py is running, then start again.')
  }, [applyChanges, canvasRef, close])

  const setPaused = useCallback((paused) => {
    const me = session.current
    if (!me) return
    me.paused = paused
    me.lastReply = 0 // do not count the pause as a slow scan
    if (!me.stream) {
      if (paused) me.video.pause()
      else me.play()
    }
    me.pump()
    setStatus(paused ? 'paused' : 'running')
  }, [])

  const stop = useCallback(() => {
    close()
    setStatus('idle')
  }, [close])

  /** Forget the plates found so far (a new shift) without stopping the video or camera. */
  const reset = useCallback(() => {
    setInvalidPlates({})
    setVehicleCount(0)
    setVehicles({})
    setCaptures({})
    const me = session.current
    if (!me) return
    me.scans = []
    if (me.socket?.readyState === WebSocket.OPEN) {
      me.dropping = true
      me.socket.send(JSON.stringify({ reset: true }))
    }
  }, [])

  return { status, error, vehicles, captures, invalidPlates, vehicleCount, progress, startedAt, start, stop, setPaused, reset }
}
