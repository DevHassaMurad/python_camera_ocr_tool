"""Web server for the live scanner UI. Run: python server.py"""
import asyncio
import base64
import json
import time
from pathlib import Path

import cv2
import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from scripts.pipeline import Models, Pipeline
from scripts.preview import make_preview
from scripts.vision import transcribe
from scripts.captures import Captures

ROOT = Path(__file__).parent
SAMPLE_VIDEO = ROOT / 'sample.mp4'
SAMPLE_PREVIEW = ROOT / 'cache' / 'sample_preview.mp4'
FRONTEND = ROOT / 'frontend' / 'dist'
# Browsers let any website open a WebSocket to localhost, so check who is asking
ALLOWED_ORIGINS = {f'http://{host}:{port}' for host in ('localhost', '127.0.0.1') for port in (8000, 5173)}

app = FastAPI()
models = Models()


def encode_jpeg(image, quality=75):
    return cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def describe(record):
    crop = record.crop
    crop = cv2.resize(crop, (240, max(1, round(240 * crop.shape[0] / crop.shape[1]))))
    return {'id': record.id, 'plate': record.text, 'score': record.score, 'type': record.type,
            'reads': record.reads, 'firstSeen': record.first_seen, 'lastSeen': record.last_seen,
            'crop': 'data:image/jpeg;base64,' + base64.b64encode(encode_jpeg(crop, 85)).decode()}


def scan(pipeline, frame, now, snapshots):
    """Run the pipeline on a frame and describe the outcome for the UI."""
    vehicles, plates = pipeline.process(frame, now)
    captures = snapshots.update(pipeline.registry, plates, frame, now)
    height, width = frame.shape[:2]

    def relative(box):
        return [box[0] / width, box[1] / height, box[2] / width, box[3] / height]

    changed, removed = pipeline.registry.drain()
    return {
        'time': now, 'captures': captures,
        'vehicles': [{'track': v['track_id'], 'box': relative(v['box']), 'type': v['type'], 'plate': v['plate']} for v in vehicles],
        'plates': [{'track': p['track_id'], 'box': relative(p['box']),
                    'text': p['vehicle']['plate'] if p['vehicle'] else p['text']} for p in plates],
        'changed': [describe(record) for record in changed],
        'removed': removed,
    }


class Session:
    """One scanning session: its own tracker, results and settings."""

    def __init__(self):
        self.pipeline = Pipeline(models, ocr_per_frame=2)
        self.snapshots = Captures()
        self.gray = False
        self.started = time.monotonic()
        self.cap = None
        self.next_frame = 0

    def scan(self, frame, now):
        if self.gray:
            # The models expect three channels
            frame = cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        return scan(self.pipeline, frame, now, self.snapshots)

    def scan_sample(self, position):
        """Scan the sample video at a position in seconds. Positions must increase."""
        if self.cap is None:
            # Hardware decoding leaves the CPU free for scanning; falls back to software
            self.cap = cv2.VideoCapture(str(SAMPLE_VIDEO), cv2.CAP_FFMPEG,
                                        [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY])
        fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        while self.next_frame < round(position * fps) and self.cap.grab():
            self.next_frame += 1
        ret, frame = self.cap.read()
        if not ret:
            return {'skipped': True}
        self.next_frame += 1
        return self.scan(frame, (self.next_frame - 1) / fps)

    def scan_jpeg(self, data):
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return {'skipped': True}
        return self.scan(frame, time.monotonic() - self.started)

    def close(self):
        if self.cap:
            self.cap.release()


@app.websocket('/ws')
async def scanner(ws: WebSocket):
    """One scanning session. The browser sends one of:

    - {"gray": bool}: scan in grayscale from now on. No reply.
    - {"scan": seconds}: scan the sample video at that position. One JSON reply.
    - a binary message: scan this JPEG camera frame. One JSON reply.
    """
    if ws.headers.get('origin') not in ALLOWED_ORIGINS | {None}:
        await ws.close(code=1008)
        return
    await ws.accept()
    session = Session()
    try:
        while True:
            message = await ws.receive()
            if message['type'] == 'websocket.disconnect':
                break
            if message.get('bytes') is not None:
                result = await asyncio.to_thread(session.scan_jpeg, message['bytes'])
            else:
                command = json.loads(message['text'])
                if 'gray' in command:
                    session.gray = bool(command['gray'])
                    continue
                result = await asyncio.to_thread(session.scan_sample, float(command['scan']))
            await ws.send_json(result)
    except WebSocketDisconnect:
        pass
    finally:
        session.close()


vision_lock = asyncio.Lock()


@app.post('/api/verify')
async def verify(request: Request):
    if request.headers.get('origin') not in ALLOWED_ORIGINS | {None}:
        raise HTTPException(403)
    if request.headers.get('content-type') != 'image/jpeg':
        raise HTTPException(415)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > 2_000_000:
            raise HTTPException(413)
    if not data.startswith(b'\xff\xd8'):
        raise HTTPException(400)
    crop = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if crop is None or crop.shape[1] < crop.shape[0]:
        raise HTTPException(400)
    async with vision_lock:
        try:
            result = await asyncio.to_thread(transcribe, crop)
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            raise HTTPException(503, 'Check Ollama and the local vision model.') from exc
    return {'plate': None if result == 'unreadable' else result}


@app.get('/sample-video')
def sample_video():
    return FileResponse(SAMPLE_PREVIEW if SAMPLE_PREVIEW.exists() else SAMPLE_VIDEO)


if FRONTEND.is_dir():
    app.mount('/', StaticFiles(directory=FRONTEND, html=True))

if __name__ == '__main__':
    models.warm_up()
    if SAMPLE_VIDEO.exists() and not SAMPLE_PREVIEW.exists():
        print('Preparing the sample video for playback (first run only, takes a few minutes)...', flush=True)
        make_preview(SAMPLE_VIDEO, SAMPLE_PREVIEW)
    uvicorn.run(app, host='127.0.0.1', port=8000)
