"""Makes a small copy of a video for the browser to play.

Playing a 4K original next to the scanner, which decodes it too, starves the scanner.
"""
from fractions import Fraction
from pathlib import Path

import av
import cv2

PREVIEW_WIDTH = 1280


def make_preview(source, target, max_frames=None):
    """Write a 720p H.264 copy of a video, with the same frames and timing."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name('partial_' + target.name)

    cap = cv2.VideoCapture(str(source), cv2.CAP_FFMPEG,
                           [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY])
    fps = Fraction(cap.get(cv2.CAP_PROP_FPS) or 30).limit_denominator(1001)
    width, height = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    scale = PREVIEW_WIDTH / max(width, height)  # the long side, so portrait videos stay small too
    size = (round(width * scale / 2) * 2, round(height * scale / 2) * 2)  # H.264 needs even sizes

    with av.open(str(partial), 'w', options={'movflags': 'faststart'}) as output:
        stream = output.add_stream('libx264', rate=fps, options={'preset': 'veryfast', 'crf': '23'})
        stream.width, stream.height = size
        stream.pix_fmt = 'yuv420p'
        count = 0
        while count != max_frames:
            ret, frame = cap.read()
            if not ret:
                break
            small = cv2.resize(frame, size, interpolation=cv2.INTER_LINEAR)
            output.mux(stream.encode(av.VideoFrame.from_ndarray(small, format='bgr24')))
            count += 1
        output.mux(stream.encode())
    cap.release()
    partial.replace(target)
