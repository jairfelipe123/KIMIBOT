import tkinter as tk
from tkinter import ttk, colorchooser
import mss
import numpy as np
import cv2
import pydirectinput
import keyboard
import threading
import time
import sys
import ctypes
import os
import urllib.request

# Try to make the process DPI aware to handle 125%, 150% scales
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1) # PROCESS_SYSTEM_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# Fast input configuration
pydirectinput.PAUSE = 0
pydirectinput.FAILSAFE = False

# ---------------------------------------------------------------------------
# ONNX / AI validation constants
#
# _BASE_DIR resolves to the directory containing the exe (when frozen by
# PyInstaller) or to the directory containing this script (when run directly).
# Models live in a sibling "models/" folder so they are never bundled inside
# the exe — they remain optional and user-replaceable.
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    _BASE_DIR = os.path.dirname(sys.executable)
else:
    _BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_ONNX_MODEL_PATH   = os.path.join(_BASE_DIR, "models", "yolov8n.onnx")
_ONNX_INPUT_SIZE   = 128    # intentionally 128×128 for speed, NOT the standard 640
_AI_SLOW_MS        = 8.0    # inference budget; auto-disable if exceeded
_MODEL_DOWNLOAD_URL = (
    "https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8n.onnx"
)


# ---------------------------------------------------------------------------
# Module-level filter helpers — kept outside the class so they can be called
# cheaply from the hot loop without a self lookup or method dispatch overhead.
# ---------------------------------------------------------------------------

def filter_contours(contours, region_w, region_h, min_area, max_area, exclusion_zones):
    """
    Narrow raw mask contours down to the single best candidate target.

    Rejection criteria (in order):
      • Area outside [min_area, max_area] — removes noise and large UI panels
      • Aspect ratio outside [0.8, 4.5] — character outlines are taller than wide;
        horizontal map decorations fail this test
      • Centroid inside an exclusion zone — permanently flagged static false-positives

    From the surviving contours the one *closest to the scan-region centre* is
    returned, because that's the position most likely to be under the crosshair.

    Returns (cX, cY, bx, by, bw, bh), valid_count  — or  None, 0 if nothing passes.
    """
    center_x = region_w / 2
    center_y = region_h / 2
    valid = []

    for cnt in contours:
        area = cv2.contourArea(cnt)
        # Size filter: ignore specks of noise and oversized UI/map regions
        if area < min_area or area > max_area:
            continue

        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw == 0:
            continue

        # Aspect ratio: reject wide/flat shapes — enemy outlines are vertical
        aspect = bh / bw
        if aspect < 0.8 or aspect > 4.5:
            continue

        M = cv2.moments(cnt)
        if M["m00"] == 0:
            continue
        cX = int(M["m10"] / M["m00"])
        cY = int(M["m01"] / M["m00"])

        # Exclusion zone check: drop contours whose centre lands on a known
        # static false-positive location (added by the user via the UI)
        skip = False
        for (zx, zy, zw, zh) in exclusion_zones:
            if zx <= cX <= zx + zw and zy <= cY <= zy + zh:
                skip = True
                break
        if skip:
            continue

        # Store squared distance so we avoid a sqrt for every candidate
        dist_sq = (cX - center_x) ** 2 + (cY - center_y) ** 2
        valid.append((dist_sq, cX, cY, bx, by, bw, bh))

    if not valid:
        return None, 0

    # Closest-to-centre wins — it's most likely under the active crosshair
    valid.sort(key=lambda t: t[0])
    _, cX, cY, bx, by, bw, bh = valid[0]
    return (cX, cY, bx, by, bw, bh), len(valid)


def check_motion(prev_gray, curr_gray, bbox, threshold, min_pixels):
    """
    Confirm that the detected region is actually moving before acting on it.

    Map decorations and UI elements are static — they produce near-zero diff.
    A live enemy outline will show pixel change between frames because the
    character is animating or the camera is tracking.

    Returns True  → motion detected, safe to act.
    Returns False → region is static, skip this cycle to avoid false fire.
    On the very first frame (prev_gray is None) we have nothing to compare,
    so we allow the action rather than blocking indefinitely.
    """
    if prev_gray is None:
        # No previous frame yet — cannot make a judgment, allow action
        return True

    bx, by, bw, bh = bbox
    h_max, w_max = curr_gray.shape[:2]
    x1 = max(0, bx)
    y1 = max(0, by)
    x2 = min(w_max, bx + bw)
    y2 = min(h_max, by + bh)

    if x2 <= x1 or y2 <= y1:
        return True

    # Single-channel absdiff in the bounding box only — minimal overhead
    diff = cv2.absdiff(curr_gray[y1:y2, x1:x2], prev_gray[y1:y2, x1:x2])
    changed = int(np.count_nonzero(diff > threshold))
    return changed >= min_pixels


# ---------------------------------------------------------------------------
# AI validation helpers
# ---------------------------------------------------------------------------

def load_onnx_model():
    """
    Try to load the YOLOv8n ONNX model from the models/ folder.

    Uses cv2.dnn.readNetFromONNX — ships with opencv-python, no new deps.
    Forces CPU backend so inference works on any Windows machine regardless
    of whether a CUDA-capable GPU is present.

    Returns the loaded cv2.dnn.Net, or None if the file is missing or
    the load fails for any reason (caller should treat None as "disabled").
    """
    if not os.path.exists(_ONNX_MODEL_PATH):
        print(f"[AI] Model not found at {_ONNX_MODEL_PATH} — AI validation disabled.")
        return None
    try:
        net = cv2.dnn.readNetFromONNX(_ONNX_MODEL_PATH)
        # Explicitly request the OpenCV CPU backend — avoids CUDA/DirectML
        # path errors on machines where those backends are unavailable.
        net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        print(f"[AI] Model loaded OK: {_ONNX_MODEL_PATH}")
        return net
    except Exception as exc:
        print(f"[AI] Failed to load model ({exc}) — AI validation disabled.")
        return None


def validate_with_onnx(frame_crop, net, conf_threshold):
    """
    Run YOLOv8n inference on a BGR crop and return True if a person is found.

    Preprocessing pipeline:
      1. Resize crop to _ONNX_INPUT_SIZE × _ONNX_INPUT_SIZE (128×128).
         The small size is intentional — speed matters more than recall here.
      2. Normalize to [0, 1] and convert BGR→RGB via blobFromImage.
      3. Forward pass through the loaded net.

    Output parsing handles two common YOLOv8 ONNX export layouts:
      • Standard (no NMS baked in): shape [1, 84, N]
          84 = 4 box coords + 80 COCO class scores (class 0 = person)
          → transpose to [N, 84], check column 4 (person score)
      • NMS-fused export:          shape [N, 6]
          columns: [x1, y1, x2, y2, confidence, class_id]
          → check rows where class_id == 0 and confidence >= threshold

    Fail-open contract: any exception returns True so the upstream pipeline
    is never silently blocked by an inference error.
    """
    try:
        # Resize the bounding-box crop to the model's expected spatial size
        resized = cv2.resize(frame_crop, (_ONNX_INPUT_SIZE, _ONNX_INPUT_SIZE))

        # blobFromImage produces an NCHW float32 tensor, values in [0, 1]
        blob = cv2.dnn.blobFromImage(
            resized,
            scalefactor=1.0 / 255.0,
            size=(_ONNX_INPUT_SIZE, _ONNX_INPUT_SIZE),
            mean=(0.0, 0.0, 0.0),
            swapRB=True,    # OpenCV is BGR; YOLOv8 expects RGB
            crop=False,
        )
        net.setInput(blob)
        output = net.forward()  # single output node for standard YOLOv8n ONNX

        # ── Layout 1: standard YOLOv8 output [1, 84, N] ──────────────────
        if output.ndim == 3:
            preds = output[0].T          # [N, 84] — one row per anchor proposal
            # Columns 0–3: box coords. Column 4 onward: class scores (0 = person).
            # Class scores are sigmoid-activated in the ONNX export.
            person_scores = preds[:, 4]
            return bool(np.any(person_scores >= conf_threshold))

        # ── Layout 2: NMS-fused output [N, 6] ────────────────────────────
        if output.ndim == 2:
            if output.shape[0] == 0:
                return False             # zero detections from the model
            person_rows = (output[:, 5] == 0) & (output[:, 4] >= conf_threshold)
            return bool(np.any(person_rows))

        # Unknown output layout — fail open to avoid blocking the pipeline
        return True

    except Exception as exc:
        # Any inference failure (shape mismatch, OOM, etc.) is treated as
        # a pass so the existing contour/motion pipeline takes over.
        print(f"[AI] Inference error (fail-open): {exc}")
        return True


# ---------------------------------------------------------------------------

class Reticle(tk.Toplevel):
    def __init__(self, master, bot_instance, size=150):
        super().__init__(master)
        self.bot = bot_instance
        self.size = size
        self.title("Reticle")

        # True Transparency for Windows
        self.overrideredirect(True)
        self.attributes("-topmost", True)

        # Use a chroma key for transparency
        chroma_key = "#000001"
        self.attributes("-transparentcolor", chroma_key)
        self.configure(bg=chroma_key)

        # Initial Position (Center of Screen)
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = int(screen_width / 2 - size / 2)
        y = int(screen_height / 2 - size / 2)
        self.geometry(f"{size}x{size}+{x}+{y}")

        # Update bot's shared position immediately
        self.update_bot_pos(x, y)

        # Canvas for the crosshair
        self.canvas = tk.Canvas(self, width=size, height=size, bg=chroma_key, highlightthickness=0)
        self.canvas.pack()

        self.redraw()

        # Dragging logic
        self.bind("<Button-1>", self.start_move)
        self.bind("<B1-Motion>", self.do_move)

    def redraw(self):
        self.canvas.delete("all")
        c = self.size / 2
        color = "#00ff00"
        rtype = self.bot.reticle_type.get()

        # Draw detection area hint (subtle white outline)
        det_size = self.bot.detect_size.get()
        half_d = det_size / 2
        self.canvas.create_rectangle(c - half_d, c - half_d, c + half_d, c + half_d, outline="#ffffff", width=1)

        if rtype == "Crosshair":
            gap = 5
            length = 15
            self.canvas.create_line(c, c - gap - length, c, c - gap, fill=color, width=2)
            self.canvas.create_line(c, c + gap, c, c + gap + length, fill=color, width=2)
            self.canvas.create_line(c - gap - length, c, c - gap, c, fill=color, width=2)
            self.canvas.create_line(c + gap, c, c + gap + length, c, fill=color, width=2)
            self.canvas.create_oval(c-1, c-1, c+1, c+1, fill=color, outline=color)
        elif rtype == "Circle":
            radius = 12
            self.canvas.create_oval(c-radius, c-radius, c+radius, c+radius, outline=color, width=2)
            self.canvas.create_oval(c-1, c-1, c+1, c+1, fill=color, outline=color)
        elif rtype == "Dot":
            self.canvas.create_oval(c-3, c-3, c+3, c+3, fill=color, outline=color)
        elif rtype == "Square":
            radius = 10
            self.canvas.create_rectangle(c-radius, c-radius, c+radius, c+radius, outline=color, width=2)
            self.canvas.create_oval(c-1, c-1, c+1, c+1, fill=color, outline=color)

        self._x = 0
        self._y = 0

    def start_move(self, event):
        # Only move if not locked
        if not self.bot.reticle_locked.get():
            self._x = event.x
            self._y = event.y

    def do_move(self, event):
        # Only move if not locked
        if not self.bot.reticle_locked.get():
            x = self.winfo_x() + (event.x - self._x)
            y = self.winfo_y() + (event.y - self._y)
            self.geometry(f"+{x}+{y}")
            self.update_bot_pos(x, y)

    def set_click_through(self, enabled):
        """Enable or disable mouse pass-through using Win32 API."""
        try:
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            if enabled:
                style |= (0x00000020 | 0x00080000)
            else:
                style &= ~0x00000020
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style)
        except Exception as e:
            print(f"[Error] Failed to set click-through: {e}")

    def update_bot_pos(self, x, y):
        # We want to scan a small area at the center of the reticle
        scale = self.bot.screen_scale.get()
        detect_size = self.bot.detect_size.get() # Dynamic region

        # Calculate center offset
        center_x = x + (self.size / 2)
        center_y = y + (self.size / 2)

        self.bot.scan_region = {
            "top": int((center_y - detect_size / 2) * scale),
            "left": int((center_x - detect_size / 2) * scale),
            "width": int(detect_size * scale),
            "height": int(detect_size * scale)
        }

class ColorBot:
    def __init__(self, root):
        self.root = root
        self.root.title("Kimibot")
        self.root.geometry("400x1280")
        self.root.resizable(False, False)
        self.root.configure(bg="#121212")

        # Color Presets (Hardcoded for best performance)
        self.color_presets = {
            "Red (Combat)": ([0, 150, 150], [10, 255, 255]),
            "Purple (Valorant)": ([140, 100, 100], [160, 255, 255]),
            "Yellow (High Vis)": ([25, 100, 100], [35, 255, 255]),
            "Green (Special)": ([50, 100, 100], [70, 255, 255])
        }

        # Configuration Variables
        self.selected_preset = tk.StringVar(value="Red (Combat)")
        self.screen_scale = tk.DoubleVar(value=1.0)
        self.reticle_locked = tk.BooleanVar(value=False)
        self.show_reticle = tk.BooleanVar(value=True)
        self.reticle_type = tk.StringVar(value="Crosshair")
        self.detect_size = tk.IntVar(value=20)
        self.trigger_key = tk.StringVar(value="f")
        self.action_type = tk.StringVar(value="Key")
        self.fire_rate = tk.DoubleVar(value=0.05) # Default fast delay
        self.tracking_strength = tk.DoubleVar(value=0.5) # Mouse follow speed
        self.disable_movement = tk.BooleanVar(value=False)
        self.burst_mode = tk.BooleanVar(value=False)
        self.is_running = False

        # --- Contour filter settings ---
        self.min_contour_area = tk.IntVar(value=30)   # px² — ignore specks
        self.max_contour_area = tk.IntVar(value=4000) # px² — ignore large UI blocks

        # --- Motion filter settings ---
        self.motion_filter_enabled = tk.BooleanVar(value=True)
        self.motion_threshold = tk.IntVar(value=15)   # per-pixel diff cutoff
        self.min_motion_pixels = tk.IntVar(value=20)  # min changed px to count as motion

        # --- Exclusion zones (scan-region-relative rectangles) ---
        self.exclusion_zones = []           # list of (x, y, w, h)
        self._adding_exclusion_zone = False # True while waiting for click

        # --- AI validation settings ---
        self.ai_validate_enabled = tk.BooleanVar(value=False)  # opt-in; off by default
        self.ai_confidence = tk.DoubleVar(value=0.45)

        # Model is loaded once at startup so the hot loop never touches the
        # filesystem.  None means "disabled" for any reason.
        self._onnx_net = load_onnx_model()
        # Flipped True in the bot thread when a single inference exceeds the
        # 8 ms budget — protects the 2 ms loop target for the rest of the session.
        self._ai_disabled_slow = False

        # --- Real-time debug counters (written by bot thread, read by UI timer) ---
        self._debug_contours_found = 0
        self._debug_contours_after = 0
        self._debug_motion = False
        # AI debug string: "OFF" | "N/A" | "PASS" | "FAIL" | "DISABLED"
        self._debug_ai = "OFF"

        # Threading/Detection state
        self.scan_thread = None
        self.reticle = None
        self.scan_region = {"top": 0, "left": 0, "width": 100, "height": 100}
        self.burst_start_time = 0.0

        self.setup_ui()
        self.toggle_reticle_visibility()
        # Start the recurring debug-label refresh (runs even when bot is off,
        # but the label is blank when inactive — cheap idle cost)
        self._update_debug_label()

    def setup_ui(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("TLabel", foreground="#999", background="#121212", font=("Segoe UI", 9))
        style.configure("TCombobox", fieldbackground="#1e1e1e", background="#121212", foreground="white")

        main_frame = tk.Frame(self.root, bg="#121212", padx=25, pady=25)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Header
        header = tk.Label(main_frame, text="KIMIBOT", font=("Segoe UI", 16, "bold"), bg="#121212", fg="#00ffcc")
        header.pack(pady=(0, 25))

        # 1. SCALE & LOCK ROW
        row1 = tk.Frame(main_frame, bg="#121212")
        row1.pack(fill=tk.X, pady=5)
        tk.Label(row1, text="Scale:", bg="#121212", fg="#999").pack(side=tk.LEFT)
        ttk.Combobox(row1, textvariable=self.screen_scale, values=[1.0, 1.25, 1.5, 1.75, 2.0], state="readonly", width=5).pack(side=tk.LEFT, padx=5)

        self.lock_btn = tk.Button(row1, text="🔓 UNLOCKED", command=self.toggle_lock, bg="#2d2d2d", fg="white", font=("Segoe UI", 8, "bold"), relief=tk.FLAT, width=12)
        self.lock_btn.pack(side=tk.RIGHT)

        # 2. COLOR PRESET
        tk.Label(main_frame, text="Target Enemy Color:", bg="#121212", fg="#00ffcc", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W, pady=(10, 0))
        ttk.Combobox(main_frame, textvariable=self.selected_preset, values=list(self.color_presets.keys()), state="readonly").pack(fill=tk.X, pady=(0, 5))

        # 3. SPEED CONTROL
        tk.Scale(main_frame, from_=0.01, to=0.5, resolution=0.01, orient=tk.HORIZONTAL, variable=self.fire_rate, bg="#121212", fg="#00ffcc", highlightthickness=0, label="Re-fire Delay (s)").pack(fill=tk.X, pady=(0, 5))

        # 3.5 TRACKING STRENGTH
        tk.Label(main_frame, text="Tracking Strength (Speed):", bg="#121212", fg="#00ffcc", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W, pady=(5, 0))
        tk.Scale(main_frame, from_=0.0, to=4.0, resolution=0.1, orient=tk.HORIZONTAL, variable=self.tracking_strength, bg="#121212", fg="#00ffcc", highlightthickness=0, label="Multiplier").pack(fill=tk.X, pady=(0, 5))

        # 4. ACTION CONFIG
        tk.Label(main_frame, text="Action On Detect:", bg="#121212", fg="#999").pack(anchor=tk.W, pady=(5, 0))
        ttk.Combobox(main_frame, textvariable=self.action_type, values=["Key", "Left Click", "Right Click"], state="readonly").pack(fill=tk.X)

        self.key_frame = tk.Frame(main_frame, bg="#121212")
        self.key_frame.pack(fill=tk.X, pady=5)
        tk.Label(self.key_frame, text="Trigger Key:", bg="#121212", fg="#999").pack(side=tk.LEFT)
        tk.Entry(self.key_frame, textvariable=self.trigger_key, bg="#1e1e1e", fg="white", width=8, borderwidth=0, insertbackground="white").pack(side=tk.RIGHT)

        # 5. RETICLE & DETECTION CONFIG
        tk.Label(main_frame, text="Reticle Type:", bg="#121212", fg="#00ffcc", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W, pady=(5, 0))
        reticle_combo = ttk.Combobox(main_frame, textvariable=self.reticle_type, values=["Crosshair", "Circle", "Dot", "Square"], state="readonly")
        reticle_combo.pack(fill=tk.X, pady=(0, 5))
        reticle_combo.bind("<<ComboboxSelected>>", lambda e: self.force_reticle_redraw())

        tk.Label(main_frame, text="Detection Area Size (px):", bg="#121212", fg="#00ffcc", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W, pady=(5, 0))
        det_scale = tk.Scale(main_frame, from_=2, to=100, resolution=2, orient=tk.HORIZONTAL, variable=self.detect_size, bg="#121212", fg="#00ffcc", highlightthickness=0, command=self.on_detect_size_change)
        det_scale.pack(fill=tk.X, pady=(0, 5))

        # 6. RETICLE TOGGLE & BURST MODE
        options_frame = tk.Frame(main_frame, bg="#121212")
        options_frame.pack(fill=tk.X, pady=5)
        tk.Checkbutton(options_frame, text="Show Visual Reticle", variable=self.show_reticle, command=self.toggle_reticle_visibility, bg="#121212", fg="#444", activebackground="#121212", selectcolor="#121212").pack(anchor=tk.W)
        tk.Checkbutton(options_frame, text="Disable Mvmt (W,A,S,D) On Detect", variable=self.disable_movement, bg="#121212", fg="#444", activebackground="#121212", selectcolor="#121212").pack(anchor=tk.W, pady=(2, 0))
        tk.Checkbutton(options_frame, text="Burst Mode (0.5s Action / 1.0s Pause)", variable=self.burst_mode, bg="#121212", fg="#444", activebackground="#121212", selectcolor="#121212").pack(anchor=tk.W, pady=(2, 0))

        # ── FILTER SETTINGS ──────────────────────────────────────────────────
        tk.Label(main_frame, text="── Filter Settings ──", bg="#121212", fg="#555",
                 font=("Segoe UI", 8)).pack(fill=tk.X, pady=(10, 2))

        # Contour area sliders — bounds decide what blob sizes are accepted
        tk.Scale(main_frame, from_=5, to=500, resolution=5, orient=tk.HORIZONTAL,
                 variable=self.min_contour_area, bg="#121212", fg="#00ffcc",
                 highlightthickness=0, label="Min Contour Area (px²)"
                 ).pack(fill=tk.X, pady=(0, 2))

        tk.Scale(main_frame, from_=200, to=8000, resolution=100, orient=tk.HORIZONTAL,
                 variable=self.max_contour_area, bg="#121212", fg="#00ffcc",
                 highlightthickness=0, label="Max Contour Area (px²)"
                 ).pack(fill=tk.X, pady=(0, 2))

        # Motion filter toggle + parameters
        tk.Checkbutton(main_frame, text="Motion Filter ON  (skip static targets)",
                       variable=self.motion_filter_enabled,
                       bg="#121212", fg="#444", activebackground="#121212",
                       selectcolor="#121212").pack(anchor=tk.W, pady=(4, 0))

        tk.Scale(main_frame, from_=1, to=50, resolution=1, orient=tk.HORIZONTAL,
                 variable=self.motion_threshold, bg="#121212", fg="#00ffcc",
                 highlightthickness=0, label="Motion Threshold (pixel diff)"
                 ).pack(fill=tk.X, pady=(0, 2))

        tk.Scale(main_frame, from_=1, to=150, resolution=1, orient=tk.HORIZONTAL,
                 variable=self.min_motion_pixels, bg="#121212", fg="#00ffcc",
                 highlightthickness=0, label="Min Motion Pixels"
                 ).pack(fill=tk.X, pady=(0, 2))

        # ── EXCLUSION ZONES ───────────────────────────────────────────────────
        tk.Label(main_frame, text="── Exclusion Zones ──", bg="#121212", fg="#555",
                 font=("Segoe UI", 8)).pack(fill=tk.X, pady=(10, 2))

        excl_row = tk.Frame(main_frame, bg="#121212")
        excl_row.pack(fill=tk.X, pady=(0, 2))

        self.excl_add_btn = tk.Button(
            excl_row, text="+ Add Exclusion Zone",
            command=self.start_add_exclusion_zone,
            bg="#2d2d2d", fg="white", font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT
        )
        self.excl_add_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))

        tk.Button(
            excl_row, text="Clear All",
            command=self.clear_exclusion_zones,
            bg="#2d2d2d", fg="#ff6666", font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT, width=8
        ).pack(side=tk.RIGHT)

        self.excl_zone_label = tk.Label(main_frame, text="No zones set",
                                        bg="#121212", fg="#555",
                                        font=("Segoe UI", 8))
        self.excl_zone_label.pack(anchor=tk.W)

        # ── DEBUG INFO (visible only while system is active) ──────────────────
        self.debug_label = tk.Label(
            main_frame, text="",
            bg="#121212", fg="#00ffcc",
            font=("Segoe UI", 8)
        )
        self.debug_label.pack(anchor=tk.W, pady=(4, 0))

        # ── AI VALIDATION ─────────────────────────────────────────────────────
        tk.Label(main_frame, text="── AI Validation ──", bg="#121212", fg="#555",
                 font=("Segoe UI", 8)).pack(fill=tk.X, pady=(10, 2))

        tk.Checkbutton(
            main_frame,
            text="AI Person Validate  (confirm target is a person)",
            variable=self.ai_validate_enabled,
            command=self._toggle_ai_controls,
            bg="#121212", fg="#444", activebackground="#121212", selectcolor="#121212",
        ).pack(anchor=tk.W)

        # Confidence slider lives in its own frame so it can be shown/hidden
        # atomically when the checkbox is toggled without disturbing other widgets.
        self.ai_conf_frame = tk.Frame(main_frame, bg="#121212")
        tk.Scale(
            self.ai_conf_frame,
            from_=0.20, to=0.80, resolution=0.01, orient=tk.HORIZONTAL,
            variable=self.ai_confidence,
            bg="#121212", fg="#00ffcc", highlightthickness=0,
            label="AI Confidence Threshold",
        ).pack(fill=tk.X)
        # Confidence slider hidden by default — AI is off at startup
        # (do NOT pack self.ai_conf_frame here; _toggle_ai_controls manages it)

        # Model status row: label on the left, download button on the right
        ai_status_row = tk.Frame(main_frame, bg="#121212")
        ai_status_row.pack(fill=tk.X, pady=(4, 0))

        # Initial label text reflects whether load_onnx_model() succeeded
        if self._onnx_net is not None:
            _model_txt, _model_fg = "Model: READY", "#00ffcc"
        else:
            _model_txt, _model_fg = "Model: NOT FOUND", "#ff4444"

        self.model_status_label = tk.Label(
            ai_status_row, text=_model_txt, bg="#121212", fg=_model_fg,
            font=("Segoe UI", 8, "bold"),
        )
        self.model_status_label.pack(side=tk.LEFT)

        self.dl_btn = tk.Button(
            ai_status_row,
            text="Download YOLOv8n ONNX",
            command=self._download_model,
            bg="#2d2d2d", fg="white", font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            # Disable immediately if model is already loaded
            state=tk.DISABLED if self._onnx_net is not None else tk.NORMAL,
        )
        self.dl_btn.pack(side=tk.RIGHT)

        tk.Label(
            main_frame,
            text="Requires yolov8n.onnx in /models folder",
            bg="#121212", fg="#444", font=("Segoe UI", 7, "italic"),
        ).pack(anchor=tk.W)

        # 7. BIG START BUTTON
        self.start_btn = tk.Button(main_frame, text="ACTIVATE SYSTEM", command=self.toggle_bot, bg="#00ffcc", fg="black", font=("Segoe UI", 12, "bold"), relief=tk.FLAT, pady=10)
        self.start_btn.pack(fill=tk.X, pady=(10, 5))

        self.status_label = tk.Label(main_frame, text="● SYSTEM READY", bg="#121212", fg="#333", font=("Segoe UI", 8))
        self.status_label.pack()

    # ── Exclusion zone management ─────────────────────────────────────────────

    def start_add_exclusion_zone(self):
        """
        Arm the capture: the next left-click position (anywhere on screen)
        is recorded as a 20×20 exclusion box in scan-region coordinates.
        Uses ctypes GetAsyncKeyState polling — no extra dependency needed.
        """
        self._adding_exclusion_zone = True
        self.excl_add_btn.configure(text="Click on false-positive...", bg="#ff9900", fg="black")
        self.root.after(50, self._poll_exclusion_click)

    def _poll_exclusion_click(self):
        """Poll every 50 ms for a left-mouse-button press to capture the zone."""
        if not self._adding_exclusion_zone:
            return
        # VK_LBUTTON = 0x01; 0x8000 = high-order bit means key is currently down
        if ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000:
            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            pt = POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))

            # Convert absolute screen coords to coords relative to the scan region
            region = self.scan_region
            rx = pt.x - region["left"]
            ry = pt.y - region["top"]

            # Store a 20×20 box centred on the clicked point
            self.exclusion_zones.append((rx - 10, ry - 10, 20, 20))

            self._adding_exclusion_zone = False
            self.excl_add_btn.configure(text="+ Add Exclusion Zone",
                                        bg="#2d2d2d", fg="white")
            self._update_excl_zone_label()
        else:
            self.root.after(50, self._poll_exclusion_click)

    def clear_exclusion_zones(self):
        """Remove all registered exclusion zones and cancel any pending capture."""
        self.exclusion_zones.clear()
        self._adding_exclusion_zone = False
        self.excl_add_btn.configure(text="+ Add Exclusion Zone",
                                    bg="#2d2d2d", fg="white")
        self._update_excl_zone_label()

    def _update_excl_zone_label(self):
        count = len(self.exclusion_zones)
        self.excl_zone_label.configure(
            text=f"Zones: {count}" if count > 0 else "No zones set"
        )

    # ── AI validation UI helpers ──────────────────────────────────────────────

    def _toggle_ai_controls(self):
        """Show or hide the AI confidence slider based on the checkbox state."""
        if self.ai_validate_enabled.get():
            # Insert the confidence frame right after the checkbox widget
            self.ai_conf_frame.pack(fill=tk.X, pady=(0, 2),
                                    before=self.model_status_label.master)
        else:
            self.ai_conf_frame.pack_forget()

    def _download_model(self):
        """
        Download yolov8n.onnx from the Ultralytics assets CDN in a background
        thread so the UI stays responsive.  Progress is reflected in the model
        status label as "Downloading... XX%".  On completion the model is loaded
        automatically and the label updates to "Model: READY".

        Uses only urllib.request (stdlib) — no new pip dependencies required.
        """
        def _run():
            try:
                # Ensure the models/ directory exists next to the exe/script
                os.makedirs(os.path.dirname(_ONNX_MODEL_PATH), exist_ok=True)

                with urllib.request.urlopen(_MODEL_DOWNLOAD_URL, timeout=60) as resp:
                    total = int(resp.headers.get("Content-Length", 0))
                    downloaded = 0
                    chunk_size = 65536  # 64 KB chunks balance progress updates and I/O

                    with open(_ONNX_MODEL_PATH, "wb") as f:
                        while True:
                            chunk = resp.read(chunk_size)
                            if not chunk:
                                break
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                pct = int(downloaded * 100 / total)
                                # Schedule UI update on the main thread — Tk is not thread-safe
                                self.root.after(0, lambda p=pct:
                                    self.model_status_label.configure(
                                        text=f"Downloading... {p}%", fg="#ff9900"
                                    )
                                )

                # Download finished — attempt to load the model
                net = load_onnx_model()
                self._onnx_net = net
                self._ai_disabled_slow = False   # reset any prior slow-flag

                if net is not None:
                    self.root.after(0, lambda: (
                        self.model_status_label.configure(
                            text="Model: READY", fg="#00ffcc"),
                        self.dl_btn.configure(state=tk.DISABLED),
                    ))
                else:
                    self.root.after(0, lambda:
                        self.model_status_label.configure(
                            text="Model: LOAD FAILED", fg="#ff4444")
                    )

            except Exception as exc:
                print(f"[AI] Download failed: {exc}")
                self.root.after(0, lambda:
                    self.model_status_label.configure(
                        text="Model: DOWNLOAD FAILED", fg="#ff4444")
                )
                # Re-enable the button so the user can retry
                self.root.after(0, lambda:
                    self.dl_btn.configure(state=tk.NORMAL)
                )

        # Disable the button immediately to prevent double-clicks
        self.dl_btn.configure(state=tk.DISABLED)
        self.model_status_label.configure(text="Downloading... 0%", fg="#ff9900")
        threading.Thread(target=_run, daemon=True).start()

    # ── Debug label refresh (scheduled every 100 ms by Tk event loop) ─────────

    def _update_debug_label(self):
        """
        Refresh the real-time filter stats label.
        Runs on the main thread via root.after — safe to touch Tk widgets.
        """
        if self.is_running:
            motion_str = "YES" if self._debug_motion else "NO"
            self.debug_label.configure(
                text=(f"Contours: {self._debug_contours_found} | "
                      f"Filtered: {self._debug_contours_after} | "
                      f"Motion: {motion_str} | "
                      f"AI: {self._debug_ai}"),
                fg="#00ffcc"
            )
        else:
            # Hide content when bot is inactive (label widget stays in layout)
            self.debug_label.configure(text="", fg="#121212")
        self.root.after(100, self._update_debug_label)

    # ── Existing methods (unchanged) ──────────────────────────────────────────

    def force_reticle_redraw(self):
        if self.reticle:
            self.reticle.redraw()

    def on_detect_size_change(self, val=None):
        if self.reticle:
            self.reticle.redraw()
            self.force_reticle_update()

    def toggle_lock(self):
        state = not self.reticle_locked.get()
        self.reticle_locked.set(state)
        self.lock_btn.configure(text="🔒 LOCKED" if state else "🔓 UNLOCKED", bg="#dc3545" if state else "#2d2d2d")
        if self.reticle: self.reticle.set_click_through(state)

    def force_reticle_update(self, event=None):
        if self.reticle: self.reticle.update_bot_pos(self.reticle.winfo_x(), self.reticle.winfo_y())

    def toggle_reticle_visibility(self):
        if self.show_reticle.get():
            if not self.reticle: self.reticle = Reticle(self.root, self)
            self.reticle.deiconify()
            if self.reticle_locked.get(): self.reticle.set_click_through(True)
        elif self.reticle: self.reticle.withdraw()

    def toggle_bot(self):
        if not self.is_running:
            self.is_running = True
            self.start_btn.configure(text="DEACTIVATE", bg="#dc3545", fg="white")
            self.status_label.configure(text="● SYSTEM ACTIVE", fg="#00ffcc")
            threading.Thread(target=self.bot_loop, daemon=True).start()
        else:
            self.is_running = False
            self.start_btn.configure(text="ACTIVATE SYSTEM", bg="#00ffcc", fg="black")
            self.status_label.configure(text="● SYSTEM OFF", fg="#333")

    def bot_loop(self):
        movement_blocked = False
        # Rolling single-frame buffer for motion detection (grayscale, same size as crop)
        prev_gray = None

        with mss.mss() as sct:
            while self.is_running:
                # Get current preset
                lower, upper = self.color_presets[self.selected_preset.get()]
                lower_hsv, upper_hsv = np.array(lower), np.array(upper)

                # Capture & Process
                region = self.scan_region.copy()
                img = np.array(sct.grab(region))
                img_bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                img_hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)

                # Grayscale copy kept for motion diff — single extra cvtColor, ~0.1 ms
                curr_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

                mask = cv2.inRange(img_hsv, lower_hsv, upper_hsv)

                detected = False
                cX_final = cY_final = 0

                if np.any(mask):
                    # ── Step 1: Contour filtering ─────────────────────────────
                    # findContours on a small crop is cheap; RETR_EXTERNAL skips
                    # inner contours we don't need, SIMPLE compresses runs.
                    contours, _ = cv2.findContours(
                        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
                    )
                    self._debug_contours_found = len(contours)

                    result, valid_count = filter_contours(
                        contours,
                        region["width"], region["height"],
                        self.min_contour_area.get(),
                        self.max_contour_area.get(),
                        self.exclusion_zones
                    )
                    self._debug_contours_after = valid_count

                    if result is not None:
                        cX, cY, bx, by, bw, bh = result

                        # ── Step 2: Motion validation ─────────────────────────
                        # Only gate on motion when the feature is enabled; if
                        # disabled, treat every detection as valid.
                        motion_ok = True
                        if self.motion_filter_enabled.get():
                            motion_ok = check_motion(
                                prev_gray, curr_gray,
                                (bx, by, bw, bh),
                                self.motion_threshold.get(),
                                self.min_motion_pixels.get()
                            )
                        self._debug_motion = motion_ok

                        # ── Step 3: AI person validation ──────────────────────
                        # Runs ONLY when motion already passed — avoids wasting
                        # inference budget on frames the motion filter would block.
                        # Entirely skipped when disabled/model-missing/auto-off,
                        # so Phase 1 behaviour is preserved with zero overhead.
                        ai_ok = True
                        if (motion_ok
                                and self.ai_validate_enabled.get()
                                and self._onnx_net is not None
                                and not self._ai_disabled_slow):

                            # Crop the BGR frame to the contour's bounding box.
                            # Clamp to frame boundaries — bounding rect can
                            # slightly exceed the capture region edge.
                            h_cap, w_cap = img_bgr.shape[:2]
                            x1c = max(0, bx)
                            y1c = max(0, by)
                            x2c = min(w_cap, bx + bw)
                            y2c = min(h_cap, by + bh)
                            crop = img_bgr[y1c:y2c, x1c:x2c]

                            if crop.size > 0:
                                t0 = time.perf_counter()
                                ai_ok = validate_with_onnx(
                                    crop,
                                    self._onnx_net,
                                    self.ai_confidence.get(),
                                )
                                elapsed_ms = (time.perf_counter() - t0) * 1000

                                # Auto-disable if inference blows the time budget.
                                # Log once, then flip the flag so no further
                                # time is spent checking for the rest of the session.
                                if elapsed_ms > _AI_SLOW_MS:
                                    print(
                                        f"[AI] Inference {elapsed_ms:.1f} ms "
                                        f"> {_AI_SLOW_MS} ms limit — "
                                        f"auto-disabled for this session."
                                    )
                                    self._ai_disabled_slow = True
                                    ai_ok = True  # fail-open on auto-disable
                                    self.root.after(0, lambda: (
                                        self.model_status_label.configure(
                                            text="Model: DISABLED (slow)",
                                            fg="#ff4444",
                                        )
                                    ))

                                self._debug_ai = "PASS" if ai_ok else "FAIL"
                            else:
                                # Bounding box was entirely outside the capture —
                                # skip inference, treat as passing (shouldn't happen
                                # in practice but handled defensively).
                                self._debug_ai = "N/A"

                        else:
                            # Record why AI validation was skipped so the debug
                            # label always reflects current state.
                            if not self.ai_validate_enabled.get():
                                self._debug_ai = "OFF"
                            elif self._onnx_net is None:
                                self._debug_ai = "N/A"
                            else:  # _ai_disabled_slow
                                self._debug_ai = "DISABLED"

                        if motion_ok and ai_ok:
                            detected = True
                            cX_final, cY_final = cX, cY
                    else:
                        self._debug_motion = False
                else:
                    # No mask pixels at all — reset debug counters
                    self._debug_contours_found = 0
                    self._debug_contours_after = 0
                    self._debug_motion = False
                    self._debug_ai = "OFF" if not self.ai_validate_enabled.get() else "N/A"

                # Advance the rolling frame buffer regardless of detection outcome
                prev_gray = curr_gray

                # ── Act on confirmed detection ────────────────────────────────
                if detected:
                    if self.disable_movement.get() and not movement_blocked:
                        for k in ['w', 'a', 's', 'd']:
                            try:
                                keyboard.block_key(k)
                                pydirectinput.keyUp(k)
                            except:
                                pass
                        movement_blocked = True

                    # Tracking: move mouse toward detected contour centroid
                    if self.tracking_strength.get() > 0:
                        target_x = region["width"] / 2
                        target_y = region["height"] / 2
                        dx = (cX_final - target_x) * self.tracking_strength.get()
                        dy = (cY_final - target_y) * self.tracking_strength.get()
                        pydirectinput.moveRel(int(dx), int(dy), relative=True)

                    if self.burst_mode.get():
                        current_time = time.time()
                        # Cycle is 1.5 seconds total (0.5s action + 1.0s pause)
                        if current_time - self.burst_start_time >= 1.5:
                            self.burst_start_time = current_time
                        elapsed = current_time - self.burst_start_time
                        if elapsed < 0.5:
                            self.perform_action()
                            time.sleep(self.fire_rate.get())
                    else:
                        self.perform_action()
                        time.sleep(self.fire_rate.get()) # Custom delay
                else:
                    if movement_blocked:
                        for k in ['w', 'a', 's', 'd']:
                            try:
                                keyboard.unblock_key(k)
                            except:
                                pass
                        movement_blocked = False

                    # Reset burst timer so first detection is always immediate
                    self.burst_start_time = 0.0

                time.sleep(0.002) # Ultra-fast cycle

        # Cleanup if system is turned off while movement was blocked
        if movement_blocked:
            for k in ['w', 'a', 's', 'd']:
                try:
                    keyboard.unblock_key(k)
                except:
                    pass

    def perform_action(self):
        action = self.action_type.get()
        if action == "Key":
            key = self.trigger_key.get().lower()
            try:
                pydirectinput.press(key)
                print(f"[Bot] Pressed: {key}")
            except Exception as e:
                print(f"[Error] {e}")
        elif "Click" in action:
            if "Left" in action:
                pydirectinput.click()
            else:
                pydirectinput.rightClick()

if __name__ == "__main__":
    root = tk.Tk()
    app = ColorBot(root)
    root.mainloop()
