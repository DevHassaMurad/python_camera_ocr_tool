import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from scripts import plate_formats, plate_ocr
from scripts.registry import Vehicle


class OriginalOCRTests(unittest.TestCase):
    def setUp(self):
        settings = plate_formats.active()
        plate_formats.set_active(plate_formats.DEFAULT)
        self.addCleanup(plate_formats.set_active, settings)
        self.crop = np.full((30, 100, 3), 140, dtype=np.uint8)

    @patch.object(plate_ocr, 'recognizer')
    def test_original_single_pass_preserves_crop_and_mean_confidence(self, recognizer):
        probabilities = np.array([.99, .99, .99, .5, .99, .99, .99])
        recognizer.return_value.run.return_value = [SimpleNamespace(plate='AB12CDE', char_probs=probabilities)]
        text, score = plate_ocr.read_plates([self.crop])[0]
        self.assertEqual(text, 'AB12CDE')
        self.assertAlmostEqual(score, probabilities.mean())
        recognizer.return_value.run.assert_called_once()
        self.assertIs(recognizer.return_value.run.call_args.args[0][0], self.crop)
        self.assertEqual(recognizer.return_value.run.call_args.kwargs, {'return_confidence': True})

    @patch.object(plate_ocr, 'recognizer')
    def test_invalid_format_is_retained_only_in_separate_requested_results(self, recognizer):
        recognizer.return_value.run.return_value = [SimpleNamespace(plate='12345678', char_probs=np.full(8, .95))]
        self.assertEqual(plate_ocr.read_plates([self.crop]), [(None, None)])
        self.assertEqual(plate_ocr.read_plates([self.crop], include_invalid=True)[0][0], '12345678')
        recognizer.return_value.run.return_value[0].char_probs[:] = .6
        self.assertEqual(plate_ocr.read_plates([self.crop], include_invalid=True), [(None, None)])

    @patch.object(plate_ocr, 'recognizer')
    def test_original_format_correction_and_accept_any_option(self, recognizer):
        recognizer.return_value.run.return_value = [SimpleNamespace(plate='ABO2CDE', char_probs=np.full(7, .95))]
        text, score = plate_ocr.read_plates([self.crop])[0]
        self.assertEqual(text, 'AB02CDE')
        self.assertAlmostEqual(score, .95)
        plate_formats.set_active({'templates': ['AA99 AAA'], 'allow_any': True})
        recognizer.return_value.run.return_value = [SimpleNamespace(plate='12345678', char_probs=np.full(8, .95))]
        self.assertEqual(plate_ocr.read_plates([self.crop])[0][0], '12345678')

    @patch.object(plate_ocr, 'recognizer')
    def test_empty_batch_does_not_load_model(self, recognizer):
        self.assertEqual(plate_ocr.read_plates([]), [])
        recognizer.assert_not_called()

    def test_original_confirmation_and_settling_thresholds(self):
        crop = np.zeros((20, 80, 3), dtype=np.uint8)
        vehicle = Vehicle(1, 0)
        vehicle.add('AB12CDE', .95, crop, 0)
        self.assertTrue(vehicle.confirmed)
        self.assertFalse(vehicle.settled)
        weaker = Vehicle(2, 0)
        for index in range(8):
            weaker.add('AB12CDE', .75, crop, index)
            self.assertEqual(weaker.confirmed, index >= 2)
        self.assertTrue(weaker.settled)
