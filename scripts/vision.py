"""Independent, local plate transcription for manual review."""
import base64
from http.client import HTTPConnection
import json
import logging
import os
import re

import cv2

from scripts import plate_formats
from scripts.preprocessing import prepare_for_ocr
from scripts.llama_vision import LocalVision

LOCAL = LocalVision()
MODEL = os.getenv('PLATE_VISION_MODEL', 'lfm3' if LOCAL.exe and LOCAL.files else 'qwen3-vl:2b')
GENERIC_PROMPT = ('Transcribe this number plate. Output only its letters and digits, without spaces. '
                  'If unclear output UNKNOWN. Do not guess.')


def transcribe(crop):
    # Send only the detected plate. Never include the OCR prediction in the prompt.
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    if MODEL == 'lfm3':
        try:
            return normalize(LOCAL.read(gray, prompt()))
        except (OSError, RuntimeError, ValueError, KeyError, IndexError) as exc:
            logging.warning('Local llama.cpp unavailable, trying Ollama: %s', exc)
    return ollama_read(gray, 'qwen3-vl:2b' if MODEL == 'lfm3' else MODEL)


def ollama_read(gray, model):
    gray = prepare_for_ocr(gray)
    image = cv2.resize(gray, (448, max(32, round(448 * gray.shape[0] / gray.shape[1]))),
                       interpolation=cv2.INTER_CUBIC)
    ok, png = cv2.imencode('.png', image)
    if not ok:
        return 'unreadable'
    request = {
        'model': model, 'stream': False, 'keep_alive': '10m',
        'think': False,
        'format': {'type': 'object', 'properties': {'plate': {'type': 'string'}}, 'required': ['plate']},
        'options': {'temperature': 0, 'num_predict': 2600, 'num_ctx': 4096, 'num_gpu': 99},
        'messages': [{
            'role': 'user',
            'content': prompt(),
            'images': [base64.b64encode(png).decode('ascii')],
        }],
    }
    endpoint = '/api/chat'
    if model == 'qwen3-vl:2b':
        # The Ollama thinking template can use the entire reply budget before
        # answering. Prefill an empty reasoning block for this specific model.
        endpoint = '/api/generate'
        message = request.pop('messages')[0]
        request.pop('think')
        request['raw'] = True
        request['images'] = message['images']
        request['prompt'] = ('<|im_start|>user\n[img-0]' + message['content'] +
                             '<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n')
        request['options']['num_predict'] = 64
    # Cold starts can queue behind another local model on an 8 GB GPU.
    client = HTTPConnection('127.0.0.1', 11434, timeout=300)
    try:
        client.request('POST', endpoint, json.dumps(request), {'Content-Type': 'application/json'})
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f'Ollama HTTP {response.status}')
        result = json.load(response)
        answer = result['response'] if request.get('raw') else result['message']['content']
    finally:
        client.close()
    try:
        answer = json.loads(answer)['plate']
    except (ValueError, TypeError, KeyError):
        return 'unreadable'
    return normalize(answer)


def prompt():
    """The question for the vision model, for the plate formats chosen in Settings."""
    settings = plate_formats.active()
    if not settings['templates']:
        return GENERIC_PROMPT
    shown = ' or '.join(settings['templates'])
    return (f'Transcribe this number plate. Its format is {shown}, where A is a letter and 9 a digit. '
            'Output only the letters and digits, without spaces. If unclear output UNKNOWN. Do not guess.')


def normalize(answer):
    if not isinstance(answer, str):
        return 'unreadable'
    text = ''.join(answer.upper().split())
    # A whole answer must be a plate: no extra words, and only O for 0 is corrected
    if not re.fullmatch(r'[A-Z0-9-]+', text):
        return 'unreadable'
    return plate_formats.match(text, strict=True) or 'unreadable'
