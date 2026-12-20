# python_camera_ocr_tool

Detects vehicles, tracks them and reads their number plates, in the formats you choose (UK
`AB12 CDE`, Pakistan `LEA-1234`, India, UAE, and others, or your own).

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

### Database and sign-in

Accounts and settings are kept in MySQL (5.7 or 8). Create a database and a user for the scanner:

```sql
CREATE DATABASE plate_scanner CHARACTER SET utf8mb4;
CREATE USER 'plates'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON plate_scanner.* TO 'plates'@'localhost';
```

Copy `.env.example` to `.env` and set `DATABASE_URL`, e.g.
`mysql+pymysql://plates:choose-a-password@localhost:3306/plate_scanner`. The tables are created on
the first start. If MySQL can't be reached, the server keeps retrying every 10 seconds and the page
explains what's wrong.

On the first visit, **onboarding** asks for the administrator account and the number plate
formats. After that everyone signs in. Administrators can change the formats and manage users
under **Settings** (the gear at the top right); operators can scan, review, export and change
their own password.

How sign-in works:

- The password is hashed with Argon2. Five failed attempts lock that name for 15 minutes.
- Signing in sets two httpOnly, SameSite=Strict cookies. One is a JWT access token
  (`ACCESS_TOKEN_MINUTES`, 30 by default). The other is a refresh token (`REFRESH_TOKEN_DAYS`, 7),
  stored in the database only as a hash. The page renews the access token every 10 minutes while
  it's open.
- Each refresh replaces the refresh token. If an old one is presented again (a stolen copy), all of
  that user's sessions end.
- Changing a password or role, or deleting a user, signs them out everywhere at once.
- Every API call, video and scanner connection needs a signed-in user. Changes also need the page's
  own `Origin` header.
- The JWT signing key is `JWT_SECRET` in `.env`; without one, a key is made on the first start
  and kept in `.jwt_secret`. Keep `.env` and `.jwt_secret` private; both are git-ignored.
- To open the scanner to other computers, set `HOST=0.0.0.0` and serve it over HTTPS, for
  example behind a reverse proxy. Then set `COOKIE_SECURE=true` and `ALLOWED_ORIGINS`.

### Password reset

**Forgot password?** on the sign-in page emails a 6-digit code and a reset link to the account's
address. The code goes into six boxes (typing moves on, pasting fills them all); the link skips that
step. Either works once and expires after 15 minutes. Then you choose a new password, which signs
out every other session and signs you in.

Limits:
- Five wrong codes cancel the code.
- Three requests per email (and per address) in 15 minutes.
- Asking for a new code cancels the previous one.
- The reply is the same whether the email has an account or not, so nobody can find out who has one.
- Codes are stored only as keyed hashes.

To send real emails, set `SMTP_HOST` and the other mail settings in `.env` (see `.env.example`;
Gmail needs an App Password). Without them, emails are saved as `.eml` files in `mail_outbox/`.
Open one to see the code, which is enough when everything runs on one PC.

### Number plate formats

A format is a template: `A` is a letter, `9` a digit and `?` either. Spaces and dashes only change
how the plate is shown, e.g. `AA99 AAA` (UK) or `AAA-9999` (Pakistan). Readings are corrected
position by position (`0`→`O` where a letter belongs, `S`→`5` where a digit belongs). Readings
that fit no format are ignored, unless **Also accept plates in other formats** is on. The live
OCR, the vehicle records, the AI verification prompt and the manual review all use the chosen
formats.

## Live scanner UI

```
python server.py
```

Open http://localhost:8000. Put video files (`.mp4`, `.mov`, `.mkv`, `.avi`) in `videos/`;
they appear in the sidebar. On first start the server makes a small 720p playback copy of each
video in `cache/previews/` (a few minutes per 4K video). Until a copy is ready, the browser plays the original.
Scanning always reads the full-size original.

The screen grid:

- Set the number of screens (1–16) in the sidebar. The grid adapts, for example 6 screens make 3 × 2.
- Each screen has its own source: any video or any camera. Click a screen to start it, click again to pause.
- Each screen has its own **Gray** (scan in grayscale) and **Report** (include its plates in the report) toggles
  and its own playback speed. Screens share the CPU, so more screens means fewer scans per screen; slower speeds catch more plates.
- **Start all** and **Stop all** control every screen. **Spread over screens** gives each idle screen a video, in order.
- Expand a screen to full size with its ⤢ button; Esc returns to the grid.

Each screen's ☀ button opens picture adjustments: brightness, contrast, shadows, highlights and
**Auto light** (local contrast), with presets for bright sun, shade, dusk and haze. They change the
frames the scanner reads, not only the view. Leave a screen on **Normal** unless its light needs help:
a preset for the wrong light lowers accuracy.

### Shifts and automatic CSV reports

For cameras that run all day, the **Shift** panel saves a report at each shift end. Set the end times
(06:00, 14:00 and 22:00 by default) and keep **Auto-save** on. At each end time the plates read during
the shift, from screens with Report on, are saved as `exports/shift_<start>_to_<end>.csv`. The list
then starts empty for the next shift. **At shift end** chooses whether scanning carries on (the camera
keeps running) or every screen stops. **End shift now** does the same immediately.

Camera rows include the date and time each vehicle was first and last seen. The page does the
scheduling, so keep it open. In a background tab the check runs about once a minute. Exclude
`localhost` from the browser's memory saver, so the tab isn't put to sleep.

### How distant plates are read

Highway cameras see plates only 50–100 px wide in a 4K frame. The scanner:

1. finds vehicles at 1280 px (instead of the detector's usual 640 px);
2. searches for plates inside each vehicle, cut from the full-resolution frame and enlarged,
   which finds plates a whole-frame search misses entirely;
3. reads them with `fast-plate-ocr` (`cct-xs-v2-global-model`), a recognizer trained on number
   plates: about three times as many plates as EasyOCR, at ~8 ms a plate;
4. votes over all readings of a vehicle, character by character.

Plates narrower than about 35 px, or blurred by motion, stay unreadable; aim or zoom the
camera so plates are at least 50 px wide.

The right-hand **Plates** tab lists the plates from screens with Report on. **Download CSV** includes
the screen and the video or camera for each plate.

### Local vision verification

The scanner keeps a snapshot for each unresolved plate in browser memory.
When a better crop appears it replaces the earlier one. After the scan,
OCR readings below 50% confidence also appear for review. Starting a new
scan or refreshing clears the snapshots.

After a screen's video ends or you press Stop, open the sidebar's **Review** tab and select **Verify with AI** to send only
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
