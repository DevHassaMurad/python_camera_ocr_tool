from io import BytesIO
import json
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from scripts import vision
from scripts.captures import Captures
from scripts.registry import VehicleRegistry


@patch.object(vision, 'MODEL', 'local-test')
class VisionTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((48, 200, 3), np.uint8)
        self.face = self.frame[6:42, 20:180]
        self.face[:] = 210
        cv2.putText(self.face, 'AB12CDE', (6, 28), cv2.FONT_HERSHEY_SIMPLEX, 1, (10, 10, 10), 2)
        self.registry = VehicleRegistry()
        self.captures = Captures()
        self.plates = [{'track_id': 8, 'vehicle': None, 'score': 0.8, 'box': [20, 6, 180, 42]}]

    def update(self):
        return self.captures.update(self.registry, self.plates, self.frame, 1)

    @patch.object(vision.LOCAL, 'read', return_value='ABO2 CDE')
    @patch.object(vision, 'ollama_read')
    def test_local_vision_uses_grayscale_and_validates_answer(self, fallback, read):
        with patch.object(vision, 'MODEL', 'lfm3'):
            self.assertEqual(vision.transcribe(self.face), 'AB02CDE')
            self.assertEqual(read.call_args.args[0].shape, self.face.shape[:2])
            read.return_value = 'UNKNOWN'
            self.assertEqual(vision.transcribe(self.face), 'unreadable')
        fallback.assert_not_called()

    @patch.object(vision.LOCAL, 'read', side_effect=ConnectionError())
    @patch.object(vision, 'ollama_read', return_value='AB12CDE')
    def test_local_service_error_falls_back_to_ollama(self, fallback, read):
        with patch.object(vision, 'MODEL', 'lfm3'), self.assertLogs(level='WARNING'):
            self.assertEqual(vision.transcribe(self.face), 'AB12CDE')
        fallback.assert_called_once()

    @patch.object(vision, 'HTTPConnection')
    def test_only_a_complete_registration_is_accepted(self, connection):
        for answer, expected in [('ab12 cde', 'AB12CDE'), ('UNKNOWN', 'unreadable'),
                                 ('maybe AB12CDE', 'unreadable'), ('AB12345', 'unreadable')]:
            response = BytesIO(json.dumps({'message': {'content': json.dumps({'plate': answer})}}).encode())
            response.status = 200
            connection.return_value.getresponse.return_value = response
            self.assertEqual(vision.transcribe(self.frame), expected)

    @patch.object(vision, 'transcribe')
    def test_scan_captures_without_model_and_removes_confirmed(self, model):
        self.assertTrue(self.update()[8]['crop'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(self.update(), {})
        self.registry.observe(8, 'AB12CDE', 0.2, self.frame, 1)
        self.assertEqual(self.update(), {})
        self.registry.observe(8, 'AB12CDE', 0.95, self.frame, 2)
        self.assertEqual(self.update(), {8: None})
        model.assert_not_called()

    @patch.object(vision, 'HTTPConnection')
    def test_qwen_reads_final_json_and_corrects_only_digit_positions(self, connection):
        response = BytesIO(json.dumps({'response': '{"plate":"ROO2FOO"}'}).encode())
        response.status = 200
        connection.return_value.getresponse.return_value = response
        with patch.object(vision, 'MODEL', 'qwen3-vl:2b'):
            self.assertEqual(vision.transcribe(self.face), 'RO02FOO')
        self.assertEqual(connection.return_value.request.call_args.args[1], '/api/generate')

    def test_better_frame_and_untracked_plate(self):
        original = self.face.copy()
        self.face[:] = cv2.GaussianBlur(original, (7, 7), 2)
        self.plates[0]['track_id'] = None
        first = self.update()[-1]
        self.assertEqual(self.update(), {})
        self.plates[0]['track_id'] = 8
        self.assertEqual(self.update(), {})
        self.face[:] = original
        self.assertNotEqual(first['crop'], self.update()[-1]['crop'])
        self.registry.observe(8, 'AB12CDE', 0.95, self.frame, 2)
        self.assertEqual(self.update(), {-1: None})

    def test_ignore_badge_blank_and_partial_text(self):
        self.face[:] = 210
        self.assertEqual(self.update(), {})
        cv2.rectangle(self.face, (60, 4), (100, 32), (0, 0, 0), -1)
        self.assertEqual(self.update(), {})
        self.face[:] = 210
        cv2.putText(self.face, 'AB12', (6, 28), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
        self.assertEqual(self.update(), {})

    def test_gap_does_not_create_another_snapshot(self):
        self.plates[0]['track_id'] = None
        self.assertIn(-1, self.update())
        self.captures.update(self.registry, [], self.frame, 1.2)
        self.assertEqual(self.captures.update(self.registry, self.plates, self.frame, 1.4), {})

    def test_confirmed_invalid_plate_leaves_unread_review_queue(self):
        self.assertIn(8, self.update())
        rejected = VehicleRegistry()
        rejected.observe(8, '12345678', 0.99, self.frame, 1)
        changes = self.captures.update(self.registry, self.plates, self.frame, 2, invalid_registry=rejected)
        self.assertEqual(changes, {8: None})
        self.assertEqual(self.captures.update(self.registry, self.plates, self.frame, 3, invalid_registry=rejected), {})
