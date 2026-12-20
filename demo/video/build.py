"""Render the demo video frame by frame: no screen recording, so nothing can lag or drop frames.

Each frame is drawn by index.html at an exact time (window.seek(t)), captured from headless Edge
and encoded straight into the MP4 together with the narration.

usage: build.py BUILD_DIR OUT.mp4
"""
import asyncio
import functools
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import av
import cv2
import numpy as np
import websockets

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
HTTP_PORT, CDP_PORT = 8765, 9345
W, H, FPS = 1920, 1080, 25
VOICE, RATE, SAMPLE_RATE = 'en-US-AndrewNeural', '+3%', 48000

# (scene, shortest length in seconds, caption as written, narration as spoken if different)
SCRIPT = [
    ('intro', 5.5, 'This is Plate Scanner: real-time number plate recognition for highway and traffic cameras.', None),
    ('console', 10.5, 'One web console runs a video wall of up to 16 cameras or recordings. Each one is scanned on its own.',
     'One web console runs a video wall of up to sixteen cameras or recordings. Each one is scanned on its own.'),
    ('scan', 12.0, 'YOLOv8 finds and tracks every vehicle. Each plate is read as soon as it is legible, and listed on the right.',
     'YOLO v8 finds and tracks every vehicle. Each plate is read as soon as it is legible, and listed on the right.'),
    ('distant', 8.5, 'Distant plates are tiny, so each vehicle is cut from the full 4K frame and searched again. A plate is read in about 8 ms.',
     'Distant plates are tiny, so each vehicle is cut from the full 4 K frame and searched again. A plate is read in about eight milliseconds.'),
    ('vote', 7.5, 'Every plate is read many times as the vehicle moves. A character-by-character vote settles it, so one misread never wins.', None),
    ('light', 8.5, 'Harsh sun, shade, dusk or haze? Per-screen presets change what the model reads, not just the view.', None),
    ('formats', 9.0, 'Choose the plate formats of your region, or add your own. Misreads are fixed by position: a Z where a digit belongs becomes a 2.',
     'Choose the plate formats of your region, or add your own. Misreads are fixed by position: a Z where a digit belongs becomes a two.'),
    ('ops', 9.0, 'At every shift end the plate report is saved as CSV. Sign-in uses JWT tokens, Argon2 hashing, and admin and operator roles.',
     'At every shift end the plate report is saved as C S V. Sign-in uses J W T tokens, Argon2 hashing, and admin and operator roles.'),
    ('outro', 7.0, 'Plate Scanner. It all runs on a regular CPU. Every plate, every lane.',
     'Plate Scanner. It all runs on a regular C P U. Every plate, every lane.'),
]


def load_audio(path):
    with av.open(str(path)) as f:
        resampler = av.AudioResampler(format='flt', layout='mono', rate=SAMPLE_RATE)
        chunks = [o.to_ndarray().reshape(-1) for fr in f.decode(audio=0) for o in resampler.resample(fr)]
        chunks += [o.to_ndarray().reshape(-1) for o in resampler.resample(None)]
    samples = np.concatenate(chunks)
    # trim the silence edge-tts leaves around a line
    loud = np.flatnonzero(np.abs(samples) > 0.01)
    return samples[max(0, loud[0] - 800): loud[-1] + 2400] if len(loud) else samples


async def narration(build):
    import edge_tts
    voice_dir = build / 'voice'
    voice_dir.mkdir(exist_ok=True)
    clips = []
    for n, (_, _, shown, said) in enumerate(SCRIPT):
        path = voice_dir / f'{n}.mp3'
        text = said or shown
        stamp = voice_dir / f'{n}.txt'
        if not path.exists() or not stamp.exists() or stamp.read_text(encoding='utf-8') != text + RATE:
            await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(path))
            stamp.write_text(text + RATE, encoding='utf-8')
        clips.append(load_audio(path))
    return clips


def timeline(clips):
    scenes, t = [], 0.0
    for (sid, shortest, shown, _), clip in zip(SCRIPT, clips):
        lead = 0.9 if sid == 'intro' else 0.55
        length = len(clip) / SAMPLE_RATE
        dur = max(shortest, lead + length + 0.9)
        captions = [c.strip() for c in re.split(r'(?<=[.?!:])\s+(?=[A-Z0-9])', shown) if c.strip()]
        scenes.append({'id': sid, 'start': round(t, 3), 'end': round(t + dur, 3), 'voice': round(t + lead, 3),
                       'voiceDur': round(length, 3), 'captions': captions})
        t += dur
    return {'scenes': scenes, 'total': round(t, 3)}


def audio_track(clips, tl):
    track = np.zeros(int((tl['total'] + 1) * SAMPLE_RATE), np.float32)
    for clip, s in zip(clips, tl['scenes']):
        at = int(s['voice'] * SAMPLE_RATE)
        track[at:at + len(clip)] += clip * 0.92
    peak = float(np.abs(track).max() or 1)
    if peak > 0.97:
        track *= 0.97 / peak
    # soft fade at the very end
    end = int(tl['total'] * SAMPLE_RATE)
    return track[:end]


def serve(build):
    class Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = path.split('?')[0]
            if path.startswith('/build/'):
                return str(build / path[len('/build/'):])
            return super().translate_path(path)

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', HTTP_PORT), functools.partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class CDP:
    def __init__(self, ws):
        self.ws, self.n, self.pending = ws, 0, {}
        self.task = asyncio.create_task(self._read())

    async def _read(self):
        async for message in self.ws:
            data = json.loads(message)
            if data.get('id') in self.pending:
                self.pending.pop(data['id']).set_result(data)

    async def send(self, method, **params):
        self.n += 1
        fut = asyncio.get_running_loop().create_future()
        self.pending[self.n] = fut
        await self.ws.send(json.dumps({'id': self.n, 'method': method, 'params': params}))
        reply = await fut
        if 'error' in reply:
            raise RuntimeError(f'{method}: {reply["error"]}')
        return reply.get('result', {})

    async def js(self, code):
        r = await self.send('Runtime.evaluate', expression=code, awaitPromise=True, returnByValue=True)
        if 'exceptionDetails' in r:
            raise RuntimeError(r['exceptionDetails'].get('exception', {}).get('description') or str(r['exceptionDetails']))
        return r.get('result', {}).get('value')


async def render(build, out, only=None):
    clips = await narration(build)
    tl = timeline(clips)
    print('scenes:', ', '.join(f"{s['id']} {s['end'] - s['start']:.1f}s" for s in tl['scenes']), f"| total {tl['total']:.1f}s", flush=True)
    track = audio_track(clips, tl)

    server = serve(build)
    profile = build / 'edge-profile'
    edge = subprocess.Popen([EDGE, '--headless=new', '--hide-scrollbars', '--mute-audio', f'--remote-debugging-port={CDP_PORT}',
                             f'--user-data-dir={profile}', f'--window-size={W},{H}', '--force-device-scale-factor=1',
                             '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
                             '--disable-backgrounding-occluded-windows', 'about:blank'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                page = next(t for t in json.load(urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json')) if t['type'] == 'page')
                break
            except Exception:
                time.sleep(0.2)
        async with websockets.connect(page['webSocketDebuggerUrl'], max_size=200_000_000) as ws:
            b = CDP(ws)
            await b.send('Page.enable')
            await b.send('Emulation.setDeviceMetricsOverride', width=W, height=H, deviceScaleFactor=1, mobile=False)
            await b.send('Page.navigate', url=f'http://127.0.0.1:{HTTP_PORT}/demo/video/index.html')
            for _ in range(100):
                if await b.js("typeof window.init === 'function' && document.readyState === 'complete'"):
                    break
                await asyncio.sleep(0.1)
            await b.js(f'init({json.dumps(tl)})')

            if only is not None:  # stills for checking: only = list of times
                for t in only:
                    await b.js(f'seek({t})')
                    shot = await b.send('Page.captureScreenshot', format='png')
                    import base64
                    (build / f'still_{t:05.1f}.png').write_bytes(base64.b64decode(shot['data']))
                print('stills written', flush=True)
                return

            container = av.open(str(out), 'w', options={'movflags': '+faststart'})
            vs = container.add_stream('libx264', rate=FPS)
            vs.width, vs.height, vs.pix_fmt = W, H, 'yuv420p'
            vs.options = {'crf': '17', 'preset': 'medium', 'tune': 'animation', 'g': str(FPS * 2), 'profile': 'high',
                          'colorprim': 'bt709', 'transfer': 'bt709', 'colormatrix': 'bt709'}
            aus = container.add_stream('aac', rate=SAMPLE_RATE, layout='mono')
            aus.bit_rate = 160_000
            frames = int(round(tl['total'] * FPS))
            audio_at, chunk = 0, 1024
            started = time.time()
            import base64
            for i in range(frames):
                t = i / FPS
                await b.js(f'seek({t:.4f})')
                shot = await b.send('Page.captureScreenshot', format='jpeg', quality=95, optimizeForSpeed=False)
                image = cv2.imdecode(np.frombuffer(base64.b64decode(shot['data']), np.uint8), cv2.IMREAD_COLOR)
                frame = av.VideoFrame.from_ndarray(image, format='bgr24')
                frame.pts = i
                for packet in vs.encode(frame):
                    container.mux(packet)
                # interleave the narration up to this point
                until = int((t + 1 / FPS) * SAMPLE_RATE)
                while audio_at + chunk <= until and audio_at < len(track):
                    piece = track[audio_at:audio_at + chunk]
                    if len(piece) < chunk:
                        piece = np.pad(piece, (0, chunk - len(piece)))
                    af = av.AudioFrame.from_ndarray(piece.reshape(1, -1), format='fltp', layout='mono')
                    af.sample_rate, af.pts = SAMPLE_RATE, audio_at
                    for packet in aus.encode(af):
                        container.mux(packet)
                    audio_at += chunk
                if i % 125 == 0:
                    spent = time.time() - started
                    print(f'frame {i}/{frames}  ({t:.0f}s of video, {spent:.0f}s spent)', flush=True)
            for packet in vs.encode():
                container.mux(packet)
            for packet in aus.encode():
                container.mux(packet)
            container.close()
            print(f'wrote {out}  ({frames} frames, {tl["total"]:.1f}s) in {time.time() - started:.0f}s', flush=True)
    finally:
        edge.terminate()
        server.shutdown()


if __name__ == '__main__':
    build, out = Path(sys.argv[1]), Path(sys.argv[2])
    only = [float(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else None
    asyncio.run(render(build, out, only))
