"""On-demand local llama.cpp server for the cached LFM3 vision model."""
import atexit
import base64
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

import cv2


def find_model():
    hub = Path(os.getenv('HF_HUB_CACHE', Path(os.getenv('HF_HOME', Path.home() / '.cache/huggingface')) / 'hub'))
    snapshots = hub / 'models--ggml-org--LFM3-Omni-2B-GGUF' / 'snapshots'
    for model in snapshots.glob('*/LFM3-Omni-2B-Q8_0.gguf'):
        projector = model.with_name('mmproj-' + model.name)
        if model.is_file() and projector.is_file():
            return model, projector
    return None


class LocalVision:
    """Called serially under the verification endpoint's lock."""

    def __init__(self):
        self.exe = shutil.which('llama')
        self.files = find_model()
        self.process = None
        atexit.register(self.close)

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)
        self.process = None

    def start(self):
        if self.process and self.process.poll() is None:
            return
        if not self.exe or not self.files:
            raise RuntimeError('Local llama.cpp executable or LFM3 vision weights missing')
        model, projector = self.files
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.process = subprocess.Popen(
            [self.exe, 'serve', '--host', '127.0.0.1', '--port', str(self.port),
             '-m', str(model), '--mmproj', str(projector), '-ngl', '99', '-c', '2048',
             '-np', '1', '--alias', 'plate-vision', '--offline', '--no-webui',
             '--sleep-idle-seconds', '120'],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + 120
        while self.process.poll() is None and time.monotonic() < deadline:
            client = HTTPConnection('127.0.0.1', self.port, timeout=1)
            try:
                client.request('GET', '/health')
                if client.getresponse().status == 200:
                    return
            except OSError:
                pass
            finally:
                client.close()
            time.sleep(0.25)
        self.close()
        raise RuntimeError('Local llama.cpp failed to start')

    def read(self, gray, prompt):
        self.start()
        image = base64.b64encode(cv2.imencode('.png', gray)[1]).decode('ascii')
        content = [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + image}},
                   {'type': 'text', 'text': prompt}]
        request = {'model': 'plate-vision', 'temperature': 0, 'max_tokens': 18,
                   'messages': [{'role': 'user', 'content': content}]}
        client = HTTPConnection('127.0.0.1', self.port, timeout=120)
        try:
            client.request('POST', '/v1/chat/completions', json.dumps(request),
                           {'Content-Type': 'application/json'})
            response = client.getresponse()
            if response.status != 200:
                raise RuntimeError(f'llama.cpp HTTP {response.status}')
            return json.load(response)['choices'][0]['message']['content']
        finally:
            client.close()
