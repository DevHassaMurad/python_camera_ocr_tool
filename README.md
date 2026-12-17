# python_camera_ocr_tool

Detects vehicles, tracks them and reads their number plates (UK format, `AB12 CDE`).

## Setup

From the project root, fetch the pinned SORT tracker dependency.

```sh
git submodule update --init --recursive
```

Use the root `requirements.txt` for the scanner and tracker. Place
`yolov8n.pt` in the project root for the vehicle detector. For sample playback,
also provide a local `sample.mp4`. Model weights and recordings are excluded from Git.

Use 64-bit Python 3.14 on Windows. The pinned pandas 3.0.3 has no Windows
wheel for Python 3.15, so pip may try to compile it and report a missing
`vswhere.exe`. For a first-time setup in PowerShell with Python 3.14 installed, run

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Activate the environment in each new terminal before running the Python commands below.

```
pip install -r requirements.txt
cd frontend
npm install
npm run build
cd ..
```

## Live scanner UI

```
python server.py
```

Open http://localhost:8000, then play the sample video or start a camera. The first start takes a
few minutes: it converts the models for faster scanning and makes a small copy of the sample video.

Stop a scan to download its results as CSV.

### Local vision verification

The scanner keeps a snapshot for each unresolved plate in browser memory.
When a better crop appears it replaces the earlier one. After the scan,
OCR readings below 50% confidence also appear for review. Starting a new
scan or refreshing clears the snapshots.

After a video ends or you press Stop, select **Verify with AI** to send only
unread and low-confidence crops to the local vision model. Compare the snapshot
with the OCR reading and AI suggestion. Use **Keep OCR**, **Accept AI** or
**Use AI** to choose a reading. Use **Edit** to enter a correction yourself.
If the AI returns no valid plate, the OCR result stays available.
CSV rows show the source as `ocr`, `ocr_confirmed`, `ai_reviewed` or `manual`.
Click a snapshot to download it before leaving the page.

Verification prefers LFM3-Omni 2B when the `llama` CLI and the Q8_0 model and
matching `mmproj` file from `ggml-org/LFM3-Omni-2B-GGUF` are in the local
Hugging Face cache. On the first review request, the backend starts a local
llama.cpp server with GPU offload. Allow time for the initial load. The model
sleeps after two minutes of inactivity. Video and camera scans use CPU detection
and OCR without calling the vision model.

If llama.cpp is unavailable, the backend tries Ollama on 127.0.0.1 port 11434.
For that fallback, start Ollama and run `ollama pull qwen3-vl:2b`.
Set `PLATE_VISION_MODEL` before starting the backend to select `lfm3` or
an installed Ollama vision model.

To work on the UI with hot reload, keep `server.py` running, run `npm run dev` in `frontend/`
and open http://localhost:5173.

## Scan a video to CSV

```
python main.py --video sample.mp4
```

Writes `results.csv` (every reading) and `vehicles.csv` (one row per vehicle).
