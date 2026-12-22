"""Vehicle + licence plate detection, tracking and OCR for a stream of frames.

Shared by main.py (batch, writes CSV) and server.py (live, feeds the web UI).
"""
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from huggingface_hub import hf_hub_download
from ultralytics import YOLO

from scripts import plate_ocr, plate_formats
from scripts.registry import VehicleRegistry
from scripts.scan_zone import contains
from scripts.util import get_car
from sort.sort import Sort, iou_batch

# COCO class IDs of the vehicles we care about
VEHICLE_TYPES = {2: 'car', 3: 'motorcycle', 5: 'bus', 7: 'truck'}

# Highway cameras see vehicles far away. At the detectors' usual 640 px a 4K frame shrinks 6x
# and distant plates vanish, so vehicles are found at 1280 px...
VEHICLE_SIZE = 1280
# ...and plates are searched for inside each vehicle, cut from the full-resolution frame and
# enlarged to this size. This finds plates the whole-frame search misses entirely.
PLATE_SEARCH_SIZE = 320
# Vehicles searched per frame, nearest first; the rest wait for the next frames.
PLATE_SEARCHES_PER_FRAME = 10
# Plates narrower than this (px, full resolution) are too blurred to read; skip them.
MIN_PLATE_WIDTH = 24


MODEL_DIR = Path(__file__).parent.parent / 'models'


def load_detector(name, weights):
    """Load YOLO weights through OpenVINO: same detections, about twice as fast on Intel CPUs."""
    converted = MODEL_DIR / f'{name}_openvino_model'
    if not (converted / 'metadata.yaml').exists():  # written last, so the conversion is complete
        MODEL_DIR.mkdir(exist_ok=True)
        copy = MODEL_DIR / f'{name}.pt'
        shutil.copyfile(weights, copy)
        YOLO(copy).export(format='openvino', dynamic=True)
    return YOLO(converted, task='detect')


class Models:
    """The detection models. Slow to load, so create once and share between pipelines."""

    def __init__(self):
        self.vehicles = load_detector('vehicles', 'yolov8n.pt')
        self.plates = load_detector('plates', hf_hub_download(
            repo_id='Koushim/yolov8-license-plate-detection',
            filename='best.pt',
            revision='9aaa5cd490abe0c165882ba87f4f62658ab54d01',  # pinned version
        ))
        # YOLO models are not thread-safe
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=2)

    def warm_up(self):
        """The first run is many times slower than the rest; get it over with."""
        blank = np.zeros((2160, 3840, 3), np.uint8)
        car = np.zeros((300, 400, 3), np.uint8)
        with self.lock:
            self.vehicles(blank, imgsz=VEHICLE_SIZE, verbose=False)
            self.plates(blank, verbose=False)
            self.plates([car] * 2, imgsz=PLATE_SEARCH_SIZE, verbose=False)
        plate_ocr.warm_up()


def pad_box(box, frame, x_margin=0.06, y_margin=0.12):
    """A plate box grown a little, so OCR sees the edge characters whole; clipped to the frame."""
    x1, y1, x2, y2 = box[:4]
    w, h = x2 - x1, y2 - y1
    height, width = frame.shape[:2]
    return (max(0, int(x1 - w * x_margin)), max(0, int(y1 - h * y_margin)),
            min(width, int(x2 + w * x_margin)), min(height, int(y2 + h * y_margin)))


def merge_boxes(boxes, overlap=0.4):
    """Drop duplicates of the same plate, found by both searches or in two overlapping vehicles."""
    kept = []
    for box in sorted(boxes, key=lambda b: -b[4]):
        if not kept or iou_batch(np.array([box[:4]]), np.array([k[:4] for k in kept]))[0].max() < overlap:
            kept.append(box)
    return kept


class Pipeline:
    """Processes one video. Create a new one per video or camera session."""

    def __init__(self, models, ocr_per_frame=None):
        """
        Args:
            models (Models): Shared detection models.
            ocr_per_frame (int): Limit on plates read per frame, to keep live views
                responsive. Vehicles whose plate is already settled are then skipped.
                None reads every plate in every frame.
        """
        self.models = models
        self.ocr_per_frame = ocr_per_frame
        # max_age: keep a track through a few missed detections instead of starting a new ID
        # iou_threshold: low, since live scans are a fraction of a second apart and highway
        # traffic moves far between them
        self.tracker = Sort(max_age=10, min_hits=2, iou_threshold=0.15)
        self.registry = VehicleRegistry()
        self.invalid_registry = VehicleRegistry()
        self.zone = None
        self.seen_tracks = set()

    def process(self, frame, now):
        """
        Args:
            frame (np.ndarray): BGR image.
            now (float): Position of the frame in the video, in seconds.

        Returns:
            tuple: (vehicles, plates), two lists of dicts describing this frame.
        """
        with self.models.lock:
            # The whole-frame plate search does not depend on the vehicles, so run it alongside
            plate_boxes = self.models.pool.submit(self._find_plate_boxes, frame) if self.zone is None else None
            vehicles = self._track_vehicles(frame)
            # The full-frame search overlaps the vehicle detector, but must finish
            # before reusing the same plate model for differently sized crops.
            whole_frame = plate_boxes.result() if plate_boxes else []
            eligible = {key: v for key, v in vehicles.items() if contains(v['box'], frame.shape, self.zone)}
            searched = self._search_vehicles(frame, eligible)
            plates = self._assign_plates(merge_boxes(whole_frame + searched), eligible)
            if self.zone is not None:
                plates = [p for p in plates if p['track_id'] is not None]
            self._read_plates(frame, plates, now)

        reading = {p['track_id'] for p in plates}
        self.seen_tracks.update(eligible)
        for vehicle in vehicles.values():
            known = self.registry.get(vehicle['track_id'])
            rejected = self.invalid_registry.get(vehicle['track_id'])
            if known and known.confirmed:
                vehicle['vehicle_id'] = known.id
                vehicle['plate'] = known.text
                vehicle['type'] = known.type or vehicle['type']
                self.invalid_registry.remove_track(vehicle['track_id'])
                rejected = None
            vehicle['scan_status'] = ('confirmed' if vehicle['plate'] else
                                      'invalid' if rejected and rejected.confirmed else
                                      'scanning' if vehicle['track_id'] in reading or known else 'waiting')
            vehicle['invalid_plate'] = rejected.text if rejected and rejected.confirmed else None
        return list(vehicles.values()), plates

    def _track_vehicles(self, frame):
        # agnostic_nms: without it one vehicle can be returned as both a car and a truck
        boxes = self.models.vehicles(frame, imgsz=VEHICLE_SIZE, classes=list(VEHICLE_TYPES),
                                     agnostic_nms=True, iou=0.6, verbose=False)[0].boxes
        detections = boxes.data.cpu().numpy().reshape(-1, 6)
        self.detections = detections
        # SORT must be updated exactly once per frame, even with no detections
        tracks = self.tracker.update(detections[:, :5])

        vehicles = {}
        for *box, track_id in tracks.tolist():
            # SORT drops the class, so recover it from the best-overlapping detection
            overlap = iou_batch(np.array([box]), detections[:, :4])[0]
            detection = detections[int(np.argmax(overlap))]
            vehicles[int(track_id)] = {'track_id': int(track_id), 'box': box,
                                       'type': VEHICLE_TYPES[int(detection[5])],
                                       'score': float(detection[4]),
                                       'vehicle_id': None, 'plate': None}
        return vehicles

    def _find_plate_boxes(self, frame):
        return self.models.plates(frame, verbose=False)[0].boxes.data.tolist()

    def _search_vehicles(self, frame, vehicles):
        """Look for plates inside vehicles, cut from the full-resolution frame and enlarged.

        Uses this frame's detections rather than the tracks: at a few scans a second, fast
        highway traffic moves too far between scans for SORT to confirm a track in time.
        """
        settled = [v['box'] for v in vehicles.values()
                   if self.registry.get(v['track_id']) and self.registry.get(v['track_id']).settled]
        # A plate is at most about a third of its vehicle's width
        sources = self.detections if self.zone is None else [v['box'] for v in vehicles.values()]
        candidates = [d[:4] for d in sources if d[2] - d[0] >= 2.5 * MIN_PLATE_WIDTH]
        if settled and candidates:
            done = iou_batch(np.array(candidates), np.array(settled)).max(axis=1) > 0.5
            candidates = [box for box, skip in zip(candidates, done) if not skip]
        # Nearest (largest) first: their plates are the most legible
        candidates = sorted(candidates, key=lambda b: b[0] - b[2])[:PLATE_SEARCHES_PER_FRAME]
        if not candidates:
            return []
        areas = [pad_box(box, frame, 0.08, 0.08) for box in candidates]
        crops = [frame[y1:y2, x1:x2] for x1, y1, x2, y2 in areas]
        found = []
        for (x1, y1, _, _), result in zip(areas, self.models.plates(crops, imgsz=PLATE_SEARCH_SIZE, verbose=False)):
            for px1, py1, px2, py2, score, class_id in result.boxes.data.tolist():
                found.append([px1 + x1, py1 + y1, px2 + x1, py2 + y1, score, class_id])
        return found

    def _assign_plates(self, boxes, vehicles):
        tracks = [[*v['box'], v['track_id']] for v in vehicles.values()]
        plates, taken = [], set()
        for detection in sorted(boxes, key=lambda b: -b[4]):
            *box, score, _ = detection
            track_id = int(get_car(detection, tracks)[4])
            if track_id in taken:
                continue  # a vehicle has one plate; keep the most confident
            if track_id == -1:
                track_id = None
            else:
                taken.add(track_id)
                known = self.registry.get(track_id)
                if known:
                    known.types[vehicles[track_id]['type']] += vehicles[track_id]['score']
            plates.append({'track_id': track_id, 'box': box, 'score': score,
                           'vehicle': vehicles.get(track_id), 'text': None, 'text_score': None})
        return plates

    def _read_plates(self, frame, plates, now):
        visible = [p['track_id'] for p in plates if p['track_id'] is not None]
        self.registry.mark_side_by_side(visible)
        self.invalid_registry.mark_side_by_side(visible)

        queue = plates
        if self.ocr_per_frame is not None:
            def reads(plate):
                known = self.registry.get(plate['track_id'])
                return known.reads if known else 0

            queue = [p for p in plates
                     if not (self.registry.get(p['track_id']) and self.registry.get(p['track_id']).settled)]
            # Least-read first; among equals the largest plate, which is the most legible
            queue.sort(key=lambda p: (reads(p), -(p['box'][2] - p['box'][0])))
            queue = queue[:self.ocr_per_frame]

        queue = [p for p in queue if p['box'][2] - p['box'][0] >= MIN_PLATE_WIDTH]
        crops = []
        for plate in queue:
            x1, y1, x2, y2 = pad_box(plate['box'], frame)
            crops.append(frame[y1:y2, x1:x2])
        for plate, crop, (text, score) in zip(queue, crops, plate_ocr.read_plates(crops, include_invalid=True)):
            if text is None:
                continue
            valid = plate_formats.match(text)
            plate['text'], plate['text_score'] = valid, float(score)
            plate['invalid_text'] = text if valid is None else None
            plate['invalid'] = valid is None
            registry = self.registry if valid else self.invalid_registry
            record = registry.observe(plate['track_id'], valid or text, float(score), crop.copy(), now, visible)
            if plate['vehicle'] and not record.types:
                record.types[plate['vehicle']['type']] += plate['vehicle']['score']
