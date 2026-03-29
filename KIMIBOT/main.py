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
        self.root.geometry("400x850")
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
        
        # Threading/Detection state
        self.scan_thread = None
        self.reticle = None
        self.scan_region = {"top": 0, "left": 0, "width": 100, "height": 100}
        self.burst_start_time = 0.0

        self.setup_ui()
        self.toggle_reticle_visibility()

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

        # 7. BIG START BUTTON
        self.start_btn = tk.Button(main_frame, text="ACTIVATE SYSTEM", command=self.toggle_bot, bg="#00ffcc", fg="black", font=("Segoe UI", 12, "bold"), relief=tk.FLAT, pady=10)
        self.start_btn.pack(fill=tk.X, pady=(10, 5))

        self.status_label = tk.Label(main_frame, text="● SYSTEM READY", bg="#121212", fg="#333", font=("Segoe UI", 8))
        self.status_label.pack()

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
        with mss.mss() as sct:
            while self.is_running:
                # Get current preset
                lower, upper = self.color_presets[self.selected_preset.get()]
                lower_hsv, upper_hsv = np.array(lower), np.array(upper)

                # Capture & Process
                region = self.scan_region.copy()
                img = np.array(sct.grab(region))
                img_hsv = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGRA2BGR), cv2.COLOR_BGR2HSV)
                
                mask = cv2.inRange(img_hsv, lower_hsv, upper_hsv)
                
                if np.any(mask):
                    if self.disable_movement.get() and not movement_blocked:
                        for k in ['w', 'a', 's', 'd']:
                            try:
                                keyboard.block_key(k)
                                pydirectinput.keyUp(k)
                            except:
                                pass
                        movement_blocked = True

                    # Tracking Logic
                    if self.tracking_strength.get() > 0:
                        M = cv2.moments(mask)
                        if M["m00"] != 0:
                            # Calculate centroid relative to the scan region
                            cX = int(M["m10"] / M["m00"])
                            cY = int(M["m01"] / M["m00"])
                            
                            # Center of the scan region
                            target_x = region["width"] / 2
                            target_y = region["height"] / 2
                            
                            # Offset from center
                            dx = (cX - target_x) * self.tracking_strength.get()
                            dy = (cY - target_y) * self.tracking_strength.get()
                            
                            # Move immediately if there is any offset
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

        # Cleanup if system is turned off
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
