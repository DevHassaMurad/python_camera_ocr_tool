"""Optional normalized scan area. None keeps the original full-frame behavior."""
import math

DEFAULT_ZONE = (0.15, 0.45, 0.85, 0.9)


def validate_zone(value):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError('Zone needs four coordinates.')
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise ValueError('Zone coordinates must be finite numbers.')
    x1, y1, x2, y2 = value
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        raise ValueError('Zone must be within the frame and have positive size.')
    return tuple(value)


def contains(box, shape, zone):
    if zone is None:
        return True
    height, width = shape[:2]
    x, y = (box[0] + box[2]) / (2 * width), box[3] / height
    return zone[0] <= x <= zone[2] and zone[1] <= y <= zone[3]
