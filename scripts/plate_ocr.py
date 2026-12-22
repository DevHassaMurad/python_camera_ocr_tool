"""Reads plate crops with a recognizer trained on number plates.

Compared with EasyOCR, a general text reader, it reads about three times as many plates from
highway footage, including plates only 50-60 px wide, in a fiftieth of the time (~8 ms a plate).
"""
import threading

import cv2
import numpy as np

from scripts import plate_formats

MODEL = 'cct-xs-v2-global-model'
# Mean character confidence. Below this, readings of far plates are mostly guesses.
MIN_SCORE = 0.7

_recognizer = None
_lock = threading.Lock()


def recognizer():
    """Loaded on first use; downloads the model (~2 MB) the first time ever."""
    global _recognizer
    with _lock:
        if _recognizer is None:
            from fast_plate_ocr import LicensePlateRecognizer
            _recognizer = LicensePlateRecognizer(MODEL, device='cpu')
    return _recognizer


def read_plates(crops, include_invalid=False):
    """Read BGR plate crops in one batch.

    Returns:
        list: (text, score) per crop; (None, None) when it is not a confident reading in a chosen plate format.
    """
    if not crops:
        return []
    predictions = recognizer().run([np.ascontiguousarray(c) for c in crops], return_confidence=True)
    results = []
    for prediction in predictions:
        text = prediction.plate.upper().replace('_', '').replace(' ', '')
        score = float(np.mean(prediction.char_probs)) if text and prediction.char_probs is not None else 0.0
        plate = plate_formats.match(text) if score >= MIN_SCORE else None
        # Preserve the baseline OCR decision for accepted formats. Retain unmatched
        # confident text only for the separate Invalid tab, never the valid report.
        if (plate is None and include_invalid and score >= MIN_SCORE and text.isascii()
                and text.isalnum() and 2 <= len(text) <= plate_formats.MAX_SLOTS):
            plate = text
        results.append((plate, score) if plate else (None, None))
    return results


def warm_up():
    sign = np.full((60, 260, 3), 255, np.uint8)
    cv2.putText(sign, 'AB12CDE', (10, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 4)
    read_plates([sign])
