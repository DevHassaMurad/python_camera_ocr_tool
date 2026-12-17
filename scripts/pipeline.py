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

from scripts.preprocessing import prepare_for_ocr
from scripts.registry import VehicleRegistry
from scripts.util import get_car, read_license_plate
from sort.sort import Sort, iou_batch

# COCO class IDs of the vehicles we care about
VEHICLE_TYPES = {2: 'car', 3: 'motorcycle', 5: 'bus', 7: 'truck'}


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
        with self.lock:
            self.vehicles(blank, verbose=False)
            self.plates(blank, verbose=False)
        sign = np.full((60, 260), 255, np.uint8)
        cv2.putText(sign, 'AB12CDE', (10, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 0, 4)
        read_license_plate(sign)


def read_plate_crop(crop):
    """Read a detected plate under varying exposure, for both cameras and videos."""
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 64, 255, cv2.THRESH_BINARY)
    if not 0.1 < binary.mean() / 255 < 0.97:
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    text, score = read_license_plate(binary)
    if text is not None:
        return text, score

    # A dark border or glare can leave a plausible-looking mask with missing strokes.
    # Estimate the cutoff per plate and read the entire line, even if EasyOCR's
    # text detector would split the registration into separate words.
    return read_license_plate(prepare_for_ocr(gray), whole_line=True)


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
        self.tracker = Sort(max_age=10, min_hits=2)
        self.registry = VehicleRegistry()

    def process(self, frame, now):
        """
        Args:
            frame (np.ndarray): BGR image.
            now (float): Position of the frame in the video, in seconds.

        Returns:
            tuple: (vehicles, plates), two lists of dicts describing this frame.
        """
        with self.models.lock:
            # The two detectors are independent, so run them side by side
            plate_boxes = self.models.pool.submit(self._find_plate_boxes, frame)
            vehicles = self._track_vehicles(frame)
            plates = self._assign_plates(plate_boxes.result(), vehicles)
            self._read_plates(frame, plates, now)

        for vehicle in vehicles.values():
            known = self.registry.get(vehicle['track_id'])
            if known and known.confirmed:
                vehicle['vehicle_id'] = known.id
                vehicle['plate'] = known.text
                vehicle['type'] = known.type or vehicle['type']
        return list(vehicles.values()), plates

    def _track_vehicles(self, frame):
        # agnostic_nms: without it one vehicle can be returned as both a car and a truck
        boxes = self.models.vehicles(frame, classes=list(VEHICLE_TYPES), agnostic_nms=True,
                                     iou=0.6, verbose=False)[0].boxes
        detections = boxes.data.cpu().numpy().reshape(-1, 6)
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

        def read(plate):
            x1, y1, x2, y2 = (max(0, int(v)) for v in plate['box'])
            crop = frame[y1:y2, x1:x2]
            return (crop, *read_plate_crop(crop)) if crop.size else (None, None, None)

        for plate, (crop, text, score) in zip(queue, self.models.pool.map(read, queue)):
            if text is None:
                continue
            plate['text'], plate['text_score'] = text, float(score)
            record = self.registry.observe(plate['track_id'], text, float(score), crop.copy(), now, visible)
            if plate['vehicle'] and not record.types:
                record.types[plate['vehicle']['type']] += plate['vehicle']['score']
