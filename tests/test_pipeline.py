import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from scripts.pipeline import Pipeline
from scripts.util import get_car


class FullFrameScanningTests(unittest.TestCase):
    def test_full_frame_plate_search_finishes_before_reusing_model_for_crops(self):
        events = []
        models = SimpleNamespace(lock=threading.Lock(), pool=Mock())
        models.pool.submit.return_value.result.side_effect = lambda: events.append('whole') or []
        pipeline = Pipeline(models)
        pipeline._track_vehicles = Mock(return_value={})
        def crops(*args):
            self.assertEqual(events, ['whole'])
            events.append('crops')
            return []
        pipeline._search_vehicles = crops
        pipeline._read_plates = Mock()
        pipeline.process(np.zeros((200, 200, 3), dtype=np.uint8), 0)
        self.assertEqual(events, ['whole', 'crops'])

    def detector(self, detections):
        data = Mock()
        data.cpu.return_value.numpy.return_value = np.array(detections, dtype=float).reshape(-1, 6)
        return SimpleNamespace(boxes=SimpleNamespace(data=data))

    def test_vehicle_boxes_use_original_tracker_geometry(self):
        models = SimpleNamespace(vehicles=Mock(return_value=[self.detector([
            [20, 10, 100, 110, 0.95, 2], [110, 20, 190, 120, 0.9, 7]])]))
        pipeline = Pipeline(models)
        pipeline.tracker = Mock()
        pipeline.tracker.update.return_value = np.array([
            [0, 0, 80, 90, 17], [95, 0, 175, 100, 18]], dtype=float)
        vehicles = pipeline._track_vehicles(np.zeros((200, 200, 3), dtype=np.uint8))
        self.assertEqual(vehicles[17]['box'], [0, 0, 80, 90])
        self.assertEqual(vehicles[18]['box'], [95, 0, 175, 100])
        self.assertEqual(vehicles[18]['type'], 'truck')

    def test_new_vehicle_uses_original_track_confirmation(self):
        models = SimpleNamespace(vehicles=Mock(side_effect=[
            [self.detector([])], [self.detector([])], [self.detector([])],
            [self.detector([[20, 10, 100, 110, 0.95, 2]])],
            [self.detector([[20, 10, 100, 110, 0.95, 2]])],
            [self.detector([[20, 10, 100, 110, 0.95, 2]])]]))
        pipeline = Pipeline(models)
        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        for _ in range(3):
            self.assertEqual(pipeline._track_vehicles(frame), {})
        self.assertEqual(pipeline._track_vehicles(frame), {})
        self.assertEqual(pipeline._track_vehicles(frame), {})
        self.assertEqual(len(pipeline._track_vehicles(frame)), 1)

    def test_original_plate_ownership_uses_strict_containment(self):
        vehicles = [[0, 0, 100, 100, 1], [0, 0, 200, 200, 2]]
        self.assertEqual(get_car([1, 70, 30, 80, 0.9, 0], vehicles)[4], 1)
        self.assertEqual(get_car([82, 70, 102, 80, 0.9, 0], vehicles)[4], 2)
        self.assertEqual(get_car([95, 70, 125, 80, 0.9, 0], vehicles)[4], 2)
        self.assertEqual(get_car([95, 70, 125, 80, 0.9, 0], vehicles[:1])[4], -1)

    def test_full_frame_search_reads_vehicles_anywhere(self):
        models = SimpleNamespace(lock=threading.Lock(), pool=Mock())
        models.pool.submit.return_value.result.return_value = [
            [120, 20, 160, 35, 0.9, 0], [20, 80, 60, 95, 0.9, 0]]
        pipeline = Pipeline(models)
        vehicles = {
            1: {'track_id': 1, 'box': [110, 0, 190, 60], 'plate': None, 'type': 'car', 'score': 0.9},
            2: {'track_id': 2, 'box': [10, 0, 90, 120], 'plate': None, 'type': 'car', 'score': 0.9},
            3: {'track_id': 3, 'box': [0, 130, 90, 190], 'plate': None, 'type': 'car', 'score': 0.9},
        }
        pipeline._track_vehicles = Mock(return_value=vehicles)
        pipeline._search_vehicles = Mock(return_value=[])
        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        with patch('scripts.pipeline.plate_ocr.read_plates', return_value=[('AB12CDE', 0.95), (None, None)]):
            for now in range(2):
                _, plates = pipeline.process(frame, now)
                self.assertEqual({p['track_id'] for p in plates}, {1, 2})
                self.assertTrue(pipeline.registry.get(1).confirmed)
                self.assertIsNone(pipeline.registry.get(2))
        self.assertEqual(models.pool.submit.call_count, 2)
        self.assertEqual(len(Pipeline(models).registry.vehicles), 0)

    def test_vehicle_search_uses_raw_detections_before_tracks_are_confirmed(self):
        result = SimpleNamespace(boxes=SimpleNamespace(data=np.empty((0, 6))))
        models = SimpleNamespace(plates=Mock(return_value=[result, result]))
        pipeline = Pipeline(models)
        pipeline.detections = np.array([[10, 0, 90, 50, 0.9, 2], [110, 0, 190, 120, 0.9, 2]])
        found = pipeline._search_vehicles(np.zeros((200, 200, 3), dtype=np.uint8), {})
        self.assertEqual(found, [])
        self.assertEqual(len(models.plates.call_args.args[0]), 2)
