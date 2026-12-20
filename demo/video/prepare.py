"""Run the real scanner over a clip, frame by frame, and save everything the demo video shows.

Nothing here runs in real time, so a slow or busy PC cannot make the video stutter.

usage: prepare.py BUILD_DIR [clip] [seconds]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import av  # noqa: E402
import cv2  # noqa: E402

from scripts import plate_formats  # noqa: E402
from scripts.adjust import Adjuster  # noqa: E402
from scripts.pipeline import Models, Pipeline  # noqa: E402

FPS = 25
OW, OH = 1920, 1080
PRESETS = {
    'Normal': {},
    'Bright sun': {'brightness': -0.1, 'contrast': 0.15, 'shadows': 0.15, 'highlights': -0.7, 'auto': True},
    'Shade': {'brightness': 0.1, 'contrast': 0.05, 'shadows': 0.6, 'highlights': -0.1, 'auto': True},
    'Dusk': {'brightness': 0.2, 'contrast': 0.15, 'shadows': 0.8, 'highlights': -0.4, 'auto': True},
    'Haze': {'brightness': -0.05, 'contrast': 0.4, 'shadows': 0, 'highlights': -0.2, 'auto': True},
}


def main(build, clip='cam1.mp4', seconds=12.0):
    build = Path(build)
    (build / 'scan').mkdir(parents=True, exist_ok=True)
    (build / 'crops').mkdir(exist_ok=True)
    plate_formats.set_active({'templates': ['AA99 AAA'], 'allow_any': False})
    models = Models()
    models.warm_up()
    pipeline = Pipeline(models, ocr_per_frame=12)  # as the live server runs it
    # Boxes on every frame keep the video smooth; plates are read about 3 times a second, as live
    OCR_EVERY = 8
    registry = pipeline.registry

    reads = []  # every OCR reading: (frame, vehicle id, text, score, plate width at full resolution)
    observe = registry.observe

    def logged(track_id, text, score, crop, now, visible=()):
        record = observe(track_id, text, score, crop, now, visible)
        reads.append({'frame': current['i'], 'vehicle': record.id, 'text': text, 'score': round(score, 3),
                      'crop': crop if len(reads) < 4000 else None})
        return record
    registry.observe = logged

    container = av.open(str(ROOT / 'videos' / clip))
    rate = float(container.streams.video[0].average_rate)
    frames, confirmed_at, current = [], {}, {'i': 0}
    smallest = None
    distant_options = {}  # plate text -> (width, frame index, plate box, vehicle box, text, vehicle crop, plate crop)
    next_time = 0.0
    for source_index, picture in enumerate(container.decode(video=0)):
        now = source_index / rate
        if now + 1e-6 < next_time:
            continue
        if now > seconds:
            break
        next_time += 1 / FPS
        i = current['i'] = len(frames)
        frame = picture.to_ndarray(format='bgr24')
        height, width = frame.shape[:2]
        if i == round(FPS * 4.5):
            cv2.imwrite(str(build / 'light_source.png'), frame)
        pipeline.ocr_per_frame = 12 if i % OCR_EVERY == 0 else 0
        vehicles, plates = pipeline.process(frame, now)
        sx, sy = OW / width, OH / height

        def scaled(box):
            return [round(box[0] * sx, 1), round(box[1] * sy, 1), round(box[2] * sx, 1), round(box[3] * sy, 1)]

        frames.append({
            'v': [scaled(v['box']) + [v['type']] for v in vehicles],
            'p': [scaled(p['box']) + [p['vehicle']['plate'] if p['vehicle'] else None] for p in plates],
        })
        for record in registry.vehicles.values():
            if record.confirmed and record.id not in confirmed_at:
                confirmed_at[record.id] = i
        # Candidates for the "distant plate" close-up: small plates, read and settled on this frame
        for p in plates:
            pw = p['box'][2] - p['box'][0]
            if not (p['text'] and p['vehicle'] and p['vehicle']['plate'] == p['text'] and pw >= 30 and i > FPS * 1.5):
                continue
            vb = [int(c) for c in p['vehicle']['box']]
            if vb[0] < 40 or vb[1] < 40 or vb[2] > width - 40 or vb[3] > height - 40:
                continue
            old = distant_options.get(p['text'])
            if old is None or pw < old[0]:
                px1, py1, px2, py2 = (int(c) for c in p['box'])
                pad_x, pad_y = (px2 - px1) // 6, (py2 - py1) // 4
                distant_options[p['text']] = (pw, i, [float(c) for c in p['box']], vb, p['text'],
                                              frame[vb[1]:vb[3], vb[0]:vb[2]].copy(),
                                              frame[max(0, py1 - pad_y):py2 + pad_y, max(0, px1 - pad_x):px2 + pad_x].copy())
        cv2.imwrite(str(build / 'scan' / f'{i:05d}.jpg'), cv2.resize(frame, (OW, OH), interpolation=cv2.INTER_AREA),
                    [cv2.IMWRITE_JPEG_QUALITY, 90])
        del frame, picture
        if i % 25 == 0:
            print(f'frame {i}  ({now:.1f} s)  plates so far: {sum(v.confirmed for v in registry.vehicles.values())}', flush=True)
    container.close()

    # Plates as the side list shows them, in the order they were confirmed
    feed = []
    for record in registry.vehicles.values():
        if not record.confirmed or record.id not in confirmed_at:
            continue
        name = f'{record.id}.jpg'
        cv2.imwrite(str(build / 'crops' / name), cv2.resize(
            record.crop, (360, max(1, round(360 * record.crop.shape[0] / record.crop.shape[1]))), interpolation=cv2.INTER_CUBIC))
        feed.append({'id': record.id, 'frame': confirmed_at[record.id], 'plate': plate_formats.display(record.text),
                     'raw': record.text, 'score': round(record.score, 3), 'type': record.type or 'Vehicle',
                     'reads': record.reads, 'crop': f'crops/{name}'})
    feed.sort(key=lambda f: f['frame'])

    # The vote: the vehicle with the most varied readings (read often, at least one misread)
    by_vehicle = {}
    for r in reads:
        by_vehicle.setdefault(r['vehicle'], []).append(r)
    final = {f['id']: f['raw'] for f in feed}
    best = None
    for vid, rs in by_vehicle.items():
        if vid not in final:
            continue
        wrong = sum(r['text'] != final[vid] for r in rs)
        rank = (min(wrong, 3), len(rs))
        if wrong and len(rs) >= 4 and (best is None or rank > best[0]):
            best = (rank, vid)
    vote = None
    if best:
        vid = best[1]
        rs = by_vehicle[vid]
        wrong = [r for r in rs if r['text'] != final[vid]]
        right = [r for r in rs if r['text'] == final[vid]]
        chosen = sorted((wrong[:3] + right)[:6], key=lambda r: r['frame'])
        for n, r in enumerate(chosen):
            if r['crop'] is not None:
                cv2.imwrite(str(build / 'crops' / f'vote{n}.jpg'), cv2.resize(
                    r['crop'], (240, max(1, round(240 * r['crop'].shape[0] / r['crop'].shape[1]))), interpolation=cv2.INTER_CUBIC))
        vote = {'final': final[vid], 'display': plate_formats.display(final[vid]), 'total': len(rs),
                'reads': [{'text': r['text'], 'score': r['score'], 'crop': f'crops/vote{n}.jpg'} for n, r in enumerate(chosen)]}

    # Picture presets, applied exactly as the server applies them before scanning
    source = cv2.imread(str(build / 'light_source.png'))
    light = []
    for name, values in PRESETS.items():
        adjuster = Adjuster()
        adjuster.set(values)
        file = f'light_{len(light)}.jpg'
        cv2.imwrite(str(build / file), cv2.resize(adjuster.apply(source), (OW, OH), interpolation=cv2.INTER_AREA),
                    [cv2.IMWRITE_JPEG_QUALITY, 92])
        light.append({'name': name, 'file': file})

    finals = {f['raw'] for f in feed}
    options = [o for text, o in distant_options.items() if text in finals]
    smallest = min(options, key=lambda o: o[0]) if options else None
    if smallest:
        cv2.imwrite(str(build / 'distant_vehicle.png'), smallest[5])
        cv2.imwrite(str(build / 'distant_plate.png'), smallest[6])
    distant = None
    if smallest:
        distant = {'frame': smallest[1], 'width': round(smallest[0]), 'box': smallest[2], 'vehicle': smallest[3],
                   'plate': plate_formats.display(smallest[4]), 'sourceWidth': width}
    data = {'fps': FPS, 'frames': frames, 'feed': feed, 'vote': vote, 'light': light, 'distant': distant}
    (build / 'scan.json').write_text(json.dumps(data), encoding='utf-8')
    print(f'done: {len(frames)} frames, {len(feed)} plates, vote={bool(vote)}, distant={distant and distant["width"]} px')


if __name__ == '__main__':
    main(sys.argv[1], *(sys.argv[2:3] or []), *([float(sys.argv[3])] if len(sys.argv) > 3 else []))
