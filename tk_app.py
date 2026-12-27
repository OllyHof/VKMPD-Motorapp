"""Tkinter interface of VKMPD motorbediening."""
from __future__ import annotations

import json
import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

import driver_tasks
from app_logic import (LIMIT_SWITCH_MODES, LIMIT_SWITCHES_OFF, POSITION_LIMIT_MODES, PROTECTION_FIELDS,
                       SEPARATE, SYMMETRIC, UNIT_SYMBOLS, ChartHistory, describe, exceeds,
                       high_current_question, motion_maximums, parse_number, parse_register,
                       poll_interval, position_limits, setting_raw, speed_symbol, switch_limit_mode,
                       unit_factor)
from driver_settings import BY_ADDRESS, BackupStore, parse_backup
from driver_worker import DriverWorker
from motor_controller import SAVED_GROUPS, Interrupted, MotorController, MoveTooSmall
from motor_learning import MotorLearning

COLORS = {
    "navy": "#090B10", "canvas": "#0B0D12", "card": "#151922",
    "surface": "#202633", "white": "#F5F7FB", "ink": "#F0F3F8",
    "muted": "#A2ACBC", "line": "#303847", "blue": "#68A9FF",
    "blue_dark": "#4385DD", "green": "#65E0B6", "purple": "#B99AFF",
    "orange": "#F0B572", "red": "#FF687D", "soft_blue": "#1C2C43",
}
PARTLY_APPLIED = ("Dit is onderbroken door een stopcommando. Mogelijk is maar een deel toegepast. "
                  "Lees de instellingen uit de driver en probeer het opnieuw.")
TONES = {"good": "green", "bad": "red", "warning": "orange", "busy": "blue", "muted": "muted",
         "normal": "white"}


def _rounded_polygon(canvas, x1, y1, x2, y2, radius, fill, outline=""):
    radius = min(radius, max(2, (x2 - x1) / 2), max(2, (y2 - y1) / 2))
    points = [x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
              x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
              x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1]
    return canvas.create_polygon(points, smooth=True, splinesteps=20, fill=fill,
                                 outline=outline, width=1)


class RoundedCard(tk.Frame):
    """A responsive, clickable card that can collapse its content."""
    def __init__(self, master, title, padding=16):
        super().__init__(master, bg=COLORS["canvas"], bd=0, highlightthickness=0)
        self.canvas = tk.Canvas(self, bg=COLORS["canvas"], bd=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.inset = 10
        self.title = title
        self.collapsed = False
        self.body = ttk.Frame(self.canvas, style="Card.TFrame", padding=padding)
        self.window = self.canvas.create_window((self.inset, self.inset), window=self.body, anchor="nw")
        self.header = ttk.Frame(self.body, style="Card.TFrame", cursor="hand2")
        self.header.pack(fill="x", pady=(0, 10))
        self.title_label = ttk.Label(self.header, text=title, style="CardTitle.TLabel", cursor="hand2")
        self.title_label.pack(side="left", anchor="w")
        self.collapse_indicator = ttk.Label(self.header, text="▾", style="CardTitle.TLabel", cursor="hand2")
        self.collapse_indicator.pack(side="right")
        self.content = ttk.Frame(self.body, style="Card.TFrame")
        self.content.pack(fill="both", expand=True)
        for widget in (self.header, self.title_label, self.collapse_indicator):
            widget.bind("<Button-1>", self.toggle)
            widget.bind("<Return>", self.toggle)
            widget.bind("<space>", self.toggle)
        self.body.bind("<Configure>", self._body_configured)
        self.canvas.bind("<Configure>", self._canvas_configured)

    def toggle(self, _event=None):
        self.collapsed = not self.collapsed
        if self.collapsed:
            self.content.pack_forget()
            self.collapse_indicator.configure(text="▸")
        else:
            self.content.pack(fill="both", expand=True)
            self.collapse_indicator.configure(text="▾")
        self.body.update_idletasks()
        self._body_configured()

    def _body_configured(self, _event=None):
        requested = max(self.body.winfo_reqheight() + self.inset * 2, 42)
        if int(float(self.canvas.cget("height"))) != requested:
            self.canvas.configure(height=requested)

    def _canvas_configured(self, event):
        self.canvas.delete("card-background")
        background = _rounded_polygon(self.canvas, 1, 1, event.width - 1, event.height - 1,
                                      16, COLORS["card"], COLORS["line"])
        self.canvas.addtag_withtag("card-background", background)
        self.canvas.itemconfigure(self.window, width=max(1, event.width - self.inset * 2),
                                  height=max(1, event.height - self.inset * 2))
        self.canvas.coords(self.window, self.inset, self.inset)
        self.canvas.tag_lower("card-background")


class PillButton(tk.Canvas):
    """A compact rounded clickable control used for prominent actions."""
    def __init__(self, master, text, command, color="surface", foreground="white",
                 height=38, padding=16, width=None, canvas_bg=None):
        self.text = text
        self.command = command
        self.color_key = color
        self.foreground_key = foreground
        self.fixed_width = width is not None
        self.enabled = True
        self.hovered = False
        self.pressed = False
        self.canvas_bg = canvas_bg or COLORS["card"]
        self.font = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        button_width = width or self.font.measure(text) + padding * 2
        super().__init__(master, width=button_width, height=height, bg=self.canvas_bg,
                         bd=0, highlightthickness=0, cursor="hand2")
        self.bind("<Configure>", lambda _event: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._draw()

    def _draw(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 5 or height < 5:
            return
        fill = COLORS.get(self.color_key, self.color_key)
        fg = COLORS.get(self.foreground_key, self.foreground_key)
        if not self.enabled:
            fill, fg = COLORS["line"], COLORS["muted"]
        elif self.hovered:
            fill = {"blue": COLORS["blue_dark"], "green": "#43C99D",
                    "red": "#E44F67", "purple": "#A17FE6"}.get(self.color_key, COLORS["surface"])
        if self.pressed and self.enabled:
            fill = "#8E6BCF" if self.color_key == "purple" else COLORS["blue_dark"]
        _rounded_polygon(self, 1, 1, width - 1, height - 1, height / 2, fill)
        self.create_text(width / 2, height / 2, text=self.text, fill=fg,
                         font=self.font, justify="center")

    def _on_enter(self, _event):
        self.hovered = True
        self._draw()

    def _on_leave(self, _event):
        self.hovered = False
        self.pressed = False
        self._draw()

    def _on_press(self, _event):
        if self.enabled:
            self.pressed = True
            self._draw()

    def _on_release(self, event):
        invoke = self.enabled and self.pressed and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        self.pressed = False
        self._draw()
        if invoke and self.command:
            self.command()

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, dict):
            kwargs = {**cnf, **kwargs}
            cnf = None
        if "text" in kwargs:
            self.text = kwargs.pop("text")
            if not self.fixed_width:
                kwargs["width"] = self.font.measure(self.text) + 32
        if "state" in kwargs:
            self.enabled = kwargs.pop("state") != "disabled"
            self.configure(cursor="hand2" if self.enabled else "arrow")
        result = super().configure(cnf, **kwargs)
        self._draw()
        return result

    config = configure


class MotorApp:
    """Presentation only: calculations, driver jobs and motor learning live in their own files."""
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("VKMPD | Motorbediening")
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        self.root.geometry(f"{min(1000, screen_width - 60)}x{min(790, screen_height - 100)}")
        self.root.minsize(680, 480)
        self.controller = MotorController()
        self.learning = MotorLearning(self.controller)
        self.worker = DriverWorker(self.controller, keep_alive_failed=lambda exc: self._poll_failed(exc))
        self.poll_job = None
        self.poll_running = False
        self.last_unit = "graden"
        self.units = tk.StringVar(value="graden")
        self.position_pulses_per_rev = tk.StringVar(value="24")
        self.auto_update = tk.BooleanVar(value=True)
        self.poll_interval = tk.StringVar(value="100")
        self.alarm_suppressed = tk.IntVar(value=1)
        self.alarm_register_value = 1
        self.travel_limit = tk.StringVar(value="360")
        self.positive_limit = tk.StringVar(value="360")
        self.negative_limit = tk.StringVar(value="360")
        self.limit_mode = tk.StringVar(value=SYMMETRIC)
        self.last_limit_mode = self.limit_mode.get()
        self.scanning = False
        self.port = tk.StringVar()
        self.address = tk.StringVar(value="1")
        self.status = tk.StringVar(value="Niet verbonden · COM-poort invullen en op Verbinden klikken")
        self.position = tk.StringVar(value="—")
        self.motor_speed = tk.StringVar(value="—")
        self.motor_current = tk.StringVar(value="— A")
        self.motor_pwm = tk.StringVar(value="— %")
        self.bus_voltage = tk.StringVar(value="— V")
        self.commutation_frequency = tk.StringVar(value="— Hz")
        self.driver_fault = tk.StringVar(value="Nog niet uitgelezen")
        self.move_state = None  # None, "moving" or "stopped"
        self.move_status = tk.StringVar(value="—")
        self.stall_status = tk.StringVar(value="—")
        self.driver_temperature = tk.StringVar(value="— °C")
        self.limit_switches = tk.StringVar(value="—")
        self.backup_store = BackupStore()
        self.backup_ids = []
        self.backup_name = tk.StringVar()
        self.backup_choice = tk.StringVar()
        self.learn_job = None
        self.learn_status = tk.StringVar(value="Verbind eerst met de driver")
        self.baudrate = tk.StringVar(value="9600")
        self.parity = tk.StringVar(value="E")
        self.speed = tk.StringVar(value="18000")
        self.acceleration = tk.StringVar(value="98302.5")
        self.pid_mode = tk.StringVar(value="Snelheidsregeling")
        self.pid_values = {
            mode: [tk.StringVar() for _ in range(3)]
            for mode in ("Snelheidsregeling", "Positieregeling", "Positie vasthouden")
        }
        self.setting_values = {
            address: tk.StringVar() for address in (*dict(PROTECTION_FIELDS), 0x0078)}
        self.limit_switch_mode = tk.StringVar()
        self.deceleration = tk.StringVar()
        self.target = tk.StringVar(value="10")
        self.raw_register_address = tk.StringVar()
        self.raw_register_value = tk.StringVar()
        self.desired_position = None
        self.chart = ChartHistory()
        self.chart_signals = {
            "position": tk.BooleanVar(value=True),
            "desired": tk.BooleanVar(value=True),
            "speed": tk.BooleanVar(value=True),
            "current": tk.BooleanVar(value=False),
        }
        self.status_values = {
            "position": self.position, "speed": self.motor_speed, "current": self.motor_current,
            "pwm": self.motor_pwm, "voltage": self.bus_voltage,
            "commutation": self.commutation_frequency, "fault": self.driver_fault,
            "move": self.move_status, "stall": self.stall_status,
            "temperature": self.driver_temperature, "limit_switches": self.limit_switches,
        }
        self._configure_style()
        self._build()
        self.refresh_ports()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.dispatch_job = None
        self._dispatch()

    def _configure_style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        self.root.configure(bg=COLORS["canvas"])
        style.configure("TFrame", background=COLORS["canvas"])
        style.configure("Canvas.TFrame", background=COLORS["canvas"])
        style.configure("CanvasMuted.TLabel", background=COLORS["canvas"], foreground=COLORS["muted"], font=("Segoe UI", 9))
        style.configure("Card.TFrame", background=COLORS["card"])
        style.configure("Card.TLabel", background=COLORS["card"], foreground=COLORS["ink"], font=("Segoe UI", 10))
        style.configure("CardTitle.TLabel", background=COLORS["card"], foreground=COLORS["green"], font=("Segoe UI", 9, "bold"))
        style.configure("TLabel", background=COLORS["card"], foreground=COLORS["ink"], font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=COLORS["card"], foreground=COLORS["muted"], font=("Segoe UI", 9))
        style.configure("Value.TLabel", background=COLORS["card"], foreground=COLORS["white"], font=("Segoe UI", 30, "bold"))
        style.configure("Section.TLabel", background=COLORS["card"], foreground=COLORS["white"], font=("Segoe UI", 10, "bold"))
        style.configure("TEntry", padding=8, fieldbackground=COLORS["surface"], foreground=COLORS["white"], bordercolor=COLORS["surface"], lightcolor=COLORS["surface"], darkcolor=COLORS["surface"], relief="flat")
        style.configure("TCombobox", padding=7, fieldbackground=COLORS["surface"], background=COLORS["surface"], foreground=COLORS["white"], arrowcolor=COLORS["green"], bordercolor=COLORS["surface"], lightcolor=COLORS["surface"], darkcolor=COLORS["surface"])
        style.map("TCombobox", fieldbackground=[("readonly", COLORS["surface"])], foreground=[("readonly", COLORS["white"])])
        style.configure("TSpinbox", padding=7, fieldbackground=COLORS["surface"], foreground=COLORS["white"], arrowcolor=COLORS["green"], bordercolor=COLORS["surface"], lightcolor=COLORS["surface"], darkcolor=COLORS["surface"])
        style.configure("TButton", padding=(11, 7), font=("Segoe UI", 9, "bold"), background=COLORS["surface"], foreground=COLORS["white"], borderwidth=0, focusthickness=0, relief="flat")
        style.map("TButton", background=[("active", COLORS["blue_dark"]), ("disabled", COLORS["line"])], foreground=[("disabled", COLORS["muted"])])
        style.configure("Primary.TButton", background=COLORS["green"], foreground=COLORS["navy"])
        style.map("Primary.TButton", background=[("active", "#43C99D")])
        style.configure("Stop.TButton", background=COLORS["red"], foreground=COLORS["white"], padding=(18, 11), font=("Segoe UI", 11, "bold"), borderwidth=0)
        style.map("Stop.TButton", background=[("active", "#E44F67")])
        style.configure("TCheckbutton", background=COLORS["card"], foreground=COLORS["ink"], font=("Segoe UI", 9))
        style.map("TCheckbutton", background=[("active", COLORS["card"])], foreground=[("active", COLORS["green"])])
        style.configure("Treeview", background=COLORS["surface"], fieldbackground=COLORS["surface"], foreground=COLORS["white"], bordercolor=COLORS["line"], rowheight=24, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", background=COLORS["line"], foreground=COLORS["white"], relief="flat", font=("Segoe UI", 9, "bold"))
        style.map("Treeview.Heading", background=[("active", COLORS["line"])])
        style.configure("TSeparator", background=COLORS["line"])
        style.configure("Vertical.TScrollbar", background=COLORS["surface"], troughcolor=COLORS["canvas"], bordercolor=COLORS["canvas"], arrowcolor=COLORS["muted"], lightcolor=COLORS["canvas"], darkcolor=COLORS["canvas"])

    def _build(self):
        header = tk.Frame(self.root, bg=COLORS["navy"], padx=28, pady=19)
        header.pack(fill="x")
        PillButton(header, "■  STOP MOTOR", self.stop, color="red", height=44,
                   canvas_bg=COLORS["navy"], width=150).pack(side="right", padx=(16, 0), fill="y")
        PillButton(header, "NOODREM", self.emergency_brake, color="orange", foreground="navy",
                   height=44, canvas_bg=COLORS["navy"], width=110).pack(side="right", padx=(16, 0), fill="y")
        tk.Label(header, text="VKMPD", bg=COLORS["navy"], fg=COLORS["green"], font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(header, text="Motorbediening", bg=COLORS["navy"], fg=COLORS["white"], font=("Segoe UI", 22, "bold")).pack(anchor="w", pady=(2, 0))
        tk.Label(header, text="AQMD3605BLS-B2  ·  57BSA79-36-01  ·  Modbus RTU", bg=COLORS["navy"], fg=COLORS["muted"], font=("Segoe UI", 10)).pack(anchor="w", pady=(2, 0))

        scroll_host = tk.Frame(self.root, bg=COLORS["canvas"])
        scroll_host.pack(fill="both", expand=True)
        self.scroll_canvas = tk.Canvas(scroll_host, bg=COLORS["canvas"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(scroll_host, orient="vertical", command=self.scroll_canvas.yview)
        self.scroll_canvas.configure(yscrollcommand=scrollbar.set)
        self.scroll_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        page = ttk.Frame(self.scroll_canvas, padding=(22, 18, 22, 14), style="Canvas.TFrame")
        self.page_window = self.scroll_canvas.create_window((0, 0), window=page, anchor="nw")
        page.bind("<Configure>", lambda _event: self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all")))
        self.scroll_canvas.bind("<Configure>", lambda event: self.scroll_canvas.itemconfigure(self.page_window, width=event.width))
        self.scroll_canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        connection_card = RoundedCard(page, "VERBINDING", padding=14)
        connection_card.pack(fill="x", pady=(0, 14))
        connection = connection_card.content
        ttk.Label(connection, text="COM-poort", style="Muted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.port_box = ttk.Combobox(connection, textvariable=self.port, width=12, state="normal")
        self.port_box.grid(row=0, column=1, sticky="w")
        self.refresh_button = PillButton(connection, "↻", self.refresh_ports, color="surface",
                                         foreground="green", width=36, height=34)
        self.refresh_button.grid(row=0, column=2, padx=(4, 8), sticky="w")
        self.scan_button = PillButton(connection, "Driver zoeken", self.scan_ports,
                                      color="blue", height=34)
        self.scan_button.grid(row=0, column=3, padx=(0, 16), sticky="w")
        ttk.Label(connection, text="Baudrate", style="Muted.TLabel").grid(row=0, column=4, sticky="w", padx=(0, 6))
        ttk.Combobox(connection, textvariable=self.baudrate, values=("9600", "19200", "115200"), width=9, state="readonly").grid(row=0, column=5, sticky="w")
        ttk.Label(connection, text="Parity", style="Muted.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        ttk.Combobox(connection, textvariable=self.parity, values=("E", "N"), width=4, state="readonly").grid(row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Label(connection, text="Slave-adres", style="Muted.TLabel").grid(row=1, column=2, sticky="w", padx=(8, 6), pady=(8, 0))
        ttk.Entry(connection, textvariable=self.address, width=5).grid(row=1, column=3, sticky="w", pady=(8, 0))
        self.connect_button = PillButton(connection, "Verbinden", self.connect,
                                         color="green", foreground="navy", height=34)
        self.connect_button.grid(row=1, column=5, padx=(12, 0), sticky="w", pady=(8, 0))
        self.status_label = ttk.Label(connection, textvariable=self.status, style="Muted.TLabel")
        self.status_label.configure(wraplength=760)
        self.status_label.grid(row=2, column=0, columnspan=6, sticky="w", pady=(10, 0))

        columns = ttk.Frame(page, style="Canvas.TFrame")
        columns.pack(fill="both", expand=True)
        columns.columnconfigure(0, weight=1, uniform="col")
        columns.columnconfigure(1, weight=1, uniform="col")
        columns.rowconfigure(0, weight=1)
        left = ttk.Frame(columns, style="Canvas.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ttk.Frame(columns, style="Canvas.TFrame")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.columns = columns
        self.left_column = left
        self.right_column = right
        self.columns_stacked = None
        columns.bind("<Configure>", self._responsive_columns)

        position_card = RoundedCard(left, "HUIDIGE POSITIE", padding=18)
        position_card.pack(fill="x", pady=(0, 14))
        position = position_card.content
        ttk.Label(position, text="Aspositie vanaf het ingestelde nulpunt", style="Muted.TLabel").pack(anchor="w")
        value_row = ttk.Frame(position, style="Card.TFrame")
        value_row.pack(fill="x", pady=(4, 12))
        ttk.Label(value_row, textvariable=self.position, style="Value.TLabel").pack(side="left")
        PillButton(value_row, "Nu uitlezen", self.read_position, color="surface",
                   foreground="blue", height=34).pack(side="right", anchor="s", pady=(0, 4))
        ttk.Separator(position).pack(fill="x", pady=(2, 12))
        unit_row = ttk.Frame(position, style="Card.TFrame")
        unit_row.pack(fill="x")
        ttk.Label(unit_row, text="Weergave-eenheid", style="Muted.TLabel").pack(side="left")
        unit_box = ttk.Combobox(unit_row, textvariable=self.units, values=("graden", "radialen", "rotaties"), width=13, state="readonly")
        unit_box.pack(side="right")
        self.units.trace_add("write", lambda *_: self._update_units())
        speed_row = ttk.Frame(position, style="Card.TFrame")
        speed_row.pack(fill="x", pady=(12, 0))
        ttk.Label(speed_row, text="Motorsnelheid", style="Muted.TLabel").pack(side="left")
        ttk.Label(speed_row, textvariable=self.motor_speed, style="Section.TLabel").pack(side="left", padx=(6, 0))
        telemetry_row = ttk.Frame(position, style="Card.TFrame")
        telemetry_row.pack(fill="x", pady=(12, 0))
        ttk.Label(telemetry_row, text="Motorfasestroom", style="Muted.TLabel").pack(side="left")
        ttk.Label(telemetry_row, textvariable=self.motor_current, style="Section.TLabel").pack(side="left", padx=(6, 0))
        power_row = ttk.Frame(position, style="Card.TFrame")
        power_row.pack(fill="x", pady=(5, 0))
        ttk.Label(power_row, text="Busspanning", style="Muted.TLabel").pack(side="left")
        ttk.Label(power_row, textvariable=self.bus_voltage, style="Section.TLabel").pack(side="left", padx=(6, 18))
        ttk.Label(power_row, text="PWM-duty", style="Muted.TLabel").pack(side="left")
        ttk.Label(power_row, textvariable=self.motor_pwm, style="Section.TLabel").pack(side="left", padx=(6, 0))
        commutation_row = ttk.Frame(position, style="Card.TFrame")
        commutation_row.pack(fill="x", pady=(5, 0))
        ttk.Label(commutation_row, text="Hall-commutatie", style="Muted.TLabel").pack(side="left")
        ttk.Label(commutation_row, textvariable=self.commutation_frequency, style="Section.TLabel").pack(side="left", padx=(6, 0))
        fault_row = ttk.Frame(position, style="Card.TFrame")
        fault_row.pack(fill="x", pady=(5, 0))
        ttk.Label(fault_row, text="Driverstatus", style="Muted.TLabel").pack(side="left")
        self.driver_fault_label = ttk.Label(fault_row, textvariable=self.driver_fault, style="Section.TLabel")
        self.driver_fault_label.pack(side="left", padx=(6, 0))
        self.move_status_label = self._status_row(position, "Beweging", self.move_status)
        self.stall_label = self._status_row(position, "Blokkering", self.stall_status)
        self._status_row(position, "Drivertemperatuur", self.driver_temperature)
        self._status_row(position, "Eindschakelaars", self.limit_switches)

        motion_card = RoundedCard(left, "BEWEGING", padding=18)
        motion_card.pack(fill="x", pady=(0, 14))
        motion = motion_card.content
        ttk.Label(motion, text="Doelpositie vanaf nulpunt", style="Section.TLabel").pack(anchor="w")
        ttk.Label(motion, text="Voer een doel binnen de ingestelde positielimiet in.", style="Muted.TLabel", wraplength=440).pack(anchor="w", pady=(3, 10))
        target_row = ttk.Frame(motion, style="Card.TFrame")
        target_row.pack(fill="x")
        ttk.Entry(target_row, textvariable=self.target, font=("Segoe UI", 14), width=14).pack(side="left", ipady=2)
        PillButton(target_row, "Beweeg naar doel  →", self.move_to, color="green",
                   foreground="navy", height=42).pack(side="left", padx=(10, 0))
        ttk.Label(motion, text="De as kan direct bewegen. Houd de as vrij en begin met lage limieten.", style="Muted.TLabel", wraplength=450).pack(anchor="w", pady=(14, 0))

        register_card = RoundedCard(left, "MODBUS-REGISTERS", padding=18)
        register_card.pack(fill="x", pady=(0, 14))
        register = register_card.content
        ttk.Label(register, text="Lees een holdingregister of schrijf een 16-bit waarde.",
                  style="Muted.TLabel", wraplength=450).pack(anchor="w", pady=(3, 8))
        ttk.Label(register, text="Adres en waarde mogen decimaal of hex zijn (hex begint met 0x).",
                  style="Muted.TLabel", wraplength=450).pack(anchor="w", pady=(0, 8))
        register_row = ttk.Frame(register, style="Card.TFrame")
        register_row.pack(fill="x")
        address_field = ttk.Frame(register_row, style="Card.TFrame")
        address_field.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Label(address_field, text="Registeradres", style="Muted.TLabel").pack(anchor="w")
        ttk.Entry(address_field, textvariable=self.raw_register_address).pack(fill="x", pady=(3, 0))
        value_field = ttk.Frame(register_row, style="Card.TFrame")
        value_field.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Label(value_field, text="Waarde (0–65535)", style="Muted.TLabel").pack(anchor="w")
        ttk.Entry(value_field, textvariable=self.raw_register_value).pack(fill="x", pady=(3, 0))
        PillButton(register_row, "Lees", self.read_register, color="surface",
                   foreground="blue", height=38).pack(side="right", anchor="s", padx=(0, 6))
        PillButton(register_row, "Verstuur", self.write_register, color="blue",
                   height=38).pack(side="right", anchor="s")
        self.register_read_result = tk.StringVar(value="Nog geen register uitgelezen")
        ttk.Label(register, textvariable=self.register_read_result, style="Muted.TLabel").pack(anchor="w", pady=(8, 0))
        ttk.Label(register, text="Let op: een register schrijven kan motorbeweging of een wijziging van driverinstellingen veroorzaken.",
                  style="Muted.TLabel", wraplength=450).pack(anchor="w", pady=(8, 0))

        learn_card = RoundedCard(left, "MOTOR INLEREN", padding=18)
        learn_card.pack(fill="x", pady=(0, 14))
        learn = learn_card.content
        ttk.Label(learn, text="Nodig bij een nieuwe motor of na het omwisselen van motor- of Hall-draden. "
                              "De motor draait tijdens het inleren.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(0, 8))
        self.learn_label = ttk.Label(learn, textvariable=self.learn_status, style="Section.TLabel", wraplength=390)
        self.learn_label.pack(anchor="w", pady=(0, 10))
        self.learn_button = PillButton(learn, "Motor inleren…", self.start_learning,
                                       color="purple", height=36)
        self.learn_button.pack(anchor="w")

        backup_card = RoundedCard(left, "INSTELLINGEN BEWAREN", padding=18)
        backup_card.pack(fill="x")
        backup = backup_card.content
        ttk.Label(backup, text="In de driver", style="Section.TLabel").pack(anchor="w")
        ttk.Label(backup, text="Wijzigingen gelden tot de driver opnieuw start, tenzij je ze opslaat.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(3, 8))
        PillButton(backup, "Alles opslaan in driver", self.save_all, color="green", foreground="navy",
                   height=36).pack(anchor="w")
        ttk.Separator(backup).pack(fill="x", pady=(14, 12))
        ttk.Label(backup, text="Back-up op deze pc", style="Section.TLabel").pack(anchor="w", pady=(0, 3))
        ttk.Label(backup, text="Back-ups worden in het Windows-register van jouw account bewaard, zonder losse "
                               "bestanden. Exporteer er een om hem op een andere pc te gebruiken.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(0, 10))
        ttk.Label(backup, text="Naam (optioneel)", style="Muted.TLabel").pack(anchor="w")
        name_row = ttk.Frame(backup, style="Card.TFrame")
        name_row.pack(fill="x", pady=(3, 12))
        PillButton(name_row, "Back-up maken", self.make_backup, color="purple",
                   height=38).pack(side="right", padx=(8, 0))
        ttk.Entry(name_row, textvariable=self.backup_name).pack(side="left", fill="x", expand=True)
        ttk.Label(backup, text="Opgeslagen back-ups", style="Muted.TLabel").pack(anchor="w")
        self.backup_box = ttk.Combobox(backup, textvariable=self.backup_choice, state="readonly")
        self.backup_box.pack(fill="x", pady=(3, 8))
        backup_actions = ttk.Frame(backup, style="Card.TFrame")
        backup_actions.pack(fill="x")
        for text, command, color in (("Terugzetten…", self.restore_backup, "blue"),
                                     ("Exporteren…", self.export_backup, "surface"),
                                     ("Importeren…", self.import_backup, "surface"),
                                     ("Verwijderen", self.delete_backup, "surface")):
            PillButton(backup_actions, text, command, color=color, height=34,
                       padding=11).pack(side="left", padx=(0, 5))
        self._refresh_backups()

        limits_card = RoundedCard(right, "SNELHEID & VERSNELLING", padding=18)
        limits_card.pack(fill="x", pady=(0, 14))
        limits = limits_card.content
        ttk.Label(limits, text="Maximums voor de positieregeling", style="Muted.TLabel").pack(anchor="w", pady=(0, 12))
        self.speed_unit_label = ttk.Label(limits, text="Snelheid (°/s)", style="Section.TLabel")
        self.speed_unit_label.pack(anchor="w")
        speed_row = ttk.Frame(limits, style="Card.TFrame")
        speed_row.pack(fill="x", pady=(4, 10))
        self.speed_entry = ttk.Entry(speed_row, textvariable=self.speed)
        self.speed_entry.pack(side="left", fill="x", expand=True)
        self.speed_entry.bind("<FocusOut>", lambda _event: self._clamp_motion_input("speed"))
        self.speed_entry.bind("<Return>", lambda _event: self._clamp_motion_input("speed"))
        self.speed_max_label = ttk.Label(speed_row, text="", style="Muted.TLabel")
        self.speed_max_label.pack(side="left", padx=(10, 0))
        self.accel_unit_label = ttk.Label(limits, text="Versnelling (°/s²)", style="Section.TLabel")
        self.accel_unit_label.pack(anchor="w")
        accel_row = ttk.Frame(limits, style="Card.TFrame")
        accel_row.pack(fill="x", pady=(4, 8))
        self.acceleration_entry = ttk.Entry(accel_row, textvariable=self.acceleration)
        self.acceleration_entry.pack(side="left", fill="x", expand=True)
        self.acceleration_entry.bind("<FocusOut>", lambda _event: self._clamp_motion_input("acceleration"))
        self.acceleration_entry.bind("<Return>", lambda _event: self._clamp_motion_input("acceleration"))
        self.accel_max_label = ttk.Label(accel_row, text="", style="Muted.TLabel")
        self.accel_max_label.pack(side="left", padx=(10, 0))
        PillButton(limits, "Limieten toepassen", self.apply_limits, color="purple",
                   height=36).pack(anchor="e", pady=(4, 0))

        protection_card = RoundedCard(right, "MOTORBEVEILIGING", padding=18)
        protection_card.pack(fill="x", pady=(0, 14))
        protection = protection_card.content
        for address, label in PROTECTION_FIELDS:
            self._setting_row(protection, label, address)
        ttk.Label(protection, text="Bij verbindingsverlies stopt de motor vanzelf. De app blijft daarvoor "
                                   "berichten sturen, ook als live verversen uit staat.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(8, 0))
        self._setting_buttons(protection, self.apply_protection)

        holding_card = RoundedCard(right, "REMMEN, VASTHOUDEN & EINDSCHAKELAARS", padding=18)
        holding_card.pack(fill="x", pady=(0, 14))
        holding = holding_card.content
        self.decel_unit_label = self._setting_row(holding, "Vertraging", None, self.deceleration)
        self._setting_row(holding, "Houdstroom", 0x0078)
        limit_row = ttk.Frame(holding, style="Card.TFrame")
        limit_row.pack(fill="x", pady=2)
        ttk.Label(limit_row, text="Eindschakelaars").pack(side="left")
        ttk.Combobox(limit_row, textvariable=self.limit_switch_mode, values=LIMIT_SWITCH_MODES,
                     state="readonly", width=23).pack(side="right")
        ttk.Label(holding, text="Houd de houdstroom lager dan de helft van de nominale stroom. De regeling bij het "
                                "vasthouden stel je in bij PID-regeling, onder ‘Positie vasthouden’.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(8, 0))
        self._setting_buttons(holding, self.apply_holding)

        pid_card = RoundedCard(right, "PID-REGELING", padding=18)
        pid_card.pack(fill="x", pady=(0, 14))
        pid = pid_card.content
        ttk.Label(pid, text="Kies welke regelkring je wilt bekijken of aanpassen.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(0, 8))
        self.pid_mode_box = ttk.Combobox(pid, textvariable=self.pid_mode,
                                         values=tuple(self.pid_values), state="readonly", width=22)
        self.pid_mode_box.pack(anchor="w", pady=(0, 10))
        self.pid_mode_box.bind("<<ComboboxSelected>>", self._select_pid_mode)
        self.pid_entries = []
        for index, name in enumerate(("P", "I", "D")):
            row = ttk.Frame(pid, style="Card.TFrame")
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=name, style="Section.TLabel", width=3).pack(side="left")
            entry = ttk.Entry(row, textvariable=self.pid_values[self.pid_mode.get()][index], width=16)
            entry.pack(side="left", fill="x", expand=True)
            self.pid_entries.append(entry)
        pid_actions = ttk.Frame(pid, style="Card.TFrame")
        pid_actions.pack(fill="x", pady=(10, 0))
        PillButton(pid_actions, "Lees uit driver", self.read_pid, color="surface",
                   foreground="blue", height=34).pack(side="left")
        PillButton(pid_actions, "Pas PID toe", self.apply_pid, color="purple",
                   height=34).pack(side="right")
        ttk.Label(pid, text="Bereik: snelheids-P 0,001–1; P bij positie en vasthouden 0,1–100; I en D 0,001–1. Pas gains voorzichtig aan.",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(8, 0))

        setup_card = RoundedCard(right, "NULPUNT & VERVERSEN", padding=18)
        setup_card.pack(fill="x")
        setup = setup_card.content
        PillButton(setup, "Maak huidige positie nul", self.set_zero, color="purple",
                   height=36).pack(anchor="w")
        ttk.Label(setup, text="Bij het verbinden wordt de huidige positie nul. Het nulpunt wordt niet in de driver opgeslagen.", style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(6, 15))
        ttk.Separator(setup).pack(fill="x", pady=(0, 13))
        ttk.Label(setup, text="Softwarematige positielimiet vanaf nul", style="Section.TLabel").pack(anchor="w")
        mode_box = ttk.Combobox(setup, textvariable=self.limit_mode,
                                values=POSITION_LIMIT_MODES,
                                state="readonly", width=22)
        mode_box.pack(anchor="w", pady=(5, 7))
        mode_box.bind("<<ComboboxSelected>>", self._change_limit_mode)
        self.limit_value_container = ttk.Frame(setup, style="Card.TFrame")
        self.limit_value_container.pack(fill="x")
        self.limit_symmetric_row = ttk.Frame(self.limit_value_container, style="Card.TFrame")
        ttk.Label(self.limit_symmetric_row, text="±", style="Section.TLabel").pack(side="left", padx=(0, 5))
        ttk.Entry(self.limit_symmetric_row, textvariable=self.travel_limit, width=12).pack(side="left")
        self.travel_unit_sym_label = ttk.Label(self.limit_symmetric_row, text="°", style="Muted.TLabel")
        self.travel_unit_sym_label.pack(side="left", padx=(8, 0))
        self.limit_asymmetric_row = ttk.Frame(self.limit_value_container, style="Card.TFrame")
        ttk.Label(self.limit_asymmetric_row, text="+", style="Section.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(self.limit_asymmetric_row, textvariable=self.positive_limit, width=9).pack(side="left")
        ttk.Label(self.limit_asymmetric_row, text="−", style="Section.TLabel").pack(side="left", padx=(12, 4))
        ttk.Entry(self.limit_asymmetric_row, textvariable=self.negative_limit, width=9).pack(side="left")
        self.travel_unit_asym_label = ttk.Label(self.limit_asymmetric_row, text="°", style="Muted.TLabel")
        self.travel_unit_asym_label.pack(side="left", padx=(8, 0))
        self.limit_info = ttk.Label(setup, text="", style="Muted.TLabel", wraplength=390)
        self.limit_info.pack(anchor="w", pady=(5, 13))
        self._show_limit_row()
        ttk.Separator(setup).pack(fill="x", pady=(0, 12))
        ttk.Checkbutton(setup, text="Live positie en grafiek verversen", variable=self.auto_update, command=self._toggle_polling).pack(anchor="w")
        refresh = ttk.Frame(setup, style="Card.TFrame")
        refresh.pack(fill="x", pady=(7, 0))
        ttk.Label(refresh, text="Interval in milliseconden", style="Muted.TLabel").pack(side="left")
        ttk.Spinbox(refresh, from_=100, to=5000, increment=100, textvariable=self.poll_interval, width=9).pack(side="right")
        ttk.Label(setup, text="Pulsen per omwenteling", style="Section.TLabel").pack(anchor="w", pady=(14, 4))
        ttk.Entry(setup, textvariable=self.position_pulses_per_rev, width=12).pack(anchor="w")
        ttk.Label(setup, text="Kalibreer deze waarde vóór gebruik. 24 is alleen een startwaarde.", style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(5, 0))
        ttk.Separator(setup).pack(fill="x", pady=(14, 12))
        ttk.Label(setup, text="Alarm bij driverfout", style="Section.TLabel").pack(anchor="w")
        ttk.Checkbutton(setup, text="Alarm onderdrukken", variable=self.alarm_suppressed,
                        command=self.set_alarm_suppression).pack(anchor="w", pady=(5, 0))
        ttk.Label(setup, text="Aan = register 0x0099 waarde 1 (alarm uit). Uit = 0 (alarm actief bij fout).",
                  style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(3, 0))

        self.chart_card = RoundedCard(page, "LIVEGRAFIEK", padding=12)
        self.chart_card.pack(fill="x", pady=(16, 0))
        chart_content = self.chart_card.content
        signal_row = ttk.Frame(chart_content, style="Card.TFrame")
        signal_row.pack(fill="x", pady=(0, 8))
        self.chart_checkbuttons = {}
        for key, label in (("position", "Positie"), ("desired", "Gewenste positie"),
                           ("speed", "Snelheid"), ("current", "Fasestroom (A)")):
            button = ttk.Checkbutton(signal_row, text=label, variable=self.chart_signals[key],
                                     command=self._draw_chart)
            button.pack(side="left", padx=(0, 14))
            self.chart_checkbuttons[key] = button
        self.chart_canvas = tk.Canvas(chart_content, height=300, bg=COLORS["card"],
                                      highlightthickness=0)
        self.chart_canvas.pack(fill="both", expand=True)
        self.chart_canvas.bind("<Configure>", lambda _event: self._draw_chart())
        ttk.Label(chart_content, text="Eén gedeelde schaal met 0 in het midden; de actuele waarden staan rechts bij de lijnen.",
                  style="Muted.TLabel", wraplength=900).pack(anchor="w", pady=(6, 0))

        footer = ttk.Frame(page, style="Canvas.TFrame")
        footer.pack(fill="x", pady=(14, 0))
        ttk.Label(footer, text="Gebruik fysieke begrenzing en houd de as vrij; de positielimiet geldt vanaf het nulpunt.", style="CanvasMuted.TLabel").pack(side="left", anchor="center")
        self._update_units()

    def _setting_row(self, master, text, address, variable=None):
        row = ttk.Frame(master, style="Card.TFrame")
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=text).pack(side="left")
        unit = ttk.Label(row, text=BY_ADDRESS[address].unit if address else "", style="Muted.TLabel", width=5)
        unit.pack(side="right", padx=(6, 0))
        ttk.Entry(row, textvariable=variable or self.setting_values[address], width=11).pack(side="right")
        return unit

    def _setting_buttons(self, master, apply):
        row = ttk.Frame(master, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        PillButton(row, "Lees uit driver", self.read_driver_fields, color="surface",
                   foreground="blue", height=34).pack(side="left")
        PillButton(row, "Toepassen", apply, color="purple", height=34).pack(side="right")

    @staticmethod
    def _status_row(master, text, variable):
        row = ttk.Frame(master, style="Card.TFrame")
        row.pack(fill="x", pady=(5, 0))
        ttk.Label(row, text=text, style="Muted.TLabel").pack(side="left")
        label = ttk.Label(row, textvariable=variable, style="Section.TLabel")
        label.pack(side="left", padx=(6, 0))
        return label

    def _responsive_columns(self, event=None):
        width = event.width if event else self.columns.winfo_width()
        stacked = width < 860
        if stacked == self.columns_stacked:
            return
        self.columns_stacked = stacked
        if stacked:
            self.columns.columnconfigure(0, weight=1, uniform="col")
            self.columns.columnconfigure(1, weight=0, uniform="col")
            self.columns.rowconfigure(0, weight=0)
            self.columns.rowconfigure(1, weight=0)
            self.left_column.grid_configure(row=0, column=0, padx=0, sticky="ew")
            self.right_column.grid_configure(row=1, column=0, padx=0, pady=(14, 0), sticky="ew")
        else:
            self.columns.columnconfigure(0, weight=1, uniform="col")
            self.columns.columnconfigure(1, weight=1, uniform="col")
            self.columns.rowconfigure(0, weight=1)
            self.columns.rowconfigure(1, weight=0)
            self.left_column.grid_configure(row=0, column=0, padx=(0, 8), pady=0, sticky="nsew")
            self.right_column.grid_configure(row=0, column=1, padx=(8, 0), pady=0, sticky="nsew")

    def _on_mousewheel(self, event):
        if event.delta:
            self.scroll_canvas.yview_scroll(-int(event.delta / 120), "units")

    def _unit_symbol(self):
        return UNIT_SYMBOLS[self.units.get()]

    def _speed_symbol(self):
        return speed_symbol(self.units.get())

    def _draw_chart(self):
        if not hasattr(self, "chart_canvas"):
            return
        canvas = self.chart_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 400)
        height = max(canvas.winfo_height(), 180)
        selected = [
            ("position", "Positie", "#2878D0", self._unit_symbol()),
            ("desired", "Gewenste positie", "#9B59B6", self._unit_symbol()),
            ("speed", "Snelheid", "#16845B", self._speed_symbol()),
            ("current", "Fasestroom", COLORS["red"], "A"),
        ]
        selected = [item for item in selected if self.chart_signals[item[0]].get()]
        if not selected:
            canvas.create_text(width / 2, height / 2, text="Selecteer minimaal één signaal",
                               fill=COLORS["muted"], font=("Segoe UI", 11))
            return
        if not self.chart.samples:
            canvas.create_text(width / 2, height / 2, text="Verbind met de driver om meetwaarden te zien",
                               fill=COLORS["muted"], font=("Segoe UI", 11))
            return

        left, right, top, bottom = 74, width - 172, 22, height - 30
        first_time = self.chart.samples[0]["time"]
        last_time = self.chart.samples[-1]["time"]
        time_span = max(last_time - first_time, 0.001)
        all_values = [sample[key] for sample in self.chart.samples
                      for key, _, _, _ in selected if sample[key] is not None]
        amplitude = max((abs(value) for value in all_values), default=0)
        amplitude = max(amplitude * 1.08, 1.0)
        for tick in range(5):
            fraction = tick / 4
            value = -amplitude + 2 * amplitude * fraction
            y = bottom - (value + amplitude) / (2 * amplitude) * (bottom - top)
            canvas.create_line(left, y, right, y, fill=COLORS["line"])
            canvas.create_text(left - 8, y, text=f"{value:.3g}", anchor="e",
                               fill=COLORS["muted"], font=("Segoe UI", 8))
        zero_y = (top + bottom) / 2
        canvas.create_line(left, zero_y, right, zero_y, fill="#8795A5", width=2)
        current_labels = []
        for key, _label, color, _unit in selected:
            points = [(sample["time"], sample[key]) for sample in self.chart.samples
                      if sample[key] is not None]
            coords = []
            for sample_time, value in points:
                x = left + (sample_time - first_time) / time_span * (right - left)
                value = max(-amplitude, min(value, amplitude))
                y = bottom - (value + amplitude) / (2 * amplitude) * (bottom - top)
                coords.extend((x, y))
            if len(coords) >= 4:
                canvas.create_line(*coords, fill=color, width=2)
            elif coords:
                x, y = coords
                canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline=color)
            if points:
                _label, unit = next((label, unit) for signal_key, label, _signal_color, unit in selected
                                    if signal_key == key)
                current_value = points[-1][1]
                value_y = bottom - (max(-amplitude, min(current_value, amplitude)) + amplitude) / (2 * amplitude) * (bottom - top)
                short_name = {"position": "Pos", "desired": "Doel", "speed": "Snelheid", "current": "Stroom"}[key]
                current_labels.append((value_y, color, f"{short_name}: {current_value:.4g} {unit}"))

        current_labels.sort(key=lambda item: item[0])
        label_gap = 15
        label_ys = []
        for value_y, _color, _text in current_labels:
            label_ys.append(max(value_y, top + 7) if not label_ys else max(value_y, label_ys[-1] + label_gap))
        if label_ys and label_ys[-1] > bottom - 7:
            shift = label_ys[-1] - (bottom - 7)
            label_ys = [y - shift for y in label_ys]
        for (value_y, color, label), label_y in zip(current_labels, label_ys):
            canvas.create_line(right, value_y, right + 6, label_y, fill=color, width=1)
            canvas.create_text(right + 9, label_y, text=label, anchor="w", fill=color,
                               font=("Segoe UI", 8, "bold"))
        canvas.create_text(left, height - 6, text=f"{first_time:.1f} s", anchor="sw",
                           fill=COLORS["muted"], font=("Segoe UI", 8))
        canvas.create_text(right, height - 6, text=f"{last_time:.1f} s", anchor="se",
                           fill=COLORS["muted"], font=("Segoe UI", 8))

    def _show_limit_row(self):
        self.limit_symmetric_row.pack_forget()
        self.limit_asymmetric_row.pack_forget()
        mode = self.limit_mode.get()
        if mode == SYMMETRIC:
            self.limit_symmetric_row.pack(anchor="w")
            self.limit_info.configure(text="Doelen zijn begrensd op ± deze waarde vanaf het nulpunt.")
        elif mode == SEPARATE:
            self.limit_asymmetric_row.pack(anchor="w")
            self.limit_info.configure(text="Stel de maximale positieve (+) en negatieve (−) positie vanaf nul in.")
        else:
            self.limit_info.configure(text="Geen softwarematige positielimiet. De 32-bit grens van de driver blijft gelden.")

    def _update_units(self):
        new_unit = self.units.get()
        if new_unit != self.last_unit:
            factor = unit_factor(self.last_unit, new_unit)
            for variable in (self.target, self.speed, self.acceleration, self.travel_limit,
                             self.positive_limit, self.negative_limit, self.deceleration):
                try:
                    variable.set(f"{parse_number(variable.get(), '') * factor:.6g}")
                except ValueError:
                    pass
            self.chart.scale(factor)
            if self.desired_position is not None:
                self.desired_position *= factor
            self.last_unit = new_unit
            if self.controller.client:
                self.read_position()
            self._draw_chart()
        symbol = UNIT_SYMBOLS[new_unit]
        max_speed, max_accel = motion_maximums(new_unit)
        self.max_speed_value = max_speed
        self.max_accel_value = max_accel
        self.speed_unit_label.configure(text=f"Snelheid ({self._speed_symbol()})")
        self.accel_unit_label.configure(text=f"Versnelling ({symbol}/s²)")
        self.decel_unit_label.configure(text=f"{symbol}/s²")
        if hasattr(self, "chart_checkbuttons"):
            self.chart_checkbuttons["position"].configure(text=f"Positie ({symbol})")
            self.chart_checkbuttons["desired"].configure(text=f"Gewenst ({symbol})")
            self.chart_checkbuttons["speed"].configure(text=f"Snelheid ({self._speed_symbol()})")
        self.travel_unit_sym_label.configure(text=symbol)
        self.travel_unit_asym_label.configure(text=symbol)
        self.speed_max_label.configure(text=f"Max {max_speed:,.1f} {self._speed_symbol()}")
        self.accel_max_label.configure(text=f"Max {max_accel:,.0f} {symbol}/s²")
        self._clamp_motion_input("speed", quiet=True)
        self._clamp_motion_input("acceleration", quiet=True)

    def _change_limit_mode(self, _event=None):
        texts = switch_limit_mode(self.last_limit_mode, self.limit_mode.get(), self.travel_limit.get(),
                                  self.positive_limit.get(), self.negative_limit.get())
        for variable, text in zip((self.travel_limit, self.positive_limit, self.negative_limit), texts):
            variable.set(text)
        self.last_limit_mode = self.limit_mode.get()
        self._show_limit_row()

    def _clamp_motion_input(self, kind, quiet=False):
        variable = self.speed if kind == "speed" else self.acceleration
        maximum = self.max_speed_value if kind == "speed" else self.max_accel_value
        if exceeds(variable.get(), maximum):
            variable.set(f"{maximum:.6g}")
            if not quiet:
                title = "Snelheid begrensd" if kind == "speed" else "Versnelling begrensd"
                messagebox.showinfo(title, f"De invoer is teruggezet naar het maximum: {maximum:.6g}.")

    # -- talking to the driver -------------------------------------------------------------------
    def _dispatch(self):
        # Plan the next round first: a callback may open a message box and take long.
        self.dispatch_job = self.root.after(15, self._dispatch)
        self.worker.dispatch()

    def _run(self, task, done=None, title="", failed=None, interrupted=""):
        """Run a driver task in the background and pass its result to done.

        Errors go to failed, or else to a message box. A task that gives way to a stop command
        only shows a message when interrupted says what the user should know. The task must not
        touch the interface: read the fields first and pass plain values.
        """
        def handle(exc):
            if failed:
                failed(exc)
            elif not isinstance(exc, Interrupted):
                messagebox.showerror(title, str(exc))
            elif interrupted:
                messagebox.showwarning(title, interrupted)
        self.worker.submit(task, done, handle)

    def _with_pulses(self, task):
        """Return the task with the pulses per turn from the screen applied first."""
        pulses = parse_number(self.position_pulses_per_rev.get(), "Pulsen per omwenteling")
        controller = self.controller

        def run():
            controller.pulses_per_revolution = pulses
            return task()
        return run

    # -- live values -----------------------------------------------------------------------------
    def _show_driver_telemetry(self, data, unit):
        texts = describe(data, unit, self.move_state)
        for name, variable in self.status_values.items():
            variable.set(texts[name][0])
        for name, label in (("fault", self.driver_fault_label), ("move", self.move_status_label),
                            ("stall", self.stall_label)):
            label.configure(foreground=COLORS[TONES[texts[name][1]]])

    def _show_chart_sample(self, data, unit):
        if unit != self.units.get():
            return  # The unit changed while this measurement was on its way.
        self._show_driver_telemetry(data, unit)
        if self.desired_position is None:
            self.desired_position = data.position
        self.chart.add(time.monotonic(), data, self.desired_position)
        self._draw_chart()
        if self.controller.zero_lost:
            self.status.set("Verbinding hersteld · klik op ‘Maak huidige positie nul’ voordat je beweegt")

    def read_position(self):
        title = "Positie uitlezen"
        unit = self.units.get()

        def done(data):
            if unit == self.units.get():
                self._show_driver_telemetry(data, unit)
                if self.desired_position is None:
                    self.desired_position = data.position
        try:
            self._run(self._with_pulses(lambda: self.controller.telemetry(unit)), done, title)
        except ValueError as exc:
            messagebox.showerror(title, str(exc))

    def _toggle_polling(self):
        self._restart_polling()

    def _restart_polling(self):
        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)
            self.poll_job = None
        self._schedule_position_poll()

    def _schedule_position_poll(self):
        if (not self.controller.client or self.poll_job is not None or self.poll_running
                or not self.auto_update.get()):
            return
        interval = poll_interval(self.poll_interval.get())
        if str(interval) != self.poll_interval.get():
            self.poll_interval.set(str(interval))
        self.poll_job = self.root.after(interval, self._poll_position)

    def _poll_position(self):
        """Measure once; the next measurement is only planned when this one is finished."""
        self.poll_job = None
        if self.controller.learning:
            self._schedule_position_poll()
            return
        unit = self.units.get()

        def done(data):
            self.poll_running = False
            self._schedule_position_poll()
            self._show_chart_sample(data, unit)

        def failed(exc):
            self.poll_running = False
            self._schedule_position_poll()
            self._poll_failed(exc)
        try:
            task = self._with_pulses(lambda: self.controller.telemetry(unit))
        except ValueError as exc:
            failed(exc)
            return
        self.poll_running = True
        self._run(task, done, failed=failed)

    def _poll_failed(self, exc):
        if not isinstance(exc, Interrupted):
            self.status.set(f"Meting mislukt: {exc}")

    # -- connecting ------------------------------------------------------------------------------
    def refresh_ports(self):
        """List Windows COM ports without probing them for a motor driver."""
        try:
            ports = MotorController.available_ports()
            self.port_box["values"] = ports
            if ports and self.port.get() not in ports:
                self.port.set(ports[0])
            if not ports:
                self.status.set("Geen COM-poorten gevonden · je kunt ook een poortnaam invullen")
            elif not self.controller.client:
                self.status.set(f"{len(ports)} COM-poort(en) beschikbaar · kies een poort en klik op Verbinden")
        except Exception as exc:
            self.status.set(f"COM-poorten ophalen mislukt: {exc}")

    def _set_scanning(self, scanning):
        self.scanning = scanning
        state = "disabled" if scanning else "normal"
        self.scan_button.configure(state=state)
        self.connect_button.configure(state=state)

    def _learning_blocks(self, title):
        if self.controller.learning:
            messagebox.showinfo(title, "De motor wordt ingeleerd. Wacht tot dat klaar is of stop de motor.")
        return self.controller.learning

    def scan_ports(self):
        if self.scanning or self._learning_blocks("Driver zoeken"):
            return
        try:
            ports = MotorController.available_ports()
        except Exception as exc:
            self.status.set(f"COM-poorten ophalen mislukt: {exc}")
            return
        self.port_box["values"] = ports
        if ports and self.port.get() not in ports:
            self.port.set(ports[0])
        if not ports:
            self.status.set("Geen COM-poorten gevonden")
            return
        unit = self.units.get()

        def report(text):
            self.worker.post(self.status.set, text)

        def failed(exc):
            self._set_scanning(False)
            self.status.set("Zoeken gestopt" if isinstance(exc, Interrupted) else f"Zoeken mislukt: {exc}")
        try:
            task = self._with_pulses(lambda: driver_tasks.scan(self.controller, ports, report, unit))
        except ValueError as exc:
            failed(exc)
            return
        self.status.set(f"Stap 1/3 · {len(ports)} COM-poort(en) gevonden · driver zoeken…")
        self._set_scanning(True)
        self._run(task, lambda result: self._scan_done(result, unit), failed=failed)

    def _scan_done(self, result, unit):
        self._set_scanning(False)
        if not result:
            self.status.set("Geen driver gevonden · controleer DIP 8, A/B, baudrate en slave-ID")
            return
        (port, baud, address, parity, stopbits, identity), session = result
        self.port.set(port)
        self.address.set(str(address))
        self.baudrate.set(str(baud))
        self.parity.set(parity)
        self._connected(f"Verbonden · {port} · {baud} baud · {parity}{stopbits} · slave {address} · "
                        f"ID 0x{identity:04X}", session, unit)

    def connect(self):
        title = "Verbinding"
        if self.scanning or self._learning_blocks(title):
            return
        port, unit = self.port.get(), self.units.get()
        baudrate, parity = int(self.baudrate.get()), self.parity.get()

        def failed(exc):
            self._set_scanning(False)
            self.status.set("Verbinding mislukt")
            if not isinstance(exc, Interrupted):
                messagebox.showerror(title, str(exc))

        def done(result):
            self._set_scanning(False)
            self._connected(f"Verbonden · {port} · slave {address} · ID 0x{result[0]:04X}", result[1], unit)
        try:
            address = parse_register(self.address.get(), "Slave-adres")
            task = self._with_pulses(lambda: driver_tasks.connect(
                self.controller, port, address, baudrate, parity, unit))
        except ValueError as exc:
            failed(exc)
            return
        self.status.set(f"Verbinden met {port}…")
        self._set_scanning(True)
        self._run(task, done, failed=failed)

    def _connected(self, summary, session, unit):
        """Shared start of a session, after connecting by hand or by scanning."""
        self.desired_position = None
        self.move_state = None
        self.chart.clear()
        self.alarm_suppressed.set(1)
        if session.alarm_error:
            alarm = f"alarmstandaard niet ingesteld: {session.alarm_error}"
        else:
            self.alarm_register_value = 1
            alarm = "alarm onderdrukt (0x0099=1)"
        notes = [summary, "nulpunt = huidige positie", session.configuration, alarm]
        self.status.set(" · ".join(note for note in notes if note))
        text, color = {True: ("Ingeleerd", "green"), False: ("Nog niet ingeleerd", "orange"),
                       None: ("Status niet uitleesbaar", "red")}[session.learned]
        self._set_learn_status(text, color)
        if unit != self.units.get():
            self._load_driver_fields()
        else:
            if session.fields:
                self._show_fields(session.fields)
            self._show_driver_telemetry(session.telemetry, unit)
            self.desired_position = session.telemetry.position
        self._restart_polling()

    # -- moving ----------------------------------------------------------------------------------
    def set_zero(self):
        self._run(self.controller.set_zero, lambda _result: self._zero_is_here(), "Nulpunt")

    def _zero_is_here(self):
        self.desired_position = 0.0
        self.chart.clear()
        self.position.set(f"0.000 {self._unit_symbol()}")
        self.status.set("Nulpunt ingesteld op de huidige positie")
        self._draw_chart()

    def _motion_input(self):
        """Return the speed and acceleration from the screen, limited to the maximums."""
        self._clamp_motion_input("speed")
        self._clamp_motion_input("acceleration")
        return parse_number(self.speed.get(), "Snelheid"), parse_number(self.acceleration.get(), "Versnelling")

    def apply_limits(self):
        title, unit = "Limieten toepassen", self.units.get()
        try:
            speed, acceleration = self._motion_input()
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return
        self._run(lambda: self.controller.apply_limits(speed, acceleration, unit),
                  lambda _result: self.status.set("Snelheids- en versnellingslimiet zijn toegepast"), title)

    def move_to(self):
        title, unit = "Bewegen naar doel", self.units.get()
        try:
            speed, acceleration = self._motion_input()
            target = parse_number(self.target.get(), "Doelpositie")
            positive, negative = position_limits(self.limit_mode.get(), self.travel_limit.get(),
                                                 self.positive_limit.get(), self.negative_limit.get())
            task = self._with_pulses(lambda: self.controller.move_to(
                target, positive, negative, speed, acceleration, unit))
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return

        def done(result):
            current, rounded = result
            self.desired_position = target * unit_factor(unit, self.units.get())
            self.move_state = "moving"
            note = ""
            if not math.isclose(rounded, target, rel_tol=1e-4, abs_tol=1e-4):
                note = f" · doel afgerond op {rounded:.6g} {UNIT_SYMBOLS[unit]} (hele puls)"
            self.status.set(f"Positiecommando verzonden · huidige pulsen {current}{note}")
            self._draw_chart()

        def failed(exc):
            if isinstance(exc, MoveTooSmall):
                messagebox.showwarning("Beweging te klein", str(exc))
            elif not isinstance(exc, Interrupted):
                messagebox.showerror(title, str(exc))
        self._run(task, done, failed=failed)

    def stop(self):
        self._send_stop(False, "Normale stop verzonden", "Stop")

    def emergency_brake(self):
        self._send_stop(True, "Noodrem verzonden", "Noodrem")

    def _send_stop(self, emergency, message, title):
        """Stop ahead of everything else that is waiting or running."""
        def done(learning_update):
            if learning_update:
                self._show_learning(learning_update)
                return
            if self.move_state:
                self.move_state = "stopped"
            self.status.set(message)
        self.worker.submit_urgent(
            lambda: driver_tasks.stop(self.controller, self.learning, emergency), done,
            lambda exc: messagebox.showerror(title, str(exc)))

    # -- motor learning --------------------------------------------------------------------------
    def _set_learn_status(self, text, color):
        self.learn_status.set(text)
        self.learn_label.configure(foreground=COLORS[color])

    def start_learning(self):
        title = "Motor inleren"
        if self._learning_blocks(title):
            return

        def allowed(rated):
            if not self._confirm_learning(rated):
                return
            self.learn_button.configure(state="disabled")
            self._run(self.learning.start, started, failed=refused)

        def started(update):
            self.move_state = None
            self.status.set("Motor wordt ingeleerd · STOP MOTOR stuurt een stop, houd de voedingsschakelaar bij de hand")
            self._show_learning(update)

        def refused(exc):
            self.learn_button.configure(state="normal")
            if not isinstance(exc, Interrupted):
                messagebox.showerror(title, str(exc))
        self._run(self.controller.check_learning_allowed, allowed, title)

    def _poll_learning(self):
        self.learn_job = None
        if self.controller.learning:
            self._run(self.learning.poll, self._show_learning, "Motor inleren")

    def _show_learning(self, update):
        if self.learn_job is not None:
            self.root.after_cancel(self.learn_job)
            self.learn_job = None
        self._set_learn_status(update.status, {"busy": "blue", "done": "green"}.get(update.state, "red"))
        if not update.finished:
            self.learn_job = self.root.after(250, self._poll_learning)
            return
        self.learn_button.configure(state="normal")
        if not self.controller.zero_lost:
            self._zero_is_here()
        self.status.set(update.status)
        show = {"done": messagebox.showinfo, "failed": messagebox.showerror}.get(
            update.state, messagebox.showwarning)
        show("Motor inleren", update.message)

    def _confirm_learning(self, rated):
        """Ask for each safety condition; learning can only start when all are ticked."""
        dialog = tk.Toplevel(self.root, bg=COLORS["card"], padx=22, pady=18)
        dialog.title("Motor inleren")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        ttk.Label(dialog, text="De motor gaat draaien. Controleer eerst:", style="Section.TLabel").pack(anchor="w", pady=(0, 10))
        current = f"{rated:.2f}".replace(".", ",")
        checks = [tk.BooleanVar(dialog, value=False) for _ in range(3)]
        accepted = tk.BooleanVar(dialog, value=False)

        def accept():
            accepted.set(True)
            dialog.destroy()

        def update():
            start.configure(state="normal" if all(check.get() for check in checks) else "disabled")

        for check, text in zip(checks, (
                "De motor is losgekoppeld van de belasting",
                "De as kan vrij draaien en niemand raakt hem aan",
                f"De nominale stroom van de motor is {current} A (register 0x006A)")):
            ttk.Checkbutton(dialog, text=text, variable=check, command=update).pack(anchor="w", pady=3)
        ttk.Label(dialog, text="Klopt de stroom niet? Annuleer en pas hem eerst aan bij Motorbeveiliging.",
                  style="Muted.TLabel", wraplength=420).pack(anchor="w", pady=(8, 14))
        buttons = ttk.Frame(dialog, style="Card.TFrame")
        buttons.pack(fill="x")
        start = PillButton(buttons, "Start inleren", accept, color="purple", height=36)
        start.pack(side="right")
        PillButton(buttons, "Annuleren", dialog.destroy, height=36).pack(side="right", padx=(0, 8))
        update()
        dialog.grab_set()
        self.root.wait_window(dialog)
        return accepted.get()

    # -- driver settings -------------------------------------------------------------------------
    def _show_fields(self, fields):
        for address, text in fields.settings.items():
            self.setting_values[address].set(text)
        self.limit_switch_mode.set(fields.limit_switches)
        self.deceleration.set(fields.deceleration)

    def read_driver_fields(self):
        self._load_driver_fields("Instellingen uit de driver gelezen")

    def _load_driver_fields(self, message=""):
        """Fill the protection, holding and deceleration fields from the driver."""
        unit = self.units.get()

        def done(fields):
            if unit != self.units.get():
                self._load_driver_fields(message)
                return
            self._show_fields(fields)
            if message:
                self.status.set(message)
        self._run(lambda: driver_tasks.read_fields(self.controller, unit), done,
                  failed=lambda exc: None if isinstance(exc, Interrupted) else self.status.set(
                      f"Driverinstellingen niet uitleesbaar: {exc}"))

    def apply_protection(self):
        title, unit = "Motorbeveiliging", self.units.get()
        try:
            wanted = {address: setting_raw(address, self.setting_values[address].get())
                      for address, _label in PROTECTION_FIELDS}
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return
        question = high_current_question(wanted)
        if question and not messagebox.askyesno(title, question):
            return
        self._run(lambda: driver_tasks.apply_protection(self.controller, wanted, unit),
                  lambda applied: self._settings_applied(applied, unit, title), title,
                  interrupted=PARTLY_APPLIED)

    def apply_holding(self):
        title, unit = "Remmen, vasthouden en eindschakelaars", self.units.get()
        try:
            wanted = {0x0078: setting_raw(0x0078, self.setting_values[0x0078].get())}
            deceleration = parse_number(self.deceleration.get(), "Vertraging")
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return
        if self.limit_switch_mode.get() in LIMIT_SWITCH_MODES:
            wanted[0x0080] = LIMIT_SWITCH_MODES.index(self.limit_switch_mode.get())

        def apply(current_mode=None):
            if current_mode not in (None, LIMIT_SWITCHES_OFF) and not messagebox.askyesno(
                    title, "De eindschakelaars stoppen de motor dan niet meer. Toch uitschakelen?"):
                return
            self._run(lambda: driver_tasks.apply_holding(self.controller, wanted, deceleration, unit),
                      lambda applied: self._settings_applied(applied, unit, title), title,
                      interrupted=PARTLY_APPLIED)
        if wanted.get(0x0080) == LIMIT_SWITCHES_OFF:
            self._run(lambda: self.controller.read_register(0x0080), apply, title)
        else:
            apply()

    def _settings_applied(self, applied, unit, title):
        if unit == self.units.get():
            self._show_fields(applied.fields)
        else:
            self._load_driver_fields()
        self._restart_polling()
        if applied.failed:
            names = ", ".join(setting.name for setting in applied.failed)
            messagebox.showwarning(title, f"De driver heeft dit niet overgenomen: {names}.")
        elif applied.changed:
            note = " · de driver heeft de vertraging begrensd" if applied.limited else ""
            self.status.set(f"Toegepast · klik op ‘Alles opslaan in driver’ om dit te bewaren{note}")
        else:
            self.status.set("De driver had deze instellingen al")

    def save_all(self):
        title, unit = "Alles opslaan in driver", self.units.get()

        def saved(refused):
            if refused:
                messagebox.showwarning(title, driver_tasks.not_stored_text(SAVED_GROUPS, refused))
            else:
                self.status.set("Alle instellingen zijn blijvend in de driver opgeslagen")

        def ask(values):
            (speed, acceleration), alarm = values
            if messagebox.askyesno(
                    title, "Alle huidige driverinstellingen blijvend opslaan? Ze gelden dan ook na een herstart.\n\n"
                           f"Maximale snelheid: {speed:.6g} {speed_symbol(unit)}\n"
                           f"Maximale versnelling: {acceleration:.6g} {UNIT_SYMBOLS[unit]}/s²\n"
                           f"Alarm bij driverfout: {'onderdrukt' if alarm else 'actief'}\n\n"
                           "Andere maximums opslaan? Kies Nee en klik eerst op ‘Limieten toepassen’."):
                self._run(self.controller.save_all, saved, title,
                    interrupted="Het opslaan is onderbroken door een stopcommando. Sla de instellingen opnieuw op.")
        # Reading the alarm first gives the clearest message when no driver is connected.
        self._run(lambda: (self.controller.read_register(0x0099),
                           self.controller.wanted_maximums(unit))[::-1], ask, title)

    def set_alarm_suppression(self):
        value = int(self.alarm_suppressed.get())

        def done(_result):
            self.alarm_register_value = value
            state = "onderdrukt" if value == 1 else "actief bij fout"
            self.status.set(f"Alarminstelling toegepast · {state} · register 0x0099={value}")

        def failed(exc):
            self.alarm_suppressed.set(self.alarm_register_value)
            if not isinstance(exc, Interrupted):
                messagebox.showerror("Alarminstelling", str(exc))
        self._run(lambda: self.controller.write_register(0x0099, value), done, failed=failed)

    def _select_pid_mode(self, _event=None):
        for index, entry in enumerate(self.pid_entries):
            entry.configure(textvariable=self.pid_values[self.pid_mode.get()][index])

    def read_pid(self):
        mode = self.pid_mode.get()

        def done(values):
            for variable, value in zip(self.pid_values[mode], values):
                variable.set(f"{value:.7g}")
            self.status.set(f"PID uitgelezen · {mode}")
        self._run(lambda: self.controller.read_pid(mode), done, "PID uitlezen")

    def apply_pid(self):
        title, mode = "PID toepassen", self.pid_mode.get()
        try:
            values = [parse_number(variable.get(), name)
                      for name, variable in zip("PID", self.pid_values[mode])]
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return
        self._run(lambda: self.controller.write_pid(mode, *values),
                  lambda _result: self.status.set(f"PID toegepast · {mode}"), title,
                  interrupted=PARTLY_APPLIED)

    def write_register(self):
        title = "Register schrijven"
        try:
            register = parse_register(self.raw_register_address.get(), "Registeradres")
            value = parse_register(self.raw_register_value.get(), "Waarde")
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return

        def done(_result):
            self._restart_polling()
            self.status.set(f"Register geschreven · 0x{register:04X} ← 0x{value:04X} ({value})")
        self._run(lambda: self.controller.write_register(register, value), done, title)

    def read_register(self):
        title = "Register uitlezen"
        try:
            register = parse_register(self.raw_register_address.get(), "Registeradres")
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return

        def done(value):
            self.register_read_result.set(f"Register 0x{register:04X}: {value} decimaal · 0x{value:04X} hex")
            self.status.set(f"Register uitgelezen · 0x{register:04X}")
        self._run(lambda: self.controller.read_register(register), done, title)

    # -- back-ups --------------------------------------------------------------------------------
    def make_backup(self):
        title, name = "Back-up maken", self.backup_name.get().strip()

        def done(result):
            backup, refused = result
            try:
                self._refresh_backups(self.backup_store.add(backup))
            except OSError as exc:
                messagebox.showerror(title, str(exc))
                return
            self.backup_name.set("")
            note = f" · {len(refused)} niet uitleesbaar" if refused else ""
            self.status.set(f"Back-up gemaakt · {len(backup['values'])} instellingen{note}")
        self._run(lambda: driver_tasks.create_backup(self.controller, name), done, title)

    def restore_backup(self):
        title, unit = "Back-up terugzetten", self.units.get()
        try:
            backup = self.backups[self._selected_backup()]
        except ValueError as exc:
            messagebox.showerror(title, str(exc))
            return

        def compared(result):
            changes, skipped = result
            if not changes and not skipped:
                messagebox.showinfo(title, "De driver heeft al precies deze instellingen.")
            elif self._confirm_restore(changes, skipped):
                self._run(lambda: driver_tasks.restore(self.controller, changes, unit),
                          lambda restored: self._restored(restored, changes, unit), title,
                          interrupted=PARTLY_APPLIED)
        self._run(lambda: driver_tasks.prepare_restore(self.controller, backup), compared, title)

    def _restored(self, restored, changes, unit):
        self.alarm_suppressed.set(restored.alarm)
        self.alarm_register_value = restored.alarm
        for variables in self.pid_values.values():
            for variable in variables:
                variable.set("")
        if unit == self.units.get():
            self._show_fields(restored.fields)
        else:
            self._load_driver_fields()
        self._restart_polling()
        if restored.failed:
            names = "\n".join(f"• {setting.name} (0x{setting.address:04X})" for setting in restored.failed)
            messagebox.showwarning(
                "Back-up terugzetten", f"De driver heeft deze instellingen niet overgenomen:\n{names}\n\n"
                "Er is niets blijvend opgeslagen. De overige instellingen gelden tot de driver opnieuw start.")
        elif restored.refused:
            groups = dict.fromkeys(setting.group for setting, _now, _new in changes)
            messagebox.showwarning("Back-up terugzetten", "De back-up is teruggezet.\n\n"
                                   + driver_tasks.not_stored_text(groups, restored.refused))
        else:
            self.status.set(f"Back-up teruggezet en opgeslagen in de driver · {len(changes)} instellingen gewijzigd")

    def _refresh_backups(self, select=None):
        try:
            self.backups = self.backup_store.load()
        except OSError as exc:
            self.backups = {}
            self.status.set(f"Back-ups laden mislukt: {exc}")
        self.backup_ids = list(self.backups)
        self.backup_box["values"] = [
            f"{item['created'].replace('T', ' ')[:16]} · {item['name'] or item['device']}"
            for item in self.backups.values()]
        if self.backup_ids:
            self.backup_box.current(self.backup_ids.index(select) if select in self.backup_ids else 0)
        else:
            self.backup_choice.set("")

    def _selected_backup(self):
        index = self.backup_box.current()
        if index < 0:
            raise ValueError("Er is nog geen back-up. Maak of importeer er eerst een.")
        return self.backup_ids[index]

    def _confirm_restore(self, changes, skipped):
        """Show what a restore changes; return True when the user accepts it."""
        dialog = tk.Toplevel(self.root, bg=COLORS["card"], padx=22, pady=18)
        dialog.title("Back-up terugzetten")
        dialog.transient(self.root)
        dialog.minsize(620, 300)
        accepted = tk.BooleanVar(dialog, value=False)

        def accept():
            accepted.set(True)
            dialog.destroy()

        text = (f"{len(changes)} instelling(en) worden gewijzigd en blijvend in de driver opgeslagen."
                if changes else "Er is niets om terug te zetten.")
        ttk.Label(dialog, text=text, style="Section.TLabel").pack(anchor="w", pady=(0, 10))
        buttons = ttk.Frame(dialog, style="Card.TFrame")
        buttons.pack(side="bottom", fill="x", pady=(14, 0))
        if changes:
            PillButton(buttons, "Terugzetten", accept, color="blue", height=36).pack(side="right")
        PillButton(buttons, "Annuleren" if changes else "Sluiten", dialog.destroy,
                   height=36).pack(side="right", padx=(0, 8))
        host = ttk.Frame(dialog, style="Card.TFrame")
        host.pack(fill="both", expand=True)
        table = ttk.Treeview(host, columns=("name", "now", "new", "note"), show="headings",
                             height=min(16, len(changes) + len(skipped)))
        for column, heading, width in (("name", "Instelling", 230), ("now", "Nu", 100),
                                       ("new", "Back-up", 100), ("note", "Opmerking", 270)):
            table.heading(column, text=heading, anchor="w")
            table.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(host, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        table.tag_configure("skipped", foreground=COLORS["muted"])
        for setting, now, new in changes:
            table.insert("", "end", values=(setting.name, setting.text(now), setting.text(new), ""))
        for setting, now, new, reason in skipped:
            table.insert("", "end", tags=("skipped",), values=(
                setting.name, "—" if now is None else setting.text(now), setting.text(new),
                f"Niet gewijzigd: {reason}"))
        dialog.grab_set()
        self.root.wait_window(dialog)
        return accepted.get()

    def export_backup(self):
        try:
            backup = self.backups[self._selected_backup()]
            path = filedialog.asksaveasfilename(
                title="Back-up exporteren", defaultextension=".json",
                filetypes=[("Back-up", "*.json")], initialfile=f"driver-{backup['created'][:10]}.json")
            if path:
                Path(path).write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
                self.status.set(f"Back-up geëxporteerd · {path}")
        except Exception as exc:
            messagebox.showerror("Back-up exporteren", str(exc))

    def import_backup(self):
        try:
            path = filedialog.askopenfilename(title="Back-up importeren", filetypes=[("Back-up", "*.json")])
            if path:
                backup = parse_backup(Path(path).read_text(encoding="utf-8-sig"))
                self._refresh_backups(self.backup_store.add(backup))
                self.status.set("Back-up geïmporteerd · klik op Terugzetten… om hem te gebruiken")
        except Exception as exc:
            messagebox.showerror("Back-up importeren", str(exc))

    def delete_backup(self):
        try:
            backup_id = self._selected_backup()
            if messagebox.askyesno("Back-up verwijderen", f"Deze back-up definitief verwijderen?\n\n{self.backup_choice.get()}"):
                self.backup_store.delete(backup_id)
                self._refresh_backups()
                self.status.set("Back-up verwijderd")
        except Exception as exc:
            messagebox.showerror("Back-up verwijderen", str(exc))

    # -- closing ---------------------------------------------------------------------------------
    def close(self):
        if self.controller.learning:
            if not messagebox.askyesno("Motor inleren", "De motor wordt nog ingeleerd. Stoppen en de app sluiten?"):
                return

        def last_task():
            if self.controller.learning:
                return self.learning.abort("Het inleren is gestopt omdat je de app sluit.")
        for job in (self.poll_job, self.learn_job, self.dispatch_job):
            if job is not None:
                self.root.after_cancel(job)
        update = self.worker.close(last_task)
        if update:
            messagebox.showwarning("Motor inleren", update.message)
        self.root.destroy()
