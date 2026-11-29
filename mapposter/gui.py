"""Desktop window (Tkinter). Everything the CLI can do, plus previews, a theme
editor and a click-on-a-map picker."""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import __version__, paths, studio, themes
from .log import Cancelled, set_sink
from .uikit import ColorPicker, PreviewCanvas, Tooltip
from .units import parse_distance, M_PER_MI

SETTINGS = paths.APP_DIR / "settings.json"

AREA_PRESETS = {
    "Neighborhood (1 mi)": 1,
    "Downtown (2.5 mi)": 2.5,
    "City (6 mi)": 6,
    "Metro (15 mi)": 15,
    "Big metro (25 mi)": 25,
}
SIZE_PRESETS = {
    "Poster 12 × 16 in (default)": (12, 16),
    "Poster 18 × 24 in": (18, 24),
    "Poster 24 × 36 in": (24, 36),
    "Print 8 × 10 in": (8, 10),
    "Print 11 × 14 in": (11, 14),
    "Print 16 × 20 in": (16, 20),
    "A4 (8.3 × 11.7)": (8.3, 11.7),
    "A3 (11.7 × 16.5)": (11.7, 16.5),
    "A2 (16.5 × 23.4)": (16.5, 23.4),
    "A1 (23.4 × 33.1)": (23.4, 33.1),
    "Poster 20 × 30 in": (20, 30),
    "Square 24 × 24 in": (24, 24),
    "Landscape 16 × 12": (16, 12),
    "Square 1080 px (3.6 × 3.6)": (3.6, 3.6),
    "Instagram post 1080 × 1350": (3.6, 4.5),
    "Phone wallpaper 1080 × 2400": (3.6, 8.0),
    "Desktop 1920 × 1080": (6.4, 3.6),
    "Desktop 4K 3840 × 2160": (12.8, 7.2),
    "Watch face 450 × 450": (1.5, 1.5),
}
LAYER_LABELS = {
    "water": "Lakes & water", "parks": "Parks & green", "coastline": "Ocean (coastline)",
    "waterways": "Rivers & canals", "railways": "Railways", "airports": "Airports",
    "buildings": "Buildings", "washes": "Washes & streams", "trails": "Trails",
    "places": "Place names (cities, suburbs)",
}
CORNERS = ["top-left", "top-right", "bottom-left", "bottom-right"]
DEFAULTS = {
    "city": "Phoenix", "country": "USA", "lat": "", "lon": "",
    "display_city": "", "display_country": "", "country_label": "",
    "distance_mi": "6", "source": "online", "pbf": "",
    "width": "12", "height": "16", "fmt": "png", "dpi": "300", "bleed": "0",
    "font": "", "road_scale": "1.0", "auto_roads": True, "classic": False,
    "workers": "Auto", "check_updates": True,
    "show_text": True, "show_coords": True, "show_gradient": True,
    "themes": ["terracotta"], "region": "north-america/us/arizona",
    "text_position": "bottom", "title_style": "spaced", "letter_spacing": "2",
    "tagline": "", "border": "none", "shape": "rect", "boundary_file": "",
    "markers": "", "gpx": [], "fit_route": False, "route_width": "2.2",
    "mockup": "none", "output_dir": "", "layers": None,
    "terrain": "none", "contour_interval": "", "terrain_strength": "1.0",
    "label_roads": False, "label_places": False, "label_parks": False, "label_scale": "1.0",
    "highlight": "", "highlight_file": "", "highlight_mode": "fill", "highlight_label": "",
    "scale_bar": False, "north_arrow": False, "grid": False, "elevation_profile": False,
    "photo": "", "photo_corner": "top-right", "qr": "", "qr_corner": "top-left",
    "font_file": "", "crop_marks": False, "icc": "", "set_places": "", "zoom_series": "",
    "dark": True, "geometry": "", "tab": 0, "live_preview": False, "ui": "",
}

TIPS = {
    "city": "The place to put on the poster. Looked up online unless you type Lat / Lon.",
    "country": "Helps the lookup find the right city, e.g. USA.",
    "lat": "Latitude of the poster centre. Fill both Lat and Lon to skip the city lookup.",
    "lon": "Longitude of the poster centre (negative = west).",
    "display_city": "Text printed as the title, if different from the city you looked up.",
    "display_country": "Text printed under the title, if different from the country.",
    "country_label": "Line printed under the city name, e.g. ARIZONA, USA.",
    "distance_mi": "Distance from the centre to the nearest poster edge, in miles. "
                   "You can also type a unit: 40 km, 5000 m, 800 ft.",
    "classic": "Draw exactly like the original maptoposter: same road widths and fade, "
               "no contrast or road-hierarchy tuning.",
    "source": "Online downloads data from OpenStreetMap. A local .pbf file is faster for big areas.",
    "pbf": "A downloaded OpenStreetMap extract (.pbf). Used when Source is Local .pbf file.",
    "region": "Geofabrik region path to download, e.g. north-america/us/arizona.",
    "width": "Poster width in inches.", "height": "Poster height in inches.",
    "fmt": "File type. PNG for images, PDF or SVG for print and editing.",
    "dpi": "Print sharpness. 300 for print, 100 for quick tests.",
    "bleed": "Extra inches around the poster for printers to trim.",
    "font": "A Google Fonts family name, e.g. Lora. Leave empty for Roboto.",
    "road_scale": "Makes all roads thicker (above 1) or thinner (below 1).",
    "auto_roads": "Adjusts road thickness to the poster size and map area automatically.",
    "show_text": "Print the title block on the poster.",
    "show_coords": "Print the latitude and longitude under the title.",
    "show_gradient": "Fade the map into the background at the top and bottom edges.",
    "text_position": "Where the title block sits.",
    "title_style": "How the title is written: spaced capitals, plain, and so on.",
    "letter_spacing": "Extra space between title letters.",
    "tagline": "An extra line of text, e.g. a date or a short quote.",
    "border": "Frame style around the poster.", "shape": "Crop the map into a circle or heart.",
    "boundary_file": "A GeoJSON outline; only the area inside is drawn.",
    "fit_route": "Zoom the poster to fit your GPX route.",
    "route_width": "Line thickness of GPX routes.",
    "mockup": "Also save a picture of the poster in a frame on a wall.",
    "output_dir": "Where finished posters are saved. Empty = the posters folder.",
    "terrain": "Shaded hills, contour lines, or both, from elevation data.",
    "contour_interval": "Feet between contour lines. Empty = chosen automatically.",
    "terrain_strength": "How strong the hill shading looks.",
    "label_roads": "Print street names along the roads.",
    "label_places": "Print neighborhood names.", "label_parks": "Print park names.",
    "label_scale": "Size of all map labels.",
    "highlight": "Place name to highlight, e.g. Encanto, Phoenix, AZ.",
    "highlight_file": "A GeoJSON outline to highlight instead of a place name.",
    "highlight_mode": "Fill tints the area; focus fades everything else.",
    "highlight_label": "Text printed on the highlighted area.",
    "scale_bar": "Draw a distance bar in miles.", "north_arrow": "Draw a compass arrow.",
    "grid": "Draw latitude and longitude grid lines.",
    "elevation_profile": "Add an elevation chart under the map (needs a GPX route).",
    "photo": "A picture placed in the heart or circle, or as a corner badge.",
    "photo_corner": "Corner for the photo badge.",
    "qr": "A web link or text made into a QR code on the poster.",
    "qr_corner": "Corner for the QR code.",
    "font_file": "A .ttf or .otf file (or a folder of them) to use instead of Roboto.",
    "crop_marks": "Add printer crop marks outside the poster edge.",
    "icc": "A CMYK colour profile (.icc) for a print-ready CMYK TIFF.",
    "zoom_series": "Several radii in miles, e.g. 1, 3, 10: one poster with all zoom levels side by side.",
}
BUTTON_TIPS = {
    "Quick preview": "A fast, low-resolution version to check the look (Ctrl+P).",
    "Batch from CSV…": "Make many posters from a spreadsheet file.",
    "Log": "Show or hide the messages from the last run.",
    "Hide log": "Show or hide the messages from the last run.",
    "Save as…": "Save these settings as a named look (Ctrl+S).",
    "Delete": "Delete the selected saved look.",
    "Pick on map…": "Click the place on a map instead of typing a name.",
    "Download": "Download the Geofabrik extract for this region.",
    "Select all": "Select every theme.", "All": "Select every theme.",
    "None": "Deselect every theme.", "Reload": "Re-read the theme files.",
    "Edit / new…": "Edit the selected theme, or save it under a new name.",
    "Folder": "Open the themes folder.",
    "Undo": "Go back one change (Ctrl+Z).", "Redo": "Redo the change you undid (Ctrl+Y).",
    "Shortcuts": "Show keyboard shortcuts (F1).",
}
SHORTCUTS = (
    ("Ctrl+G", "Generate"), ("Ctrl+P", "Quick preview"), ("Esc", "Cancel the running job"),
    ("Ctrl+S", "Save these settings as a look"), ("Ctrl+O", "Open the posters folder"),
    ("Ctrl+Z / Ctrl+Y", "Undo / redo a change"), ("Ctrl+1 … 7", "Jump to a section on the left rail"),
    ("Ctrl+D", "Dark mode on / off"), ("Ctrl+F", "Search themes"), ("F1", "This list"),
    ("Mouse wheel", "Zoom the preview"), ("Drag", "Move the zoomed preview"),
    ("Double-click", "Open the poster file"),
)


def open_path(p: Path) -> None:
    p = Path(p)
    if sys.platform.startswith("win"):
        os.startfile(p)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])


def _pil_thumb(path: Path, w: int, h: int):
    from PIL import Image, ImageTk
    with Image.open(path) as im:
        im.thumbnail((max(w, 50), max(h, 50)))
        return ImageTk.PhotoImage(im)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        paths.ensure_dirs()
        self.title(f"Map Poster Studio {__version__}")
        self.geometry("1440x900")
        self.minsize(1100, 680)
        try:
            ico = paths.RESOURCES.parent.parent / "assets" / "icon.ico"
            if sys.platform.startswith("win") and ico.exists():
                self.iconbitmap(str(ico))
        except tk.TclError:
            pass

        self.q: queue.Queue = queue.Queue()
        self.cancel_evt = threading.Event()
        self.worker: threading.Thread | None = None
        self.preview_img = None
        self.last_output: Path | None = None

        self.s = dict(DEFAULTS)
        try:
            self.s.update(json.loads(SETTINGS.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
        if "distance_km" in self.s:  # settings saved by version 1.0/1.1 were in km
            try:
                self.s["distance_mi"] = f"{float(self.s['distance_km']) * 1000 / M_PER_MI:.1f}"
            except ValueError:
                pass
            self.s.pop("distance_km")
        if self.s.get("ui") != "studio":   # first start with the 1.5 window: dark by default
            self.s["dark"] = True

        self._restore_geometry()
        self._t0 = 0.0
        self._run_label = ""
        self._step = ""
        self.recent_imgs: list = []
        self.tiles: dict = {}
        self._tcache: dict = {}
        self._ready = False
        self._restoring = False
        self._quiet = False
        self._live_run = False
        self._live_again = False
        self._settle_id = None
        self.undo: list[dict] = []
        self.redo: list[dict] = []
        self.v: dict = {}
        self.dark_var = tk.BooleanVar(value=bool(self.s.get("dark")))
        self.live_var = tk.BooleanVar(value=bool(self.s.get("live_preview")))
        self.section = 0
        self._log_shown = False
        self._recent_items: list = []
        self.pal = studio.PALETTES["dark" if self.dark_var.get() else "light"]
        self._build()
        self._load_themes()
        self._apply_theme_mode()
        self._wire_changes()
        self._bind_shortcuts()
        self._attach_tips()
        try:
            self._show_section(int(self.s.get("tab") or 0))
        except ValueError:
            self._show_section(0)
        self._update_title()
        self._push_snapshot()
        self._update_undo_buttons()
        self._ready = True
        set_sink(lambda m: self.q.put(("log", m)))
        from .log import set_progress_sink
        set_progress_sink(lambda f: self.q.put(("progress", f)))
        self.after(100, self._poll)
        self.after(600, self._scan_recent)
        self.after(3000, self._check_updates)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _restore_geometry(self) -> None:
        """Reopen at the last size and position, if that spot is still on screen."""
        g = str(self.s.get("geometry") or "")
        m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", g)
        if not m:
            return
        w, h, x, y = map(int, m.groups())
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        if w >= 1100 and h >= 680 and -w + 120 < x < sw - 120 and 0 <= y < sh - 80:
            self.geometry(g)

    # ---------------------------------------------------------- helpers
    def var(self, key, kind=tk.StringVar):
        v = kind(value=self.s.get(key, DEFAULTS[key]))
        self.v[key] = v
        return v

    @staticmethod
    def row(parent, r, label, widget, hint=None):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
        widget.grid(row=r, column=1, sticky="ew", pady=3)
        if hint:
            ttk.Label(parent, text=hint, style="Muted.TLabel", wraplength=215, justify="left").grid(
                row=r + 1, column=1, sticky="w", pady=(0, 2))
        return widget

    @staticmethod
    def frame(parent, text):
        first = not parent.winfo_children()
        if not first:
            ttk.Separator(parent).pack(fill="x", pady=(18, 14))
        ttk.Label(parent, text=text, style="Group.TLabel").pack(
            anchor="w", pady=(2 if first else 0, 8))
        f = ttk.Frame(parent)
        f.pack(fill="x")
        f.columnconfigure(0, minsize=112)
        f.columnconfigure(1, weight=1)
        return f

    # ------------------------------------------------------------ layout
    SECTIONS = (
        ("place", "Place", "Choose a place",
         "Where the poster is, how much it covers and where the map data comes from."),
        ("style", "Style", "Choose a style",
         "Pick one or more themes, the map layers and the road widths."),
        ("text", "Text", "Title & text", "Title, fonts, frame, photo and QR code."),
        ("details", "Details", "Map details", "Terrain, labels, a highlighted area and map extras."),
        ("overlays", "Overlays", "Overlays", "Your own markers and GPX routes."),
        ("size", "Size", "Poster size", "Paper size, pixels and print bleed."),
        ("output", "Export", "Export", "File type, printing and poster sets."),
    )
    INSPECTOR_W = 400
    RAIL_W = 166

    def _build(self) -> None:
        pal = self.pal
        self.columnconfigure(3, weight=1)
        self.rowconfigure(1, weight=1)
        self._chrome: list = []        # hand-coloured widgets in the dark frame

        def chrome(w, kind):
            self._chrome.append((w, kind))
            return w

        def divider(parent, h=28):
            d = chrome(tk.Frame(parent, width=1, height=h, bg=pal["c_line"]), "line")
            return d

        # ---- top bar
        top = self.topbar = chrome(tk.Frame(self, height=62, bg=pal["rail"]), "bg")
        top.grid(row=0, column=0, columnspan=4, sticky="ew")
        top.pack_propagate(False)
        self.logo = chrome(tk.Canvas(top, width=40, height=40, highlightthickness=0,
                                     borderwidth=0, bg=pal["rail"]), "bg")
        self.logo.pack(side="left", padx=(18, 8))
        chrome(tk.Label(top, text="Map Poster Studio", font=studio.serif(18), bg=pal["rail"],
                        fg=pal["c_text"]), "text").pack(side="left")
        divider(top).pack(side="left", padx=22)
        self.title_lbl = chrome(tk.Label(top, text="", font=studio.serif(12), bg=pal["rail"],
                                         fg=pal["c_text"]), "text")
        self.title_lbl.pack(side="left")

        self.mode_btn = studio.ModeSwitch(top, self.dark_var, self._toggle_dark, pal)
        self.mode_btn.pack(side="right", padx=(0, 18))
        Tooltip(self.mode_btn, "Dark / light mode (Ctrl+D)")
        divider(top).pack(side="right", padx=16)
        self.redo_btn = studio.IconButton(top, "redo", self._redo, pal, size=38)
        self.redo_btn.pack(side="right")
        Tooltip(self.redo_btn, "Redo (Ctrl+Y)")
        self.undo_btn = studio.IconButton(top, "undo", self._undo, pal, size=38)
        self.undo_btn.pack(side="right", padx=(0, 6))
        Tooltip(self.undo_btn, "Undo (Ctrl+Z)")
        divider(top).pack(side="right", padx=16)
        self.live_sw = studio.MiniSwitch(top, "Live", self.live_var, self._live_toggled, pal)
        self.live_sw.pack(side="right")
        Tooltip(self.live_sw, "Live preview: redraws a quick preview a moment after you change "
                              "something. Works best with a local .pbf file or after the area "
                              "is cached.")
        # shown only when a newer release exists
        self.update_btn = studio.PillButton(top, "", "download", None, pal, accent=True,
                                            w=150, h=36)
        chrome(tk.Frame(self, height=1, bg=pal["c_line"]), "line").grid(
            row=0, column=0, columnspan=4, sticky="sew")

        # ---- left rail
        rail = self.rail = chrome(tk.Frame(self, width=self.RAIL_W, bg=pal["rail"]), "bg")
        rail.grid(row=1, column=0, sticky="ns")
        rail.pack_propagate(False)
        chrome(tk.Frame(rail, width=1, bg=pal["c_line"]), "line").place(
            relx=1.0, x=-1, rely=0, relheight=1)
        chrome(tk.Frame(rail, height=14, bg=pal["rail"]), "bg").pack()
        self.rail_btns: list = []
        for i, (kind, label, _title, _sub) in enumerate(self.SECTIONS):
            b = studio.NavButton(rail, kind, label, lambda i=i: self._show_section(i), pal,
                                 w=self.RAIL_W - 10)
            b.pack(pady=2)
            Tooltip(b, f"{label} (Ctrl+{i + 1})")
            self.rail_btns.append(b)
        chrome(tk.Frame(rail, bg=pal["rail"]), "bg").pack(fill="both", expand=True)
        self.keys_btn = studio.NavButton(rail, "keys", "Shortcuts", self._show_shortcuts, pal,
                                         w=self.RAIL_W - 10, h=40)
        self.folder_btn = studio.NavButton(rail, "folder", "Posters",
                                           lambda: open_path(self._out_dir()), pal,
                                           w=self.RAIL_W - 10, h=40)
        for b, tip in ((self.keys_btn, "Keyboard shortcuts (F1)"),
                       (self.folder_btn, "Open the posters folder (Ctrl+O)")):
            b.pack(pady=1)
            Tooltip(b, tip)
        chrome(tk.Frame(rail, height=12, bg=pal["rail"]), "bg").pack()

        # ---- inspector (the cream panel)
        insp = ttk.Frame(self, width=self.INSPECTOR_W)
        insp.grid(row=1, column=1, sticky="ns")
        insp.pack_propagate(False)
        head = ttk.Frame(insp, padding=(22, 22, 22, 6))
        head.pack(fill="x")
        self.sec_title = ttk.Label(head, text="", style="Title.TLabel")
        self.sec_title.pack(anchor="w")
        self.sec_tip = Tooltip(self.sec_title, "")

        looks = ttk.Frame(insp, padding=(22, 10, 22, 12))
        looks.pack(fill="x", side="bottom")
        ttk.Separator(insp).pack(fill="x", side="bottom")
        ttk.Label(looks, text="Look").pack(side="left")
        self.preset_var = tk.StringVar()
        self.preset_cb = ttk.Combobox(looks, textvariable=self.preset_var, width=6, state="readonly")
        self.preset_cb.pack(side="left", padx=(8, 6), fill="x", expand=True)
        self.preset_cb.bind("<<ComboboxSelected>>", lambda e: self._load_preset())
        Tooltip(self.preset_cb, "Saved looks: every setting except the place. Pick one to load it.")
        ttk.Button(looks, text="Save as…", command=self._save_preset).pack(side="left")
        ttk.Button(looks, text="Delete", command=self._delete_preset).pack(side="left", padx=(4, 0))
        self._refresh_presets()

        self.scroll = studio.ScrollFrame(insp)
        self.scroll.pack(fill="both", expand=True)
        self.sections = []
        for _ in self.SECTIONS:
            f = ttk.Frame(self.scroll.inner, padding=(22, 8, 22, 22))
            self.sections.append(f)
        self._tab_place(self.sections[0])
        self._tab_map(self.sections[1])
        self._tab_text(self.sections[2])
        self._tab_details(self.sections[3])
        self._tab_overlays(self.sections[4])
        self._tab_output(self.sections[5], self.sections[6])

        ttk.Separator(self, orient="vertical").grid(row=1, column=2, sticky="ns")

        # ---- bottom bar
        bb = self.bottombar = chrome(tk.Frame(self, height=78, bg=pal["rail"]), "bg")
        bb.grid(row=2, column=0, columnspan=4, sticky="ew")
        bb.pack_propagate(False)
        chrome(tk.Frame(self, height=1, bg=pal["c_line"]), "line").grid(
            row=2, column=0, columnspan=4, sticky="new")
        self.page_icon = chrome(tk.Canvas(bb, width=30, height=30, highlightthickness=0,
                                          borderwidth=0, bg=pal["rail"]), "page")
        self.page_icon.pack(side="left", padx=(22, 10))
        self.meta_lbl = chrome(tk.Label(bb, text="", font=studio.serif(12), bg=pal["rail"],
                                        fg=pal["c_text"]), "text")
        self.meta_lbl.pack(side="left")
        divider(bb, 34).pack(side="left", padx=20)
        self.recent_row = chrome(tk.Frame(bb, height=78, bg=pal["rail"]), "bg")
        self.go_btn = studio.PillButton(bb, "Generate poster", "download", self._generate, pal,
                                        accent=True, w=214, h=48)
        self.go_btn.pack(side="right", padx=(0, 18))
        self.go_tip = Tooltip(self.go_btn, "Make the posters for every selected theme (Ctrl+G).")
        self.prev_btn = studio.PillButton(bb, "Quick preview", "eye", lambda: self._generate(True),
                                          pal, accent=False, w=190, h=48)
        self.prev_btn.pack(side="right", padx=(0, 12))
        Tooltip(self.prev_btn, "A fast, low-resolution version of the first theme (Ctrl+P).")
        self.log_btn = studio.IconButton(bb, "log", self._toggle_log, pal, size=38)
        self.log_btn.pack(side="right", padx=(0, 14))
        Tooltip(self.log_btn, "Show or hide the log")
        pbx = self.pbx = chrome(tk.Frame(bb, width=230, height=78, bg=pal["rail"]), "bg")
        pbx.pack(side="right", fill="y", padx=(0, 12))
        pbx.pack_propagate(False)
        self.status = chrome(tk.Label(pbx, text="Ready", anchor="e", font=studio.serif(10),
                                      bg=pal["rail"], fg=pal["c_muted"]), "muted")
        self.status.pack(side="top", fill="x", pady=(29, 0))
        self.progress = ttk.Progressbar(pbx, mode="indeterminate")
        self.recent_row.pack(side="left", fill="y")   # packed last: it gives way first

        # ---- stage
        main = ttk.Frame(self)
        main.grid(row=1, column=3, sticky="nsew")
        self.pane = ttk.PanedWindow(main, orient="vertical")
        self.pane.pack(fill="both", expand=True)
        stage = ttk.Frame(self.pane, style="Stage.TFrame")
        self.preview = PreviewCanvas(stage, on_open=lambda: self.last_output and open_path(self.last_output))
        self.preview.pack(fill="both", expand=True)
        self.preview.set_text("Your poster shows up here\n"
                              "Pick a place and a theme, then press Generate poster. "
                              "Quick preview makes a fast, low-resolution version first.")
        self.pane.add(stage, weight=1)

        lg = self.log_frame = ttk.Frame(self.pane, padding=(14, 8, 8, 8))
        lg.columnconfigure(0, weight=1)
        lg.rowconfigure(0, weight=1)
        self.log = tk.Text(lg, height=6, wrap="word", state="disabled", relief="flat",
                           borderwidth=0, padx=8, pady=6,
                           font=("Consolas", 9) if sys.platform.startswith("win") else None)
        lsb = ttk.Scrollbar(lg, command=self.log.yview)
        self.log.configure(yscrollcommand=lsb.set)
        self.log.grid(row=0, column=0, sticky="nsew")
        lsb.grid(row=0, column=1, sticky="ns")

    def _use_switches(self, root) -> None:
        """Every on/off option in the panel as a switch, like the design."""
        if getattr(self, "_studio_loaded", "") != "sv":
            return

        def walk(w):
            for c in w.winfo_children():
                if c.winfo_class() == "TCheckbutton":
                    try:
                        c.configure(style="Switch.TCheckbutton")
                    except tk.TclError:
                        pass
                walk(c)
        walk(root)

    def _show_section(self, i: int) -> None:
        i = max(0, min(len(self.sections) - 1, i))
        for f in self.sections:
            f.pack_forget()
        self.sections[i].pack(fill="x")
        self.section = i
        for j, b in enumerate(self.rail_btns):
            b.set_active(j == i)
        _kind, _label, title, sub = self.SECTIONS[i]
        self.sec_title.configure(text=title)
        self.sec_tip.text = sub
        self.scroll.to_top()

    def _toggle_log(self, show: bool | None = None) -> None:
        show = (not self._log_shown) if show is None else show
        if show and not self._log_shown:
            self.pane.add(self.log_frame, weight=0)
            self.after(60, self._size_log)
        elif not show and self._log_shown:
            self.pane.forget(self.log_frame)
        self._log_shown = show
        self.log_btn.configure(text="Hide log" if show else "Log")

    def _size_log(self) -> None:
        try:
            h = self.pane.winfo_height()
            if h > 300:
                self.pane.sashpos(0, h - 170)
        except tk.TclError:
            pass

    def _update_title(self) -> None:
        if not hasattr(self, "title_lbl"):
            return

        def g(k):
            return str(self.v[k].get()).strip() if k in self.v else ""
        city = g("display_city") or g("city") or "No place yet"
        sel = self._selected_themes()
        crumb = city if len(city) <= 28 else city[:27] + "…"
        if sel:
            t = self._tcache.get(sel[0]) or {}
            name = str(t.get("name") or sel[0].replace("_", " ").title())
            crumb += f"  ·  {name}" + (f"  +{len(sel) - 1}" if len(sel) > 1 else "")
        else:
            crumb += "  ·  no theme picked"
        self.title_lbl.configure(text=crumb)
        bits = []
        try:
            w, h = float(g("width")), float(g("height"))
            bits.append(f"{w:g} × {h:g} in")
            self.preview.set_aspect(w / h)
        except (ValueError, ZeroDivisionError):
            pass
        if g("dpi"):
            bits.append(f"{g('dpi')} DPI")
        if g("fmt"):
            bits.append(g("fmt").upper())
        try:
            from .units import fmt_miles
            m = parse_distance(g("distance_mi"), bare="mi")
            bits.append(fmt_miles(m) + (f" ({m / 1000:g} km)" if "km" in g("distance_mi") else ""))
        except ValueError:
            pass
        if g("source") == "pbf":
            bits.append("offline")
        self.meta_lbl.configure(text="  ·  ".join(bits))

    # ----- tab: place
    def _tab_place(self, t) -> None:
        loc = self.frame(t, "Location")
        from . import regions
        sf0 = ttk.Frame(loc)
        self.state_cb = ttk.Combobox(sf0, values=regions.state_names(), state="readonly", width=16)
        self.state_cb.set("pick a state…")
        self.state_cb.bind("<<ComboboxSelected>>", lambda e: self._pick_state())
        self.state_cb.pack(side="left", fill="x", expand=True)
        self.row(loc, 0, "Whole state", sf0, "frames the state and sets up its map file")
        self.row(loc, 2, "City", ttk.Entry(loc, textvariable=self.var("city"), width=20))
        self.row(loc, 3, "Country", ttk.Entry(loc, textvariable=self.var("country")))
        ll = ttk.Frame(loc)
        ttk.Entry(ll, textvariable=self.var("lat"), width=8).pack(side="left", fill="x",
                                                                   expand=True)
        ttk.Entry(ll, textvariable=self.var("lon"), width=8).pack(side="left", fill="x",
                                                                   expand=True, padx=(4, 0))
        self.row(loc, 4, "Lat / Lon", ll)
        ttk.Button(loc, text="Pick on map…", command=self._map_picker).grid(
            row=5, column=1, sticky="w", pady=(2, 0))
        self.row(loc, 6, "Display city", ttk.Entry(loc, textvariable=self.var("display_city")))
        self.row(loc, 7, "Display country",
                 ttk.Entry(loc, textvariable=self.var("display_country")))
        self.row(loc, 8, "Country label", ttk.Entry(loc, textvariable=self.var("country_label")))

        area = self.frame(t, "Area")
        af = ttk.Frame(area)
        ttk.Entry(af, textvariable=self.var("distance_mi"), width=7).pack(side="left")
        ttk.Label(af, text="mi").pack(side="left", padx=(2, 6))
        preset = ttk.Combobox(af, values=list(AREA_PRESETS), state="readonly", width=12)
        preset.set("presets…")
        preset.bind("<<ComboboxSelected>>",
                    lambda e: self.v["distance_mi"].set(str(AREA_PRESETS[preset.get()])))
        preset.pack(side="left", fill="x", expand=True)
        self.row(area, 0, "Radius", af, "center → nearest edge · miles, or type 40 km")

        data = self.frame(t, "Map data")
        src = self.var("source")
        sf = ttk.Frame(data)
        ttk.Radiobutton(sf, text="Online (OSM)", value="online", variable=src).pack(side="left")
        ttk.Radiobutton(sf, text="Local file", value="pbf", variable=src).pack(
            side="left", padx=6)
        self.row(data, 0, "Source", sf)
        pf = ttk.Frame(data)
        ttk.Entry(pf, textvariable=self.var("pbf"), width=8).pack(side="left", fill="x", expand=True)
        ttk.Button(pf, text="…", width=3, command=self._browse_pbf).pack(side="left", padx=2)
        self.row(data, 1, "PBF file", pf)
        df = ttk.Frame(data)
        ttk.Entry(df, textvariable=self.var("region"), width=8).pack(side="left", fill="x", expand=True)
        ttk.Button(df, text="Download", command=self._download).pack(side="left", padx=2)
        self.row(data, 2, "Geofabrik", df, "e.g. north-america/us/arizona (≈300 MB)")

    # ----- tab: map
    def _tab_map(self, t) -> None:
        st = self.frame(t, "Themes")
        st.columnconfigure(0, weight=1)
        # The listbox is only the selection model (not shown); the swatch gallery drives it.
        self.theme_list = tk.Listbox(st, selectmode="extended", exportselection=False)
        self.theme_filter = tk.StringVar()
        self.search_entry = ttk.Entry(st, textvariable=self.theme_filter)
        self.search_entry.grid(row=0, column=0, columnspan=2, sticky="ew")
        Tooltip(self.search_entry, "Type part of a theme name to filter the swatches (Ctrl+F).")
        studio.Placeholder(self.search_entry, self.theme_filter, "Search themes   (Ctrl+F)")
        self.theme_filter.trace_add("write", lambda *a: self._rebuild_gallery())
        cf = ttk.Frame(st)
        cf.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 8))
        self.theme_count = ttk.Label(cf, text="", style="Muted.TLabel")
        self.theme_count.pack(side="left")
        ttk.Button(cf, text="None", width=6, command=lambda: (
            self.theme_list.selection_clear(0, "end"), self._show_swatch())).pack(side="right")
        ttk.Button(cf, text="All", width=5, command=self._select_all).pack(side="right", padx=(0, 6))
        self.gal_inner = ttk.Frame(st)
        self.gal_inner.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.swatch = tk.Canvas(st, width=280, height=22, highlightthickness=0)
        self.swatch.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 4))
        self.theme_desc = ttk.Label(st, text="", style="Muted.TLabel",
                                    wraplength=self.INSPECTOR_W - 50, justify="left")
        self.theme_desc.grid(row=4, column=0, columnspan=2, sticky="w")
        bf = ttk.Frame(st)
        bf.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        for text, cmd in (("Edit / new…", self._edit_theme), ("Reload", self._load_themes),
                          ("Folder", lambda: open_path(paths.THEMES_DIR))):
            ttk.Button(bf, text=text, command=cmd).pack(side="left", padx=(0, 6))

        ly = self.frame(t, "Layers")
        all_layers = paths.load_layers()
        enabled = self.s.get("layers")
        if enabled is None:
            enabled = paths.default_enabled_layers()
        self.layer_vars = {}
        for i, name in enumerate([n for n in paths.LAYER_ORDER if n in all_layers]
                                 + [n for n in all_layers if n not in paths.LAYER_ORDER]):
            v = tk.BooleanVar(value=name in enabled)
            self.layer_vars[name] = v
            ttk.Checkbutton(ly, text=LAYER_LABELS.get(name, name.capitalize()), variable=v).grid(
                row=i // 2, column=i % 2, sticky="w")
        ttk.Button(ly, text="Edit layer tags…", command=lambda: open_path(paths.LAYERS_FILE)).grid(
            row=10, column=0, sticky="w", pady=(4, 0))

        rd = self.frame(t, "Roads & shape")
        rf = ttk.Frame(rd)
        rs = self.var("road_scale")
        try:
            rdv = tk.DoubleVar(value=float(rs.get()))
        except (ValueError, tk.TclError):
            rdv = tk.DoubleVar(value=1.0)
        ttk.Scale(rf, from_=0.3, to=3.0, variable=rdv, command=lambda v: rs.set(
            f"{float(v):.2f}".rstrip("0").rstrip("."))).pack(side="left", fill="x", expand=True)
        ttk.Entry(rf, textvariable=rs, width=5).pack(side="left", padx=(8, 0))

        def _sync_scale(*_):
            try:
                rdv.set(float(rs.get()))
            except (ValueError, tk.TclError):
                pass
        rs.trace_add("write", _sync_scale)
        self.row(rd, 0, "Road width", rf)
        ttk.Checkbutton(rd, text="Scale roads with the area", variable=self.var(
            "auto_roads", tk.BooleanVar)).grid(row=19, column=1, sticky="w", pady=(2, 0))
        ttk.Checkbutton(rd, text="Classic look (exactly like the original)",
                        variable=self.var("classic", tk.BooleanVar)).grid(
            row=20, column=1, sticky="w", pady=(2, 0))
        self.row(rd, 1, "Map shape", ttk.Combobox(rd, textvariable=self.var("shape"), state="readonly",
                                                  values=["rect", "circle", "heart", "boundary"]),
                 "boundary = the city's real outline")
        bf2 = ttk.Frame(rd)
        ttk.Entry(bf2, textvariable=self.var("boundary_file"), width=8).pack(side="left", fill="x",
                                                                    expand=True)
        ttk.Button(bf2, text="…", width=3, command=lambda: self._browse_into(
            "boundary_file", [("Shapes", "*.geojson *.json *.gpkg *.shp"), ("All", "*.*")])).pack(
            side="left", padx=2)
        self.row(rd, 3, "Outline file", bf2, "optional, for shape = boundary")

    # ----- tab: details (terrain, labels, highlight, map furniture)
    def _tab_details(self, t) -> None:
        tr = self.frame(t, "Terrain")
        self.row(tr, 0, "Show", ttk.Combobox(tr, textvariable=self.var("terrain"),
                                             values=["none", "hillshade", "contours", "both"],
                                             state="readonly"),
                 "shaded hills and/or contour lines")
        cf = ttk.Frame(tr)
        ttk.Entry(cf, textvariable=self.var("contour_interval"), width=6).pack(side="left")
        ttk.Label(cf, text="ft").pack(side="left", padx=(6, 0))
        self.row(tr, 2, "Contour every", cf, "blank = chosen automatically")
        self.row(tr, 4, "Shading ×", ttk.Entry(tr, textvariable=self.var("terrain_strength"), width=6))
        ttk.Button(tr, text="Save terrain for offline use", command=self._prefetch_terrain).grid(
            row=5, column=1, sticky="w", pady=(6, 0))

        lb = self.frame(t, "Labels")
        lf = ttk.Frame(lb)
        for key, text in (("label_roads", "Street names"), ("label_places", "Neighborhoods"),
                          ("label_parks", "Parks")):
            ttk.Checkbutton(lf, text=text, variable=self.var(key, tk.BooleanVar)).pack(
                anchor="w", pady=1)
        self.row(lb, 0, "Show", lf, "Neighborhoods also needs that layer on (Style)")
        self.row(lb, 2, "Size ×", ttk.Entry(lb, textvariable=self.var("label_scale"), width=6))

        hl = self.frame(t, "Highlight an area")
        self.row(hl, 0, "Place", ttk.Entry(hl, textvariable=self.var("highlight")),
                 "e.g. Encanto, Phoenix, AZ")
        hf = ttk.Frame(hl)
        ttk.Entry(hf, textvariable=self.var("highlight_file"), width=8).pack(side="left", fill="x",
                                                                    expand=True)
        ttk.Button(hf, text="…", width=3, command=lambda: self._browse_into(
            "highlight_file", [("Shapes", "*.geojson *.json *.gpkg *.shp"), ("All", "*.*")])).pack(
            side="left", padx=2)
        self.row(hl, 2, "or file", hf)
        mf = ttk.Frame(hl)
        ttk.Combobox(mf, textvariable=self.var("highlight_mode"), values=["fill", "focus"],
                     state="readonly", width=7).pack(side="left")
        ttk.Label(mf, text="  label").pack(side="left")
        ttk.Entry(mf, textvariable=self.var("highlight_label"), width=8).pack(side="left", fill="x",
                                                                     expand=True, padx=3)
        self.row(hl, 3, "Style", mf, "focus = fade everything else")

        fu = self.frame(t, "Map details")
        ff = ttk.Frame(fu)
        for key, text in (("scale_bar", "Scale bar (miles)"), ("north_arrow", "North arrow"),
                          ("grid", "Lat/lon grid")):
            ttk.Checkbutton(ff, text=text, variable=self.var(key, tk.BooleanVar)).pack(
                anchor="w", pady=1)
        self.row(fu, 0, "Show", ff)

    # ----- tab: text
    def _tab_text(self, t) -> None:
        tx = self.frame(t, "Text")
        cf = ttk.Frame(tx)
        for key, text in (("show_text", "Text"), ("show_coords", "Coordinates"),
                          ("show_gradient", "Fade")):
            ttk.Checkbutton(cf, text=text, variable=self.var(key, tk.BooleanVar)).pack(
                anchor="w", pady=1)
        self.row(tx, 0, "Show", cf)
        self.row(tx, 1, "Position", ttk.Combobox(tx, textvariable=self.var("text_position"),
                                                 values=["bottom", "top"], state="readonly"))
        self.row(tx, 2, "Title style", ttk.Combobox(tx, textvariable=self.var("title_style"),
                                                    values=["spaced", "caps", "normal"],
                                                    state="readonly"),
                 "S P A C E D,  CAPS,  or as typed")
        self.row(tx, 4, "Letter spacing", ttk.Spinbox(tx, from_=0, to=6, width=5,
                                                      textvariable=self.var("letter_spacing")))
        self.row(tx, 5, "Tagline", ttk.Entry(tx, textvariable=self.var("tagline")),
                 "e.g. EST. 1881 · Our first home")
        self.row(tx, 7, "Google font", ttk.Entry(tx, textvariable=self.var("font")),
                 "e.g. Playfair Display, Noto Sans JP (blank = Roboto)")

        fo = ttk.Frame(tx)
        ttk.Entry(fo, textvariable=self.var("font_file"), width=8).pack(side="left", fill="x", expand=True)
        ttk.Button(fo, text="…", width=3, command=lambda: self._browse_into(
            "font_file", [("Fonts", "*.ttf *.otf"), ("All", "*.*")])).pack(side="left", padx=2)
        self.row(tx, 9, "Your font file", fo, "overrides the Google font")

        fr = self.frame(t, "Frame")
        self.row(fr, 0, "Border", ttk.Combobox(fr, textvariable=self.var("border"),
                                               values=["none", "thin", "thick", "double"],
                                               state="readonly"))

        ph = self.frame(t, "Photo & QR code")
        pf = ttk.Frame(ph)
        ttk.Entry(pf, textvariable=self.var("photo"), width=8).pack(side="left", fill="x", expand=True)
        ttk.Button(pf, text="…", width=3, command=lambda: self._browse_into(
            "photo", [("Images", "*.jpg *.jpeg *.png *.webp *.heic"), ("All", "*.*")])).pack(
            side="left", padx=2)
        self.row(ph, 0, "Photo", pf, "fills a circle/heart shape, otherwise a corner badge")
        self.row(ph, 2, "Photo corner", ttk.Combobox(ph, textvariable=self.var("photo_corner"),
                                                     values=CORNERS, state="readonly"))
        self.row(ph, 3, "QR code", ttk.Entry(ph, textvariable=self.var("qr")),
                 "a link or any text, e.g. a photo album")
        self.row(ph, 5, "QR corner", ttk.Combobox(ph, textvariable=self.var("qr_corner"),
                                                  values=CORNERS, state="readonly"))

    # ----- tab: overlays
    def _tab_overlays(self, t) -> None:
        mk = self.frame(t, "Markers")
        ttk.Label(mk, text="One per line:  lat, lon, label, icon\n"
                           "icon = pin, heart, star or dot (label and icon optional)",
                  style="Muted.TLabel", wraplength=330, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w")
        self.markers_txt = tk.Text(mk, height=6, width=30, wrap="none")
        self.markers_txt.grid(row=1, column=0, columnspan=2, sticky="ew", pady=3)
        self.markers_txt.insert("1.0", self.s.get("markers", ""))
        ttk.Button(mk, text="Add by clicking the map…", command=self._map_picker).grid(
            row=2, column=0, sticky="w")

        rt = self.frame(t, "GPX routes")
        self.gpx_list = tk.Listbox(rt, height=4)
        self.gpx_list.grid(row=0, column=0, columnspan=2, sticky="ew")
        for g in self.s.get("gpx") or []:
            self.gpx_list.insert("end", g)
        gb = ttk.Frame(rt)
        gb.grid(row=1, column=0, columnspan=2, sticky="w", pady=3)
        ttk.Button(gb, text="Add GPX…", command=self._add_gpx).pack(side="left")
        ttk.Button(gb, text="Remove", command=lambda: [self.gpx_list.delete(i) for i in
                                                       reversed(self.gpx_list.curselection())]
                   ).pack(side="left", padx=4)
        ttk.Checkbutton(rt, text="Center and size the poster on the route",
                        variable=self.var("fit_route", tk.BooleanVar)).grid(
            row=2, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(rt, text="Elevation profile under the map",
                        variable=self.var("elevation_profile", tk.BooleanVar)).grid(
            row=3, column=0, columnspan=2, sticky="w")
        self.row(rt, 4, "Line width", ttk.Entry(rt, textvariable=self.var("route_width"), width=6))

    def _check_updates(self) -> None:
        if not self.s.get("check_updates", True):
            return

        def bg():
            from .update import check
            found = check()
            if found:
                self.q.put(("update", found))
        threading.Thread(target=bg, daemon=True).start()

    def _show_update(self, info: dict) -> None:
        import webbrowser
        tag = info.get("tag", "")
        self.update_btn.configure(text=f"{tag} is out", command=lambda: webbrowser.open(info["url"]))
        self.update_btn.pack(side="right", padx=(0, 16), before=self.live_sw)
        Tooltip(self.update_btn, f"Map Poster Studio {tag} is out. Opens the download page "
                                 "(turn this check off under Export).")
        self._append(f"A new version is available: {tag}  {info['url']}")

    def _update_px(self) -> None:
        """'3600 × 4800 px · 17 MP' under the size, with a warning past 36 in."""
        from .core import MAX_INCHES
        try:
            w, h = float(self.v["width"].get()), float(self.v["height"].get())
            dpi = int(float(self.v["dpi"].get()))
        except (ValueError, KeyError):
            self.px_lbl.configure(text="enter numbers for width, height and DPI")
            return
        if max(w, h) > MAX_INCHES:
            self.px_lbl.configure(text=f"⚠ over {MAX_INCHES:g} in: the long side will be "
                                       f"cut to {MAX_INCHES:g} in")
            return
        if self.v["fmt"].get() != "png":
            self.px_lbl.configure(text=f"vector file, {w:g} × {h:g} in at any size")
            return
        pw, ph = round(w * dpi), round(h * dpi)
        mp = pw * ph / 1e6
        note = "  · large: allow a minute and ~3 GB" if mp > 80 else ""
        self.px_lbl.configure(text=f"{pw:,} × {ph:,} px · {mp:.0f} MP{note}")

    # ----- tab: output
    def _tab_output(self, ts, t) -> None:
        size = self.frame(ts, "Paper")
        sp = ttk.Combobox(size, values=list(SIZE_PRESETS), state="readonly")
        sp.set("presets…")

        def pick_size(_e):
            name = sp.get()
            w, h = SIZE_PRESETS[name]
            self.v["width"].set(f"{w:g}")
            self.v["height"].set(f"{h:g}")
            # screen presets are exact pixel sizes at 300 dpi, PNG
            if any(k in name for k in ("px", "Instagram", "wallpaper", "Desktop", "Watch")):
                self.v["dpi"].set("300")
                self.v["fmt"].set("png")
        sp.bind("<<ComboboxSelected>>", pick_size)
        self.row(size, 0, "Preset", sp)
        wf = ttk.Frame(size)
        ttk.Entry(wf, textvariable=self.var("width"), width=6).pack(side="left")
        ttk.Label(wf, text=" × ").pack(side="left")
        ttk.Entry(wf, textvariable=self.var("height"), width=6).pack(side="left")
        ttk.Label(wf, text=" in").pack(side="left")

        def swap():
            w, h = self.v["width"].get(), self.v["height"].get()
            self.v["width"].set(h)
            self.v["height"].set(w)
        sw = ttk.Button(wf, text="⇄", width=3, command=swap)
        sw.pack(side="left", padx=(6, 0))
        Tooltip(sw, "Swap portrait and landscape.")
        self.row(size, 1, "Width × height", wf)
        self.px_lbl = ttk.Label(size, text="", style="Muted.TLabel")
        self.px_lbl.grid(row=2, column=1, sticky="w")

        self.row(size, 3, "Print bleed", ttk.Entry(size, textvariable=self.var("bleed"), width=6),
                 "inches per side; 0.125 is standard for print shops")

        of = self.frame(t, "File")
        self.after_idle(self._update_title)
        ff = ttk.Frame(of)
        ttk.Combobox(ff, textvariable=self.var("fmt"), values=["png", "svg", "pdf"],
                     state="readonly", width=6).pack(side="left")
        ttk.Label(ff, text="  DPI").pack(side="left")
        ttk.Entry(ff, textvariable=self.var("dpi"), width=6).pack(side="left")
        self.row(of, 0, "Format", ff, "SVG keeps layers for Inkscape / Illustrator")
        for k in ("width", "height", "dpi", "fmt"):
            self.v[k].trace_add("write", lambda *_: self._update_px())
        self.after_idle(self._update_px)
        self.row(of, 6, "Parallel renders",
                 ttk.Combobox(of, textvariable=self.var("workers"),
                              values=["Auto", "1", "2", "3", "4", "6", "8"],
                              state="readonly", width=6),
                 "themes drawn at the same time; Auto uses your cores and free memory")
        self.row(of, 2, "Wall mockup", ttk.Combobox(of, textvariable=self.var("mockup"),
                                                    values=["none", "black", "white", "oak"],
                                                    state="readonly"),
                 "framed-on-a-wall image next to each PNG")
        od = ttk.Frame(of)
        ttk.Entry(od, textvariable=self.var("output_dir"), width=8).pack(side="left", fill="x",
                                                                expand=True)
        ttk.Button(od, text="…", width=3, command=self._browse_outdir).pack(side="left", padx=2)
        self.row(of, 4, "Save to", od, "blank = the posters folder")
        upd = ttk.Checkbutton(of, text="Tell me when a new version is out",
                              variable=self.var("check_updates", tk.BooleanVar))
        upd.grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 0))
        Tooltip(upd, "Checks the GitHub releases page once a day when the app starts.")

        pr = self.frame(t, "Print shop")
        ttk.Checkbutton(pr, text="Crop marks (use with bleed)",
                        variable=self.var("crop_marks", tk.BooleanVar)).grid(
            row=0, column=0, columnspan=2, sticky="w")
        icf = ttk.Frame(pr)
        ttk.Entry(icf, textvariable=self.var("icc"), width=8).pack(side="left", fill="x", expand=True)
        ttk.Button(icf, text="…", width=3, command=lambda: self._browse_into(
            "icc", [("ICC profiles", "*.icc *.icm"), ("All", "*.*")])).pack(side="left", padx=2)
        self.row(pr, 1, "CMYK profile", icf, "adds a CMYK TIFF next to each PNG")

        st = self.frame(t, "Poster sets")
        self.row(st, 0, "Zoom series", ttk.Entry(st, textvariable=self.var("zoom_series")),
                 "radii in miles, e.g. 1, 4, 12 (one place, side by side)")
        ttk.Label(st, text="Places side by side (one “City, Country” per line):").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.set_txt = tk.Text(st, height=3, width=30)
        self.set_txt.grid(row=3, column=0, columnspan=2, sticky="ew")
        self.set_txt.insert("1.0", self.s.get("set_places", ""))

        ba = self.frame(t, "Many posters at once")
        ttk.Label(ba, text="A spreadsheet (CSV) with one place per row. See batch_example.csv "
                           "for the columns.", style="Muted.TLabel", wraplength=330,
                  justify="left").grid(row=0, column=0, columnspan=2, sticky="w")
        self.batch_btn = ttk.Button(ba, text="Batch from CSV…", command=self._batch)
        self.batch_btn.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    # ------------------------------------------------------------ themes
    def _load_themes(self, select: str | None = None) -> None:
        self._tcache = {}
        prev = set(self.s.get("themes") or [])
        if self.theme_list.size():
            prev = {self.theme_list.get(i) for i in self.theme_list.curselection()}
        if select:
            prev.add(select)
        self.theme_list.delete(0, "end")
        for i, key in enumerate(themes.available_themes()):
            self.theme_list.insert("end", key)
            if key in prev:
                self.theme_list.selection_set(i)
        self._rebuild_gallery()
        self._show_swatch()

    def _select_all(self) -> None:
        self.theme_list.selection_set(0, "end")
        self._show_swatch()

    def _selected_themes(self) -> list[str]:
        return [self.theme_list.get(i) for i in self.theme_list.curselection()]

    TILE_W, TILE_H = 166, 128

    def _rebuild_gallery(self) -> None:
        for w in self.gal_inner.winfo_children():
            w.destroy()
        self.tiles = {}
        W, H = self.TILE_W, self.TILE_H
        needle = self.theme_filter.get().strip().lower() if hasattr(self, "theme_filter") else ""
        shown = 0
        for n in range(self.theme_list.size()):
            key = self.theme_list.get(n)
            try:
                t = self._tcache.get(key) or themes.load_theme(key)
                self._tcache[key] = t
            except Exception:
                continue
            if needle and needle not in key.lower() and needle not in str(t.get("name", "")).lower():
                continue
            n = shown
            shown += 1
            c = tk.Canvas(self.gal_inner, width=W, height=H, highlightthickness=0,
                          borderwidth=0, cursor="hand2", bg=self.pal["panel"])
            c.grid(row=n // 2, column=n % 2, padx=(0, 10) if n % 2 == 0 else 0, pady=(0, 10))
            studio.rounded(c, 1.5, 1.5, W - 1.5, H - 1.5, 10, fill=self.pal["card"],
                           outline=self.pal["line"], width=1)
            tx, ty, tw, th = 9, 9, W - 18, H - 46
            c.create_rectangle(tx, ty, tx + tw, ty + th, fill=t["bg"], outline="")

            def X(x):
                return tx + x * tw / W

            def Y(y):
                return ty + y * th / MH
            MH = th
            Wd = W
            c.create_polygon(X(0), Y(MH * .62), X(Wd * .3), Y(MH * .55), X(Wd * .6), Y(MH * .68),
                             X(Wd), Y(MH * .58), X(Wd), Y(MH * .82), X(0), Y(MH * .84),
                             fill=t.get("water", t["bg"]), outline="")
            c.create_rectangle(X(Wd * .08), Y(MH * .12), X(Wd * .3), Y(MH * .32),
                               fill=t.get("parks", t["bg"]), outline="")
            minor = t.get("road_residential", t["text"])
            for i in range(1, 7):
                c.create_line(X(0), Y(MH * i / 7), X(Wd), Y(min(MH, MH * i / 7 + 5)),
                              fill=minor, width=1)
                c.create_line(X(Wd * i / 7), Y(0), X(Wd * i / 7 - 8), Y(MH), fill=minor, width=1)
            for pts, k, wd in (((0, MH * .3, Wd, MH * .55), "road_motorway", 3.0),
                               ((Wd * .25, 0, Wd * .55, MH), "road_primary", 2.2),
                               ((0, MH * .75, Wd, MH * .45), "road_secondary", 1.7),
                               ((Wd * .72, 0, Wd * .62, MH), "road_tertiary", 1.3)):
                c.create_line(X(pts[0]), Y(pts[1]), X(pts[2]), Y(pts[3]),
                              fill=t.get(k, t["text"]), width=wd)
            name = str(t.get("name") or key.replace("_", " ").title())
            c.create_text(W / 2, H - 19, text=name if len(name) <= 19 else name[:18] + "…",
                          fill=self.pal["text"], font=studio.serif(11))
            c.bind("<Button-1>", lambda e, k=key: self._toggle_theme(k))
            c.bind("<Double-Button-1>", lambda e, k=key: self._edit_theme_key(k))
            Tooltip(c, f"{t.get('name', key)} - {t.get('description', '')}\n"
                       "Click to select or deselect. Double-click to edit.")
            self.tiles[key] = c
        if not shown:
            ttk.Label(self.gal_inner, text="No theme matches that search.",
                      style="Muted.TLabel").grid(row=0, column=0, sticky="w", pady=6)
        self._mark_tiles()

    def _mark_tiles(self) -> None:
        sel = set(self._selected_themes())
        W, H = self.TILE_W, self.TILE_H
        pal = self.pal
        for key, c in self.tiles.items():
            c.delete("sel")
            if key in sel:
                studio.rounded(c, 1.5, 1.5, W - 1.5, H - 1.5, 10, outline=pal["accent"],
                               width=2.4, tags="sel")
                c.create_oval(W - 31, 4, W - 7, 28, fill=pal["accent"], outline="#ffffff",
                              width=2, tags="sel")
                c.create_line(W - 24, 16.5, W - 20.5, 20, W - 14, 12.5, fill=pal["on_accent"],
                              width=2, capstyle="round", joinstyle="round", tags="sel")
        if hasattr(self, "title_lbl"):
            self._update_title()

    def _toggle_theme(self, key: str) -> None:
        names = [self.theme_list.get(i) for i in range(self.theme_list.size())]
        if key not in names:
            return
        i = names.index(key)
        if self.theme_list.selection_includes(i):
            self.theme_list.selection_clear(i)
        else:
            self.theme_list.selection_set(i)
        self._show_swatch()

    def _edit_theme_key(self, key: str) -> None:
        names = [self.theme_list.get(i) for i in range(self.theme_list.size())]
        if key in names:
            self.theme_list.selection_set(names.index(key))
        self._show_swatch()
        self._edit_theme()

    def _show_swatch(self) -> None:
        self._mark_tiles()
        total = self.theme_list.size()
        nsel = len(self.theme_list.curselection())
        self.theme_count.configure(
            text=f"{nsel} selected · {total} themes" if len(self.tiles) == total
            else f"{nsel} selected · {len(self.tiles)} of {total} shown")
        self._update_title()
        self._changed()
        self.swatch.delete("all")
        sel = self._selected_themes()
        if not sel:
            self.theme_desc.configure(text="Click themes to pick one or more. "
                                           "Double-click a theme to edit it.")
            return
        t = themes.load_theme(sel[-1])
        keys = ["bg", "water", "parks", "road_residential", "road_tertiary",
                "road_secondary", "road_primary", "road_motorway", "text", "marker"]
        for i, k in enumerate(keys):
            self.swatch.create_rectangle(i * 27 + 1, 2, i * 27 + 25, 21, fill=t[k],
                                         outline=self.pal["line"])
        n = len(sel)
        self.theme_desc.configure(
            text=f"{t.get('name', sel[-1])} – {t.get('description', '')}"
                 + (f"\n({n} themes selected)" if n > 1 else ""))

    def _edit_theme(self) -> None:
        sel = self._selected_themes()
        ThemeEditor(self, sel[-1] if sel else "terracotta")

    # ----------------------------------------------------------- pickers
    def _browse_into(self, key, types) -> None:
        f = filedialog.askopenfilename(filetypes=types)
        if f:
            self.v[key].set(f)

    def _pick_state(self) -> None:
        """Whole-state poster: fill in the place, the framing and the map file."""
        from . import regions
        name = self.state_cb.get()
        if name not in regions.US_STATES:
            return
        try:
            w, h = float(self.v["width"].get()), float(self.v["height"].get())
        except ValueError:
            w, h = 12.0, 16.0
        fit = regions.fit_state(name, w, h)
        self.v["city"].set(name)
        self.v["country"].set("USA")
        self.v["lat"].set(str(fit["lat"]))
        self.v["lon"].set(str(fit["lon"]))
        self.v["distance_mi"].set(f"{fit['radius_m'] / M_PER_MI:.0f}")
        self.v["region"].set(regions.geofabrik_region(name))
        pbf = regions.local_pbf(name)
        self.v["source"].set("pbf")
        if pbf:
            self.v["pbf"].set(str(pbf))
            self._append(f"✓ {name}: the whole state is framed, using {pbf.name}.")
        else:
            self.v["pbf"].set("")
            self._append(f"✓ {name} is framed. Click Download (Map data) to get its map file, "
                         "then Generate. States are big, so use a local file.")
        self.status.configure(text=f"{name}: whole state")

    def _browse_pbf(self) -> None:
        f = filedialog.askopenfilename(
            title="Choose an OpenStreetMap extract", initialdir=paths.DATA_DIR,
            filetypes=[("OSM PBF", "*.osm.pbf *.pbf"), ("All files", "*.*")])
        if f:
            self.v["pbf"].set(f)
            self.v["source"].set("pbf")

    def _browse_outdir(self) -> None:
        d = filedialog.askdirectory(initialdir=self._out_dir())
        if d:
            self.v["output_dir"].set(d)

    def _add_gpx(self) -> None:
        for f in filedialog.askopenfilenames(filetypes=[("GPX", "*.gpx"), ("All", "*.*")]):
            self.gpx_list.insert("end", f)
            self._changed()

    def _out_dir(self) -> Path:
        d = self.v["output_dir"].get().strip()
        return Path(d) if d else paths.POSTERS_DIR

    def _map_picker(self) -> None:
        try:
            MapPicker(self)
        except ImportError:
            messagebox.showerror("Map picker", "The map widget (tkintermapview) is not installed.")

    def add_marker_line(self, lat, lon, label, icon) -> None:
        cur = self.markers_txt.get("1.0", "end").strip()
        line = f"{lat:.6f}, {lon:.6f}" + (f", {label}" if label else "") + f", {icon}"
        self.markers_txt.delete("1.0", "end")
        self.markers_txt.insert("1.0", (cur + "\n" if cur else "") + line)

    # ----------------------------------------------------------- actions
    def _collect(self) -> dict:
        s = {k: v.get() for k, v in self.v.items()}
        s["themes"] = self._selected_themes()
        s["layers"] = [n for n, v in self.layer_vars.items() if v.get()]
        s["markers"] = self.markers_txt.get("1.0", "end").strip()
        s["gpx"] = list(self.gpx_list.get(0, "end"))
        s["set_places"] = self.set_txt.get("1.0", "end").strip()
        s["dark"] = self.dark_var.get()
        s["geometry"] = self.geometry()
        s["tab"] = self.section
        s["ui"] = "studio"
        s["live_preview"] = self.live_var.get()
        return s

    def _save_settings(self) -> None:
        try:
            SETTINGS.write_text(json.dumps(self._collect(), indent=1), encoding="utf-8")
        except OSError:
            pass

    def _start(self, target, label: str) -> None:
        if self.worker and self.worker.is_alive():
            return
        self.cancel_evt.clear()
        for b in (self.prev_btn, self.batch_btn):
            b.configure(state="disabled")
        self.go_btn.icon = ""
        self.go_btn.configure(text="Cancel", style="TButton", command=self._cancel)
        self.go_tip.text = "Stop after the current step (Esc)."
        self.status.configure(text=label)
        self._t0 = time.time()
        self._run_label = label
        self._step = ""
        self._count = ""
        self._pct = None
        self.progress.configure(mode="indeterminate", value=0)
        self.status.pack_configure(pady=(16, 6))
        self.progress.pack(side="top", fill="x")
        self.progress.start(12)
        self.after(1000, self._tick)

        def check():
            if self.cancel_evt.is_set():
                raise Cancelled()

        def body():
            try:
                target(check)
                self.q.put(("done", None))
            except Cancelled:
                self.q.put(("log", "\nCancelled."))
                self.q.put(("done", None))
            except Exception as e:
                self.q.put(("error", str(e)))

        self.worker = threading.Thread(target=body, daemon=True)
        self.worker.start()

    def _build_job(self, s: dict, need_city=True):
        from .core import Job
        try:
            dist = parse_distance(s["distance_mi"], bare="mi")
            w, h = float(s["width"]), float(s["height"])
            dpi = int(float(s["dpi"]))
            road_scale = float(s["road_scale"] or 1)
            bleed = float(s["bleed"] or 0)
            contour = float(s["contour_interval"]) if s["contour_interval"].strip() else None
            t_strength = float(s["terrain_strength"] or 1)
            l_scale = float(s["label_scale"] or 1)
            zooms = [parse_distance(x) for x in s["zoom_series"].replace(";", ",").split(",")
                     if x.strip()]
            spacing = int(float(s["letter_spacing"] or 0))
            route_w = float(s["route_width"] or 2.2)
        except ValueError as e:
            self._err("Invalid number",
                      f"Check the numbers (radius, size, DPI, bleed, spacing, widths, "
                                 f"terrain, zoom series).\n\n{e}")
            return None
        pbf = s["pbf"].strip() if s["source"] == "pbf" else None
        if s["source"] == "pbf" and not pbf:
            self._warn("No file", "Choose a .pbf file or switch to Online.")
            return None
        return Job(
            city=s["city"].strip(), country=s["country"].strip(), themes=s["themes"],
            distance_m=dist, width=w, height=h,
            latitude=s["lat"].strip() or None, longitude=s["lon"].strip() or None,
            country_label=s["country_label"].strip() or None,
            display_city=s["display_city"].strip() or None,
            display_country=s["display_country"].strip() or None,
            font_family=s["font"].strip() or None, fmt=s["fmt"], dpi=dpi,
            road_scale=road_scale, auto_roads=s["auto_roads"], classic=bool(s.get("classic")),
            workers=0 if str(s.get("workers", "Auto")) == "Auto" else int(s["workers"]),
            show_text=s["show_text"], show_coords=s["show_coords"],
            show_gradient=s["show_gradient"], pbf=pbf,
            output_dir=s["output_dir"].strip() or None,
            layers=s["layers"], text_position=s["text_position"],
            title_style=s["title_style"], letter_spacing=spacing,
            tagline=s["tagline"].strip(), border=s["border"], shape=s["shape"],
            boundary_file=s["boundary_file"].strip() or None, bleed=bleed,
            markers=[ln for ln in s["markers"].splitlines() if ln.strip()],
            gpx=s["gpx"], fit_route=s["fit_route"], route_width=route_w,
            mockup=None if s["mockup"] == "none" else s["mockup"],
            elevation_profile=s["elevation_profile"], terrain=s["terrain"],
            contour_interval_ft=contour, terrain_strength=t_strength,
            labels=[k for k in ("roads", "places", "parks") if s[f"label_{k}"]],
            label_scale=l_scale, highlight=s["highlight"].strip() or None,
            highlight_file=s["highlight_file"].strip() or None,
            highlight_mode=s["highlight_mode"], highlight_label=s["highlight_label"].strip(),
            scale_bar=s["scale_bar"], north_arrow=s["north_arrow"], grid=s["grid"],
            photo=s["photo"].strip() or None, photo_corner=s["photo_corner"],
            qr=s["qr"].strip(), qr_corner=s["qr_corner"],
            font_file=s["font_file"].strip() or None, crop_marks=s["crop_marks"],
            icc=s["icc"].strip() or None,
            set_places=[ln.strip() for ln in s["set_places"].splitlines() if ln.strip()],
            zoom_series=zooms,
        )

    def _warn(self, title: str, msg: str) -> None:
        if not self._quiet:
            messagebox.showwarning(title, msg)

    def _err(self, title: str, msg: str) -> None:
        if not self._quiet:
            messagebox.showerror(title, msg)

    def _ask(self, title: str, msg: str) -> bool:
        return False if self._quiet else messagebox.askyesno(title, msg)

    def _generate(self, preview: bool = False) -> None:
        s = self._collect()
        if not s["themes"]:
            self._warn("No theme", "Select at least one theme (Style).")
            return
        if not s["set_places"].strip() and (not s["city"].strip() or not s["country"].strip()):
            self._warn("Missing", "City and country are required (Place).")
            return
        job = self._build_job(s)
        if job is None:
            return
        job.preview = preview
        self._job_info = (preview, job.width, job.height, job.dpi, job.fmt)
        if job.distance_m > 20000 and not job.pbf and not job.fit_route:
            if not self._ask(
                    "Large area",
                    "Downloading this much from the online OSM servers can take a long time "
                    "and may time out.\n\nFor big areas, a local .pbf extract is much faster "
                    "(Place → Download).\n\nContinue online anyway?"):
                return
        self._save_settings()
        from .core import run

        def work(check):
            run(job, check_cancel=check, on_output=lambda p: self.q.put(("poster", p)))

        n = len(job.themes)
        self._start(work, "Rendering preview…" if preview else
                    f"Generating {n} poster{'s' if n > 1 else ''}…")

    def _batch(self) -> None:
        f = filedialog.askopenfilename(title="Batch CSV", initialdir=paths.APP_DIR,
                                       filetypes=[("CSV", "*.csv"), ("All", "*.*")])
        if not f:
            return
        s = self._collect()
        if not s["themes"]:
            s["themes"] = ["terracotta"]
        base = self._build_job(s)
        if base is None:
            return
        # rows set their own place; don't inherit the window's coordinates
        base.latitude = base.longitude = None
        self._save_settings()
        from .core import run_batch

        def work(check):
            run_batch(f, base=base, check_cancel=check,
                      on_output=lambda p: self.q.put(("poster", p)))

        self._start(work, f"Batch: {Path(f).name}…")

    def _download(self) -> None:
        region = self.v["region"].get().strip()
        if not region:
            return
        from .download import download_pbf

        def work(check):
            p = download_pbf(region, check_cancel=check)
            self.q.put(("pbf", p))

        self._start(work, f"Downloading {region}…")

    def _cancel(self) -> None:
        self.cancel_evt.set()
        self.status.configure(text="Cancelling after the current step…")

    # ----------------------------------------------------------- presets
    PRESET_TO_VAR = {
        "fmt": "fmt", "dpi": "dpi", "width": "width", "height": "height", "bleed": "bleed",
        "road_scale": "road_scale", "auto_roads": "auto_roads", "classic": "classic",
        "show_text": "show_text",
        "show_coords": "show_coords", "show_gradient": "show_gradient",
        "text_position": "text_position", "title_style": "title_style",
        "letter_spacing": "letter_spacing", "tagline": "tagline", "border": "border",
        "shape": "shape", "route_width": "route_width", "fit_route": "fit_route",
        "terrain": "terrain", "terrain_strength": "terrain_strength",
        "label_scale": "label_scale", "highlight_mode": "highlight_mode",
        "scale_bar": "scale_bar", "north_arrow": "north_arrow", "grid": "grid",
        "photo_corner": "photo_corner", "qr_corner": "qr_corner", "font_file": "font_file",
        "crop_marks": "crop_marks", "icc": "icc", "elevation_profile": "elevation_profile",
        "font_family": "font", "output_dir": "output_dir",
    }

    def _refresh_presets(self) -> None:
        from .presets import list_presets
        self.preset_cb.configure(values=list_presets())

    def _save_preset(self) -> None:
        name = simpledialog.askstring("Save preset", "Name for this look:", parent=self,
                                      initialvalue=self.preset_var.get())
        if not name:
            return
        s = self._collect()
        s["themes"] = s["themes"] or ["terracotta"]
        job = self._build_job(s)
        if job is None:
            return
        from .presets import save_preset
        save_preset(name, job)
        self._refresh_presets()
        self.preset_var.set(name)

    def _delete_preset(self) -> None:
        name = self.preset_var.get()
        if name and messagebox.askyesno("Delete preset", f"Delete '{name}'?"):
            from .presets import delete_preset
            delete_preset(name)
            self.preset_var.set("")
            self._refresh_presets()

    def _load_preset(self) -> None:
        from .presets import load_preset
        from .units import M_PER_MI
        try:
            p = load_preset(self.preset_var.get())
        except Exception as e:
            messagebox.showerror("Preset", str(e))
            return
        for k, key in self.PRESET_TO_VAR.items():
            if k in p and key in self.v:
                v = p[k]
                self.v[key].set("" if v is None else v)
        if "mockup" in p:
            self.v["mockup"].set(p["mockup"] or "none")
        if "distance_m" in p and not p.get("legacy_distance"):
            self.v["distance_mi"].set(f"{p['distance_m'] / M_PER_MI:g}")
        if p.get("contour_interval_ft"):
            self.v["contour_interval"].set(f"{p['contour_interval_ft']:g}")
        else:
            self.v["contour_interval"].set("")
        if "labels" in p:
            for k in ("roads", "places", "parks"):
                self.v[f"label_{k}"].set(k in (p["labels"] or []))
        if p.get("layers") is not None:
            for n, var in self.layer_vars.items():
                var.set(n in p["layers"])
        if p.get("themes"):
            self.theme_list.selection_clear(0, "end")
            for i in range(self.theme_list.size()):
                if self.theme_list.get(i) in p["themes"]:
                    self.theme_list.selection_set(i)
            self._show_swatch()
        if p.get("pbf"):
            self.v["pbf"].set(p["pbf"])
            self.v["source"].set("pbf")
        zs = p.get("zoom_series") or []
        self.v["zoom_series"].set(", ".join(f"{z / M_PER_MI:g}" for z in zs))
        self._append(f"✓ Loaded preset '{self.preset_var.get()}'")

    # ----------------------------------------------------------- terrain
    def _prefetch_terrain(self) -> None:
        s = self._collect()
        job = self._build_job({**s, "themes": s["themes"] or ["terracotta"]})
        if job is None:
            return
        from . import geocode, terrain
        from .sources import bbox_for, view_half_extents

        def work(check):
            if job.latitude and job.longitude:
                lat = geocode.parse_coordinate(job.latitude)
                lon = geocode.parse_coordinate(job.longitude)
            else:
                lat, lon = geocode.get_coordinates(job.city, job.country)
            w, so, e, n = bbox_for(lat, lon, *view_half_extents(job.distance_m, job.width,
                                                                job.height), margin=1.2)
            terrain.prefetch(w, so, e, n, check_cancel=check)

        self._start(work, "Saving terrain for offline use…")

    # --------------------------------------------------------- dark mode
    def _apply_theme_mode(self) -> None:
        dark = self.dark_var.get()
        pal = self.pal = studio.use_theme(self, dark)
        if not getattr(self, "_switched", False):
            self._use_switches(self)
            self._switched = True
        for w in (self.log, self.markers_txt, self.set_txt, self.theme_list, self.gpx_list):
            try:
                w.configure(bg=pal["field"], fg=pal["text"], insertbackground=pal["text"],
                            selectbackground=pal["sel"], selectforeground=pal["text"],
                            highlightthickness=1, highlightbackground=pal["line"],
                            highlightcolor=pal["accent"])
            except tk.TclError:
                pass
        self.log.configure(highlightthickness=0)
        for w, kind in self._chrome:
            try:
                if kind == "line":
                    w.configure(bg=pal["c_line"])
                elif kind == "text":
                    w.configure(bg=pal["rail"], fg=pal["c_text"])
                elif kind == "muted":
                    w.configure(bg=pal["rail"], fg=pal["c_muted"])
                else:
                    w.configure(bg=pal["rail"])
            except tk.TclError:
                pass
        for b in self.rail_btns + [self.keys_btn, self.folder_btn, self.mode_btn, self.undo_btn,
                                   self.redo_btn, self.live_sw, self.update_btn, self.go_btn,
                                   self.prev_btn, self.log_btn]:
            b.set_palette(pal)
        self._draw_logo()
        self.page_icon.delete("all")
        studio.draw_icon(self.page_icon, "page", 15, 15, pal["c_text"], s=1.0)
        self.preview.set_colors(pal["stage"], pal["text"], pal["muted"], pal["placeholder"])
        self.preview.set_bar_palette(pal["bar"], pal["bar_fg"], pal["bar_hov"], pal["bar_line"],
                                     pal["muted"])
        self.scroll.set_bg(pal["panel"])
        studio.Placeholder.restyle(pal)
        self.swatch.configure(bg=pal["panel"])
        if self.tiles:
            self._rebuild_gallery()     # cards are drawn in the panel colours
        else:
            self._mark_tiles()
        if self._recent_items or self.recent_row.winfo_children():
            self._show_recent(self._recent_items)
        self.after_idle(self._title_bar_colour)

    def _title_bar_colour(self) -> None:
        """Windows 11: colour the system title bar like the top bar (dark or light)."""
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute

            def setattr_(attr, val):
                v = ctypes.c_int(val)
                dwm(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

            def colorref(hexc):
                r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
                return r | (g << 8) | (b << 16)
            setattr_(20, 1 if self.dark_var.get() else 0)     # dark title bar (Win10 20H1+)
            setattr_(35, colorref(self.pal["rail"]))           # caption colour (Win11)
            setattr_(36, colorref(self.pal["c_text"]))         # caption text (Win11)
            setattr_(34, colorref(self.pal["rail"]))           # border (Win11)
        except Exception:
            pass   # older Windows: keep the normal title bar

    def _draw_logo(self) -> None:
        c, pal = self.logo, self.pal
        c.configure(bg=pal["rail"])
        c.delete("all")
        studio.draw_icon(c, "logo", 20, 20, pal["accent"], s=1.35)

    def _polish_fonts(self) -> None:
        """Fonts are set by studio.use_theme (serif, like the design)."""

    # ----------------------------------------------------------- preview
    def _badge_for(self, p: Path) -> str:
        info = getattr(self, "_job_info", None)
        if p.parent.name == "preview" and info:
            _, w, h, dpi, fmt = info
            from .core import preview_dpi
            return (f"PREVIEW · {preview_dpi(w, h)} dpi  —  final: {w:g} × {h:g} in, "
                    + (f"{dpi} dpi {fmt.upper()}" if fmt == "png" else fmt.upper()))
        if info:
            _, w, h, dpi, fmt = info
            return f"{w:g} × {h:g} in · {dpi} dpi"
        return ""

    def _refresh_preview(self, badge: str = "") -> None:
        p = self.last_output
        if not p or p.suffix.lower() != ".png" or not p.exists():
            return
        try:
            self.preview.set_image(p, badge)
        except Exception as e:  # preview is a nicety, never fatal
            self.preview.set_text(f"(preview unavailable: {e})")

    # ------------------------------------------------- undo / redo / live preview
    def _wire_changes(self) -> None:
        for v in list(self.v.values()) + list(self.layer_vars.values()):
            v.trace_add("write", lambda *a: self._changed())
        for k in ("city", "country", "display_city", "display_country", "distance_mi",
                  "width", "height", "source", "dpi", "fmt"):
            self.v[k].trace_add("write", lambda *a: self._update_title())
        for t in (self.markers_txt, self.set_txt):
            t.bind("<KeyRelease>", lambda e: self._changed(), add="+")

    def _changed(self) -> None:
        if not self._ready or self._restoring:
            return
        if self._settle_id:
            self.after_cancel(self._settle_id)
        self._settle_id = self.after(900, self._settled)
        self.undo_btn.configure(state="normal")   # the pending change can be undone now

    def _snapshot(self) -> dict:
        snap = self._collect()
        for k in ("geometry", "tab", "dark", "live_preview", "ui"):
            snap.pop(k, None)
        return snap

    def _push_snapshot(self) -> None:
        snap = self._snapshot()
        if not self.undo or snap != self.undo[-1]:
            self.undo.append(snap)
            self.redo.clear()
            del self.undo[:-40]

    def _settled(self) -> None:
        self._settle_id = None
        self._push_snapshot()
        self._update_undo_buttons()
        if self.live_var.get():
            self._live_preview()

    def _flush(self) -> None:
        if self._settle_id:
            self.after_cancel(self._settle_id)
            self._settle_id = None
            self._push_snapshot()
            self._update_undo_buttons()

    def _update_undo_buttons(self) -> None:
        self.undo_btn.configure(state="normal" if len(self.undo) > 1 else "disabled")
        self.redo_btn.configure(state="normal" if self.redo else "disabled")

    def _undo(self) -> None:
        self._flush()
        if len(self.undo) < 2:
            return
        self.redo.append(self.undo.pop())
        self._restore(self.undo[-1])

    def _redo(self) -> None:
        if not self.redo:
            return
        snap = self.redo.pop()
        self.undo.append(snap)
        self._restore(snap)

    def _restore(self, snap: dict) -> None:
        self._restoring = True
        try:
            for k, val in snap.items():
                if k in self.v:
                    try:
                        self.v[k].set(val)
                    except tk.TclError:
                        pass
            for n, var in self.layer_vars.items():
                var.set(n in (snap.get("layers") or []))
            want = set(snap.get("themes") or [])
            self.theme_list.selection_clear(0, "end")
            for i in range(self.theme_list.size()):
                if self.theme_list.get(i) in want:
                    self.theme_list.selection_set(i)
            for widget, key in ((self.markers_txt, "markers"), (self.set_txt, "set_places")):
                widget.delete("1.0", "end")
                widget.insert("1.0", snap.get(key, ""))
            self.gpx_list.delete(0, "end")
            for g in snap.get("gpx") or []:
                self.gpx_list.insert("end", g)
            self._show_swatch()
        finally:
            self._restoring = False
        self._update_undo_buttons()
        if self.live_var.get():
            self._live_preview()

    def _live_toggled(self) -> None:
        if self.live_var.get():
            self._live_preview()

    def _live_preview(self) -> None:
        """Quick preview without popups; skips quietly while the settings are incomplete."""
        if self.worker and self.worker.is_alive():
            self._live_again = True
            return
        self._quiet = True
        self._live_run = True
        try:
            self._generate(True)
        finally:
            self._quiet = False
        if not (self.worker and self.worker.is_alive()):
            self._live_run = False  # nothing started (settings incomplete)

    def _after_run(self) -> None:
        if self._live_again and self.live_var.get():
            self._live_again = False
            self.after(200, self._live_preview)
        else:
            self._live_again = False

    # ------------------------------------------------------ shortcuts & tips
    def _bind_shortcuts(self) -> None:
        def key(seq, fn):
            def handler(e):
                fn()
                return "break"
            self.bind_all(seq, handler)
            # Tk's text boxes use some of these keys themselves (Ctrl+D deletes a letter,
            # Ctrl+O opens a line...); take them over there too.
            for cls in ("TEntry", "Entry", "TCombobox", "TSpinbox", "Text"):
                self.bind_class(cls, seq, handler)

        key("<Control-g>", self._generate)
        key("<Control-p>", lambda: self._generate(True))
        key("<Control-s>", self._save_preset)
        key("<Control-o>", lambda: open_path(self._out_dir()))
        key("<Control-z>", self._undo)
        key("<Control-y>", self._redo)
        key("<Control-Z>", self._redo)
        key("<Control-d>", self._toggle_dark)
        key("<Control-f>", self._focus_search)
        key("<F1>", self._show_shortcuts)
        key("<Escape>", lambda: self._cancel() if self.worker and self.worker.is_alive() else None)
        for i in range(len(self.SECTIONS)):
            key(f"<Control-Key-{i + 1}>", lambda i=i: self._show_section(i))

    def _toggle_dark(self) -> None:
        self.dark_var.set(not self.dark_var.get())
        self._apply_theme_mode()

    def _focus_search(self) -> None:
        self._show_section(1)
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, "end")

    def _show_shortcuts(self) -> None:
        messagebox.showinfo("Keyboard shortcuts", "\n".join(f"{k:<18}{d}" for k, d in SHORTCUTS))

    def _attach_tips(self) -> None:
        by_var = {str(v): k for k, v in self.v.items()}
        by_layer = {str(v): n for n, v in self.layer_vars.items()}

        def walk(w) -> None:
            for c in w.winfo_children():
                text = None
                try:
                    name = str(c.cget("textvariable"))
                    text = TIPS.get(by_var.get(name, ""))
                except tk.TclError:
                    pass
                if text is None:
                    try:
                        name = str(c.cget("variable"))
                        if name in by_var:
                            text = TIPS.get(by_var[name])
                        elif name in by_layer:
                            lbl = LAYER_LABELS.get(by_layer[name], by_layer[name])
                            text = f"Draw {lbl.lower()} on the map."
                    except tk.TclError:
                        pass
                if text is None:
                    try:
                        text = BUTTON_TIPS.get(str(c.cget("text")))
                    except tk.TclError:
                        pass
                if text and c.winfo_class() not in ("TFrame", "TLabelframe", "Frame"):
                    Tooltip(c, text)
                walk(c)

        walk(self)

    # ------------------------------------------------------ recent posters
    def _scan_recent(self) -> None:
        d = self._out_dir()

        def work():
            try:
                from PIL import Image
                files = sorted((p for p in d.glob("*.png") if p.is_file()),
                               key=lambda p: p.stat().st_mtime, reverse=True)[:8]
                tdir = paths.CACHE_DIR / "thumbs"
                tdir.mkdir(parents=True, exist_ok=True)
                out = []
                for p in files:
                    tp = tdir / f"{p.stem}_{int(p.stat().st_mtime)}_b.png"
                    if not tp.exists():
                        with Image.open(p) as im:
                            im.thumbnail((42, 56))
                            im.convert("RGB").save(tp)
                    out.append((p, tp))
                self.q.put(("recent", out))
            except Exception:
                pass  # the strip is a nicety

        threading.Thread(target=work, daemon=True).start()

    def _show_recent(self, items) -> None:
        for w in self.recent_row.winfo_children():
            w.destroy()
        self._recent_items = list(items)
        self.recent_imgs = []
        pal = self.pal
        if not items:
            tk.Label(self.recent_row, text="Recent posters appear here", font=studio.serif(10),
                     bg=pal["rail"], fg=pal["c_muted"]).pack(side="left", pady=29)
            return
        from PIL import ImageTk, Image
        for p, tp in items[:7]:
            try:
                with Image.open(tp) as im:
                    img = ImageTk.PhotoImage(im.copy())
            except Exception:
                continue
            self.recent_imgs.append(img)
            lb = tk.Label(self.recent_row, image=img, cursor="hand2", borderwidth=0,
                          bg=pal["rail"], highlightthickness=2, highlightbackground=pal["c_line"],
                          highlightcolor=pal["accent"], takefocus=1)
            lb.pack(side="left", padx=(0, 8), pady=9)
            lb.bind("<Button-1>", lambda e, q=p: self._open_recent(q))
            lb.bind("<Return>", lambda e, q=p: self._open_recent(q))
            lb.bind("<Double-Button-1>", lambda e, q=p: open_path(q))
            lb.bind("<Enter>", lambda e, w=lb: w.configure(highlightbackground=self.pal["accent_line"]))
            lb.bind("<Leave>", lambda e, w=lb: w.configure(highlightbackground=self.pal["c_line"]))
            Tooltip(lb, f"{p.name}\nClick to show it here, double-click to open the file.")

    def _open_recent(self, p: Path) -> None:
        self.last_output = p
        self._refresh_preview()

    # -------------------------------------------------------------- loop
    def _tick(self) -> None:
        if self.worker and self.worker.is_alive():
            secs = int(time.time() - self._t0)
            step = f" · {self._step}" if self._step else ""
            pct = getattr(self, "_pct", None)
            pct = f" · {pct * 100:.0f}%" if pct is not None else ""
            self.status.configure(
                text=f"{self._run_label}{step}{pct} · {secs // 60}:{secs % 60:02d}")
            self.after(1000, self._tick)

    STAGES = (("Reading ", "reading map data"), ("Downloading", "downloading"),
              ("Using cached", "map data ready"), ("already in memory", "map data ready"),
              ("Rendering", "drawing"), ("at a time", "drawing in parallel"),
              ("Saving", "saving"), ("Saved", "saved"))

    def _append(self, text: str) -> None:
        m = re.match(r"\s*(?:=+ )?\[(\d+)/(\d+)\]", text)
        if m and self.worker and self.worker.is_alive():
            i, n = int(m.group(1)), int(m.group(2))
            self._count = f"{i} of {n}" if n > 1 else ""
            self._step = self._count
            if getattr(self, "_pct", None) is None:
                self.progress.stop()
                self.progress.configure(mode="determinate", maximum=max(n, 1), value=i - 1)
        elif self.worker and self.worker.is_alive():
            for key, stage in self.STAGES:
                if key in text:
                    cnt = getattr(self, "_count", "")
                    self._step = f"{cnt} · {stage}" if cnt else stage
                    break
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _finish(self) -> None:
        self.progress.stop()
        self.progress.pack_forget()
        self.status.pack_configure(pady=(29, 0))
        for b in (self.prev_btn, self.batch_btn):
            b.configure(state="normal")
        self.go_btn.icon = "download"
        self.go_btn.configure(text="Generate poster", style="Accent.TButton", command=self._generate)
        self.go_tip.text = "Make the posters for every selected theme (Ctrl+G)."

    def _poll(self) -> None:
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self._append(val)
                elif kind == "update":
                    self._show_update(val)
                elif kind == "progress":
                    if self.worker and self.worker.is_alive():
                        self._pct = val
                        if str(self.progress.cget("mode")) != "determinate":
                            self.progress.stop()
                            self.progress.configure(mode="determinate", maximum=1000)
                        self.progress.configure(maximum=1000, value=int(val * 1000))
                elif kind == "poster":
                    self.last_output = Path(val)
                    if self.last_output.suffix.lower() == ".png":
                        self._refresh_preview(self._badge_for(self.last_output))
                    else:
                        self.preview.set_text(f"Saved {self.last_output.name}\n"
                                              "(double-click to open)")
                elif kind == "pbf":
                    self.v["pbf"].set(str(val))
                    self.v["source"].set("pbf")
                elif kind == "recent":
                    self._show_recent(val)
                elif kind == "done":
                    self._finish()
                    secs = int(time.time() - self._t0)
                    self.status.configure(text=f"Done in {secs // 60}:{secs % 60:02d}")
                    if not self._live_run:
                        self._scan_recent()
                    self._live_run = False
                    self._after_run()
                elif kind == "error":
                    self._finish()
                    if not self._live_run:
                        self.preview.set_text("This poster could not be made\n"
                                              "See the log for what went wrong. Earlier posters "
                                              "are still under Recent.")
                    self._append(f"\n✗ Error: {val}")
                    self.status.configure(text="Error – see the log")
                    self._toggle_log(True)
                    if not self._live_run:
                        messagebox.showerror("Error", val)
                    self._live_run = False
                    self._after_run()
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _on_close(self) -> None:
        self._save_settings()
        self.cancel_evt.set()
        self.destroy()


# ===================================================================== editor

class ThemeEditor(tk.Toplevel):
    """Color pickers for every theme key with an instant sample-town preview."""

    LABELS = {
        "bg": "Background", "text": "Text", "gradient_color": "Fade",
        "water": "Lakes & rivers", "ocean": "Ocean", "waterway": "Canals & streams",
        "parks": "Parks", "buildings": "Buildings", "airports": "Airports",
        "railway": "Railways", "road_motorway": "Motorways", "road_primary": "Primary roads",
        "road_secondary": "Secondary roads", "road_tertiary": "Tertiary roads",
        "road_residential": "Residential", "road_default": "Paths & other",
        "marker": "Markers", "route": "Routes", "border": "Border",
    }

    def __init__(self, app: App, key: str) -> None:
        super().__init__(app)
        self.app = app
        self.title("Theme editor")
        self.geometry("1040x700")
        self.transient(app)
        self.theme = themes.load_theme(key)
        self.key = key
        self._img = None
        self._pending = None
        self._sample = None

        left = ttk.Frame(self, padding=8)
        left.pack(side="left", fill="y")
        self.name_var = tk.StringVar(value=self.theme.get("name", key))
        self.desc_var = tk.StringVar(value=self.theme.get("description", ""))
        self.file_var = tk.StringVar(value=key)
        for r, (lbl, var) in enumerate((("Name", self.name_var), ("Description", self.desc_var),
                                        ("File name", self.file_var))):
            ttk.Label(left, text=lbl).grid(row=r, column=0, sticky="w")
            ttk.Entry(left, textvariable=var, width=40).grid(row=r, column=1, columnspan=2,
                                                             sticky="ew", pady=1)

        self.buttons = {}
        grid = ttk.Frame(left)
        grid.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        keys = list(themes.EDITABLE_KEYS)
        half = (len(keys) + 1) // 2
        for i, k in enumerate(keys):
            r, c = i % half, (i // half) * 3
            ttk.Label(grid, text=self.LABELS.get(k, k)).grid(row=r, column=c, sticky="w",
                                                             padx=(0 if c == 0 else 10, 4))
            b = tk.Button(grid, width=3, relief="groove", command=lambda k=k: self._pick(k))
            b.grid(row=r, column=c + 1, sticky="w", pady=1)
            hexl = ttk.Label(grid, text="", width=8, foreground="gray")
            hexl.grid(row=r, column=c + 2, sticky="w")
            self.buttons[k] = (b, hexl)
        bb = ttk.Frame(left)
        bb.grid(row=99, column=0, columnspan=3, pady=8, sticky="ew")
        ttk.Button(bb, text="Save", command=self._save).pack(side="left", fill="x", expand=True)
        ttk.Button(bb, text="Close", command=self.destroy).pack(side="left", padx=4)
        ttk.Label(left, text="Saving under a new file name\ncreates a new theme.",
                  foreground="gray").grid(row=100, column=0, columnspan=3, sticky="w")

        self.preview = tk.Label(self, text="Rendering preview…", anchor="center")
        self.preview.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        self._refresh_buttons()
        self.after(50, self._render)

    def _refresh_buttons(self) -> None:
        for k, (b, hexl) in self.buttons.items():
            c = self.theme.get(k, "#000000")
            b.configure(bg=c, activebackground=c)
            hexl.configure(text=c)

    def _pick(self, k: str) -> None:
        def live(hexc: str) -> None:
            self.theme[k] = hexc
            self._refresh_buttons()
            if self._pending:
                self.after_cancel(self._pending)
            self._pending = self.after(250, self._render)

        dlg = ColorPicker(self, self.theme.get(k, "#000000"), self.LABELS.get(k, k), on_change=live)
        self.wait_window(dlg)

    def _render(self) -> None:
        self._pending = None
        try:
            from .extras import sample_data
            from .fonts import roboto
            from .geometry import Marker
            from .render import PosterOptions, render_poster
            if self._sample is None:
                self._sample = sample_data()
            out = paths.CACHE_DIR / "preview" / "theme_editor.png"
            t = dict(self.theme)
            t["name"] = self.name_var.get()
            opts = PosterOptions("Sample", "Town", 0, 0, 1000, fonts=roboto(), dpi=45,
                                 markers=[Marker(0.0012, -0.0021, "Home", "pin")])
            from . import log as logmod
            old = logmod._sink
            logmod.set_sink(lambda m: None)
            try:
                render_poster(self._sample, t, opts, out)
            finally:
                logmod.set_sink(old)
            self._img = _pil_thumb(out, 480, 660)
            self.preview.configure(image=self._img, text="")
        except Exception as e:
            self.preview.configure(text=f"Preview failed: {e}", image="")

    def _save(self) -> None:
        import re
        key = re.sub(r"[^\w-]+", "_", self.file_var.get().strip().lower()).strip("_")
        if not key:
            messagebox.showwarning("File name", "Enter a file name.", parent=self)
            return
        if themes.theme_path(key).exists() and key != self.key:
            if not messagebox.askyesno("Overwrite?", f"Theme '{key}' exists. Replace it?",
                                       parent=self):
                return
        self.theme["name"] = self.name_var.get().strip() or key
        self.theme["description"] = self.desc_var.get().strip()
        themes.save_theme(key, self.theme)
        self.key = key
        self.app._load_themes(select=key)
        self.app._append(f"✓ Saved theme {themes.theme_path(key)}")


# ================================================================ map picker

TILE_SERVERS = {
    "OpenStreetMap": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "CARTO light": "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
    "CARTO dark": "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png",
}
TILE_UA = "MapPosterStudio/1.0 (desktop map poster app)"


def _patch_tile_requests() -> None:
    """tkintermapview sends a generic User-Agent that OSM's tile servers block.
    Send an identifying one instead (OSM tile usage policy)."""
    import requests
    import tkintermapview.map_widget as mw

    if getattr(mw, "_mps_patched", False):
        return

    class _Requests:
        def __getattr__(self, name):
            return getattr(requests, name)

        @staticmethod
        def get(url, **kw):
            headers = dict(kw.pop("headers", None) or {})
            headers["User-Agent"] = TILE_UA
            kw.setdefault("timeout", 20)
            return requests.get(url, headers=headers, **kw)

    mw.requests = _Requests()
    mw._mps_patched = True


class MapPicker(tk.Toplevel):
    """Click to set the poster center; right-click to drop a marker."""

    def __init__(self, app: App) -> None:
        import tkintermapview
        _patch_tile_requests()
        super().__init__(app)
        self.app = app
        self.title("Pick the center – left-click: center · right-click: add marker")
        self.geometry("980x720")
        self.transient(app)

        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        self.search = tk.StringVar(value=f"{app.v['city'].get()}, {app.v['country'].get()}")
        e = ttk.Entry(top, textvariable=self.search, width=40)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self._go())
        ttk.Button(top, text="Search", command=self._go).pack(side="left", padx=4)
        self.style_var = tk.StringVar(value="OpenStreetMap")
        cb = ttk.Combobox(top, textvariable=self.style_var, values=list(TILE_SERVERS),
                          state="readonly", width=14)
        cb.pack(side="left", padx=4)
        ttk.Button(top, text="Use this center", command=self._use).pack(side="right")
        self.info = ttk.Label(top, text="")
        self.info.pack(side="left", padx=10)
        cb.bind("<<ComboboxSelected>>",
                lambda e: self.map.set_tile_server(TILE_SERVERS[self.style_var.get()]))

        self.map = tkintermapview.TkinterMapView(self, corner_radius=0)
        self.map.set_tile_server(TILE_SERVERS["OpenStreetMap"])
        self.map.pack(fill="both", expand=True)
        self.map.add_left_click_map_command(self._clicked)
        self.map.add_right_click_menu_command("Add marker here…", self._add_marker,
                                              pass_coords=True)
        self.center = None
        self.center_marker = None
        self.extent = None

        lat, lon = app.v["lat"].get().strip(), app.v["lon"].get().strip()
        try:
            from .geocode import parse_coordinate
            self._set_center(parse_coordinate(lat), parse_coordinate(lon), zoom=True)
        except Exception:
            self.after(200, self._go)

    def _go(self) -> None:
        try:
            ok = self.map.set_address(self.search.get())
            if ok:
                self.map.set_zoom(11)
        except Exception as e:
            self.info.configure(text=f"Search failed: {e}")

    def _clicked(self, coords) -> None:
        self._set_center(*coords)

    def _set_center(self, lat, lon, zoom=False) -> None:
        from .sources import M_PER_DEG, view_half_extents
        import math
        self.center = (lat, lon)
        if self.center_marker:
            self.center_marker.delete()
        self.center_marker = self.map.set_marker(lat, lon, text="center")
        if self.extent:
            self.extent.delete()
        try:
            r = parse_distance(self.app.v["distance_mi"].get(), bare="mi")
            w, h = float(self.app.v["width"].get()), float(self.app.v["height"].get())
            hx, hy = view_half_extents(r, w, h)
            dlat = hy / M_PER_DEG
            dlon = hx / (M_PER_DEG * math.cos(math.radians(lat)))
            self.extent = self.map.set_polygon(
                [(lat + dlat, lon - dlon), (lat + dlat, lon + dlon),
                 (lat - dlat, lon + dlon), (lat - dlat, lon - dlon)],
                outline_color="#d9480f", fill_color=None, border_width=2)
        except ValueError:
            pass
        self.info.configure(text=f"{lat:.5f}, {lon:.5f}  (orange box = poster area)")
        if zoom:
            self.map.set_position(lat, lon)
            self.map.set_zoom(11)

    def _add_marker(self, coords) -> None:
        lat, lon = coords
        label = simpledialog.askstring("Marker", "Label (optional):", parent=self) or ""
        icon = simpledialog.askstring("Marker", "Icon: pin, heart, star or dot", parent=self,
                                      initialvalue="pin") or "pin"
        icon = icon.strip().lower() if icon.strip().lower() in ("pin", "heart", "star",
                                                                 "dot") else "pin"
        self.app.add_marker_line(lat, lon, label.strip(), icon)
        self.map.set_marker(lat, lon, text=label or icon)

    def _use(self) -> None:
        if self.center:
            self.app.v["lat"].set(f"{self.center[0]:.6f}")
            self.app.v["lon"].set(f"{self.center[1]:.6f}")
        self.destroy()


def main() -> None:
    App().mainloop()
