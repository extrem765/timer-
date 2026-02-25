"""
Pomodoro Pulse - Desktop Timer for Windows
==========================================
Requirements: pip install customtkinter pygame
To build .exe: pip install pyinstaller
               pyinstaller --onefile --windowed --name "PomodoroP ulse" "PomodoroP ulse.py"
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import font as tkfont
import json
import os
import math
import time
import threading
from datetime import datetime, date

# ── Try importing pygame for sound ──────────────────────────────────────────
try:
    import pygame
    pygame.mixer.init(frequency=44100, size=-16, channels=1, buffer=512)
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False

# ── Theme constants ──────────────────────────────────────────────────────────
BG         = "#16161d"
BG2        = "#1e1e27"
BG3        = "#252531"
CARD       = "#1e1e2a"
BORDER     = "#2e2e3e"
BLUE       = "#3b9eff"
BLUE_DIM   = "#1a4a80"
GREEN      = "#4ade80"
ORANGE     = "#fb923c"
TEXT       = "#e8e8f0"
TEXT_DIM   = "#7a7a96"
TEXT_MUTED = "#45455a"

DATA_FILE = os.path.join(os.path.expanduser("~"), ".pomodoro_pulse_data.json")

# ── Persistence ──────────────────────────────────────────────────────────────
def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "settings": {"focus": 25, "short": 5, "long": 15, "interval": 4,
                     "sound": True, "auto_break": False, "auto_focus": False},
        "stats": {"total_focus_min": 0, "pomodoros": 0, "streak": 1,
                  "last_date": "", "interruptions_total": 0},
        "history": []
    }

def save_data(data):
    try:
        with open(DATA_FILE, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

# ── Sound ────────────────────────────────────────────────────────────────────
def play_complete_sound():
    if not PYGAME_AVAILABLE:
        # Fallback: Windows beep
        try:
            import winsound
            for freq in [523, 659, 784, 1047]:
                winsound.Beep(freq, 200)
        except Exception:
            pass
        return
    try:
        sample_rate = 44100
        duration    = 0.25
        notes       = [523, 659, 784, 1047]
        import array, struct
        samples = []
        for freq in notes:
            for i in range(int(sample_rate * duration)):
                t = i / sample_rate
                val = int(32767 * math.sin(2 * math.pi * freq * t) *
                          max(0, 1 - t / duration))
                samples.append(struct.pack('<h', val))
            samples.extend([struct.pack('<h', 0)] * int(sample_rate * 0.05))
        raw = b"".join(samples)
        snd = pygame.mixer.Sound(buffer=raw)
        snd.play()
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════════════════
#  MAIN APP
# ═══════════════════════════════════════════════════════════════════════════
class PomodoroApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Pomodoro Pulse")
        self.geometry("860x640")
        self.minsize(700, 520)
        self.configure(fg_color=BG)

        # ── State ──
        self.data      = load_data()
        self.settings  = self.data["settings"]
        self.stats     = self.data["stats"]
        self.history   = self.data["history"]

        self.mode      = "focus"   # focus | short | long
        self.running   = False
        self.seconds   = self.settings["focus"] * 60
        self.cycle     = 1
        self.interrupts = 0
        self._timer_id  = None
        self._tick_count = 0

        # Fullscreen window ref
        self.fs_win = None

        self._update_streak()
        self._build_ui()
        self._update_display()

        self.bind("<space>", lambda e: self.toggle_timer())
        self.bind("<KeyPress-f>", lambda e: self.open_fullscreen())
        self.bind("<KeyPress-F>", lambda e: self.open_fullscreen())

    # ── Streak ────────────────────────────────────────────────────────────
    def _update_streak(self):
        today = str(date.today())
        last  = self.stats.get("last_date", "")
        if last == "":
            self.stats["streak"] = 1
        # keep as is; increment when pomodoro completes

    # ── UI BUILD ──────────────────────────────────────────────────────────
    def _build_ui(self):
        # ── Sidebar ──
        self.sidebar = ctk.CTkFrame(self, fg_color=BG2, width=64, corner_radius=0,
                                     border_width=1, border_color=BORDER)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        logo = ctk.CTkLabel(self.sidebar, text="P",
                            font=ctk.CTkFont(family="Consolas", size=18, weight="bold"),
                            fg_color=BLUE, text_color="white",
                            width=38, height=38, corner_radius=10)
        logo.pack(pady=(16,20))

        self.nav_btns = {}
        nav_items = [("timer", "⏱", "Таймер"), ("history", "≡", "Історія"), ("settings", "⚙", "Налаштування")]
        for key, icon, tip in nav_items:
            btn = ctk.CTkButton(self.sidebar, text=icon, width=38, height=38,
                                fg_color="transparent", hover_color=BG3,
                                text_color=TEXT_MUTED, corner_radius=10,
                                font=ctk.CTkFont(size=18),
                                command=lambda k=key: self.show_page(k))
            btn.pack(pady=4)
            self.nav_btns[key] = btn

        # ── Content area ──
        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.pack(side="left", fill="both", expand=True)

        self.pages = {}
        self._build_timer_page()
        self._build_history_page()
        self._build_settings_page()

        self.show_page("timer")

        # Status bar
        self.statusbar = ctk.CTkLabel(self.content, text="Готовий до фокусу.",
                                       font=ctk.CTkFont(size=11), text_color=TEXT_MUTED,
                                       anchor="w")
        self.statusbar.pack(side="bottom", fill="x", padx=16, pady=6)

    # ── Timer page ────────────────────────────────────────────────────────
    def _build_timer_page(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["timer"] = page

        # Timer card
        card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=20,
                             border_width=1, border_color=BORDER)
        card.pack(fill="x", padx=32, pady=(28, 0))

        # Canvas for arc progress
        self.arc_canvas = tk.Canvas(card, width=320, height=320,
                                     bg=CARD, highlightthickness=0)
        self.arc_canvas.pack(pady=(24, 0))

        # Mode badge (overlay on canvas)
        self.mode_lbl = ctk.CTkLabel(card, text="FOCUS TIME",
                                      font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
                                      fg_color=BG3, text_color=BLUE,
                                      corner_radius=20, width=120, height=26)
        self.mode_lbl.place(in_=card, relx=0.5, rely=0.0, anchor="n", y=20)

        # Timer digits
        self.timer_lbl = ctk.CTkLabel(card, text="25:00",
                                       font=ctk.CTkFont(family="Consolas", size=72, weight="bold"),
                                       text_color=BLUE, cursor="hand2")
        self.timer_lbl.pack()
        self.timer_lbl.bind("<Button-1>", lambda e: self.open_fullscreen())

        # Hint
        ctk.CTkLabel(card, text="[клік → повний екран]  [F] → повний екран  [Пробіл] → старт/пауза",
                     font=ctk.CTkFont(size=10), text_color=TEXT_MUTED).pack(pady=(0,4))

        # Cycle / interrupts
        self.meta_lbl = ctk.CTkLabel(card, text="Цикл #1  •  Перерви: 0",
                                      font=ctk.CTkFont(size=13), text_color=TEXT_DIM)
        self.meta_lbl.pack(pady=(0, 20))

        # Controls
        ctrl = ctk.CTkFrame(page, fg_color="transparent")
        ctrl.pack(pady=16)

        self.reset_btn = ctk.CTkButton(ctrl, text="↺", width=42, height=42,
                                        fg_color=BG3, hover_color=BORDER,
                                        text_color=TEXT_DIM, corner_radius=12,
                                        font=ctk.CTkFont(size=18),
                                        command=self.reset_timer)
        self.reset_btn.pack(side="left", padx=6)

        self.main_btn = ctk.CTkButton(ctrl, text="▶  Почати фокус", width=200, height=44,
                                       fg_color=BLUE, hover_color="#2d8ef0",
                                       text_color="white", corner_radius=22,
                                       font=ctk.CTkFont(size=15, weight="bold"),
                                       command=self.toggle_timer)
        self.main_btn.pack(side="left", padx=6)

        self.skip_btn = ctk.CTkButton(ctrl, text="⏭", width=42, height=42,
                                       fg_color=BG3, hover_color=BORDER,
                                       text_color=TEXT_DIM, corner_radius=12,
                                       font=ctk.CTkFont(size=16),
                                       command=self.skip_phase)
        self.skip_btn.pack(side="left", padx=6)

        # Tags row
        tags_row = ctk.CTkFrame(page, fg_color="transparent")
        tags_row.pack(fill="x", padx=32, pady=(0, 4))
        tags_row.columnconfigure(0, weight=1)
        tags_row.columnconfigure(1, weight=1)

        ctk.CTkLabel(tags_row, text="ТЕГИ", font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=TEXT_DIM).grid(row=0, column=1, sticky="w", padx=8, pady=(4,2))
        self.tags_entry = ctk.CTkEntry(tags_row, placeholder_text="Додати теги...",
                                        fg_color=BG3, border_color=BORDER,
                                        text_color=TEXT_DIM, placeholder_text_color=TEXT_MUTED,
                                        corner_radius=10, height=36)
        self.tags_entry.grid(row=1, column=1, sticky="ew", padx=8)

        # Stats row
        stats_frame = ctk.CTkFrame(page, fg_color="transparent")
        stats_frame.pack(fill="x", padx=32, pady=(8, 0))
        for i in range(5):
            stats_frame.columnconfigure(i, weight=1)

        stat_defs = [
            ("stat_focus",    "ФОКУС",     "0 хв"),
            ("stat_pomodoros","ПОМОДОРО",  "0"),
            ("stat_streak",   "СЕРІЯ",     "1 дн"),
            ("stat_interrupts","ПЕРЕРВИ",  "0"),
            ("stat_avg",      "СЕР/ДЕНЬ",  "0 хв"),
        ]
        self.stat_labels = {}
        for i, (key, title, val) in enumerate(stat_defs):
            f = ctk.CTkFrame(stats_frame, fg_color=CARD, corner_radius=14,
                              border_width=1, border_color=BORDER)
            f.grid(row=0, column=i, sticky="ew", padx=4)
            ctk.CTkLabel(f, text=title, font=ctk.CTkFont(size=10, weight="bold"),
                         text_color=TEXT_MUTED).pack(pady=(10,2))
            lbl = ctk.CTkLabel(f, text=val, font=ctk.CTkFont(size=18, weight="bold"),
                                text_color=TEXT)
            lbl.pack(pady=(0,10))
            self.stat_labels[key] = lbl

    # ── History page ──────────────────────────────────────────────────────
    def _build_history_page(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["history"] = page

        ctk.CTkLabel(page, text="Історія сесій",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=TEXT).pack(anchor="w", padx=32, pady=(28,16))

        self.hist_scroll = ctk.CTkScrollableFrame(page, fg_color="transparent",
                                                   scrollbar_button_color=BG3)
        self.hist_scroll.pack(fill="both", expand=True, padx=32, pady=(0, 16))

    def _render_history(self):
        for w in self.hist_scroll.winfo_children():
            w.destroy()
        if not self.history:
            ctk.CTkLabel(self.hist_scroll, text="Ще немає завершених сесій",
                         text_color=TEXT_MUTED, font=ctk.CTkFont(size=13)).pack(pady=20)
            return
        mode_map = {"focus": ("ФОКУС", BLUE), "short": ("КОРОТКА ПАУЗА", GREEN),
                    "long":  ("ДОВГА ПАУЗА", ORANGE)}
        for item in reversed(self.history[-50:]):
            row = ctk.CTkFrame(self.hist_scroll, fg_color=CARD, corner_radius=12,
                                border_width=1, border_color=BORDER)
            row.pack(fill="x", pady=4)
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", padx=16, pady=10)
            m_label, m_color = mode_map.get(item.get("mode","focus"), ("ФОКУС", BLUE))
            ctk.CTkLabel(left, text=m_label,
                         font=ctk.CTkFont(size=11, weight="bold"),
                         text_color=m_color).pack(anchor="w")
            ctk.CTkLabel(left, text=f"{item.get('time','')} · {item.get('duration',0)} хв",
                         font=ctk.CTkFont(size=12), text_color=TEXT_DIM).pack(anchor="w")
            ctk.CTkLabel(row, text=f"перерви: {item.get('interruptions',0)}",
                         font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(side="right", padx=16)

    # ── Settings page ─────────────────────────────────────────────────────
    def _build_settings_page(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["settings"] = page

        ctk.CTkLabel(page, text="Налаштування",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=TEXT).pack(anchor="w", padx=32, pady=(28,16))

        scroll = ctk.CTkScrollableFrame(page, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=32, pady=(0,16))

        # Timer settings card
        tcard = ctk.CTkFrame(scroll, fg_color=CARD, corner_radius=16,
                              border_width=1, border_color=BORDER)
        tcard.pack(fill="x", pady=(0,12))
        ctk.CTkLabel(tcard, text="Час таймера",
                     font=ctk.CTkFont(size=15, weight="bold"),
                     text_color=TEXT).pack(anchor="w", padx=24, pady=(18,12))

        grid = ctk.CTkFrame(tcard, fg_color="transparent")
        grid.pack(fill="x", padx=24, pady=(0,18))
        grid.columnconfigure(0, weight=1); grid.columnconfigure(1, weight=1)

        def num_field(parent, label, key, row, col):
            ctk.CTkLabel(parent, text=label, font=ctk.CTkFont(size=12, weight="bold"),
                         text_color=TEXT_DIM).grid(row=row*2, column=col, sticky="w", padx=8, pady=(8,2))
            var = tk.StringVar(value=str(self.settings[key]))
            entry = ctk.CTkEntry(parent, textvariable=var,
                                  fg_color=BG3, border_color=BORDER,
                                  text_color=TEXT, corner_radius=10, height=38)
            entry.grid(row=row*2+1, column=col, sticky="ew", padx=8, pady=(0,4))
            return var

        self.sv_focus    = num_field(grid, "Фокус (хв)",          "focus",    0, 0)
        self.sv_short    = num_field(grid, "Коротка пауза (хв)",  "short",    0, 1)
        self.sv_long     = num_field(grid, "Довга пауза (хв)",    "long",     1, 0)
        self.sv_interval = num_field(grid, "Інтервал довгої паузи","interval", 1, 1)

        # Toggles card
        tgcard = ctk.CTkFrame(scroll, fg_color=CARD, corner_radius=16,
                               border_width=1, border_color=BORDER)
        tgcard.pack(fill="x", pady=(0,12))
        ctk.CTkLabel(tgcard, text="Параметри",
                     font=ctk.CTkFont(size=15, weight="bold"),
                     text_color=TEXT).pack(anchor="w", padx=24, pady=(18,8))

        self.toggle_vars = {}
        toggles = [
            ("sound",      "Звукові сповіщення",  "Сигнал при завершенні таймера"),
            ("auto_break", "Автостарт перерв",    "Автоматично починати паузу після фокусу"),
            ("auto_focus", "Автостарт фокусу",    "Автоматично починати фокус після паузи"),
        ]
        for key, title, desc in toggles:
            row = ctk.CTkFrame(tgcard, fg_color="transparent")
            row.pack(fill="x", padx=24, pady=6)
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="both", expand=True)
            ctk.CTkLabel(left, text=title, font=ctk.CTkFont(size=14, weight="bold"),
                         text_color=TEXT).pack(anchor="w")
            ctk.CTkLabel(left, text=desc, font=ctk.CTkFont(size=11),
                         text_color=TEXT_MUTED).pack(anchor="w")
            sw = ctk.CTkSwitch(row, text="", onvalue=True, offvalue=False,
                                fg_color=BORDER, progress_color=BLUE,
                                button_color="white", button_hover_color="#ddd")
            sw.pack(side="right")
            if self.settings.get(key, False):
                sw.select()
            self.toggle_vars[key] = sw
        ctk.CTkFrame(tgcard, fg_color=BORDER, height=1).pack(fill="x", padx=24)
        ctk.CTkFrame(tgcard, fg_color="transparent", height=12).pack()

        ctk.CTkButton(scroll, text="💾  Зберегти налаштування", height=42,
                      fg_color=BLUE, hover_color="#2d8ef0",
                      font=ctk.CTkFont(size=14, weight="bold"),
                      corner_radius=10, command=self.save_settings).pack(anchor="w", pady=4)

    # ── Navigation ────────────────────────────────────────────────────────
    def show_page(self, name):
        for key, page in self.pages.items():
            page.pack_forget()
        for key, btn in self.nav_btns.items():
            btn.configure(text_color=TEXT_MUTED, fg_color="transparent")
        self.pages[name].pack(fill="both", expand=True)
        self.nav_btns[name].configure(text_color=BLUE, fg_color=BG3)
        if name == "history":
            self._render_history()

    # ── Timer logic ───────────────────────────────────────────────────────
    def get_mode_duration(self):
        if self.mode == "focus": return self.settings["focus"] * 60
        if self.mode == "short": return self.settings["short"] * 60
        return self.settings["long"] * 60

    def toggle_timer(self):
        if self.running:
            if self.mode == "focus":
                self.interrupts += 1
            self.running = False
            if self._timer_id:
                self.after_cancel(self._timer_id)
                self._timer_id = None
        else:
            self.running = True
            self._tick()
        self._update_display()

    def _tick(self):
        if not self.running:
            return
        self.seconds -= 1
        self._tick_count += 1
        if self.mode == "focus":
            self.stats["total_focus_min"] = (
                self.stats.get("total_focus_min", 0) + 1/60)
        if self.seconds <= 0:
            self._phase_complete()
        else:
            self._update_display()
            self._timer_id = self.after(1000, self._tick)

    def _phase_complete(self):
        self.running = False
        self._timer_id = None
        threading.Thread(target=play_complete_sound, daemon=True).start()

        completed = self.mode
        dur = self.settings[completed] if completed in ["focus","short","long"] else (
              self.settings["focus"] if completed == "focus" else
              self.settings["short"] if completed == "short" else self.settings["long"])
        dur = (self.settings["focus"]   if completed == "focus" else
               self.settings["short"]   if completed == "short" else self.settings["long"])

        self.history.append({
            "mode": completed,
            "duration": dur,
            "time": datetime.now().strftime("%H:%M"),
            "interruptions": self.interrupts if completed == "focus" else 0
        })

        if completed == "focus":
            self.stats["pomodoros"] = self.stats.get("pomodoros", 0) + 1
            today = str(date.today())
            if self.stats.get("last_date","") != today:
                if self.stats.get("last_date","") == str(date.today().__class__.fromordinal(
                        date.today().toordinal()-1)):
                    self.stats["streak"] = self.stats.get("streak",1) + 1
                else:
                    self.stats["streak"] = 1
                self.stats["last_date"] = today
            self.interrupts = 0
            p = self.stats["pomodoros"]
            if p % self.settings["interval"] == 0:
                self.mode = "long"
                self.cycle += 1
            else:
                self.mode = "short"
        else:
            self.mode = "focus"
            if completed == "long":
                self.cycle += 1

        self.seconds = self.get_mode_duration()
        self.data["history"] = self.history
        save_data(self.data)
        self._update_display()
        self._show_toast("✓ Завершено!", f"{'Фокус' if completed=='focus' else 'Пауза'} закінчилась")

        auto = (completed == "focus" and self.settings.get("auto_break")) or \
               (completed != "focus" and self.settings.get("auto_focus"))
        if auto:
            self.after(1500, lambda: (setattr(self,'running',True), self._tick(), self._update_display()))

    def reset_timer(self):
        self.running = False
        if self._timer_id:
            self.after_cancel(self._timer_id)
            self._timer_id = None
        self.seconds = self.get_mode_duration()
        self._update_display()

    def skip_phase(self):
        self.running = False
        if self._timer_id:
            self.after_cancel(self._timer_id)
            self._timer_id = None
        if self.mode == "focus":
            p = self.stats.get("pomodoros", 0)
            self.mode = "long" if (p+1) % self.settings["interval"] == 0 else "short"
        else:
            self.mode = "focus"
        self.seconds = self.get_mode_duration()
        self._update_display()

    # ── Display update ────────────────────────────────────────────────────
    def _update_display(self):
        m   = self.seconds // 60
        s   = self.seconds % 60
        t   = f"{m:02d}:{s:02d}"
        total  = self.get_mode_duration()
        ratio  = self.seconds / total if total > 0 else 1

        color  = BLUE if self.mode == "focus" else (GREEN if self.mode == "short" else ORANGE)
        labels = {"focus": "FOCUS TIME", "short": "SHORT BREAK", "long": "LONG BREAK"}
        label  = labels[self.mode]

        self.timer_lbl.configure(text=t, text_color=color)
        self.mode_lbl.configure(text=label, text_color=color)
        self.meta_lbl.configure(text=f"Цикл #{self.cycle}  •  Перерви: {self.interrupts}")

        btn_text = ("⏸  Пауза" if self.running else
                    ("▶  Почати фокус" if self.mode=="focus" else "▶  Почати паузу"))
        self.main_btn.configure(text=btn_text,
                                 fg_color=(BG3 if self.running else BLUE),
                                 text_color=(TEXT_DIM if self.running else "white"))

        # Draw arc on canvas
        self._draw_arc(ratio, color)

        # Stats
        tf = self.stats.get("total_focus_min", 0)
        h_, m_ = int(tf)//60, int(tf)%60
        self.stat_labels["stat_focus"].configure(
            text=f"{h_}г {m_}хв" if h_>0 else f"{m_} хв")
        self.stat_labels["stat_pomodoros"].configure(text=str(self.stats.get("pomodoros",0)))
        self.stat_labels["stat_streak"].configure(text=f"{self.stats.get('streak',1)} дн")
        self.stat_labels["stat_interrupts"].configure(text=str(self.stats.get("interruptions_total",0)+self.interrupts))
        p = self.stats.get("pomodoros",0)
        avg = int(tf/p) if p>0 else 0
        self.stat_labels["stat_avg"].configure(text=f"{avg} хв")

        status = "🎯 Фокус активний..." if (self.running and self.mode=="focus") else \
                 "☕ Перерва..." if self.running else "Готовий до фокусу."
        self.statusbar.configure(text=status)

        # Sync fullscreen if open
        if self.fs_win and self.fs_win.winfo_exists():
            self.fs_win.sync(t, color, label, ratio,
                              self.cycle, self.interrupts, self.running, self.mode)

    def _draw_arc(self, ratio, color, canvas=None, size=320):
        c = canvas or self.arc_canvas
        c.delete("all")
        pad  = 20
        x0, y0 = pad, pad
        x1, y1 = size-pad, size-pad
        # Background ring
        c.create_arc(x0,y0,x1,y1, start=90, extent=360,
                     outline=BG3, width=8, style="arc")
        # Progress arc
        if ratio > 0:
            extent = -(1-ratio)*360
            c.create_arc(x0,y0,x1,y1, start=90, extent=extent,
                         outline=color, width=8, style="arc")
        # Dot at end position
        angle_rad = math.radians(90 + (1-ratio)*360)
        cx, cy = size/2, size/2
        r = (size/2) - pad
        dx = cx + r * math.cos(angle_rad)
        dy = cy - r * math.sin(angle_rad)
        c.create_oval(dx-5,dy-5,dx+5,dy+5, fill=color, outline="")

    # ── Toast notification ────────────────────────────────────────────────
    def _show_toast(self, title, body):
        toast = ctk.CTkToplevel(self)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.configure(fg_color=CARD)
        w, h = 280, 68
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        toast.geometry(f"{w}x{h}+{sw-w-20}+{sh-h-60}")
        ctk.CTkLabel(toast, text=title,
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT).pack(anchor="w", padx=16, pady=(10,2))
        ctk.CTkLabel(toast, text=body,
                     font=ctk.CTkFont(size=11), text_color=TEXT_DIM).pack(anchor="w", padx=16)
        toast.after(3000, toast.destroy)

    # ── Fullscreen ────────────────────────────────────────────────────────
    def open_fullscreen(self):
        if self.fs_win and self.fs_win.winfo_exists():
            self.fs_win.lift()
            return
        self.fs_win = FullscreenWindow(self)

    # ── Settings save ─────────────────────────────────────────────────────
    def save_settings(self):
        try:
            self.settings["focus"]    = int(self.sv_focus.get())
            self.settings["short"]    = int(self.sv_short.get())
            self.settings["long"]     = int(self.sv_long.get())
            self.settings["interval"] = int(self.sv_interval.get())
        except ValueError:
            pass
        for key, sw in self.toggle_vars.items():
            self.settings[key] = bool(sw.get())
        if not self.running:
            self.seconds = self.get_mode_duration()
        save_data(self.data)
        self._update_display()
        self._show_toast("✅ Збережено", "Налаштування застосовано")


# ═══════════════════════════════════════════════════════════════════════════
#  FULLSCREEN WINDOW
# ═══════════════════════════════════════════════════════════════════════════
class FullscreenWindow(ctk.CTkToplevel):
    def __init__(self, app: PomodoroApp):
        super().__init__(app)
        self.app = app
        self.title("Pomodoro Pulse — Повний екран")
        self.configure(fg_color=BG)
        self.state("zoomed")   # Maximized on Windows
        self.attributes("-topmost", True)

        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<KeyPress-f>", lambda e: self.destroy())
        self.bind("<space>",  lambda e: (app.toggle_timer(), self._refresh()))

        self._build()
        self._refresh()

    def _build(self):
        # Exit button
        exit_btn = ctk.CTkButton(self, text="✕  Вийти", width=100, height=32,
                                  fg_color="transparent", hover_color=BG3,
                                  text_color=TEXT_MUTED, corner_radius=8,
                                  font=ctk.CTkFont(size=12),
                                  command=self.destroy)
        exit_btn.place(relx=1, rely=0, anchor="ne", x=-20, y=16)

        center = ctk.CTkFrame(self, fg_color="transparent")
        center.place(relx=0.5, rely=0.5, anchor="center")

        self.fs_mode = ctk.CTkLabel(center, text="FOCUS TIME",
                                     font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
                                     fg_color=BG3, text_color=BLUE,
                                     corner_radius=20, width=140, height=30)
        self.fs_mode.pack(pady=(0,24))

        # Big arc canvas
        self.fs_canvas = tk.Canvas(center, width=460, height=460,
                                    bg=BG, highlightthickness=0)
        self.fs_canvas.pack()

        self.fs_timer = ctk.CTkLabel(center, text="25:00",
                                      font=ctk.CTkFont(family="Consolas", size=110, weight="bold"),
                                      text_color=BLUE)
        self.fs_timer.place(in_=center, relx=0.5, rely=0.5, anchor="center", y=-20)

        self.fs_meta = ctk.CTkLabel(center, text="Цикл #1  •  Перерви: 0",
                                     font=ctk.CTkFont(size=16), text_color=TEXT_DIM)
        self.fs_meta.pack(pady=(12,28))

        ctrl = ctk.CTkFrame(center, fg_color="transparent")
        ctrl.pack()

        ctk.CTkButton(ctrl, text="↺", width=52, height=52,
                      fg_color=BG3, hover_color=BORDER, text_color=TEXT_DIM,
                      corner_radius=14, font=ctk.CTkFont(size=20),
                      command=lambda: (self.app.reset_timer(), self._refresh())
                      ).pack(side="left", padx=8)

        self.fs_main_btn = ctk.CTkButton(ctrl, text="▶  Почати фокус",
                                          width=240, height=56,
                                          fg_color=BLUE, hover_color="#2d8ef0",
                                          text_color="white", corner_radius=28,
                                          font=ctk.CTkFont(size=18, weight="bold"),
                                          command=lambda: (self.app.toggle_timer(), self._refresh()))
        self.fs_main_btn.pack(side="left", padx=8)

        ctk.CTkButton(ctrl, text="⏭", width=52, height=52,
                      fg_color=BG3, hover_color=BORDER, text_color=TEXT_DIM,
                      corner_radius=14, font=ctk.CTkFont(size=18),
                      command=lambda: (self.app.skip_phase(), self._refresh())
                      ).pack(side="left", padx=8)

        hint = ctk.CTkLabel(center, text="[Пробіл] старт/пауза   [F] або [Esc] вийти",
                             font=ctk.CTkFont(size=11), text_color=TEXT_MUTED)
        hint.pack(pady=(20,0))

    def _refresh(self):
        self.app._update_display()

    def sync(self, t, color, label, ratio, cycle, interrupts, running, mode):
        self.fs_timer.configure(text=t, text_color=color)
        self.fs_mode.configure(text=label, text_color=color)
        self.fs_meta.configure(text=f"Цикл #{cycle}  •  Перерви: {interrupts}")
        btn_text = ("⏸  Пауза" if running else
                    ("▶  Почати фокус" if mode=="focus" else "▶  Почати паузу"))
        self.fs_main_btn.configure(text=btn_text,
                                    fg_color=(BG3 if running else BLUE),
                                    text_color=(TEXT_DIM if running else "white"))
        self.app._draw_arc(ratio, color, canvas=self.fs_canvas, size=460)


# ── Entry point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = PomodoroApp()
    app.mainloop()
