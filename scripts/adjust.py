"""Per-screen picture adjustments for difficult light: strong sun, shade, dusk.

Applied to each frame before scanning. frontend/src/adjust.js draws the same curve on screen,
so keep the two tone() functions identical.
"""
import cv2
import numpy as np

NEUTRAL = {'brightness': 0.0, 'contrast': 0.0, 'shadows': 0.0, 'highlights': 0.0, 'auto': False}


def tone(x, brightness=0.0, contrast=0.0, shadows=0.0, highlights=0.0):
    """Map intensities x in [0, 1]. Every setting runs from -1 to 1; 0 leaves the picture as it is.

    shadows > 0 lifts dark areas (shade, dusk); highlights < 0 pulls back bright areas (sun glare).
    """
    x = np.asarray(x, dtype=np.float64)
    y = x + shadows * 1.5 * x * (1 - x) ** 2 + highlights * 1.5 * x ** 2 * (1 - x) + brightness * 0.4
    y = (y - 0.5) * (1 + contrast) + 0.5
    return np.clip(y, 0, 1)


def clean(settings):
    """Settings from the browser, checked and limited to their ranges."""
    result = dict(NEUTRAL)
    for key in ('brightness', 'contrast', 'shadows', 'highlights'):
        try:
            result[key] = float(np.clip(float(settings.get(key, 0)), -1, 1))
        except (TypeError, ValueError):
            pass
    result['auto'] = bool(settings.get('auto', False))
    return result


class Adjuster:
    def __init__(self):
        self.settings = dict(NEUTRAL)
        self.lut = None
        self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

    def set(self, settings):
        self.settings = clean(settings)
        curve = {k: v for k, v in self.settings.items() if k != 'auto'}
        self.lut = None if not any(curve.values()) else \
            np.round(tone(np.linspace(0, 1, 256), **curve) * 255).astype(np.uint8)

    def apply(self, frame):
        if self.settings['auto']:
            # Local contrast: evens out a bright sky beside a shaded road, without touching colour
            lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
            lab[..., 0] = self.clahe.apply(lab[..., 0])
            frame = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
        if self.lut is not None:
            frame = cv2.LUT(frame, self.lut)
        return frame
