"""Web server for the live scanner UI. Run: python server.py"""
import asyncio
import base64
import json
import re
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from scripts import config, local_mysql
from scripts.adjust import Adjuster
from scripts.auth import Auth
from scripts.db import Database
from scripts.pipeline import Models, Pipeline
from scripts.preview import make_preview
from scripts.vision import transcribe
from scripts.captures import Captures
from scripts.scan_zone import validate_zone

ROOT = Path(__file__).parent
SAMPLE_VIDEO = ROOT / 'sample.mp4'
VIDEO_DIR = ROOT / 'videos'
PREVIEW_DIR = ROOT / 'cache' / 'previews'
EXPORT_DIR = ROOT / 'exports'
VIDEO_TYPES = {'.mp4', '.mov', '.mkv', '.avi', '.m4v', '.webm'}
FRONTEND = ROOT / 'frontend' / 'dist'
# Browsers let any website open a WebSocket to localhost, so check who is asking
ALLOWED_ORIGINS = ({f'http://{host}:{port}' for host in ('localhost', '127.0.0.1', config.HOST)
                    for port in (config.PORT, 5173)} | config.EXTRA_ORIGINS)

if not config.DATABASE_URL:
    raise SystemExit('Set DATABASE_URL in .env, e.g. mysql+pymysql://plates:password@localhost:3306/plate_scanner\n'
                     'Copy .env.example to .env to start.')

app = FastAPI()
database = Database(config.DATABASE_URL)
auth = Auth(database, config.JWT_SECRET, ALLOWED_ORIGINS, config.ACCESS_MINUTES, config.REFRESH_DAYS,
            config.COOKIE_SECURE, public_url=config.PUBLIC_URL)
auth.install(app)
signed_in = Depends(auth.current_user)
changes = Depends(auth.check_origin)
models = Models()


def connect_database():
    """Create the tables and load the settings, retrying until MySQL answers. Meanwhile the API says so."""
    if local_mysql.manages(config.DATABASE_URL):
        try:
            local_mysql.start()
        except RuntimeError as exc:
            print(exc, flush=True)
    while True:
        try:
            database.create_tables()
            auth.load_plate_settings()
            print('Database ready.', flush=True)
            return
        except SQLAlchemyError as exc:
            print(f"Can't reach the database ({type(exc).__name__}: {str(exc).splitlines()[0][:200]}). "
                  'Retrying in 10 s; check DATABASE_URL in .env.', flush=True)
            time.sleep(10)


def list_videos():
    """Videos the UI can scan, by file name: everything in videos/, plus sample.mp4 if present."""
    videos = {}
    if VIDEO_DIR.is_dir():
        videos = {p.name: p for p in sorted(VIDEO_DIR.iterdir()) if p.is_file() and p.suffix.lower() in VIDEO_TYPES}
    if SAMPLE_VIDEO.exists():
        videos.setdefault(SAMPLE_VIDEO.name, SAMPLE_VIDEO)
    return videos


def preview_path(video):
    """The small playback copy of a video. Named after its size and time, so a replaced file gets a new one."""
    stat = video.stat()
    return PREVIEW_DIR / f'{video.stem}-{stat.st_size}-{int(stat.st_mtime)}.mp4'


def prepare_previews():
    """Make playback copies of all videos that lack one. Until then the browser plays the original."""
    for name, video in list_videos().items():
        target = preview_path(video)
        if target.exists():
            continue
        print(f'Preparing {name} for playback (first run only)...', flush=True)
        try:
            make_preview(video, target)
        except Exception as exc:  # a broken file must not stop the others
            print(f'Could not prepare {name}: {exc}', flush=True)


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
    captures = snapshots.update(pipeline.registry, plates, frame, now, invalid_registry=pipeline.invalid_registry)
    height, width = frame.shape[:2]

    def relative(box):
        return [box[0] / width, box[1] / height, box[2] / width, box[3] / height]

    changed, removed = pipeline.registry.drain()
    invalid_changed, invalid_removed = pipeline.invalid_registry.drain()
    return {
        'time': now, 'captures': captures, 'vehicleCount': len(pipeline.seen_tracks),
        'vehicles': [{'track': v['track_id'], 'box': relative(v['box']), 'type': v['type'],
                      'plate': v['plate'], 'scanStatus': v['scan_status'], 'invalidPlate': v['invalid_plate']} for v in vehicles],
        'plates': [{'track': p['track_id'], 'box': relative(p['box']),
                    'text': (p['vehicle']['plate'] or p['vehicle']['invalid_plate'] or p['text'] or p.get('invalid_text')) if p['vehicle'] else p['text'] or p.get('invalid_text'),
                    'invalid': p.get('invalid', False) and not (p['vehicle'] and p['vehicle']['plate'])} for p in plates],
        'changed': [describe(record) for record in changed],
        'removed': removed,
        'invalidChanged': [{**describe(record), 'reason': 'Does not match configured plate formats'} for record in invalid_changed],
        'invalidRemoved': invalid_removed,
    }


class Session:
    """One scanning session: its own tracker, results and settings."""

    def __init__(self, video=SAMPLE_VIDEO):
        self.video = video
        self.pipeline = Pipeline(models, ocr_per_frame=12)
        self.snapshots = Captures()
        self.gray = False
        self.adjuster = Adjuster()
        self.started = time.monotonic()
        self.cap = None
        self.next_frame = 0

    def reset(self):
        """Forget all vehicles and snapshots, e.g. at the start of a new shift. Settings stay."""
        zone = self.pipeline.zone
        self.pipeline = Pipeline(models, ocr_per_frame=12)
        self.pipeline.zone = zone
        self.snapshots = Captures()

    def scan(self, frame, now):
        frame = self.adjuster.apply(frame)
        if self.gray:
            # The models expect three channels
            frame = cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        return scan(self.pipeline, frame, now, self.snapshots)

    def scan_sample(self, position):
        """Scan the session's video at a position in seconds. Positions must increase."""
        if self.cap is None:
            # Hardware decoding leaves the CPU free for scanning; falls back to software
            self.cap = cv2.VideoCapture(str(self.video), cv2.CAP_FFMPEG,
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
async def scanner(ws: WebSocket, video: str | None = None):
    """One scanning session, for one screen of the UI. ?video=<name> picks the video to scan.

    The browser sends one of:

    - {"gray": bool, "adjust": {...}}: settings for the following scans, either or both. No reply.
      adjust: brightness, contrast, shadows, highlights (-1 to 1) and auto (bool); see scripts/adjust.py.
    - {"scan": seconds}: scan the video at that position. One JSON reply.
    - a binary message: scan this JPEG camera frame. One JSON reply.
    - {"reset": true}: forget the vehicles found so far (a new shift). Replies {"reset": true};
      scan replies that arrive before it still describe the old results.
    """
    videos = list_videos()
    if ws.headers.get('origin') not in ALLOWED_ORIGINS | {None} or (video is not None and video not in videos):
        await ws.close(code=1008)
        return
    try:
        user = await asyncio.to_thread(auth.websocket_user, ws)
    except SQLAlchemyError:
        user = None
    await ws.accept()
    if user is None:
        await ws.close(code=4401, reason='Sign in first.')  # the page refreshes its sign-in and retries
        return
    session = Session(videos[video]) if video else Session()
    try:
        while True:
            message = await ws.receive()
            if message['type'] == 'websocket.disconnect':
                break
            if message.get('bytes') is not None:
                result = await asyncio.to_thread(session.scan_jpeg, message['bytes'])
            else:
                command = json.loads(message['text'])
                if command.get('reset'):
                    session.reset()
                    await ws.send_json({'reset': True})
                    continue
                if 'gray' in command or 'adjust' in command or 'zone' in command:
                    if 'zone' in command:
                        try:
                            session.pipeline.zone = validate_zone(command['zone'])
                        except ValueError as exc:
                            await ws.close(code=1008, reason=str(exc))
                            break
                    if 'gray' in command:
                        session.gray = bool(command['gray'])
                    if isinstance(command.get('adjust'), dict):
                        session.adjuster.set(command['adjust'])
                    continue
                result = await asyncio.to_thread(session.scan_sample, float(command['scan']))
            await ws.send_json(result)
    except WebSocketDisconnect:
        pass
    finally:
        session.close()


vision_lock = asyncio.Lock()


@app.post('/api/verify', dependencies=[signed_in, changes])
async def verify(request: Request):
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


EXPORT_NAME = re.compile(r'[A-Za-z0-9_-]{1,100}\.csv')
MAX_EXPORT = 50_000_000


@app.post('/api/exports', dependencies=[signed_in, changes])
async def save_export(request: Request, name: str):
    """Save a CSV report (a shift's plates) in exports/. Never overwrites: a taken name gets a number."""
    if not EXPORT_NAME.fullmatch(name):
        raise HTTPException(400, 'Bad file name')
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_EXPORT:
            raise HTTPException(413)
    EXPORT_DIR.mkdir(exist_ok=True)
    target = EXPORT_DIR / name
    number = 1
    while target.exists():
        number += 1
        target = EXPORT_DIR / f'{Path(name).stem}-{number}.csv'
    target.write_bytes(data)
    print(f'Saved {target.relative_to(ROOT)}', flush=True)
    return {'file': target.relative_to(ROOT).as_posix()}


@app.get('/api/videos', dependencies=[signed_in])
def videos():
    """The videos to choose from. ready: its small playback copy exists."""
    return [{'name': name, 'ready': preview_path(path).exists()} for name, path in list_videos().items()]


@app.get('/video/{name}', dependencies=[signed_in])
def video_file(name: str):
    path = list_videos().get(name)
    if path is None:
        raise HTTPException(404)
    preview = preview_path(path)
    return FileResponse(preview if preview.exists() else path, media_type='video/mp4')


if FRONTEND.is_dir():
    app.mount('/', StaticFiles(directory=FRONTEND, html=True))

if __name__ == '__main__':
    threading.Thread(target=connect_database, daemon=True).start()
    models.warm_up()
    # Scanning works meanwhile: it always reads the original
    threading.Thread(target=prepare_previews, daemon=True).start()
    uvicorn.run(app, host=config.HOST, port=config.PORT)
