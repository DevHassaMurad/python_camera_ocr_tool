"""Plate enhancement shared by OCR and on-demand image review."""
import cv2
import numpy as np


def prepare_for_ocr(gray):
    """Isolate a light plate face and enhance the lettering without losing faint strokes."""
    height, width = gray.shape
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    _, _, regions, _ = cv2.connectedComponentsWithStats(mask)
    if len(regions) > 1:
        x, y, w, h, _ = max(regions[1:], key=lambda region: region[cv2.CC_STAT_AREA])
        # Ignore isolated reflections. Only trim a rim on a broad, plate-sized region.
        if w >= 0.7 * width and h >= 0.45 * height and w >= 2 * h:
            margin = round(h * 0.12)
            gray = gray[y + margin:y + h - margin, x + 2 * margin:x + w - 2 * margin]

    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contrast = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
    enhanced = cv2.addWeighted(contrast, 0.65, binary, 0.35, 0)
    # Separate the end characters from the crop edge and widen narrow strokes.
    padded = cv2.copyMakeBorder(enhanced, 2, 2, 5, 5, cv2.BORDER_CONSTANT, value=255)
    return cv2.resize(padded, None, fx=1.15, fy=1)
