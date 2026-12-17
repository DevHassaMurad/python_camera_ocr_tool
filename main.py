"""Scan a whole video and write results.csv (every reading) and vehicles.csv (one row per vehicle)."""
import argparse

import cv2

from scripts.pipeline import Models, Pipeline
from scripts.util import write_csv, write_vehicles_csv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', default='./sample.mp4')
    parser.add_argument('--results', default='results.csv')
    parser.add_argument('--vehicles', default='vehicles.csv')
    args = parser.parse_args()

    pipeline = Pipeline(Models())
    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    results = {}
    frame_nmr = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        _, plates = pipeline.process(frame, frame_nmr / fps)
        results[frame_nmr] = {
            plate['track_id']: {'car': {'bbox': plate['vehicle']['box']},
                                'license_plate': {'bbox': plate['box'],
                                                  'text': plate['text'],
                                                  'bbox_score': plate['score'],
                                                  'text_score': plate['text_score']}}
            for plate in plates if plate['vehicle'] and plate['text']}
        frame_nmr += 1
    cap.release()

    write_csv(results, args.results)
    write_vehicles_csv({v.id: {'types': v.types, 'text': v.text}
                        for v in pipeline.registry.vehicles.values() if v.types and v.confirmed}, args.vehicles)


if __name__ == '__main__':
    main()
