"""Keep one readable review crop per plate while the live scanner tracks vehicles."""
import base64
import math

import cv2
import numpy as np


def plate_quality(crop, confidence):
    """Reject empty trim, badges and partial plates before encoding a snapshot."""
    h, w = crop.shape[:2]
    if h < 12 or w < 56 or not 2.4 * h <= w <= 6.8 * h:
        return 0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    # Ignore the rim. Across the middle of a registration each third should
    # have several transitions between strokes and the plate background.
    band = cv2.resize(gray, (144, 36), interpolation=cv2.INTER_AREA)[7:29, 6:-6]
    if band.std() < 9:
        return 0
    _, mask = cv2.threshold(band, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thirds = mask.reshape(22, 3, 44)
    edges = np.count_nonzero(np.diff(thirds, axis=2), axis=2).mean(axis=0)
    if edges.min() < 2 or not 10 <= edges.sum() <= 32:
        return 0
    sharpness = cv2.Laplacian(band, cv2.CV_32F).var()
    return w * confidence * math.log1p(sharpness)


class Captures:
    def __init__(self):
        self.quality = {}
        self.recent = {}
        self.untracked = 0

    def update(self, registry, plates, frame, now, invalid_registry=None):
        changes = {}
        # Track IDs are preferred. Match nearby detections briefly when SORT
        # loses a vehicle, without assigning two simultaneous plates to one ID.
        self.recent = {key: value for key, value in self.recent.items() if now - value[0] < 0.8}
        used = {p['track_id'] for p in plates if p['track_id'] is not None}
        for plate in plates:
            track = plate['track_id']
            x, y, right, bottom = (int(v) for v in plate['box'])
            if x <= 0 or y <= 0 or right >= frame.shape[1] - 1 or bottom >= frame.shape[0] - 1:
                continue
            crop = frame[y:bottom, x:right]
            h, w = crop.shape[:2]
            if not w or not h:
                continue
            near = next((key for key, (_, px, py, pw) in self.recent.items()
                         if key not in used and (track is None or key < 0)
                         and abs(x - px) < w / 2 and abs(y - py) < h and 0.65 < w / pw < 1.55), None)
            if track is None:
                if near is None:
                    self.untracked -= 1
                track = near if near is not None else self.untracked
            elif near is not None:
                # Keep the original browser key when a temporary track gets a vehicle.
                del self.recent[near]
                if near in self.quality:
                    if track in self.quality:
                        changes[near] = None
                        del self.quality[near]
                    else:
                        self.quality[track] = self.quality.pop(near)
            used.add(track)
            self.recent[track] = (now, x, y, w)
            record = registry.get(track)
            invalid = invalid_registry.get(track) if invalid_registry else None
            if (record and record.confirmed) or (invalid and invalid.confirmed):
                continue
            score = plate_quality(crop, plate['score'])
            best, key = self.quality.get(track, (0, track))
            # Ignore small fluctuations in the detector score between frames.
            if score <= best * 1.15:
                continue
            self.quality[track] = (score, key)
            jpeg = cv2.imencode('.jpg', crop, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]
            changes[key] = dict(time=now, type=(plate['vehicle'] or {}).get('type'),
                                crop='data:image/jpeg;base64,' + base64.b64encode(jpeg).decode())
        for track, (_, key) in list(self.quality.items()):
            record = registry.get(track)
            invalid = invalid_registry.get(track) if invalid_registry else None
            if (record and record.confirmed) or (invalid and invalid.confirmed):
                changes[key] = None
                del self.quality[track]
        return changes
