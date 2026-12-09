#!/usr/bin/env python3
"""
UVTools2 Desktop - a Python/Tk desktop port of Armel's UVTools2.

Same serial protocol and tool set as the browser version:
flash firmware, dump/restore calibration, upload/download the boot logo,
and export the RF Log as CSV.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageTk

import logo
import rf_log
from i18n import I18n, LANGUAGES
from radio import (
    RadioError,
    RadioLink,
    list_serial_ports,
    CALIB_SIZE,
)

APP_VERSION = "1.0"
UVTOOLS_VERSION = "2.4"
CONFIG_PATH = Path.home() / ".uvtools2-desktop.json"


def load_config() -> dict:
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(config: dict) -> None:
    try:
        with CONFIG_PATH.open("w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
    except OSError:
        pass


class UVTools2Desktop:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.config = load_config()
        self.i18n = I18n(self.config.get("language", "en"))
        self.link = RadioLink(self._link_log, self._link_progress)
        self.link.verbose = bool(self.config.get("verbose", False))
        self.events: queue.Queue = queue.Queue()
        self.busy = False

        self.firmware_path: Path | None = None
        self.firmware_size = 0
        self.calib_path: Path | None = None
        self.calib_data: bytes | None = None
        self.logo_source: Image.Image | None = None
        self.logo_bitmap: bytes | None = None
        self.downloaded_bitmap: bytes | None = None
        self.downloaded_image: Image.Image | None = None

        self.port_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.firmware_name_var = tk.StringVar()
        self.firmware_info_var = tk.StringVar()
        self.calib_name_var = tk.StringVar()
        self.calib_info_var = tk.StringVar()
        self.logo_name_var = tk.StringVar()
        self.threshold_var = tk.IntVar(value=128)
        self.threshold_text_var = tk.StringVar(value="128")
        self.invert_var = tk.BooleanVar(value=False)
        self.verbose_var = tk.BooleanVar(value=self.link.verbose)

        self.translatables: list[tuple[object, str, str]] = []
        self.action_buttons: list[ttk.Button] = []
        self.file_choose_buttons: list[ttk.Button] = []
        self._preview_photo = None
        self._downloaded_photo = None

        self._build_style()
        self._build_ui()
        self._refresh_ports()
        self._apply_language()
        self._update_buttons()
        self._set_connected(False)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._poll_events)

    # ------------------------------------------------------------------
    # Theme / styling
    # ------------------------------------------------------------------

    def _build_style(self) -> None:
        self.root.configure(bg="#0d1117")
        self.root.title(f"UVTools2 v{UVTOOLS_VERSION} Desktop")
        self.root.geometry(self.config.get("geometry", "980x900"))
        self.root.minsize(900, 740)

        try:
            tkfont.nametofont("TkDefaultFont").configure(size=12)
            tkfont.nametofont("TkTextFont").configure(size=11)
        except tk.TclError:
            pass

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        self.bg = "#0d1117"
        self.panel = "#161b22"
        self.panel2 = "#21262d"
        self.fg = "#c9d1d9"
        self.muted = "#8b949e"
        self.border = "#30363d"
        self.accent = "#238636"
        self.accent_hover = "#2ea043"
        self.error = "#f85149"
        self.warning = "#d29922"
        self.success = "#3fb950"
        self.info = "#58a6ff"

        style.configure(".", background=self.bg, foreground=self.fg,
                        fieldbackground=self.panel, bordercolor=self.border,
                        lightcolor=self.panel, darkcolor=self.panel)
        style.configure("TFrame", background=self.bg)
        style.configure("Panel.TFrame", background=self.panel)
        style.configure("TLabel", background=self.bg, foreground=self.fg)
        style.configure("Muted.TLabel", background=self.bg, foreground=self.muted)
        style.configure("Panel.TLabel", background=self.panel, foreground=self.fg)
        style.configure("PanelMuted.TLabel", background=self.panel, foreground=self.muted)
        style.configure("PanelGood.TLabel", background=self.panel, foreground=self.success)
        style.configure("PanelBad.TLabel", background=self.panel, foreground=self.error)
        style.configure("Title.TLabel", background=self.bg, foreground=self.fg,
                        font=("TkDefaultFont", 22, "bold"))
        style.configure("Heading.TLabel", background=self.bg, foreground=self.fg,
                        font=("TkDefaultFont", 13, "bold"))
        style.configure("Info.TLabel", background=self.panel, foreground=self.muted,
                        padding=(12, 10), wraplength=860, justify="left")
        style.configure("Good.TLabel", background=self.bg, foreground=self.success)
        style.configure("Bad.TLabel", background=self.bg, foreground=self.error)
        style.configure("TButton", background=self.panel2, foreground=self.fg,
                        padding=(12, 7), borderwidth=0, focusthickness=0)
        style.map("TButton",
                  background=[("active", "#30363d"), ("disabled", self.panel)],
                  foreground=[("disabled", "#484f58")])
        style.configure("Accent.TButton", background=self.accent, foreground="#ffffff")
        style.map("Accent.TButton",
                  background=[("active", self.accent_hover), ("disabled", "#1b4726")],
                  foreground=[("disabled", "#8b949e")])
        style.configure("TEntry", fieldbackground=self.panel, foreground=self.fg,
                        insertcolor=self.fg, bordercolor=self.border)
        style.map("TEntry",
                  fieldbackground=[("readonly", self.panel), ("disabled", self.panel)],
                  foreground=[("readonly", self.fg), ("disabled", "#484f58")])
        style.configure("TCombobox", fieldbackground=self.panel, foreground=self.fg,
                        background=self.panel, arrowcolor=self.fg, bordercolor=self.border)
        style.map("TCombobox",
                  fieldbackground=[("readonly", self.panel), ("disabled", self.panel)],
                  foreground=[("readonly", self.fg), ("readonly", "focus", self.fg),
                              ("disabled", "#484f58")],
                  selectbackground=[("readonly", self.panel)],
                  selectforeground=[("readonly", self.fg)],
                  arrowcolor=[("active", self.fg)])
        style.configure("TNotebook", background=self.bg, borderwidth=0, tabmargins=(0, 8, 0, 0))
        style.configure("TNotebook.Tab", background=self.panel, foreground=self.muted,
                        padding=(16, 9), borderwidth=0)
        style.map("TNotebook.Tab",
                  background=[("selected", self.bg)],
                  foreground=[("selected", self.fg)])
        style.configure("TCheckbutton", background=self.bg, foreground=self.fg)
        style.map("TCheckbutton", background=[("active", self.bg)])
        style.configure("TScale", background=self.bg)
        style.configure("Horizontal.TProgressbar", troughcolor=self.panel,
                        background=self.accent, bordercolor=self.border,
                        lightcolor=self.accent, darkcolor=self.accent)
        style.configure("TSeparator", background=self.border)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _register_text(self, widget, key: str, plain: bool = False) -> None:
        self.translatables.append((widget, "plain" if plain else "text", key))

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=(18, 14, 18, 10))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(4, weight=1)
        outer.rowconfigure(6, weight=1)

        # Header -------------------------------------------------------
        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.columnconfigure(0, weight=1)

        self.title_label = ttk.Label(header, style="Title.TLabel")
        self.title_label.grid(row=0, column=0, sticky="w")
        self.subtitle_label = ttk.Label(header, style="Muted.TLabel")
        self.subtitle_label.grid(row=1, column=0, sticky="w", pady=(2, 0))

        right = ttk.Frame(header)
        right.grid(row=0, column=1, rowspan=2, sticky="e")
        ttk.Label(right, text="Language", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.language_combo = ttk.Combobox(
            right, state="readonly", width=14,
            values=[name for _, name in LANGUAGES])
        self.language_combo.pack(side="left")
        self.language_combo.bind("<<ComboboxSelected>>", self._on_language)

        # Connection ---------------------------------------------------
        connection = ttk.Frame(outer, style="Panel.TFrame", padding=(12, 10))
        connection.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        connection.columnconfigure(2, weight=1)

        ttk.Label(connection, text="Port", style="PanelMuted.TLabel").grid(
            row=0, column=0, padx=(0, 8))
        self.port_combo = ttk.Combobox(connection, textvariable=self.port_var,
                                       state="normal", width=42)
        self.port_combo.grid(row=0, column=1, columnspan=2, sticky="w")

        self.refresh_button = ttk.Button(connection, text="Refresh",
                                         command=self._refresh_ports)
        self.refresh_button.grid(row=0, column=3, padx=(8, 6))
        self.connect_button = ttk.Button(connection, text="Connect",
                                         command=self._toggle_connect)
        self.connect_button.grid(row=0, column=4)

        self.conn_status = ttk.Label(connection, text="", style="PanelBad.TLabel")
        self.conn_status.grid(row=1, column=0, columnspan=5, sticky="w", pady=(8, 0))

        # Notebook -----------------------------------------------------
        self.notebook = ttk.Notebook(outer)
        self.notebook.grid(row=2, column=0, sticky="nsew")
        outer.rowconfigure(2, weight=1)

        self.tab_flash = ttk.Frame(self.notebook, padding=16)
        self.tab_dump = ttk.Frame(self.notebook, padding=16)
        self.tab_restore = ttk.Frame(self.notebook, padding=16)
        self.tab_logo_up = ttk.Frame(self.notebook, padding=16)
        self.tab_logo_down = ttk.Frame(self.notebook, padding=16)
        self.tab_rf = ttk.Frame(self.notebook, padding=16)
        for frame in (self.tab_flash, self.tab_dump, self.tab_restore,
                      self.tab_logo_up, self.tab_logo_down, self.tab_rf):
            self.notebook.add(frame, text="")

        self._build_flash_tab()
        self._build_dump_tab()
        self._build_restore_tab()
        self._build_logo_upload_tab()
        self._build_logo_download_tab()
        self._build_rf_log_tab()

        # Progress -----------------------------------------------------
        self.progress = ttk.Progressbar(outer, mode="determinate",
                                        maximum=100, value=0)
        self.progress.grid(row=3, column=0, sticky="ew", pady=(8, 8))

        # Console ------------------------------------------------------
        console = ttk.Frame(outer)
        console.grid(row=5, column=0, sticky="nsew")
        console.columnconfigure(0, weight=1)
        console.rowconfigure(1, weight=1)

        console_header = ttk.Frame(console)
        console_header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        console_header.columnconfigure(0, weight=1)
        self.log_title = ttk.Label(console_header, style="Heading.TLabel")
        self.log_title.grid(row=0, column=0, sticky="w")

        self.verbose_check = ttk.Checkbutton(
            console_header, text="Verbose", variable=self.verbose_var,
            command=self._on_verbose)
        self.verbose_check.grid(row=0, column=1, padx=(0, 10))
        self.clear_button = ttk.Button(console_header, text="Clear",
                                       command=self._clear_log)
        self.clear_button.grid(row=0, column=2)

        text_frame = ttk.Frame(console)
        text_frame.grid(row=1, column=0, sticky="nsew")
        text_frame.columnconfigure(0, weight=1)
        text_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            text_frame, height=9, wrap="word", state="disabled",
            bg="#010409", fg=self.fg, insertbackground=self.fg,
            relief="flat", padx=10, pady=8, font=("TkFixedFont", 11))
        self.log_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical",
                                  command=self.log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.tag_configure("time", foreground="#6e7681")
        self.log_text.tag_configure("info", foreground=self.fg)
        self.log_text.tag_configure("success", foreground=self.success)
        self.log_text.tag_configure("warning", foreground=self.warning)
        self.log_text.tag_configure("error", foreground=self.error)
        self.log_text.tag_configure("debug", foreground="#6e7681")

        # Status -------------------------------------------------------
        self.status_label = ttk.Label(outer, textvariable=self.status_var,
                                      style="Muted.TLabel")
        self.status_label.grid(row=7, column=0, sticky="w", pady=(8, 0))

    def _info(self, parent, key: str):
        label = tk.Label(parent, bg=self.panel, fg=self.muted,
                         padx=12, pady=10, wraplength=860, justify="left",
                         anchor="w", font=("TkDefaultFont", 11))
        self._register_text(label, key, plain=True)
        label.pack(fill="x", pady=(0, 12))
        return label

    def _file_row(self, parent, label_key: str, name_var: tk.StringVar,
                  browse_command) -> ttk.Frame:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(0, 6))
        row.columnconfigure(1, weight=1)
        label = ttk.Label(row, style="Heading.TLabel")
        self._register_text(label, label_key)
        label.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        entry = tk.Entry(row, textvariable=name_var, state="readonly",
                         bg=self.panel, fg=self.fg, readonlybackground=self.panel,
                         relief="flat", highlightthickness=1,
                         highlightbackground=self.border, highlightcolor=self.border,
                         insertbackground=self.fg)
        entry.grid(row=1, column=0, sticky="ew")
        button = ttk.Button(row, text="Choose file", command=browse_command)
        self._register_text(button, "fileChoose")
        self.file_choose_buttons.append(button)
        button.grid(row=1, column=1, padx=(8, 0))
        return row

    def _build_flash_tab(self) -> None:
        frame = self.tab_flash
        self._info(frame, "flashDesktopInfo")
        self._file_row(frame, "labelFirmwareFile", self.firmware_name_var,
                       self._choose_firmware)
        ttk.Label(frame, textvariable=self.firmware_info_var,
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 14))
        self.flash_button = ttk.Button(frame, text="Flash firmware",
                                       style="Accent.TButton",
                                       command=self._flash_firmware)
        self.action_buttons.append(self.flash_button)
        self.flash_button.pack(anchor="w")

    def _build_dump_tab(self) -> None:
        frame = self.tab_dump
        self._info(frame, "dumpDescription")
        self.dump_button = ttk.Button(frame, text="Dump Calibration Data",
                                      command=self._dump_calibration)
        self.action_buttons.append(self.dump_button)
        self.dump_button.pack(anchor="w")

    def _build_restore_tab(self) -> None:
        frame = self.tab_restore
        self._info(frame, "restoreDesktopInfo")
        self._file_row(frame, "labelCalibFile", self.calib_name_var,
                       self._choose_calibration)
        ttk.Label(frame, textvariable=self.calib_info_var,
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 14))
        self.restore_button = ttk.Button(frame, text="Restore Calibration Data",
                                         command=self._restore_calibration)
        self.action_buttons.append(self.restore_button)
        self.restore_button.pack(anchor="w")

    def _build_logo_upload_tab(self) -> None:
        frame = self.tab_logo_up
        self._info(frame, "logoUploadDescription")
        self._file_row(frame, "labelLogoFile", self.logo_name_var,
                       self._choose_logo)

        body = ttk.Frame(frame)
        body.pack(fill="x", pady=(0, 10))
        body.columnconfigure(1, weight=1)

        controls = ttk.Frame(body)
        controls.grid(row=0, column=0, sticky="nw", padx=(0, 24))
        threshold_label = ttk.Label(controls, text="Threshold")
        self._register_text(threshold_label, "labelLogoThreshold")
        threshold_label.grid(row=0, column=0, sticky="w")
        ttk.Label(controls, textvariable=self.threshold_text_var).grid(
            row=0, column=1, sticky="w", padx=(6, 12))
        scale = ttk.Scale(controls, from_=0, to=255, variable=self.threshold_var,
                          command=self._on_threshold, length=220)
        scale.grid(row=0, column=2, sticky="ew")
        controls.columnconfigure(2, weight=1)

        invert = ttk.Checkbutton(controls, text="Invert colors",
                                 variable=self.invert_var,
                                 command=self._refresh_logo_preview)
        self._register_text(invert, "labelLogoInvert")
        invert.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))

        preview_frame = ttk.Frame(body)
        preview_frame.grid(row=0, column=1, sticky="nw")
        preview_label = ttk.Label(preview_frame, text="Preview (128x64):",
                                  style="Muted.TLabel")
        self._register_text(preview_label, "labelLogoPreview")
        preview_label.pack(anchor="w", pady=(0, 4))
        self.logo_canvas = tk.Canvas(preview_frame, width=256, height=128,
                                     bg="#ffffff", highlightthickness=1,
                                     highlightbackground=self.border)
        self.logo_canvas.pack(anchor="w")

        self.logo_upload_button = ttk.Button(
            frame, text="Upload Logo to Radio", style="Accent.TButton",
            command=self._upload_logo)
        self._register_text(self.logo_upload_button, "logoUploadBtn")
        self.action_buttons.append(self.logo_upload_button)
        self.logo_upload_button.pack(anchor="w")

    def _build_logo_download_tab(self) -> None:
        frame = self.tab_logo_down
        self._info(frame, "logoDumpDescription")
        self.logo_download_button = ttk.Button(
            frame, text="Download Logo from Radio",
            command=self._download_logo)
        self._register_text(self.logo_download_button, "logoDumpBtn")
        self.action_buttons.append(self.logo_download_button)
        self.logo_download_button.pack(anchor="w")

        preview_label = ttk.Label(frame, text="Downloaded logo (128x64):",
                                  style="Muted.TLabel")
        self._register_text(preview_label, "logoDumpedLabel")
        preview_label.pack(anchor="w", pady=(16, 4))
        self.download_canvas = tk.Canvas(frame, width=256, height=128,
                                         bg="#ffffff", highlightthickness=1,
                                         highlightbackground=self.border)
        self.download_canvas.pack(anchor="w", pady=(0, 12))

        self.logo_save_button = ttk.Button(
            frame, text="Download logo.png", command=self._save_downloaded_logo)
        self._register_text(self.logo_save_button, "logoDumpDownloadText")
        self.action_buttons.append(self.logo_save_button)
        self.logo_save_button.pack(anchor="w")

    def _build_rf_log_tab(self) -> None:
        frame = self.tab_rf
        self._info(frame, "rfLogDescription")
        self.rf_button = ttk.Button(frame, text="Export RF Log",
                                    command=self._export_rf_log)
        self._register_text(self.rf_button, "rfLogExportBtn")
        self.action_buttons.append(self.rf_button)
        self.rf_button.pack(anchor="w")

    # ------------------------------------------------------------------
    # Localization
    # ------------------------------------------------------------------

    def _register_custom(self):
        # Extra desktop-only strings that are not in the web locale files.
        return {
            "en": {
                "flashDesktopInfo": "Put the radio in DFU mode (flash mode) before flashing. Keep the cable connected until the operation completes.",
                "restoreDesktopInfo": "Keep the radio in normal mode. Restoring writes the 512-byte calibration area.",
                "subtitleDesktop": "UV-K5 V3 & UV-K1 · Firmware, calibration, logo and RF Log — desktop serial edition",
            },
            "fr": {
                "flashDesktopInfo": "Mettez la radio en mode DFU (mode flash) avant de flasher. Gardez le câble connecté jusqu'à la fin.",
                "restoreDesktopInfo": "Laissez la radio en mode normal. La restauration écrit la zone de calibration de 512 octets.",
                "subtitleDesktop": "UV-K5 V3 & UV-K1 · Firmware, calibration, logo et RF Log — édition série de bureau",
            },
        }

    def _translate(self, key: str) -> str:
        extras = self._register_custom()
        if key in extras.get(self.i18n.language, {}):
            return extras[self.i18n.language][key]
        if key in extras.get("en", {}):
            return extras["en"][key]
        return self.i18n.plain(key)

    def _apply_language(self) -> None:
        self.language_combo.set(dict((code, name) for code, name in LANGUAGES)
                                .get(self.i18n.language, "English"))
        self.title_label.configure(
            text=f"{self.i18n.t('title')} v{UVTOOLS_VERSION}  ·  Desktop {APP_VERSION}")
        self.subtitle_label.configure(text=self._translate("subtitleDesktop"))

        for widget, kind, key in self.translatables:
            text = self._translate(key) if kind == "plain" else self.i18n.t(key)
            try:
                widget.configure(text=text)
            except tk.TclError:
                pass

        self.notebook.tab(self.tab_flash, text=self.i18n.t("tabFlash"))
        self.notebook.tab(self.tab_dump, text=self.i18n.t("tabDump"))
        self.notebook.tab(self.tab_restore, text=self.i18n.t("tabRestore"))
        self.notebook.tab(self.tab_logo_up, text=self.i18n.t("tabLogoUpload"))
        self.notebook.tab(self.tab_logo_down, text=self.i18n.t("tabLogoDump"))
        self.notebook.tab(self.tab_rf, text=self.i18n.t("tabRfLog"))

        self.log_title.configure(text=self.i18n.t("logTitle"))
        self.clear_button.configure(text="Clear")
        self.verbose_check.configure(text="Verbose")
        self.refresh_button.configure(text="Refresh")
        self.connect_button.configure(
            text=self.i18n.t("disconnectBtn" if self.link.connected else "connectBtn"))
        self._update_file_labels()
        self._update_status()
        self._set_connected(self.link.connected)

        self.logo_upload_button.configure(text=self.i18n.t("logoUploadBtn"))
        self.logo_save_button.configure(text=self.i18n.t("logoDumpDownloadText"))
        self.rf_button.configure(text=self.i18n.t("rfLogExportBtn"))
        self.flash_button.configure(text=self.i18n.t("flashBtn"))
        self.dump_button.configure(text=self.i18n.t("dumpBtn"))
        self.restore_button.configure(text=self.i18n.t("restoreBtn"))
        self.logo_download_button.configure(text=self.i18n.t("logoDumpBtn"))

    def _on_language(self, _event=None) -> None:
        name = self.language_combo.get()
        for code, display in LANGUAGES:
            if display == name:
                self.i18n.set_language(code)
                self.config["language"] = code
                save_config(self.config)
                break
        self._apply_language()

    def _update_status(self) -> None:
        if self.busy:
            self.status_var.set("Working…")
            return
        if self.link.connected:
            self.status_var.set(self.i18n.t("connected") +
                                (f" — {self.link.port}" if self.link.port else ""))
        else:
            self.status_var.set(self.i18n.t("disconnected"))

    # ------------------------------------------------------------------
    # File selection
    # ------------------------------------------------------------------

    def _update_file_labels(self) -> None:
        if self.firmware_path:
            self.firmware_info_var.set(self.i18n.t(
                "firmwareLoaded", self.firmware_path.name, self.firmware_size))
        else:
            self.firmware_info_var.set(self.i18n.t("fileNoFile"))

        if self.calib_data is not None:
            self.calib_info_var.set(self.i18n.t(
                "calibLoaded", self.calib_path.name if self.calib_path else "",
                len(self.calib_data)))
        else:
            self.calib_info_var.set(self.i18n.t("fileNoFile"))

    def _choose_firmware(self) -> None:
        path = filedialog.askopenfilename(
            title=self.i18n.t("labelFirmwareFile"),
            filetypes=[("Firmware", "*.bin"), ("All files", "*.*")])
        if not path:
            return
        p = Path(path)
        try:
            size = p.stat().st_size
        except OSError as exc:
            messagebox.showerror("UVTools2", str(exc))
            return
        self.firmware_path = p
        self.firmware_size = size
        self.firmware_name_var.set(p.name)
        self._update_file_labels()
        self._update_buttons()

    def _choose_calibration(self) -> None:
        path = filedialog.askopenfilename(
            title=self.i18n.t("labelCalibFile"),
            filetypes=[("Calibration", "*.dat"), ("All files", "*.*")])
        if not path:
            return
        p = Path(path)
        try:
            data = p.read_bytes()
        except OSError as exc:
            messagebox.showerror("UVTools2", str(exc))
            return
        if len(data) != CALIB_SIZE:
            messagebox.showerror(
                "UVTools2",
                self.i18n.t("calibInvalidSize", len(data)))
            return
        self.calib_path = p
        self.calib_data = data
        self.calib_name_var.set(p.name)
        self._update_file_labels()
        self._update_buttons()

    def _choose_logo(self) -> None:
        path = filedialog.askopenfilename(
            title=self.i18n.t("labelLogoFile"),
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.gif *.webp"),
                       ("All files", "*.*")])
        if not path:
            return
        try:
            image = Image.open(path)
            image.load()
        except Exception as exc:
            messagebox.showerror("UVTools2", str(exc))
            return
        self.logo_source = image.copy()
        self.logo_name_var.set(Path(path).name)
        self._refresh_logo_preview()

    def _on_threshold(self, value) -> None:
        try:
            self.threshold_var.set(int(float(value)))
        except (TypeError, ValueError):
            pass
        self.threshold_text_var.set(str(self.threshold_var.get()))
        self._refresh_logo_preview()

    def _refresh_logo_preview(self) -> None:
        if self.logo_source is None:
            return
        self.logo_bitmap = logo.image_to_bitmap(
            self.logo_source, self.threshold_var.get(), self.invert_var.get())
        image = logo.bitmap_to_image(self.logo_bitmap)
        self._draw_preview(self.logo_canvas, image, "logo")
        self._update_buttons()

    # ------------------------------------------------------------------
    # Preview helpers
    # ------------------------------------------------------------------

    def _draw_preview(self, canvas: tk.Canvas, image: Image.Image, which: str) -> None:
        scaled = image.resize((256, 128), Image.Resampling.NEAREST)
        photo = ImageTk.PhotoImage(scaled)
        canvas.delete("all")
        canvas.create_image(0, 0, anchor="nw", image=photo)
        if which == "logo":
            self._preview_photo = photo
        else:
            self._downloaded_photo = photo

    # ------------------------------------------------------------------
    # Buttons / busy state
    # ------------------------------------------------------------------

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self._update_buttons()
        self._update_status()

    def _update_buttons(self) -> None:
        busy = self.busy
        self.flash_button.configure(
            state="normal" if self.firmware_path and not busy else "disabled")
        self.dump_button.configure(state="disabled" if busy else "normal")
        self.restore_button.configure(
            state="normal" if self.calib_data is not None and not busy else "disabled")
        self.logo_upload_button.configure(
            state="normal" if self.logo_bitmap and not busy else "disabled")
        self.logo_download_button.configure(state="disabled" if busy else "normal")
        self.logo_save_button.configure(
            state="normal" if self.downloaded_bitmap and not busy else "disabled")
        self.rf_button.configure(state="disabled" if busy else "normal")
        self.connect_button.configure(state="disabled" if busy else "normal")
        self.refresh_button.configure(state="disabled" if busy else "normal")
        for button in self.file_choose_buttons:
            button.configure(state="disabled" if busy else "normal")

    def _set_connected(self, connected: bool) -> None:
        self.connect_button.configure(
            text=self.i18n.t("disconnectBtn" if connected else "connectBtn"))
        self.conn_status.configure(
            text=self.i18n.t("connected") if connected
            else self.i18n.t("disconnected"),
            style="PanelGood.TLabel" if connected else "PanelBad.TLabel")
        self._update_status()

    # ------------------------------------------------------------------
    # Ports / connection
    # ------------------------------------------------------------------

    def _refresh_ports(self) -> None:
        ports = list_serial_ports()
        current = self.port_var.get().strip()
        self.port_combo.configure(values=ports)
        saved = self.config.get("port", "")
        if current and current in ports:
            self.port_var.set(current)
        elif saved and saved in ports:
            self.port_var.set(saved)
        elif ports:
            self.port_var.set(ports[0])
        else:
            self.port_var.set("")
        self.config["port"] = self.port_var.get()

    def _capture_port(self) -> str:
        port = self.port_var.get().strip()
        self.config["port"] = port
        save_config(self.config)
        return port

    def _toggle_connect(self) -> None:
        if self.busy:
            return
        if self.link.connected:
            self.link.close()
            self._set_connected(False)
            return

        port = self._capture_port()
        if not port:
            messagebox.showwarning("UVTools2", "Select a serial port first.")
            return

        self._set_busy(True)

        def job():
            try:
                self.link.open(port)
                self.events.put(("connected", True))
            except Exception as exc:
                self.events.put(("log", self.i18n.t("error", str(exc)), "error"))
                self.events.put(("connected", False))
            finally:
                self.events.put(("busy", False))

        threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------------
    # Worker plumbing
    # ------------------------------------------------------------------

    def _link_log(self, message: str, kind: str = "info") -> None:
        self.events.put(("log", message, kind))

    def _link_progress(self, percent: int) -> None:
        self.events.put(("progress", percent))

    def _run_operation(self, fn, title: str = "") -> None:
        if self.busy:
            return
        port = self._capture_port()
        if not port:
            messagebox.showwarning("UVTools2", "Select a serial port first.")
            return

        self._set_busy(True)
        self.events.put(("progress", 0))
        if title:
            self._append_log(title, "info")

        def job():
            try:
                if self.link.connected and self.link.port != port:
                    self.link.close()
                if not self.link.connected:
                    self.link.open(port)
                fn()
                self.events.put(("status", self.i18n.t("connected"), "success"))
            except Exception as exc:
                self.events.put(("log", self.i18n.t("error", str(exc)), "error"))
                if self.link.verbose:
                    self.events.put(("log", traceback.format_exc(), "debug"))
            finally:
                try:
                    if self.link.connected:
                        self.link.close()
                finally:
                    self.events.put(("connected", False))
                    self.events.put(("busy", False))
                    self.events.put(("progress", 0))

        threading.Thread(target=job, daemon=True).start()

    def _poll_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._append_log(event[1], event[2])
                elif kind == "progress":
                    self.progress["value"] = event[1]
                elif kind == "busy":
                    self._set_busy(event[1])
                elif kind == "connected":
                    self._set_connected(event[1])
                elif kind == "status":
                    self.status_var.set(event[1])
                elif kind == "logo_downloaded":
                    _, dump, bitmap = event
                    self.downloaded_bitmap = bitmap
                    self.downloaded_image = logo.bitmap_to_image(bitmap)
                    self._draw_preview(self.download_canvas,
                                       self.downloaded_image, "download")
                    self._update_buttons()
                elif kind == "error_dialog":
                    messagebox.showerror("UVTools2", event[1])
        except queue.Empty:
            pass
        self.root.after(50, self._poll_events)

    # ------------------------------------------------------------------
    # Console
    # ------------------------------------------------------------------

    def _append_log(self, message: str, kind: str = "info") -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", time.strftime("[%H:%M:%S] "), "time")
        self.log_text.insert("end", message + "\n", kind)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _on_verbose(self) -> None:
        self.link.verbose = bool(self.verbose_var.get())
        self.config["verbose"] = self.link.verbose
        save_config(self.config)

    # ------------------------------------------------------------------
    # Operations
    # ------------------------------------------------------------------

    def _flash_firmware(self) -> None:
        if not self.firmware_path:
            return
        try:
            data = self.firmware_path.read_bytes()
        except OSError as exc:
            messagebox.showerror("UVTools2", str(exc))
            return
        if not data:
            messagebox.showerror("UVTools2", "Firmware file is empty.")
            return
        self._run_operation(lambda: self.link.flash_firmware(data),
                            self.i18n.t("flashBtn"))

    def _dump_calibration(self) -> None:
        path = filedialog.asksaveasfilename(
            title=self.i18n.t("dumpBtn"),
            defaultextension=".dat",
            initialfile="calibration.dat",
            filetypes=[("Calibration", "*.dat"), ("All files", "*.*")])
        if not path:
            return

        def job():
            data = self.link.dump_calibration()
            with open(path, "wb") as f:
                f.write(data)
            self.events.put(("log", self.i18n.t("dumpSaved"), "success"))

        self._run_operation(job, self.i18n.t("dumpBtn"))

    def _restore_calibration(self) -> None:
        if not self.calib_data:
            return
        if not messagebox.askyesno(
                "UVTools2",
                "Restore the 512-byte calibration area and reboot the radio?"):
            return
        data = self.calib_data
        self._run_operation(lambda: self.link.restore_calibration(data),
                            self.i18n.t("restoreBtn"))

    def _upload_logo(self) -> None:
        if not self.logo_bitmap:
            return
        if not messagebox.askyesno(
                "UVTools2",
                "Write this logo to the radio and reboot?"):
            return
        bitmap = self.logo_bitmap
        self._run_operation(lambda: self.link.upload_logo(bitmap),
                            self.i18n.t("logoUploadBtn"))

    def _download_logo(self) -> None:
        def job():
            dump = self.link.download_logo()
            bitmap = logo.logo_bitmap_from_dump(dump)
            self.events.put(("logo_downloaded", dump, bitmap))
            self.events.put(("log", self.i18n.t("logoDumpComplete"), "success"))

        self._run_operation(job, self.i18n.t("logoDumpBtn"))

    def _save_downloaded_logo(self) -> None:
        if self.downloaded_image is None:
            return
        path = filedialog.asksaveasfilename(
            title=self.i18n.t("logoDumpDownloadText"),
            defaultextension=".png",
            initialfile="logo.png",
            filetypes=[("PNG image", "*.png"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.downloaded_image.save(path, "PNG")
            self._append_log(f"Logo saved: {path}", "success")
        except Exception as exc:
            messagebox.showerror("UVTools2", str(exc))

    def _export_rf_log(self) -> None:
        path = filedialog.asksaveasfilename(
            title=self.i18n.t("rfLogExportBtn"),
            defaultextension=".csv",
            initialfile="rf-log.csv",
            filetypes=[("CSV", "*.csv"), ("All files", "*.*")])
        if not path:
            return

        def job():
            rows = self.link.collect_rf_log()
            traffic = sum(1 for row in rows
                          if (row["flags"] & rf_log.FLAG_SESSION) == 0)
            if traffic == 0:
                raise RadioError(self.i18n.t("rfLogEmpty"))
            csv_text = rf_log.rows_to_csv(rows)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(csv_text)
            self.events.put(("log", self.i18n.t("rfLogComplete", traffic), "success"))

        self._run_operation(job, self.i18n.t("rfLogExportBtn"))

    # ------------------------------------------------------------------
    # Close
    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        self.config["geometry"] = self.root.geometry()
        self.config["language"] = self.i18n.language
        self.config["port"] = self.port_var.get().strip()
        self.config["verbose"] = self.link.verbose
        save_config(self.config)
        try:
            self.link.close()
        finally:
            self.root.destroy()


def main() -> int:
    root = tk.Tk()
    app = UVTools2Desktop(root)
    app._append_log("UVTools2 Desktop ready.", "info")
    app._append_log("Flash needs DFU mode; calibration, logo and RF Log need normal mode.", "warning")
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
