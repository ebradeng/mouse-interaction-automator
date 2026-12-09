#!/usr/bin/env python3
"""Mouse Interaction Automator: randomized scroll and click desktop utility."""

import sys
import os

# Keep Tkinter and PyAutoGUI coordinates consistent under Windows display scaling.
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass

import json
import math
from pathlib import Path
import queue
import random
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from automation_core import ActiveTimer, AllowedPositions, choose_scroll_steps

try:
    import pyautogui
    from pynput import keyboard
    import pystray
    from PIL import Image, ImageDraw
except ImportError as exc:
    raise SystemExit(
        "Missing dependency. Install with:\n"
        "    python -m pip install -r requirements.txt\n"
        f"Details: {exc}"
    ) from exc

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.04


def config_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "RandomScrollClick"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "MouseInteractionAutomator"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "mouse-interaction-automator"
    return base / "config.json"


def valid_rectangles(value, screen_size):
    width, height = screen_size
    result = []
    if not isinstance(value, list):
        return result
    for rect in value:
        if (isinstance(rect, list) and len(rect) == 4 and
                all(type(v) is int for v in rect)):
            x1, y1, x2, y2 = rect
            if 0 <= x1 < x2 < width and 0 <= y1 < y2 < height:
                result.append((x1, y1, x2, y2))
    return result


class RegionSelector:
    """Full-screen overlay for drawing a region while displaying existing zones."""

    def __init__(self, parent, screen_size, click_regions, exclusions, kind, on_select, on_cancel):
        self.on_select = on_select
        self.on_cancel = on_cancel
        self.kind = kind
        self.width, self.height = screen_size
        self.start = None
        self.rectangle_id = None

        self.window = tk.Toplevel(parent)
        self.window.title("Select a region")
        self.window.attributes("-topmost", True)
        self.window.attributes("-fullscreen", True)
        self.window.attributes("-alpha", 0.43)
        self.window.configure(bg="#0f172a")
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        self.window.bind("<Escape>", lambda _event: self.cancel())

        self.canvas = tk.Canvas(self.window, bg="#0f172a", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        for label, rectangles, colour in (
            ("Click", click_regions, "#60a5fa"),
            ("Exclude", exclusions, "#f87171"),
        ):
            for number, (x1, y1, x2, y2) in enumerate(rectangles, start=1):
                self.canvas.create_rectangle(x1, y1, x2, y2, outline=colour, width=3, dash=(7, 4))
                self.canvas.create_text(x1 + 5, max(12, y1 + 12), text=f"{label} {number}",
                                        anchor="w", fill=colour, font=("Arial", 12, "bold"))
        label = "click region" if kind == "click" else "exclusion zone"
        self.canvas.create_text(
            self.width // 2, max(55, self.height // 15),
            text=f"Drag to draw a {label}   |   Esc to cancel",
            fill="white", font=("Arial", 18, "bold"),
        )
        self.canvas.bind("<ButtonPress-1>", self.mouse_down)
        self.canvas.bind("<B1-Motion>", self.mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.mouse_up)
        self.window.after(100, self.window.focus_force)

    def mouse_down(self, event):
        self.start = (event.x_root, event.y_root)
        if self.rectangle_id is not None:
            self.canvas.delete(self.rectangle_id)
        colour = "#60a5fa" if self.kind == "click" else "#f87171"
        self.rectangle_id = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y,
            outline=colour, width=3, dash=(3, 2),
        )

    def mouse_drag(self, event):
        if self.start is None:
            return
        local_x = self.start[0] - self.window.winfo_rootx()
        local_y = self.start[1] - self.window.winfo_rooty()
        self.canvas.coords(self.rectangle_id, local_x, local_y, event.x, event.y)

    def mouse_up(self, event):
        if self.start is None:
            return
        x1, x2 = sorted((self.start[0], event.x_root))
        y1, y2 = sorted((self.start[1], event.y_root))
        x1, x2 = max(0, x1), min(self.width - 1, x2)
        y1, y2 = max(0, y1), min(self.height - 1, y2)
        if x2 - x1 < 20 or y2 - y1 < 20:
            messagebox.showwarning("Region too small", "Draw a rectangle at least 20 x 20 pixels.",
                                   parent=self.window)
            self.start = None
            return
        self.window.destroy()
        self.on_select((x1, y1, x2, y2))

    def cancel(self):
        self.window.destroy()
        self.on_cancel()


class MouseAutomationApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Mouse Interaction Automator")
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{max(350, min(780, width - 64))}x{max(400, min(970, height - 90))}")
        root.minsize(min(600, width), min(520, height))

        self.screen_size = tuple(pyautogui.size())
        self.click_regions = []
        self.exclusion_zones = []
        self.selecting = False
        self.state = "idle"
        self.worker = None
        self.stop_event = threading.Event()
        self.run_event = threading.Event()
        self.messages = queue.Queue()
        self.tray_icon = None
        self.active_timer = ActiveTimer()
        self.timer_expired = threading.Event()
        self.finish_reason = None
        self.config_file = config_path()
        self.loading = True

        self.scroll_min_var = tk.StringVar(value="200")
        self.scroll_max_var = tk.StringVar(value="400")
        self.scroll_wait_min_var = tk.StringVar(value="0.8")
        self.scroll_wait_max_var = tk.StringVar(value="1.8")
        self.click_wait_min_var = tk.StringVar(value="10")
        self.click_wait_max_var = tk.StringVar(value="180")
        self.timer_enabled_var = tk.BooleanVar(value=False)
        self.hours_var = tk.StringVar(value="1")
        self.minutes_var = tk.StringVar(value="0")
        self.countdown_var = tk.StringVar(value="Disabled")
        self.status_var = tk.StringVar(value="Idle. Add a click region to begin.")
        self.load_settings()
        self.make_ui()
        self.loading = False
        for variable in (
            self.scroll_min_var, self.scroll_max_var,
            self.scroll_wait_min_var, self.scroll_wait_max_var,
            self.click_wait_min_var, self.click_wait_max_var,
            self.timer_enabled_var, self.hours_var, self.minutes_var,
        ):
            variable.trace_add("write", self.on_setting_changed)
        self.refresh_controls()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        try:
            self.hotkeys = keyboard.GlobalHotKeys({
                "<ctrl>+<shift>+s": self.request_toggle,
                "<ctrl>+<shift>+q": self.request_stop,
            })
            self.hotkeys.start()
        except Exception as exc:
            self.hotkeys = None
            self.status_var.set(f"Hotkeys unavailable: {exc}. Use the buttons.")
        self.root.after(80, self.process_messages)
        self.root.after(150, self.update_countdown)

    def make_ui(self):
        outer = ttk.Frame(self.root)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        main = ttk.Frame(canvas, padding=16)
        main_window = canvas.create_window((0, 0), window=main, anchor="nw")
        main.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(main_window, width=event.width))
        self.scroll_canvas = canvas
        self.root.bind("<MouseWheel>", self.on_mouse_wheel)

        ttk.Label(main, text="Mouse Interaction Automator", font=("Arial", 17, "bold")).pack(anchor="w")
        ttk.Label(main, text="Each cycle: optional scroll → wait → one click → wait.").pack(anchor="w", pady=(2, 10))

        self.click_list = self.region_panel(main, "1. Click regions (at least one required)", "click")
        self.exclusion_list = self.region_panel(main, "2. Click exclusion zones (optional)", "exclusion")
        self.refresh_region_lists()

        ranges = ttk.LabelFrame(main, text="3. Random ranges", padding=9)
        ranges.pack(fill="x", pady=(0, 8))
        ranges.columnconfigure(1, weight=1)
        ranges.columnconfigure(2, weight=1)
        ttk.Label(ranges, text="", width=23).grid(row=0, column=0)
        ttk.Label(ranges, text="Minimum").grid(row=0, column=1, sticky="w")
        ttk.Label(ranges, text="Maximum").grid(row=0, column=2, sticky="w")
        self.entry_widgets = []
        self.add_range(ranges, 1, "Scroll amount (steps)", self.scroll_min_var, self.scroll_max_var)
        self.add_range(ranges, 2, "Wait after scroll (sec)", self.scroll_wait_min_var, self.scroll_wait_max_var)
        self.add_range(ranges, 3, "Wait after click (sec)", self.click_wait_min_var, self.click_wait_max_var)
        ttk.Label(ranges, text="Set scroll minimum and maximum to 0 to disable scrolling.").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(5, 0))
        ttk.Label(ranges, text="When scrolling is disabled, the after-scroll wait is skipped.").grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(2, 0))

        timer_frame = ttk.LabelFrame(main, text="4. Optional automatic stop", padding=9)
        timer_frame.pack(fill="x", pady=(0, 8))
        self.timer_checkbox = ttk.Checkbutton(timer_frame, text="Enable automatic stop",
                                              variable=self.timer_enabled_var)
        self.timer_checkbox.grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(timer_frame, text="Hours").grid(row=1, column=0, sticky="w", padx=(0, 5), pady=5)
        self.hours_entry = ttk.Entry(timer_frame, textvariable=self.hours_var, width=8)
        self.hours_entry.grid(row=1, column=1, sticky="w", padx=(0, 16))
        ttk.Label(timer_frame, text="Minutes").grid(row=1, column=2, sticky="w", padx=(0, 5))
        self.minutes_entry = ttk.Entry(timer_frame, textvariable=self.minutes_var, width=8)
        self.minutes_entry.grid(row=1, column=3, sticky="w")
        ttk.Label(timer_frame, text="Time remaining:").grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Label(timer_frame, textvariable=self.countdown_var, font=("Consolas", 12, "bold")).grid(
            row=2, column=2, columnspan=2, sticky="w", pady=(4, 0))

        controls = ttk.LabelFrame(main, text="5. Controls", padding=9)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Label(controls, text="Ctrl + Shift + S: Start / Pause / Resume").pack(anchor="w")
        ttk.Label(controls, text="Ctrl + Shift + Q: Stop").pack(anchor="w", pady=(2, 5))
        buttons = ttk.Frame(controls)
        buttons.pack(fill="x")
        self.toggle_button = ttk.Button(buttons, text="Start", command=self.toggle)
        self.toggle_button.pack(side="left", expand=True, fill="x", padx=(0, 5))
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop)
        self.stop_button.pack(side="left", expand=True, fill="x", padx=(5, 0))
        ttk.Button(main, text="Run in Background (System Tray)", command=self.minimize_to_tray).pack(
            fill="x", pady=(0, 8))
        ttk.Label(main, textvariable=self.status_var, wraplength=650, foreground="#226e85").pack(anchor="w")
        ttk.Label(main, text="Emergency stop: move the pointer to a screen corner. Primary display only.",
                  foreground="#777777", wraplength=650).pack(anchor="w", pady=(5, 0))

    def region_panel(self, parent, heading, kind):
        panel = ttk.LabelFrame(parent, text=heading, padding=8)
        panel.pack(fill="x", pady=(0, 8))
        rows = ttk.Frame(panel)
        rows.pack(fill="x")
        listbox = tk.Listbox(rows, height=3, exportselection=False, activestyle="none")
        listbox.pack(side="left", fill="x", expand=True)
        bar = ttk.Scrollbar(rows, orient="vertical", command=listbox.yview)
        bar.pack(side="right", fill="y")
        listbox.configure(yscrollcommand=bar.set)
        buttons = ttk.Frame(panel)
        buttons.pack(fill="x", pady=(5, 0))
        for text, callback in (
            ("Add", lambda k=kind: self.select_region(k)),
            ("Edit selected", lambda k=kind: self.edit_selected(k)),
            ("Remove selected", lambda k=kind: self.remove_selected(k)),
        ):
            button = ttk.Button(buttons, text=text, command=callback)
            button.pack(side="left", padx=(0, 7))
            setattr(self, f"{kind}_{text.split()[0].lower()}_button", button)
        return listbox

    def add_range(self, parent, row, caption, min_var, max_var):
        ttk.Label(parent, text=caption).grid(row=row, column=0, sticky="w", pady=4)
        for column, variable in ((1, min_var), (2, max_var)):
            field = ttk.Entry(parent, textvariable=variable, width=11)
            field.grid(row=row, column=column, sticky="ew", padx=(0, 12), pady=4)
            self.entry_widgets.append(field)

    def on_mouse_wheel(self, event):
        if not isinstance(event.widget, tk.Listbox):
            self.scroll_canvas.yview_scroll(-int(event.delta / 120), "units")

    def refresh_region_lists(self):
        for listbox, rectangles in (
            (self.click_list, self.click_regions),
            (self.exclusion_list, self.exclusion_zones),
        ):
            selected = listbox.curselection()
            index = selected[0] if selected else None
            listbox.delete(0, "end")
            for number, (x1, y1, x2, y2) in enumerate(rectangles, start=1):
                listbox.insert("end", f"{number}. ({x1}, {y1}) to ({x2}, {y2})")
            if index is not None and index < len(rectangles):
                listbox.selection_set(index)

    def edit_selected(self, kind):
        listbox = self.click_list if kind == "click" else self.exclusion_list
        selected = listbox.curselection()
        if not selected:
            self.status_var.set("Select a region in the list before choosing Edit.")
            return
        self.select_region(kind, selected[0])

    def remove_selected(self, kind):
        if self.state != "idle" or self.selecting:
            return
        listbox = self.click_list if kind == "click" else self.exclusion_list
        selected = listbox.curselection()
        if not selected:
            self.status_var.set("Select a region in the list before choosing Remove.")
            return
        rectangles = self.click_regions if kind == "click" else self.exclusion_zones
        del rectangles[selected[0]]
        self.refresh_region_lists()
        self.save_settings()
        self.status_var.set("Region removed. At least one click region is required to start.")

    def select_region(self, kind, edit_index=None):
        if self.state != "idle" or self.selecting:
            return
        self.selecting = True
        self.select_kind = kind
        self.edit_index = edit_index
        self.refresh_controls()
        self.root.withdraw()
        self.root.after(180, self.show_selector)

    def show_selector(self):
        try:
            if not self.check_screen_size():
                self.region_cancelled()
                return
            RegionSelector(
                self.root, self.screen_size, self.click_regions, self.exclusion_zones,
                self.select_kind, self.region_selected, self.region_cancelled,
            )
        except Exception as exc:
            self.region_cancelled()
            self.status_var.set(f"Region selection failed: {exc}")

    def region_selected(self, rectangle):
        rectangles = self.click_regions if self.select_kind == "click" else self.exclusion_zones
        if self.edit_index is None:
            rectangles.append(rectangle)
        else:
            rectangles[self.edit_index] = rectangle
        self.region_cancelled()
        self.refresh_region_lists()
        self.save_settings()
        self.status_var.set("Region saved. Click and exclusion areas are updated.")

    def region_cancelled(self):
        self.selecting = False
        self.root.deiconify()
        self.root.lift()
        self.refresh_controls()

    def on_setting_changed(self, *_args):
        if not self.loading:
            self.refresh_controls()
            self.save_settings()

    def refresh_controls(self):
        editable = self.state == "idle" and not self.selecting
        state = "normal" if editable else "disabled"
        for kind in ("click", "exclusion"):
            for action in ("add", "edit", "remove"):
                getattr(self, f"{kind}_{action}_button").configure(state=state)
        for field in self.entry_widgets:
            field.configure(state=state)
        for listbox in (self.click_list, self.exclusion_list):
            listbox.configure(state=state)
        self.timer_checkbox.configure(state=state)
        timer_state = "normal" if editable and self.timer_enabled_var.get() else "disabled"
        self.hours_entry.configure(state=timer_state)
        self.minutes_entry.configure(state=timer_state)

    def load_settings(self):
        if not self.config_file.is_file():
            return
        try:
            data = json.loads(self.config_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return
            mapping = {
                "scroll_min": self.scroll_min_var, "scroll_max": self.scroll_max_var,
                "scroll_wait_min": self.scroll_wait_min_var, "scroll_wait_max": self.scroll_wait_max_var,
                "click_wait_min": self.click_wait_min_var, "click_wait_max": self.click_wait_max_var,
                "hours": self.hours_var, "minutes": self.minutes_var,
            }
            for key, variable in mapping.items():
                if key in data and isinstance(data[key], (str, int, float)):
                    variable.set(str(data[key]))
            if type(data.get("timer_enabled")) is bool:
                self.timer_enabled_var.set(data["timer_enabled"])
            saved_size = data.get("screen_size")
            if saved_size == list(self.screen_size):
                self.click_regions = valid_rectangles(data.get("click_regions"), self.screen_size)
                self.exclusion_zones = valid_rectangles(data.get("exclusion_zones"), self.screen_size)
            elif saved_size is not None:
                self.status_var.set("Screen resolution changed. Redraw click regions and exclusion zones.")
        except (OSError, ValueError, TypeError) as exc:
            self.status_var.set(f"Could not load saved settings: {exc}")

    def save_settings(self):
        data = {
            "version": 1,
            "screen_size": list(self.screen_size),
            "click_regions": [list(rect) for rect in self.click_regions],
            "exclusion_zones": [list(rect) for rect in self.exclusion_zones],
            "scroll_min": self.scroll_min_var.get(), "scroll_max": self.scroll_max_var.get(),
            "scroll_wait_min": self.scroll_wait_min_var.get(),
            "scroll_wait_max": self.scroll_wait_max_var.get(),
            "click_wait_min": self.click_wait_min_var.get(),
            "click_wait_max": self.click_wait_max_var.get(),
            "timer_enabled": self.timer_enabled_var.get(),
            "hours": self.hours_var.get(), "minutes": self.minutes_var.get(),
        }
        try:
            self.config_file.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.config_file.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(self.config_file)
        except OSError as exc:
            self.status_var.set(f"Could not save settings: {exc}")

    def check_screen_size(self):
        current = tuple(pyautogui.size())
        if current == self.screen_size:
            return True
        self.screen_size = current
        self.click_regions.clear()
        self.exclusion_zones.clear()
        self.refresh_region_lists()
        self.save_settings()
        self.status_var.set("Primary display size changed. Reselect regions and exclusion zones.")
        return False

    def configuration(self):
        if not self.check_screen_size():
            raise ValueError("Screen resolution changed. Reselect click regions before starting.")
        if not self.click_regions:
            raise ValueError("Add at least one click region before starting.")

        def range_pair(a, b, label, integer=False, allow_zero=False):
            converter = int if integer else float
            try:
                minimum, maximum = converter(a.get()), converter(b.get())
            except ValueError as exc:
                raise ValueError(f"{label}: enter valid numbers.") from exc
            lower = 0 if integer or allow_zero else 0.1
            if not (math.isfinite(minimum) and math.isfinite(maximum) and lower <= minimum <= maximum <= 3600):
                raise ValueError(f"{label}: enter a range from {lower} to 3600, minimum first.")
            return minimum, maximum

        amount = range_pair(self.scroll_min_var, self.scroll_max_var, "Scroll steps", integer=True)
        after_scroll = range_pair(self.scroll_wait_min_var, self.scroll_wait_max_var, "Wait after scroll", allow_zero=True)
        after_click = range_pair(self.click_wait_min_var, self.click_wait_max_var, "Wait after click")
        click_positions = AllowedPositions(self.click_regions, self.exclusion_zones, self.screen_size)
        scroll_positions = AllowedPositions(self.click_regions, [], self.screen_size)
        stop_seconds = None
        if self.timer_enabled_var.get():
            try:
                hours = int(self.hours_var.get())
                minutes = int(self.minutes_var.get())
            except ValueError as exc:
                raise ValueError("Timer: enter whole numbers for hours and minutes.") from exc
            if not (0 <= hours <= 999 and 0 <= minutes <= 59 and (hours or minutes)):
                raise ValueError("Timer: use 0–999 hours and 0–59 minutes, with a duration greater than zero.")
            stop_seconds = hours * 3600 + minutes * 60
        return click_positions, scroll_positions, amount, after_scroll, after_click, stop_seconds

    def request_toggle(self):
        self.messages.put(("toggle", None))

    def request_stop(self):
        self.stop_event.set()
        self.run_event.set()
        self.messages.put(("stop", None))

    def toggle(self):
        if self.selecting or self.state == "stopping":
            return
        if self.state == "running":
            self.active_timer.pause()
            self.run_event.clear()
            self.state = "paused"
            self.toggle_button.configure(text="Resume")
            self.status_var.set("Paused. Ctrl + Shift + S to resume.")
            self.refresh_controls()
            return
        if self.state == "paused":
            self.active_timer.resume()
            self.run_event.set()
            self.state = "running"
            self.toggle_button.configure(text="Pause")
            self.status_var.set("Running: random scroll → click.")
            self.refresh_controls()
            return
        try:
            config = self.configuration()
        except ValueError as exc:
            if self.root.winfo_viewable():
                messagebox.showerror("Invalid settings", str(exc), parent=self.root)
            else:
                self.status_var.set(f"Cannot start: {exc}")
            return
        self.stop_event.clear()
        self.run_event.set()
        self.timer_expired.clear()
        self.finish_reason = None
        self.active_timer.begin(config[-1])
        self.state = "running"
        self.toggle_button.configure(text="Pause")
        self.status_var.set("Running: random scroll → click.")
        self.refresh_controls()
        self.worker = threading.Thread(target=self.automation_loop, args=(config,), daemon=True)
        self.worker.start()

    def stop(self):
        if self.state in ("idle", "stopping"):
            return
        self.active_timer.pause()
        self.stop_event.set()
        self.run_event.set()
        self.state = "stopping"
        self.toggle_button.configure(text="Stopping...")
        self.status_var.set("Stopping automation...")
        self.refresh_controls()

    def expire_timer(self):
        if not self.timer_expired.is_set():
            self.timer_expired.set()
            self.stop_event.set()
            self.run_event.set()
            self.messages.put(("timer_expired", None))

    def check_ready(self):
        while not self.stop_event.is_set():
            left = self.active_timer.remaining()
            if left is not None and left <= 0:
                self.expire_timer()
                return False
            if self.run_event.wait(timeout=0.05):
                return not self.stop_event.is_set()
        return False

    def interruptible_wait(self, seconds):
        remaining = seconds
        while remaining > 0:
            if not self.check_ready():
                return False
            chunk = min(remaining, 0.05)
            start = time.monotonic()
            if self.stop_event.wait(chunk):
                return False
            remaining -= time.monotonic() - start
        return self.check_ready()

    def automation_loop(self, config):
        click_positions, scroll_positions, amount, after_scroll, after_click, _ = config
        try:
            while self.check_ready():
                if tuple(pyautogui.size()) != self.screen_size:
                    self.messages.put(("screen_changed", None))
                    break
                scroll_steps = choose_scroll_steps(amount)
                if scroll_steps:
                    pyautogui.moveTo(*scroll_positions.sample(), duration=0.10)
                    if not self.check_ready():
                        break
                    pyautogui.scroll(scroll_steps)
                    if not self.interruptible_wait(random.uniform(*after_scroll)):
                        break
                if tuple(pyautogui.size()) != self.screen_size:
                    self.messages.put(("screen_changed", None))
                    break
                click_point = click_positions.sample()
                pyautogui.moveTo(*click_point, duration=0.10)
                if not self.check_ready():
                    break
                pyautogui.click(button="left")
                if not self.interruptible_wait(random.uniform(*after_click)):
                    break
        except pyautogui.FailSafeException:
            self.messages.put(("error", "Emergency fail-safe triggered at a screen corner."))
        except Exception as exc:
            self.messages.put(("error", f"Automation error: {exc}"))
        finally:
            self.messages.put(("finished", None))

    def _tray_image(self):
        """Draw an MIA monogram for the system tray."""
        image = Image.new("RGBA", (64, 64), (28, 50, 72, 255))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((2, 2, 61, 61), radius=15,
                               outline=(108, 191, 210, 255), width=3)
        draw.polygon([(16, 44), (16, 21), (24, 35), (32, 21), (32, 44)],
                     fill=(255, 255, 255, 255))
        draw.rectangle((38, 21, 43, 44), fill=(255, 255, 255, 255))
        draw.polygon([(47, 44), (51, 21), (55, 44)], fill=(255, 255, 255, 255))
        return image

    def minimize_to_tray(self):
        if self.selecting:
            return
        if self.tray_icon is None:
            menu = pystray.Menu(
                pystray.MenuItem("Open Mouse Interaction Automator",
                                 lambda icon, item: self.messages.put(("show_window", None)), default=True),
                pystray.MenuItem("Stop automation", lambda icon, item: self.request_stop()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit Mouse Interaction Automator",
                                 lambda icon, item: self.messages.put(("quit_app", None))),
            )
            self.tray_icon = pystray.Icon("mouse_interaction_automator", self._tray_image(), "MIA", menu)
            try:
                self.tray_icon.run_detached()
            except Exception as exc:
                self.tray_icon = None
                messagebox.showerror("System tray unavailable", str(exc), parent=self.root)
                return
        self.root.withdraw()

    def show_from_tray(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def process_messages(self):
        try:
            while True:
                kind, data = self.messages.get_nowait()
                if kind == "show_window":
                    self.show_from_tray()
                elif kind == "quit_app":
                    self.close()
                    return
                elif kind == "toggle":
                    self.toggle()
                elif kind == "stop":
                    self.stop()
                elif kind == "timer_expired":
                    self.finish_reason = "timer"
                    self.status_var.set("Automatic stop timer expired. Automation stopped.")
                elif kind == "screen_changed":
                    self.finish_reason = "screen"
                    self.stop_event.set()
                    self.run_event.set()
                    self.check_screen_size()
                elif kind == "error":
                    self.finish_reason = "error"
                    self.status_var.set(data)
                elif kind == "finished":
                    self.active_timer.pause()
                    self.state = "idle"
                    self.stop_event.set()
                    self.run_event.clear()
                    self.toggle_button.configure(text="Start")
                    self.refresh_controls()
                    if self.finish_reason not in ("timer", "error", "screen"):
                        self.status_var.set("Stopped. Ready to start again.")
        except queue.Empty:
            pass
        self.root.after(80, self.process_messages)

    def update_countdown(self):
        if self.state == "idle" and not self.selecting:
            self.check_screen_size()
        seconds_left = self.active_timer.remaining()
        if self.state == "idle" and not self.timer_enabled_var.get():
            self.countdown_var.set("Disabled")
        elif self.state == "idle" and self.timer_enabled_var.get() and seconds_left is None:
            try:
                seconds_left = max(0, int(self.hours_var.get()) * 3600 + int(self.minutes_var.get()) * 60)
            except ValueError:
                seconds_left = 0
            self.countdown_var.set(self.format_duration(seconds_left))
        elif seconds_left is None:
            self.countdown_var.set("Disabled")
        else:
            self.countdown_var.set(self.format_duration(seconds_left))
        self.root.after(150, self.update_countdown)

    @staticmethod
    def format_duration(seconds):
        seconds = max(0, math.ceil(seconds))
        hours, rest = divmod(seconds, 3600)
        minutes, seconds = divmod(rest, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def close(self):
        self.save_settings()
        self.stop_event.set()
        self.run_event.set()
        if self.hotkeys is not None:
            self.hotkeys.stop()
        if self.tray_icon is not None:
            self.tray_icon.stop()
            self.tray_icon = None
        self.root.destroy()


def main():
    root = tk.Tk()
    if sys.platform == "win32":
        icon_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")
        if os.path.isfile(icon_file):
            try:
                root.iconbitmap(icon_file)
            except tk.TclError:
                pass
    try:
        MouseAutomationApp(root)
    except Exception as exc:
        messagebox.showerror("Startup error", str(exc), parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
