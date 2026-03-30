# KIMIBOT

A real-time color detection assistant for Windows. Captures a configurable screen region,
detects a target color in HSV space, and moves the mouse to the detected target.

> **Warning:** Using automated input tools may violate the Terms of Service of the games
> you play. Use responsibly and at your own risk.

---

## Requirements

- Windows 10 or 11 (x64)
- Python 3.9+ (only needed to build from source)
- Dependencies: `mss`, `numpy`, `opencv-python`, `pydirectinput`, `keyboard`, `pyinstaller`

---

## Quick Start (pre-built exe)

1. Download `Kimibot.exe` from the [Releases](../../releases) page.
2. Right-click → **Run as Administrator** (required for raw input injection).
3. Position the reticle over your target area, select a color preset, and click **ACTIVATE**.

---

## Build from Source

```bat
git clone https://github.com/jairfelipe123/KIMIBOT
cd KIMIBOT

python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

build.bat
```

The compiled executable lands at `dist\Kimibot.exe`.
`build.bat` handles venv activation, dependency install, and PyInstaller automatically.

### Manual build

```bat
python -m PyInstaller --clean --noconfirm Kimibot.spec
```

---

## Configuration

| Control | Description |
|---|---|
| **Scale** | Match your Windows display scale (100% = 1.0, 125% = 1.25, …) |
| **Target Color** | HSV preset for the enemy outline color |
| **Re-fire Delay** | Minimum time between actions (seconds) |
| **Tracking Strength** | Mouse movement multiplier toward detected target |
| **Detection Area** | Width/height of the scan crop centered on the reticle |
| **Reticle Type** | Visual style of the on-screen crosshair |
| **Action On Detect** | Key press, left click, or right click when target found |
| **Min / Max Contour Area** | Blob size gates for the contour filter (px²) |
| **Motion Filter ON** | Skip detections with no pixel change between frames |
| **Motion Threshold** | Per-pixel diff value to count as "changed" |
| **Min Motion Pixels** | Minimum changed pixels to confirm motion |
| **AI Person Validate** | Run ONNX inference to confirm target is a person (opt-in) |
| **AI Confidence** | Minimum YOLOv8 person-class score to accept a detection |

---

## Release Notes

### v2.0.0 — Detection Quality Update

This release replaces the raw centroid approach with a multi-stage filter pipeline
that dramatically reduces false positives from map decorations and UI elements.

#### Contour Filtering

The bot no longer acts on the center-of-mass of every matching pixel. Instead:

1. `cv2.findContours()` extracts individual blobs from the color mask.
2. Each blob is tested against a **minimum area** (default 30 px²) and **maximum area**
   (default 4 000 px²) — eliminating specks of noise and large UI panels.
3. The bounding rect **aspect ratio** (height ÷ width) must be between **0.8 and 4.5** —
   enemy character outlines are taller than wide; flat horizontal decorations are rejected.
4. The surviving blob **closest to the scan-region centre** is used as the target centroid,
   since that position is most likely under the active crosshair.

New sliders: **Min Contour Area** and **Max Contour Area**.

#### Frame Difference Motion Filter

A rolling single-frame buffer keeps the previous grayscale capture. Before acting on a
detection, `cv2.absdiff()` is computed inside the detected contour's bounding box only.
If fewer than **Min Motion Pixels** changed by more than **Motion Threshold**, the cycle
is skipped — static map art produces near-zero diff and cannot trigger the bot.

New controls: **Motion Filter ON** checkbox, **Motion Threshold** slider (pixel diff
cutoff, default 15), **Min Motion Pixels** slider (default 20).
First-frame edge case: the filter always allows action when no prior frame exists yet.

#### Exclusion Zones

A list of screen rectangles (in scan-region-relative coordinates) that are permanently
ignored. Any detected contour whose centroid falls inside a registered zone is discarded
before the motion check even runs.

To add a zone: click **+ Add Exclusion Zone**, then left-click on the false-positive
location on screen. A 20 × 20 px box is recorded around that point.
**Clear All** removes every registered zone.

The zone count is shown beneath the buttons and persists for the lifetime of the session.

#### Real-Time Debug Label

While the system is active, a label below the filter controls displays:

```
Contours: X | Filtered: Y | Motion: YES/NO | AI: PASS
```

The `AI` column reflects the last AI validation result:
`OFF` = disabled by user · `N/A` = no model loaded · `PASS/FAIL` = inference result ·
`DISABLED` = auto-disabled because inference exceeded the 8 ms budget.

Updated every 100 ms. Hidden when the bot is inactive.

---

### v2.1.0 — AI Validation Layer (Phase 2)

This release adds an **optional** AI person-detection layer between the motion filter
and the final mouse action. It is off by default and has no performance impact when
disabled — the Phase 1 pipeline is completely unchanged.

#### How It Works

After contour filtering and motion validation both pass, the bounding-box crop of the
candidate contour is passed through a YOLOv8n ONNX model. The model runs entirely
inside `cv2.dnn` — no new pip dependencies are required, OpenCV ships the DNN module.

1. The crop (however small) is resized to **128 × 128 px** — intentionally smaller than
   the standard 640 × 640 to keep inference under ~3 ms on a modern CPU.
2. `cv2.dnn.blobFromImage` normalises to \[0, 1\] and converts BGR → RGB.
3. The network's forward pass produces either the standard YOLOv8 output
   `[1, 84, N]` or the NMS-fused layout `[N, 6]` — both are parsed correctly.
4. If any proposal has COCO class 0 (person) score ≥ **AI Confidence** threshold
   (default 0.45), the detection is confirmed and the action fires.

#### Safety Guarantees

- **Fail-open:** any inference exception returns `True` so the pipeline is never
  silently blocked by a model error.
- **Auto-disable:** if a single forward pass exceeds **8 ms**, a one-time warning is
  printed to the console, the model is disabled for the rest of the session, and the
  status label changes to `Model: DISABLED (slow)`. The loop budget is protected.
- **Opt-in only:** the checkbox is unchecked at startup. Enabling it with no model
  present is harmless — the feature is skipped and the label shows `Model: NOT FOUND`.

#### Getting the Model

**Option 1 — In-app download button** (recommended):

Click **Download YOLOv8n ONNX** in the AI Validation section of the UI. The app
downloads the model in a background thread, shows progress in the status label, and
loads it automatically when complete. The file is saved to `models\yolov8n.onnx`
next to the exe (or next to `main.py` when running from source).

**Option 2 — Manual download**:

```
https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8n.onnx
```

Save the file to `models\yolov8n.onnx` relative to `Kimibot.exe` (or `main.py`),
then restart the application. The status label will show `Model: READY`.

**Option 3 — Export your own at 128 × 128** (best accuracy at this input size):

```python
# requires: pip install ultralytics
from ultralytics import YOLO
YOLO("yolov8n.pt").export(format="onnx", imgsz=128, dynamic=False)
# Place the generated yolov8n.onnx into models\
```

> **Note:** The standard model downloaded from Option 1/2 was exported at 640 × 640.
> When fed a 128 × 128 blob the spatial resolution mismatch means accuracy is
> reduced, but the fail-open contract ensures the existing filters still protect you.
> For best AI accuracy, use Option 3.

---

### v1.0.0 — Initial Release

- HSV color detection via `cv2.inRange()`
- Raw centroid tracking with configurable strength
- Reticle overlay (Crosshair / Circle / Dot / Square)
- Burst mode, movement blocking, DPI-aware capture
- Four built-in color presets (Red, Purple, Yellow, Green)

---

## Architecture Notes

```
main.py
├── filter_contours()     # module-level — area, aspect ratio, exclusion zone gates
├── check_motion()        # module-level — frame diff motion validation
├── load_onnx_model()     # module-level — one-shot startup load via cv2.dnn
├── validate_with_onnx()  # module-level — 128×128 YOLOv8n person check, fail-open
├── Reticle               # Toplevel overlay, drag, lock, click-through (Win32 API)
└── ColorBot
    ├── setup_ui()        # Tkinter layout — all controls including AI section
    ├── bot_loop()        # Detection thread: capture→mask→contours→motion→AI→act
    ├── perform_action()
    ├── exclusion zone helpers
    ├── _toggle_ai_controls()   # show/hide confidence slider
    └── _download_model()       # background urllib download + live progress label
```

`filter_contours`, `check_motion`, `load_onnx_model`, and `validate_with_onnx` are
all at module level so the hot loop avoids `self` method dispatch overhead.

**Detection pipeline (Step 1 → 5):**

```
1. mss screen capture
2. HSV inRange → binary mask
3. findContours → filter by area, aspect ratio, exclusion zones → best contour
4. Frame diff absdiff → motion check on bounding box
5. [OPTIONAL] cv2.dnn YOLOv8n inference → person confidence check
   └─ only runs when enabled + model loaded + not auto-disabled
6. Move mouse to centroid + perform_action()
```

---

## License

For personal, educational use only.
