#!/usr/bin/env python3
"""
Dead Vector - Minimal GUI (Loop 2)
- Reuses core logic from deadvector.GameState
- Provides difficulty selection, event list, random event trigger, and d20 roll
"""

import argparse
import random
from typing import Dict, List, Optional, Tuple
from pathlib import Path
import io
import json
from PIL import Image

try:
    import PySimpleGUI as sg
except ImportError as e:
    raise SystemExit(
        "PySimpleGUI is not installed. Run: pip install -r requirements.txt"
    ) from e

try:
    from deadvector import GameState
except Exception as e:
    raise SystemExit(
        "Failed to import GameState from deadvector.py. Ensure the file exists and is error-free."
    ) from e


# ---------- Blueprint Config (Loop 3) ----------
GRAPH_W, GRAPH_H = 800, 500

# Normalized hotspots within the content bounding box (0..1 coordinates)
# Grid mapping: 3 columns x 3 rows; center only has middle (Jump Spine Chamber)
HOTSPOTS_NORM: Dict[str, Tuple[float, float, float, float]] = {
    "Bridge": (0.0, 2.0/3.0, 1.0/3.0, 1.0),
    "Living Quarters": (0.0, 1.0/3.0, 1.0/3.0, 2.0/3.0),
    "Cargo Hold": (0.0, 0.0, 1.0/3.0, 1.0/3.0),
    "Jump Spine Chamber": (1.0/3.0, 1.0/3.0, 2.0/3.0, 2.0/3.0),
    "Life Support": (2.0/3.0, 2.0/3.0, 1.0, 1.0),
    "Engine Bay": (2.0/3.0, 1.0/3.0, 1.0, 2.0/3.0),
    "Reactor Core": (2.0/3.0, 0.0, 1.0, 1.0/3.0),
}

# Optional Ship-Builder JSON layout (normalized 0..1 rectangles)
SHIP_JSON_PATH = Path("ships/default_ship.json")

# Palette and styling for programmatic ship rendering
PALETTE: Dict[str, str] = {
    "Bridge": "#DCEAFE",             # light slate/blue
    "Living Quarters": "#DCFCE7",    # light green
    "Cargo Hold": "#F1E3D3",         # light tan
    "Jump Spine Chamber": "#EDE9FE", # light purple
    "Life Support": "#CCFBF1",       # light teal
    "Engine Bay": "#E5E7EB",         # light grey
    "Reactor Core": "#FDE2E2"        # light red
}
OUTLINE_COLOR = "#0EA5E9"   # cyan outline
GRID_COLOR = "#94A3B8"      # slate grid
LABEL_COLOR = "#0F172A"     # very dark navy text
SHADOW_COLOR = "#FFFFFF"    # subtle light highlight behind text

def load_ship_layout_json(path: Path) -> Dict[str, Tuple[float, float, float, float]]:
    data = json.loads(Path(path).read_text())
    rooms = {}
    for room in data.get("rooms", []):
        name = room["name"]
        rect = room["rect"]
        if len(rect) != 4:
            continue
        rx1, ry1, rx2, ry2 = rect
        rooms[name] = (float(rx1), float(ry1), float(rx2), float(ry2))
    return rooms

def draw_ship_json(graph: "sg.Graph", regions_norm: Dict[str, Tuple[float, float, float, float]], bbox: Tuple[int, int, int, int]) -> None:
    # Decorative background grid and outer hull
    x1, y1, x2, y2 = bbox
    # Outer hull (Graph expects top-left and bottom-right)
    tl = (x1, y2)
    br = (x2, y1)
    graph.draw_rectangle(tl, br, line_color=OUTLINE_COLOR, line_width=4)
    # Grid lines (thirds)
    tx = x1 + (x2 - x1) // 3
    t2x = x1 + 2 * (x2 - x1) // 3
    ty = y1 + (y2 - y1) // 3
    t2y = y1 + 2 * (y2 - y1) // 3
    graph.draw_line((tx, y1), (tx, y2), color=GRID_COLOR, width=2)
    graph.draw_line((t2x, y1), (t2x, y2), color=GRID_COLOR, width=2)
    graph.draw_line((x1, ty), (x2, ty), color=GRID_COLOR, width=2)
    graph.draw_line((x1, t2y), (x2, t2y), color=GRID_COLOR, width=2)

    # Rooms
    for name, (rx1, ry1, rx2, ry2) in regions_norm.items():
        r_x1, r_y1 = norm_to_graph(rx1, ry1, bbox)
        r_x2, r_y2 = norm_to_graph(rx2, ry2, bbox)
        # Normalize to top-left / bottom-right for fill to render correctly
        top_left = (min(r_x1, r_x2), max(r_y1, r_y2))
        bottom_right = (max(r_x1, r_x2), min(r_y1, r_y2))
        fill = PALETTE.get(name, "#E5E7EB")
        graph.draw_rectangle(top_left, bottom_right, line_color=OUTLINE_COLOR, line_width=2, fill_color=fill)
        cx, cy = (r_x1 + r_x2) // 2, (r_y1 + r_y2) // 2
        # Text with simple highlight for readability
        graph.draw_text(name, (cx + 1, cy - 1), color=SHADOW_COLOR, font=("Helvetica", 16, "bold"))
        graph.draw_text(name, (cx, cy), color=LABEL_COLOR, font=("Helvetica", 16, "bold"))

def norm_to_graph(nx: float, ny: float, bbox: Tuple[int, int, int, int]) -> Tuple[int, int]:
    x1, y1, x2, y2 = bbox
    gx = int(x1 + nx * (x2 - x1))
    gy = int(y1 + ny * (y2 - y1))
    return gx, gy

def graph_to_norm(gx: int, gy: int, bbox: Tuple[int, int, int, int]) -> Tuple[float, float]:
    x1, y1, x2, y2 = bbox
    if x2 == x1 or y2 == y1:
        return -1.0, -1.0
    nx = (gx - x1) / (x2 - x1)
    ny = (gy - y1) / (y2 - y1)
    return nx, ny

# ---------- Helpers ----------

def format_event_label(event: Dict, idx: int) -> str:
    """Format an event for display in the listbox."""
    event_id = event.get("id", f"EVT-{idx:03d}")
    subsystem = event.get("subsystem", "Unknown")
    severity = event.get("severity", "Minor")
    return f"[{idx:02d}] {event_id} · {subsystem} · {severity}"


def build_event_labels(events: List[Dict]) -> List[str]:
    return [format_event_label(e, i) for i, e in enumerate(events)]


def parse_selected_index(label: str) -> Optional[int]:
    """Extract the numeric index from a label like: [03] ELEC-000 · ..."""
    try:
        if label.startswith("["):
            end = label.find("]")
            return int(label[1:end])
    except Exception:
        return None
    return None


def get_difficulty_hint(event: Dict, difficulty: str) -> str:
    diff = event.get("difficulty", {})
    return diff.get(difficulty, "No hint available for this difficulty.")


def safe_get_narration(event: Dict, outcome: str) -> str:
    narr = event.get("narration", {})
    return narr.get(outcome, f"(No narration provided for outcome: {outcome})")


def threshold_label(game: GameState) -> str:
    try:
        thr = game.get_success_threshold()
        return f"Threshold: {thr}+"
    except Exception:
        return "Threshold: ?"


def append_output(window: sg.Window, text: str, clear: bool = False) -> None:
    prev = "" if clear else window["-OUT-"].get()
    if prev and not prev.endswith("\n"):
        prev += "\n"
    window["-OUT-"].update(prev + text + "\n")


# ---------- GUI Application ----------

def make_layout(game: GameState, events: List[Dict]) -> List[List[sg.Element]]:
    difficulty_row = [
        sg.Text("Difficulty:"),
        sg.Combo(
            values=["easy", "medium", "hard"],
            default_value=game.difficulty,
            key="-DIFF-",
            readonly=True,
            enable_events=True,
            size=(12, 1),
        ),
        sg.Text(threshold_label(game), key="-THRESH-", pad=((12, 0), (0, 0))),
        sg.Push(),
        sg.Button("Load Events", key="-LOAD-"),
    ]

    left_panel = [
        [sg.Text("Events"), sg.Push(), sg.Text("Active Filter: None", key="-FILTER-")],
        [
            sg.Listbox(
                values=build_event_labels(events),
                size=(36, 18),
                key="-EVENT_LIST-",
                enable_events=True,
                font=("Consolas", 10),
            )
        ],
        [sg.Button("Random Event", key="-RANDOM-")],
        [sg.Button("Clear Filter", key="-CLEAR_FILTER-")],
    ]

    right_panel = [
        [sg.Text("Blueprint")],
        [
            sg.Graph(
                canvas_size=(GRAPH_W, GRAPH_H),
                graph_bottom_left=(0, 0),
                graph_top_right=(GRAPH_W, GRAPH_H),
                key="-GRAPH-",
                enable_events=True,
                background_color="#111827",
            )
        ],
        [
            sg.Button("Calibrate BBox", key="-CAL-"),
            sg.Button("Use Full Image", key="-CAL_RESET-"),
            sg.Text("BBox: full", key="-CAL_LABEL-"),
        ],
        [sg.HSeparator()],
        [sg.Text("Output")],
        [
            sg.Multiline(
                "",
                size=(64, 12),
                autoscroll=True,
                key="-OUT-",
                font=("Consolas", 11),
                disabled=True,
                write_only=True,
                expand_x=True,
                expand_y=True,
            )
        ],
    ]

    bottom_row = [
        sg.Button("Roll d20", key="-ROLL-", disabled=True),
        sg.Push(),
        sg.Button("Exit", key="-EXIT-", button_color=("white", "firebrick4")),
    ]

    layout = [
        difficulty_row,
        [
            sg.Column(left_panel, expand_y=True),
            sg.VSeparator(),
            sg.Column(right_panel, expand_x=True, expand_y=True),
        ],
        [sg.HSeparator()],
        bottom_row,
    ]
    return layout


def run_gui(theme: str = "DarkBlue3") -> None:
    sg.theme(theme)
    print("[GUI] Launching Dead Vector — Minimal GUI")
    print(f"[GUI] Theme={theme}")

    game = GameState()
    try:
        all_events = game.load_events()
        events = list(all_events)
    except Exception as e:
        sg.popup_error(f"Failed to load events: {e}")
        all_events = []
        events = []

    window = sg.Window(
        "Dead Vector — Minimal GUI (Loop 2)",
        make_layout(game, events),
        resizable=True,
        finalize=True,
    )

    # Determine ship layout source (JSON builder preferred; fallback to image)
    ship_mode = "image"
    regions_norm: Dict[str, Tuple[float, float, float, float]] = dict(HOTSPOTS_NORM)

    if SHIP_JSON_PATH.exists():
        try:
            regions_norm = load_ship_layout_json(SHIP_JSON_PATH)
            if regions_norm:
                ship_mode = "json"
                append_output(window, f"Ship layout loaded from {SHIP_JSON_PATH}")
            else:
                append_output(window, f"No rooms found in {SHIP_JSON_PATH}, falling back to image.")
        except Exception as e:
            append_output(window, f"Failed to load {SHIP_JSON_PATH}: {e}. Falling back to image.")

    # Draw ship (JSON or Image)
    try:
        if ship_mode == "json":
            draw_ship_json(window["-GRAPH-"], regions_norm, (0, 0, GRAPH_W, GRAPH_H))
            # Disable calibration (only relevant for image mode)
            try:
                window["-CAL-"].update(disabled=True)
                window["-CAL_RESET-"].update(disabled=True)
                window["-CAL_LABEL-"].update("BBox: N/A (JSON layout)")
            except Exception:
                pass
        else:
            image_path = Path("test_ship.png")
            if image_path.exists():
                img = Image.open(image_path).convert("RGBA")
                orig_w, orig_h = img.size
                img = img.resize((GRAPH_W, GRAPH_H), Image.LANCZOS)
                bio = io.BytesIO()
                img.save(bio, format="PNG")
                window["-GRAPH-"].draw_image(data=bio.getvalue(), location=(0, GRAPH_H))
                append_output(window, f"Blueprint loaded: {image_path} (scaled {orig_w}x{orig_h} -> {GRAPH_W}x{GRAPH_H})")
            else:
                append_output(window, "Blueprint image not found: test_ship.png")
    except Exception as e:
        append_output(window, f"Failed to draw ship view: {e}")

    active_filter: Optional[str] = None
    highlight_handle: Optional[int] = None
    # Calibration state: content bounding box within the image (defaults to full image)
    cal_bbox: Tuple[int, int, int, int] = (0, 0, GRAPH_W, GRAPH_H)
    calibrating_step: int = 0  # 0=off, 1=awaiting top-left, 2=awaiting bottom-right
    cal_pts: List[Tuple[int, int]] = []
    bbox_handle: Optional[int] = None

    current_event: Optional[Dict] = None

    def refresh_events_list() -> None:
        window["-EVENT_LIST-"].update(values=build_event_labels(events))

    def find_subsystem_by_point(x: int, y: int) -> Optional[str]:
        nx, ny = graph_to_norm(x, y, cal_bbox)
        if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
            return None
        for name, (rx1, ry1, rx2, ry2) in regions_norm.items():
            if rx1 <= nx <= rx2 and ry1 <= ny <= ry2:
                return name
        return None

    def set_filter(sub: Optional[str]) -> None:
        nonlocal active_filter, events, highlight_handle
        active_filter = sub
        label = f"Active Filter: {sub}" if sub else "Active Filter: None"
        window["-FILTER-"].update(label)
        if sub:
            events = [ev for ev in all_events if ev.get("subsystem") == sub]
        else:
            events = list(all_events)
        refresh_events_list()
        # Draw/update highlight using normalized rect -> graph coords within cal_bbox
        try:
            g = window["-GRAPH-"]
            if highlight_handle:
                g.delete_figure(highlight_handle)
                highlight_handle = None
            if sub and sub in regions_norm:
                (rx1, ry1, rx2, ry2) = regions_norm[sub]
                x1, y1 = norm_to_graph(rx1, ry1, cal_bbox)
                x2, y2 = norm_to_graph(rx2, ry2, cal_bbox)
                highlight_handle = g.draw_rectangle((x1, y1), (x2, y2), line_color="yellow", line_width=2)
        except Exception:
            pass

    def set_current_event(ev: Dict, source: str) -> None:
        nonlocal current_event
        current_event = ev
        window["-ROLL-"].update(disabled=False)
        # Show intro + hint
        opening = ev.get("ai_opening", "(No AI opening provided.)")
        hint = get_difficulty_hint(ev, game.difficulty)
        append_output(
            window,
            f"[{source}] {ev.get('id', 'EVT')} · {ev.get('subsystem', 'Unknown')} · {ev.get('severity', 'Minor')}",
            clear=False,
        )
        append_output(window, f"AI: {opening}")
        append_output(window, f"Hint ({game.difficulty}): {hint}")

    # Initial status
    append_output(window, f"Loaded {len(events)} event(s).", clear=True)
    window["-THRESH-"].update(threshold_label(game))

    # Event loop
    while True:
        event, values = window.read()
        if event in (sg.WINDOW_CLOSED, "-EXIT-"):
            break

        if event == "-DIFF-":
            game.difficulty = values["-DIFF-"]
            window["-THRESH-"].update(threshold_label(game))
            # If we have an active event, refresh the hint line
            if current_event:
                hint = get_difficulty_hint(current_event, game.difficulty)
                append_output(window, f"Difficulty set to {game.difficulty} — {threshold_label(game)}")
                append_output(window, f"Updated Hint: {hint}")

        elif event == "-LOAD-":
            try:
                all_events = game.load_events()
                # Reapply filter if active
                if active_filter:
                    events = [ev for ev in all_events if ev.get("subsystem") == active_filter]
                else:
                    events = list(all_events)
                refresh_events_list()
                append_output(window, f"Reloaded {len(events)} event(s){' (filtered)' if active_filter else ''}.")
            except Exception as e:
                sg.popup_error(f"Failed to load events: {e}")

        elif event == "-CAL-":
            calibrating_step = 1
            cal_pts.clear()
            append_output(window, "Calibration: click top-left of the outer hull border.")
            window["-CAL_LABEL-"].update("BBox: awaiting top-left")

        elif event == "-CAL_RESET-":
            cal_bbox = (0, 0, GRAPH_W, GRAPH_H)
            # Remove existing bbox overlay if any
            if bbox_handle:
                try:
                    window["-GRAPH-"].delete_figure(bbox_handle)
                except Exception:
                    pass
            window["-CAL_LABEL-"].update("BBox: full")
            append_output(window, "Calibration reset to full image.")
            if active_filter:
                set_filter(active_filter)

        elif event == "-GRAPH-":
            coords = values.get("-GRAPH-")
            if isinstance(coords, tuple):
                x, y = int(coords[0]), int(coords[1])
                append_output(window, f"Click: ({x},{y})")
                if calibrating_step == 1:
                    cal_pts[:] = [(x, y)]
                    calibrating_step = 2
                    window["-CAL_LABEL-"].update("BBox: awaiting bottom-right")
                    append_output(window, "Calibration: now click bottom-right of the outer hull border.")
                elif calibrating_step == 2:
                    cal_pts.append((x, y))
                    x1, y1 = cal_pts[0]
                    x2, y2 = cal_pts[1]
                    # Normalize to min/max ordering
                    cal_bbox = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                    # Draw/refresh bbox rectangle
                    try:
                        g = window["-GRAPH-"]
                        if bbox_handle:
                            g.delete_figure(bbox_handle)
                        bx1, by1, bx2, by2 = cal_bbox
                        bbox_handle = g.draw_rectangle((bx1, by1), (bx2, by2), line_color="red", line_width=2)
                    except Exception:
                        pass
                    window["-CAL_LABEL-"].update(f"BBox: ({cal_bbox[0]},{cal_bbox[1]})→({cal_bbox[2]},{cal_bbox[3]})")
                    append_output(window, f"Calibration complete. BBox set to {cal_bbox}.")
                    calibrating_step = 0
                    # Redraw any active filter highlight using the new bbox
                    if active_filter:
                        set_filter(active_filter)
                else:
                    sub = find_subsystem_by_point(x, y)
                    if sub:
                        set_filter(sub)
                        append_output(window, f"Filter set to subsystem: {sub}")
                    else:
                        append_output(window, "No subsystem at clicked location.")

        elif event == "-EVENT_LIST-":
            sel = values.get("-EVENT_LIST-") or []
            if not sel:
                continue
            idx = parse_selected_index(sel[0])
            if idx is None or idx < 0 or idx >= len(events):
                continue
            set_current_event(events[idx], source="Selected")

        elif event == "-RANDOM-":
            if not events:
                sg.popup("No events available. Check the filter or click 'Load Events'.")
                continue
            ev = game.select_random_event(events)
            set_current_event(ev, source="Random")

        elif event == "-CLEAR_FILTER-":
            set_filter(None)
            append_output(window, "Filter cleared.")

        elif event == "-ROLL-":
            if not current_event:
                sg.popup("Select or generate an event first.")
                continue
            roll = random.randint(1, 20)
            outcome = game.resolve_outcome(roll)
            narration = safe_get_narration(current_event, outcome)

            append_output(window, f"You rolled: {roll}")
            append_output(window, f"Outcome: {outcome.replace('_', ' ').title()}")
            append_output(window, narration)

            follow_up = current_event.get("follow_up")
            if follow_up:
                append_output(window, f"Follow-up: {follow_up}")

    window.close()


# ---------- CLI Entry ----------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Dead Vector — Minimal GUI (Loop 2)"
    )
    parser.add_argument(
        "--theme",
        default="DarkBlue3",
        help="PySimpleGUI theme (default: DarkBlue3). Try: SystemDefault, Dark, LightGrey6, Reddit, DarkBlue14, etc.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_gui(theme=args.theme)


if __name__ == "__main__":
    main()