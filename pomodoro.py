"""
Pomodoro Timer — a clean desktop tomato-clock with work/break cycling.
Double-click to run. Requires Python 3.7+ (stdlib only).
"""

import tkinter as tk
import time
import threading
import winsound
import json
from dataclasses import dataclass
from pathlib import Path

# ── config ──────────────────────────────────────────────────────────────────
SETTINGS_PATH = Path(__file__).with_suffix(".json")

@dataclass
class Config:
    work_minutes: int = 25
    short_break_minutes: int = 5
    long_break_minutes: int = 15
    long_break_interval: int = 4
    always_on_top: bool = True
    alarm_repeat: int = 3
    font_size_px: int = 64

    def save(self):
        SETTINGS_PATH.write_text(json.dumps(self.__dict__, indent=2))

    @classmethod
    def load(cls) -> "Config":
        if SETTINGS_PATH.exists():
            try:
                data = json.loads(SETTINGS_PATH.read_text())
                return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})
            except Exception:
                pass
        return cls()


# ── color scheme ────────────────────────────────────────────────────────────
BG         = "#1e1e2e"
SURFACE    = "#2a2a3c"
FG         = "#cdd6f4"
ACCENT     = "#f38ba8"
GREEN      = "#a6e3a1"
YELLOW     = "#f9e2af"
BLUE       = "#89b4fa"
MUTED      = "#6c7086"
BTN_BG     = "#3b3b52"
BTN_HOVER  = "#4a4a64"
RING_R     = 130

# ── helpers ─────────────────────────────────────────────────────────────────
def fmt_time(seconds: int) -> str:
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"


def play_alarm():
    freq, dur = 880, 200
    for _ in range(Config.load().alarm_repeat):
        winsound.Beep(freq, dur)
        time.sleep(0.15)
        winsound.Beep(freq + 200, dur)
        time.sleep(0.15)


# ── circular progress canvas ────────────────────────────────────────────────
class CircleProgress(tk.Canvas):
    def __init__(self, parent, **kw):
        super().__init__(parent, width=300, height=300,
                         bg=BG, highlightthickness=0, **kw)

    def draw(self, fraction: float, color: str):
        self.delete("all")
        cx = cy = 150
        r, w = RING_R, 12
        self.create_arc(cx - r, cy - r, cx + r, cy + r,
                        start=90, extent=-359.9, style="arc",
                        outline=MUTED, width=w)
        angle = 360 * fraction
        if angle >= 0.5:
            self.create_arc(cx - r, cy - r, cx + r, cy + r,
                            start=90, extent=-angle, style="arc",
                            outline=color, width=w)


# ── main app ────────────────────────────────────────────────────────────────
class PomodoroApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = Config.load()
        self.title("Pomodoro")
        self.configure(bg=BG)
        self.resizable(False, False)

        try:
            self.iconbitmap(default="tomato.ico")
        except Exception:
            pass

        self.running   = False
        self.paused    = False
        self.phase     = "work"
        self.completed = 0
        self.remaining = self.cfg.work_minutes * 60
        self.total     = self.remaining
        self._tick_id  = None
        self._blink_id = None

        self._build_ui()
        self._update_display()

        if self.cfg.always_on_top:
            self.attributes("-topmost", True)

        self.bind("<space>", lambda e: self._toggle())
        self.bind("<Escape>", lambda e: self._reset())
        self.bind("<Control-s>", lambda e: self._open_settings())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── layout ──────────────────────────────────────────────────────────
    def _build_ui(self):
        self._main = tk.Frame(self, bg=BG, padx=28, pady=20)
        self._main.pack()

        self.phase_lbl = tk.Label(self._main, text="Focus",
                                  font=("Segoe UI", 14, "bold"), bg=BG, fg=ACCENT)
        self.phase_lbl.pack(pady=(0, 6))

        ring_frame = tk.Frame(self._main, bg=BG)
        ring_frame.pack()
        self.canvas = CircleProgress(ring_frame)
        self.canvas.pack()

        self.timer_lbl = tk.Label(ring_frame, text="25:00",
                                  font=("Segoe UI", self.cfg.font_size_px, "bold"),
                                  bg=BG, fg=FG)
        self.timer_lbl.place(relx=0.5, rely=0.5, anchor="center", y=-4)

        self.dots_frame = tk.Frame(self._main, bg=BG)
        self.dots_frame.pack(pady=(6, 2))
        self.dot_labels: list[tk.Label] = []
        self._rebuild_dots()

        self.info_lbl = tk.Label(self._main, text="", font=("Segoe UI", 10),
                                 bg=BG, fg=MUTED)
        self.info_lbl.pack(pady=(2, 8))

        btn_frame = tk.Frame(self._main, bg=BG)
        btn_frame.pack()

        self.start_btn = self._make_btn(btn_frame, "▶  Start", ACCENT, self._toggle)
        self.start_btn.pack(side="left", padx=6)

        self.reset_btn = self._make_btn(btn_frame, "↺  Reset", MUTED, self._reset)
        self.reset_btn.pack(side="left", padx=6)

        gear = tk.Label(btn_frame, text="⚙", font=("Segoe UI", 14),
                        bg=BG, fg=MUTED, cursor="hand2")
        gear.pack(side="left", padx=(12, 0))
        gear.bind("<Button-1>", lambda e: self._open_settings())

    def _make_btn(self, parent, text, color, cmd):
        w = 110
        frm = tk.Frame(parent, bg=BTN_BG, cursor="hand2", width=w, height=38)
        frm.pack_propagate(False)
        lbl = tk.Label(frm, text=text, font=("Segoe UI", 12, "bold"),
                       bg=BTN_BG, fg=color)
        lbl.pack(expand=True)

        def on_enter(e):
            frm.configure(bg=BTN_HOVER)
            lbl.configure(bg=BTN_HOVER)
        def on_leave(e):
            frm.configure(bg=BTN_BG)
            lbl.configure(bg=BTN_BG)

        for wgt in (frm, lbl):
            wgt.bind("<Enter>", on_enter)
            wgt.bind("<Leave>", on_leave)
            wgt.bind("<Button-1>", lambda e: cmd())
        return frm

    def _rebuild_dots(self):
        for lbl in self.dot_labels:
            lbl.destroy()
        self.dot_labels.clear()
        for i in range(self.cfg.long_break_interval):
            lbl = tk.Label(self.dots_frame, text="●", font=("Segoe UI", 16),
                           bg=BG, fg=MUTED)
            lbl.pack(side="left", padx=4)
            self.dot_labels.append(lbl)

    # ── state machine ───────────────────────────────────────────────────
    def _toggle(self):
        if not self.running:
            self._start()
        else:
            self._pause_resume()

    def _start(self):
        self.running = True
        self.paused = False
        self._set_btn("⏸  Pause")
        self._tick()

    def _pause_resume(self):
        self.paused = not self.paused
        if self.paused:
            self._set_btn("▶  Resume")
            if self._tick_id:
                self.after_cancel(self._tick_id)
                self._tick_id = None
        else:
            self._set_btn("⏸  Pause")
            self._tick()

    def _reset(self):
        self.running = False
        self.paused = False
        if self._tick_id:
            self.after_cancel(self._tick_id)
            self._tick_id = None
        if self._blink_id:
            self.after_cancel(self._blink_id)
            self._blink_id = None
        self.remaining = self._phase_duration()
        self.total = self.remaining
        self._set_btn("▶  Start")
        self._update_display()

    def _tick(self):
        if self.paused or not self.running:
            return
        if self.remaining <= 0:
            self._on_session_end()
            return
        self.remaining -= 1
        self._update_display()
        self._tick_id = self.after(1000, self._tick)

    def _on_session_end(self):
        self.running = False
        if self._tick_id:
            self.after_cancel(self._tick_id)
            self._tick_id = None

        threading.Thread(target=play_alarm, daemon=True).start()

        if self.phase == "work":
            self.completed += 1
            self._update_dots()
            if self.completed % self.cfg.long_break_interval == 0:
                self.phase = "long_break"
                self.remaining = self.cfg.long_break_minutes * 60
            else:
                self.phase = "short_break"
                self.remaining = self.cfg.short_break_minutes * 60
            self.total = self.remaining

        elif self.phase == "short_break":
            self.phase = "work"
            self.remaining = self.cfg.work_minutes * 60
            self.total = self.remaining

        elif self.phase == "long_break":
            self.phase = "work"
            self.completed = 0
            self.remaining = self.cfg.work_minutes * 60
            self.total = self.remaining
            self._update_dots()

        self._set_btn("▶  Start")
        self._update_display()
        self._blink_phase()

    def _blink_phase(self):
        count = [0]

        def blink():
            if count[0] >= 6:
                self.phase_lbl.configure(fg=MUTED)
                self._blink_id = None
                return
            color = ACCENT if count[0] % 2 == 0 else MUTED
            self.phase_lbl.configure(fg=color)
            count[0] += 1
            self._blink_id = self.after(400, blink)

        blink()

    # ── display ─────────────────────────────────────────────────────────
    def _update_display(self):
        self.timer_lbl.configure(text=fmt_time(self.remaining))
        frac = 1 - (self.remaining / self.total) if self.total > 0 else 0

        if self.phase == "work":
            color, name = ACCENT, "Focus"
        elif self.phase == "short_break":
            color, name = GREEN, "Short Break"
        else:
            color, name = YELLOW, "Long Break"

        self.canvas.draw(frac, color)
        if not self._blink_id:
            self.phase_lbl.configure(text=name, fg=color)
        self.info_lbl.configure(text=f"Session {self.completed + 1} / {self.cfg.long_break_interval}")

    def _update_dots(self):
        n = self.completed % self.cfg.long_break_interval
        for i, lbl in enumerate(self.dot_labels):
            lbl.configure(fg=ACCENT if i < n else MUTED)

    def _set_btn(self, text):
        for child in self.start_btn.winfo_children():
            child.configure(text=text)

    def _phase_duration(self) -> int:
        if self.phase == "work":
            return self.cfg.work_minutes * 60
        elif self.phase == "short_break":
            return self.cfg.short_break_minutes * 60
        else:
            return self.cfg.long_break_minutes * 60

    # ── settings ────────────────────────────────────────────────────────
    def _open_settings(self):
        SettingsDialog(self, self.cfg, self._on_config_changed)

    def _on_config_changed(self):
        self.cfg = Config.load()
        if self.cfg.always_on_top:
            self.attributes("-topmost", True)
        else:
            self.attributes("-topmost", False)
        self._rebuild_dots()
        self._reset()

    def _on_close(self):
        self.cfg.save()
        self.destroy()


# ── settings dialog ─────────────────────────────────────────────────────────
class SettingsDialog(tk.Toplevel):
    def __init__(self, parent, cfg: Config, on_save):
        super().__init__(parent)
        self.cfg = cfg
        self.on_save = on_save
        self.title("Settings")
        self.configure(bg=SURFACE)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        frm = tk.Frame(self, bg=SURFACE, padx=24, pady=20)
        frm.pack()

        tk.Label(frm, text="Settings", font=("Segoe UI", 14, "bold"),
                 bg=SURFACE, fg=FG).pack(anchor="w", pady=(0, 14))

        self._spin(frm, "Work (min)", cfg.work_minutes, 1, 120, "work")
        self._spin(frm, "Short Break (min)", cfg.short_break_minutes, 1, 60, "sbreak")
        self._spin(frm, "Long Break (min)", cfg.long_break_minutes, 1, 60, "lbreak")
        self._spin(frm, "Long break every N sessions", cfg.long_break_interval, 1, 10, "interval")

        self.top_var = tk.BooleanVar(value=cfg.always_on_top)
        tk.Checkbutton(frm, text="Always on top", variable=self.top_var,
                       bg=SURFACE, fg=FG, selectcolor=SURFACE,
                       activebackground=SURFACE, activeforeground=FG,
                       font=("Segoe UI", 11)).pack(anchor="w", pady=(8, 4))

        self.alarm_var = tk.IntVar(value=cfg.alarm_repeat)
        self._spin(frm, "Alarm beeps", cfg.alarm_repeat, 1, 10, "alarm")

        btn_row = tk.Frame(frm, bg=SURFACE)
        btn_row.pack(pady=(16, 0))
        tk.Button(btn_row, text="Save", font=("Segoe UI", 11, "bold"),
                  bg=ACCENT, fg=BG, activebackground=ACCENT, activeforeground=BG,
                  relief="flat", padx=20, pady=4, cursor="hand2",
                  command=self._save).pack(side="left", padx=6)
        tk.Button(btn_row, text="Cancel", font=("Segoe UI", 11),
                  bg=BTN_BG, fg=FG, activebackground=BTN_HOVER, activeforeground=FG,
                  relief="flat", padx=20, pady=4, cursor="hand2",
                  command=self.destroy).pack(side="left", padx=6)

        self.update_idletasks()
        self._center(parent)

    def _spin(self, parent, label, initial, lo, hi, attr):
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, font=("Segoe UI", 11),
                 bg=SURFACE, fg=FG, width=26, anchor="w").pack(side="left")
        var = tk.IntVar(value=initial)
        setattr(self, f"_{attr}_var", var)
        sp = tk.Spinbox(row, from_=lo, to=hi, textvariable=var, width=6,
                        font=("Segoe UI", 11), bg=SURFACE, fg=FG,
                        buttonbackground=BTN_BG, justify="center",
                        readonlybackground=SURFACE)
        sp.pack(side="left")

    def _save(self):
        self.cfg.work_minutes        = self._work_var.get()
        self.cfg.short_break_minutes = self._sbreak_var.get()
        self.cfg.long_break_minutes  = self._lbreak_var.get()
        self.cfg.long_break_interval = self._interval_var.get()
        self.cfg.always_on_top       = self.top_var.get()
        self.cfg.alarm_repeat        = self._alarm_var.get()
        self.cfg.save()
        self.on_save()
        self.destroy()

    def _center(self, parent):
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_x()
        py = parent.winfo_y()
        w = self.winfo_reqwidth()
        h = self.winfo_reqheight()
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
        self.geometry(f"+{x}+{y}")


if __name__ == "__main__":
    PomodoroApp().mainloop()
