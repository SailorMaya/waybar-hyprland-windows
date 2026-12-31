#!/usr/bin/env python3
"""Waybar dropdown: every open window, grouped by workspace. Click one to focus it.

Click the bar icon to open it under the mouse; click again, press Esc or move the
mouse away to close it. Middle-click a window in the list to close that window.
Needs Hyprland, gtk4-layer-shell and PyGObject (GTK 4).
"""
import json
import os
import signal
import subprocess
import sys

LAYER_SHELL_LIB = next((p for p in ("/usr/lib/libgtk4-layer-shell.so", "/usr/lib64/libgtk4-layer-shell.so",
                                     "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so",
                                     "/usr/lib/aarch64-linux-gnu/libgtk4-layer-shell.so")
                        if os.path.exists(p)), None)
if LAYER_SHELL_LIB and LAYER_SHELL_LIB not in os.environ.get("LD_PRELOAD", ""):
    # gtk4-layer-shell must be loaded before libwayland-client (required for Python)
    os.environ["LAYER_SHELL_ORIG_PRELOAD"] = os.environ.get("LD_PRELOAD", "")
    os.environ["LD_PRELOAD"] = (LAYER_SHELL_LIB + " " + os.environ.get("LD_PRELOAD", "")).strip()
    os.execv(sys.executable, [sys.executable] + sys.argv)
if "LAYER_SHELL_ORIG_PRELOAD" in os.environ:
    # Loaded at startup now. Don't pass it on to the programs this script starts (hyprctl & co.):
    # it would load GTK4 into each of them.
    _orig_preload = os.environ.pop("LAYER_SHELL_ORIG_PRELOAD")
    if _orig_preload:
        os.environ["LD_PRELOAD"] = _orig_preload
    else:
        os.environ.pop("LD_PRELOAD", None)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402
try:   # GLib 2.86+ moved DesktopAppInfo to GioUnix; the Gio name is deprecated
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix  # noqa: E402
    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ValueError, ImportError):
    DesktopAppInfo = Gio.DesktopAppInfo

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
PIDFILE = os.path.join(RUNTIME, "waybar-app-menu.pid")
WIDTH = 380
MAX_LIST_HEIGHT = 620
CLOSE_AFTER_LEAVE_MS = 1200
CLOSE_IF_UNTOUCHED_MS = 10000   # opened but the mouse never went into the menu

CSS = """
window.appmenu { background: transparent; }
.panel { background-color: rgb(27, 26, 38); border: 1px solid rgba(255, 255, 255, 0.15);
         border-radius: 14px; padding: 12px 10px 12px 10px; }
.title { font-weight: bold; margin: 0 6px 6px 6px; }
.ws { font-weight: bold; font-size: 0.85em; opacity: 0.55; margin: 8px 8px 2px 8px; }
.ws.current { opacity: 0.9; }
button.win { background-image: none; background-color: transparent; box-shadow: none; border: none;
             border-radius: 9px; padding: 5px 8px; margin: 0; }
button.win:hover { background-color: rgba(255, 255, 255, 0.09); }
button.win.focused { background-color: rgba(255, 105, 180, 0.22); }
button.win.focused:hover { background-color: rgba(255, 105, 180, 0.32); }
.app { font-weight: bold; }
.wtitle { opacity: 0.65; font-size: 0.9em; }
.empty { opacity: 0.6; margin: 6px; }
"""


def hypr(*args):
    return json.loads(subprocess.check_output(["hyprctl", *args, "-j"], text=True))


def dispatch(lua, legacy):
    """Run a Hyprland dispatcher. Hyprland 0.57+ (Lua config) takes `lua`;
    older versions don't understand it, so fall back to the classic syntax."""
    try:
        out = subprocess.run(["hyprctl", "dispatch", lua], capture_output=True, text=True).stdout.strip()
    except OSError:
        return
    if out != "ok":
        subprocess.run(["hyprctl", "dispatch", *legacy], capture_output=True)


# --------------------------------------------------------------- app icons + names
class Apps:
    """Find the .desktop entry for a window class, for its icon and nice name."""

    def __init__(self):
        self.by_key = {}
        for info in Gio.AppInfo.get_all():
            if not isinstance(info, DesktopAppInfo):
                continue
            keys = [(info.get_id() or "").removesuffix(".desktop"),
                    info.get_startup_wm_class() or "",
                    os.path.basename(info.get_executable() or "")]
            for k in keys:
                if k:
                    self.by_key.setdefault(k.lower(), info)
                    self.by_key.setdefault(k.lower().split(".")[-1], info)
        self.theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())

    def lookup(self, cls):
        c = (cls or "").lower()
        info = self.by_key.get(c) or self.by_key.get(c.split(".")[-1])
        name = info.get_name() if info else (cls or "Unknown")
        icon = info.get_icon() if info else None
        if icon is None:
            for cand in (cls, c, c.split(".")[-1], c.replace("steam_app_", "steam_icon_")):
                if cand and self.theme.has_icon(cand):
                    icon = Gio.ThemedIcon.new(cand)
                    break
        return name, icon or Gio.ThemedIcon.new("application-x-executable")


# --------------------------------------------------------------- single instance
def toggle_existing():
    """If the menu is already open, close it and exit (a second click closes)."""
    try:
        pid = int(open(PIDFILE).read().strip())
        # only a real app-menu.py: a pidfile left behind by a crash may point at a reused pid
        cmd = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
    except (OSError, ValueError):
        return
    if pid == os.getpid() or not any(a.endswith(b"app-menu.py") for a in cmd):
        return
    os.kill(pid, signal.SIGTERM)
    sys.exit(0)


def ws_sort_key(ws):
    wid, name = ws
    return (1 if name.startswith("special") else 0, wid if wid > 0 else 10_000 - wid, name)


class Menu(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.add_css_class("appmenu")
        self.leave_timer = None
        self.entered = False

        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "waybar-app-menu")
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.ON_DEMAND)
        LayerShell.set_anchor(self, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(self, LayerShell.Edge.LEFT, True)
        self.place_under_cursor()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("panel")
        box.set_size_request(WIDTH, -1)
        self.title = Gtk.Label(xalign=0)
        self.title.add_css_class("title")
        box.append(self.title)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=True, max_content_height=MAX_LIST_HEIGHT)
        scroll.set_child(self.list)
        box.append(scroll)
        self.set_child(box)
        self.fill()

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda c, k, *a: k == Gdk.KEY_Escape and self.close())
        self.add_controller(keys)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self.on_enter)
        motion.connect("leave", self.on_leave)
        self.add_controller(motion)
        GLib.timeout_add(CLOSE_IF_UNTOUCHED_MS, self.close_untouched)

    # position: under the mouse on the monitor that was clicked
    def place_under_cursor(self):
        try:
            cx, cy = (int(v) for v in subprocess.check_output(["hyprctl", "cursorpos"], text=True).split(","))
            monitors = hypr("monitors")
        except Exception:
            return
        for m in monitors:
            w, h = m["width"] / m["scale"], m["height"] / m["scale"]
            if m["transform"] % 2:
                w, h = h, w
            if m["x"] <= cx < m["x"] + w and m["y"] <= cy < m["y"] + h:
                for gm in Gdk.Display.get_default().get_monitors():
                    if gm.get_connector() == m["name"]:
                        LayerShell.set_monitor(self, gm)
                left = int(cx - m["x"] - WIDTH / 2)
                LayerShell.set_margin(self, LayerShell.Edge.LEFT, max(8, min(left, int(w) - WIDTH - 40)))
                LayerShell.set_margin(self, LayerShell.Edge.TOP, 6)
                return

    def fill(self):
        try:
            clients = hypr("clients")
            active = hypr("activewindow").get("address")
            monitors = {m["id"]: m for m in hypr("monitors")}
        except Exception as e:
            self.title.set_text(f"Couldn't ask Hyprland: {e}")
            return
        shown = {m["activeWorkspace"].get("name") for m in monitors.values()} | \
                {m.get("specialWorkspace", {}).get("name") for m in monitors.values()}
        clients = [c for c in clients if c.get("mapped", True) and c.get("workspace", {}).get("name")
                   and (c.get("class") or c.get("title"))]
        self.title.set_text(f"Open applications · {len(clients)}")
        if not clients:
            lab = Gtk.Label(label="No open windows", xalign=0)
            lab.add_css_class("empty")
            self.list.append(lab)
            return
        apps = Apps()
        groups = {}
        for c in clients:
            ws = c["workspace"]
            wid = ws.get("id")
            if not isinstance(wid, int):
                wid = int(ws["name"]) if str(ws["name"]).lstrip("-").isdigit() else -1
            groups.setdefault((wid, ws["name"]), []).append(c)
        for ws in sorted(groups, key=ws_sort_key):
            wid, wname = ws
            mon = monitors.get(groups[ws][0]["monitor"], {}).get("name", "")
            label = (wname.replace("special:", "") + " (hidden)") if wname.startswith("special") \
                else f"Workspace {wname}"
            head = Gtk.Label(label=f"{label}  ·  {mon}".upper() if mon else label.upper(), xalign=0)
            head.add_css_class("ws")
            if wname in shown:
                head.add_css_class("current")
            self.list.append(head)
            for c in sorted(groups[ws], key=lambda c: c.get("focusHistoryID", 99)):
                self.list.append(self.row(c, apps, c["address"] == active))

    def row(self, c, apps, focused):
        name, icon = apps.lookup(c.get("class") or c.get("initialClass"))
        btn = Gtk.Button()
        btn.add_css_class("win")
        if focused:
            btn.add_css_class("focused")
        line = Gtk.Box(spacing=10)
        img = Gtk.Image.new_from_gicon(icon)
        img.set_pixel_size(24)
        line.append(img)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        a = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        a.add_css_class("app")
        text.append(a)
        title = (c.get("title") or "").strip()
        if title and title.lower() != name.lower():
            t = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            t.add_css_class("wtitle")
            text.append(t)
        line.append(text)
        btn.set_child(line)
        btn.set_tooltip_text(f"{title or name}\n{c.get('class', '')}\n\nClick: go to it · Middle-click: close it")
        btn.connect("clicked", lambda *_: self.focus(c))
        middle = Gtk.GestureClick(button=2)
        middle.connect("released", lambda *_: self.close_window(c))
        btn.add_controller(middle)
        return btn

    def focus(self, c):
        # also switches workspace/monitor, and reveals a hidden scratchpad if needed
        dispatch(f'hl.dsp.focus({{ window = "address:{c["address"]}" }})',
                 ["focuswindow", f'address:{c["address"]}'])
        self.close()

    def close_window(self, c):
        dispatch(f'hl.dsp.window.close({{ window = "address:{c["address"]}" }})',
                 ["closewindow", f'address:{c["address"]}'])
        self.close()

    def close_untouched(self):
        if not self.entered:
            self.close()
        return False

    def on_enter(self, *_):
        self.entered = True
        if self.leave_timer:
            GLib.source_remove(self.leave_timer)
            self.leave_timer = None

    def on_leave(self, *_):
        if self.leave_timer:
            GLib.source_remove(self.leave_timer)
        self.leave_timer = GLib.timeout_add(CLOSE_AFTER_LEAVE_MS, lambda: self.close() or False)


def main():
    toggle_existing()
    open(PIDFILE, "w").write(str(os.getpid()))
    try:
        app = Gtk.Application(application_id=None)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)

        def activate(a):
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_USER + 10)
            try:
                Menu(a).present()
            except Exception:
                import traceback
                traceback.print_exc()
                a.quit()   # never leave an invisible, stuck menu behind
        app.connect("activate", activate)
        signal.signal(signal.SIGTERM, lambda *a: GLib.idle_add(app.quit))
        app.run([])
    finally:
        try:
            if open(PIDFILE).read().strip() == str(os.getpid()):
                os.unlink(PIDFILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()
