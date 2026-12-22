import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from scripts import plate_formats
from scripts.pipeline import Pipeline
from scripts.scan_zone import DEFAULT_ZONE, contains, validate_zone


class ScanModesTests(unittest.TestCase):
    def setUp(self):
        settings = plate_formats.active()
        plate_formats.set_active(plate_formats.DEFAULT)
        self.addCleanup(plate_formats.set_active, settings)
        self.frame = np.zeros((200, 200, 3), dtype=np.uint8)
        self.models = SimpleNamespace(lock=threading.Lock(), pool=Mock())
        self.models.pool.submit.return_value.result.return_value = [[120, 20, 160, 35, 0.9, 0]]
        self.pipeline = Pipeline(self.models, ocr_per_frame=12)
        self.vehicle = {'track_id': 1, 'box': [110, 0, 190, 60], 'plate': None, 'type': 'car', 'score': 0.9}
        self.pipeline._track_vehicles = Mock(return_value={1: self.vehicle})
        self.pipeline._search_vehicles = Mock(return_value=[])

    def test_zone_validation_and_bottom_center_trigger(self):
        self.assertIsNone(validate_zone(None))
        self.assertEqual(validate_zone(list(DEFAULT_ZONE)), DEFAULT_ZONE)
        self.assertTrue(contains([20, 10, 60, 50], (100, 100), DEFAULT_ZONE))
        self.assertFalse(contains([20, 10, 60, 40], (100, 100), DEFAULT_ZONE))
        for zone in [[0, 1], [0, 0, 0, 1], [-1, 0, 1, 1], [0, 0, float('nan'), 1], [False, 0, 1, 1]]:
            with self.subTest(zone=zone), self.assertRaises(ValueError):
                validate_zone(zone)

    def test_mode_switch_gates_whole_frame_search_and_vehicle_candidates(self):
        with patch('scripts.pipeline.plate_ocr.read_plates', return_value=[]) as read:
            self.pipeline.zone = DEFAULT_ZONE
            _, plates = self.pipeline.process(self.frame, 0)
            self.assertEqual(plates, [])
            self.assertEqual(self.pipeline._search_vehicles.call_args.args[1], {})
            self.models.pool.submit.assert_not_called()
            self.assertEqual(len(self.pipeline.seen_tracks), 0)
        self.pipeline.zone = None
        with patch('scripts.pipeline.plate_ocr.read_plates', return_value=[('AB12CDE', 0.99)]):
            _, plates = self.pipeline.process(self.frame, 1)
            self.assertEqual(len(plates), 1)
            self.models.pool.submit.assert_called_once()
            self.assertEqual(len(self.pipeline.seen_tracks), 1)

    def test_invalid_plate_never_enters_valid_registry_or_batch_export(self):
        with patch('scripts.pipeline.plate_ocr.read_plates', return_value=[('12345678', 0.95)]):
            for now in range(2):
                _, plates = self.pipeline.process(self.frame, now)
                self.assertIsNone(plates[0]['text'])
                self.assertEqual(plates[0]['invalid_text'], '12345678')
                self.assertEqual(self.pipeline.registry.drain()[0], [])
            rejected = self.pipeline.invalid_registry.drain()[0]
            self.assertEqual([v.text for v in rejected], ['12345678'])
            self.assertEqual(self.vehicle['scan_status'], 'invalid')

        # A later reliable reading can resolve a misread on this same track.
        with patch('scripts.pipeline.plate_ocr.read_plates', return_value=[('AB12CDE', 0.95)]):
            self.pipeline.process(self.frame, 2)
            self.pipeline.process(self.frame, 3)
        self.assertIsNone(self.pipeline.invalid_registry.get(1))
        self.assertEqual(self.pipeline.invalid_registry.drain()[1], [rejected[0].id])
        self.assertEqual(self.vehicle['scan_status'], 'confirmed')

    def test_allow_any_routes_other_formats_to_valid_results(self):
        plate_formats.set_active({'templates': ['AA99 AAA'], 'allow_any': True})
        with patch('scripts.pipeline.plate_ocr.read_plates', return_value=[('12345678', 0.99)]):
            self.pipeline.process(self.frame, 0)
        self.assertTrue(self.pipeline.registry.get(1).confirmed)
        self.assertEqual(self.pipeline.invalid_registry.drain()[0], [])
