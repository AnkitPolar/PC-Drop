import concurrent.futures
import ctypes
import ctypes.wintypes
import http.client
import io
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import tkinter as tk
from tkinter import filedialog, messagebox
import queue as pyqueue

try:
    import customtkinter as ctk
    HAS_CTK = True
except ImportError:
    HAS_CTK = False

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_TK_DND = True
except ImportError:
    HAS_TK_DND = False

try:
    import qrcode
    from PIL import Image
    HAS_QR = True
except ImportError:
    HAS_QR = False

HOST = "0.0.0.0"
PORT = 8000
DISCOVERY_PORT = 53318
CHUNK_SIZE = 16 * 1024 * 1024
STREAM_BUF = 262144  # 256 KB slices for continuous progress updates
CONCURRENCY = 6
ALLOW_ALL_DRIVES = True

DEVICE_ID = str(uuid.uuid4())[:8]
DEVICE_NAME = socket.gethostname()
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".pc_drop_config.json")

# True Pitch-Black Dark Palette
C_BG = "#09090b"
C_SIDEBAR = "#0e0e11"
C_CARD = "#141418"
C_CARD_ALT = "#1c1c22"
C_BORDER = "#24242c"
C_HOVER = "#27272f"
C_SCROLL = "#27272f"
C_SCROLL_HOV = "#3f3f46"
C_ACCENT = "#6366f1"
C_ACCENT_HOV = "#4f46e5"
C_SKY = "#38bdf8"
C_GREEN = "#10b981"
C_GREEN_HOV = "#059669"
C_RED = "#f87171"
C_RED_HOV = "#2a1419"
C_TEXT = "#f4f4f5"
C_MUTED = "#a1a1aa"
C_DIM = "#71717a"

_CACHED_ICON_PNG = None
_CACHED_ICON_ICO = None

net_cache_lock = threading.Lock()
net_cache = {"ip": "127.0.0.1", "network": "Local Wi-Fi"}


def sanitize_rel_path(raw_path):
    """Normalizes a relative path (preserving subfolders) and blocks path traversal."""
    if not raw_path:
        return "upload.bin"
    cleaned = str(raw_path).replace("\\", "/").strip("/")
    parts = [p for p in cleaned.split("/") if p and p not in (".", "..")]
    if not parts:
        return "upload.bin"
    # Strip Windows drive letters or invalid filename chars from each segment
    safe_parts = []
    for seg in parts:
        seg = re.sub(r'[<>:"|?*\x00-\x1f]', "_", seg).strip()
        if seg and seg not in (".", ".."):
            safe_parts.append(seg)
    return "/".join(safe_parts) if safe_parts else "upload.bin"


def rel_to_os_path(base_dir, rel_path):
    safe_rel = sanitize_rel_path(rel_path)
    target = os.path.abspath(os.path.join(base_dir, *safe_rel.split("/")))
    base_abs = os.path.abspath(base_dir)
    if os.path.commonpath([base_abs, target]) != base_abs:
        return os.path.join(base_abs, os.path.basename(safe_rel))
    return target


def expand_paths_to_entries(paths):
    """Expands a list of file and/or folder paths into [{'abs': ..., 'rel': ..., 'size': ...}]."""
    entries = []
    seen_rel = set()
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        p = os.path.abspath(p)
        if os.path.isfile(p):
            rel = sanitize_rel_path(os.path.basename(p))
            if rel not in seen_rel:
                seen_rel.add(rel)
                entries.append({"abs": p, "rel": rel, "size": os.path.getsize(p)})
        elif os.path.isdir(p):
            root_name = os.path.basename(p.rstrip("\\/")) or "Folder"
            for dirpath, _, filenames in os.walk(p):
                for fn in filenames:
                    full = os.path.join(dirpath, fn)
                    if not os.path.isfile(full):
                        continue
                    sub_rel = os.path.relpath(full, p)
                    rel = sanitize_rel_path(f"{root_name}/{sub_rel}")
                    if rel not in seen_rel:
                        seen_rel.add(rel)
                        entries.append({"abs": full, "rel": rel, "size": os.path.getsize(full)})
    return entries


def get_icon_path():
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "icon.ico"))
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "icon.ico"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico"))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def get_web_icon_png():
    global _CACHED_ICON_PNG
    if _CACHED_ICON_PNG is not None:
        return _CACHED_ICON_PNG
    ico = get_icon_path()
    if ico and HAS_QR:
        try:
            with Image.open(ico) as im:
                im = im.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                _CACHED_ICON_PNG = buf.getvalue()
                return _CACHED_ICON_PNG
        except Exception:
            pass
    return None


def get_web_icon_ico():
    global _CACHED_ICON_ICO
    if _CACHED_ICON_ICO is not None:
        return _CACHED_ICON_ICO
    ico = get_icon_path()
    if ico:
        try:
            with open(ico, "rb") as f:
                _CACHED_ICON_ICO = f.read()
                return _CACHED_ICON_ICO
        except Exception:
            pass
    return None


def set_windows_app_id():
    if platform.system() == "Windows":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AnkitPolar.PCDrop.App.1")
        except Exception:
            pass


def apply_dark_titlebar(window):
    if platform.system() != "Windows":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        val = ctypes.c_int(2)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
        color = ctypes.c_int(0x001C1311)  # #09090b in 0x00BBGGRR
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))
    except Exception:
        pass


def apply_dark_titlebar(window):
    if platform.system() != "Windows":
        return
    try:
        window.update_idletasks()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetParent.argtypes = [ctypes.wintypes.HWND]
        user32.GetParent.restype = ctypes.wintypes.HWND

        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.wintypes.DWORD,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        dark_flag = ctypes.c_int(1)  # Win32 TRUE
        for attr in (20, 19):
            dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(dark_flag), ctypes.sizeof(dark_flag))
        caption_color = ctypes.c_int(0x000B0909)  # #09090b in 0x00BBGGRR
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_color), ctypes.sizeof(caption_color))
    except Exception:
        pass


def apply_window_branding(window):
    if platform.system() == "Windows":
        apply_dark_titlebar(window)
        window.after(150, lambda: window.winfo_exists() and apply_dark_titlebar(window))
        ico = get_icon_path()
        if ico:
            def _set_icon():
                try:
                    if window.winfo_exists():
                        window.iconbitmap(ico)
                except Exception:
                    pass
            _set_icon()
            window.after(60, _set_icon)
            window.after(260, _set_icon)
    else:
        png_bytes = get_web_icon_png()
        if png_bytes:
            def _set_unix_icon():
                try:
                    if not window.winfo_exists():
                        return
                    try:
                        from PIL import ImageTk
                        im = Image.open(io.BytesIO(png_bytes)).resize((64, 64), Image.Resampling.LANCZOS)
                        photo = ImageTk.PhotoImage(im, master=window)
                    except Exception:
                        photo = tk.PhotoImage(data=png_bytes, master=window)
                    window._pc_drop_icon = photo
                    window.iconphoto(False, photo)
                except Exception:
                    pass
            _set_unix_icon()
            window.after(260, _set_unix_icon)


def enable_native_windows_drop(window, on_drop_callback):
    """Crash-safe Win32 WM_DROPFILES hook (strict 64-bit ctypes + queue handoff to Tk main thread)."""
    if platform.system() != "Windows":
        return
    try:
        window.update_idletasks()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        user32.GetParent.argtypes = [ctypes.wintypes.HWND]
        user32.GetParent.restype = ctypes.wintypes.HWND

        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        if not hwnd:
            return

        GWL_WNDPROC = -4
        WM_DROPFILES = 0x0233
        WM_NCDESTROY = 0x0082
        LONG_PTR = ctypes.c_ssize_t

        if ctypes.sizeof(ctypes.c_void_p) == 8:
            set_wndproc = user32.SetWindowLongPtrW
        else:
            set_wndproc = user32.SetWindowLongW

        set_wndproc.argtypes = [ctypes.wintypes.HWND, ctypes.c_int, LONG_PTR]
        set_wndproc.restype = LONG_PTR

        call_wndproc = user32.CallWindowProcW
        call_wndproc.argtypes = [LONG_PTR, ctypes.wintypes.HWND, ctypes.wintypes.UINT, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
        call_wndproc.restype = LONG_PTR

        def_wndproc = user32.DefWindowProcW
        def_wndproc.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.UINT, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
        def_wndproc.restype = LONG_PTR

        shell32.DragAcceptFiles.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.BOOL]
        shell32.DragAcceptFiles.restype = None
        shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, ctypes.wintypes.UINT, ctypes.c_wchar_p, ctypes.wintypes.UINT]
        shell32.DragQueryFileW.restype = ctypes.wintypes.UINT
        shell32.DragFinish.argtypes = [ctypes.c_void_p]
        shell32.DragFinish.restype = None

        WNDPROC = ctypes.WINFUNCTYPE(
            LONG_PTR,
            ctypes.wintypes.HWND,
            ctypes.wintypes.UINT,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
        )

        drop_q = pyqueue.Queue()
        old_proc = [0]

        def _wndproc(h, msg, wparam, lparam):
            if msg == WM_DROPFILES:
                hdrop = ctypes.c_void_p(wparam)
                try:
                    count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
                    dropped = []
                    for i in range(count):
                        length = shell32.DragQueryFileW(hdrop, i, None, 0)
                        if length > 0:
                            buf = ctypes.create_unicode_buffer(length + 1)
                            shell32.DragQueryFileW(hdrop, i, buf, length + 1)
                            if buf.value:
                                dropped.append(buf.value)
                    if dropped:
                        drop_q.put(dropped)
                finally:
                    shell32.DragFinish(hdrop)
                return 0

            if msg == WM_NCDESTROY and old_proc[0]:
                prev = old_proc[0]
                old_proc[0] = 0
                set_wndproc(h, GWL_WNDPROC, prev)
                return call_wndproc(prev, h, msg, wparam, lparam)

            if old_proc[0]:
                return call_wndproc(old_proc[0], h, msg, wparam, lparam)
            return def_wndproc(h, msg, wparam, lparam)

        cb = WNDPROC(_wndproc)
        window._win_drop_cb = cb  # keep alive
        old_proc[0] = set_wndproc(hwnd, GWL_WNDPROC, ctypes.cast(cb, ctypes.c_void_p).value)
        shell32.DragAcceptFiles(hwnd, True)

        def _poll_drops():
            try:
                while True:
                    paths = drop_q.get_nowait()
                    if paths:
                        on_drop_callback(paths)
            except pyqueue.Empty:
                pass
            try:
                if window.winfo_exists():
                    window.after(80, _poll_drops)
            except Exception:
                pass

        window.after(80, _poll_drops)
    except Exception:
        pass


def load_upload_dir():
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f).get("upload_dir")
            if saved and os.path.isdir(saved):
                return saved
        except Exception:
            pass
    if platform.system() == "Windows" and os.path.isdir(r"E:\Movies"):
        return r"E:\Movies"
    fallback = os.path.join(os.path.expanduser("~"), "Downloads", "PC Drop")
    try:
        os.makedirs(fallback, exist_ok=True)
        return fallback
    except Exception:
        return os.path.expanduser("~")


def save_upload_dir_config(path):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"upload_dir": path}, f)
    except Exception:
        pass


UPLOAD_DIR = load_upload_dir()

file_locks = {}
file_start_times = {}
meta_cache = {}
locks_guard = threading.Lock()

transfer_sessions = {}
sessions_guard = threading.Lock()

web_clients = {}
web_clients_guard = threading.Lock()

outgoing_pushes = {}
pushes_guard = threading.Lock()

# Phone-to-Phone in-memory chunk relay sessions (zero PC disk writes)
phone_relays = {}
relays_guard = threading.Lock()

nearby_peers = {}
peers_guard = threading.Lock()

ui_state_lock = threading.Lock()
ui_pending_state = {
    "transfer_id": None,
    "header_text": None,
    "overall_pct": None,
    "state": "idle",
    "file_updates": {},
}

transfer_ui_hooks = {}
approval_prompt_callback = None
folder_change_listeners = []


def short_path(path, max_len=40):
    if len(path) <= max_len:
        return path
    keep = (max_len - 3) // 2
    return path[:keep] + "..." + path[-keep:]


def set_default_save_dir(new_dir):
    global UPLOAD_DIR
    if not new_dir or not os.path.isdir(new_dir):
        return False
    UPLOAD_DIR = os.path.abspath(new_dir)
    save_upload_dir_config(UPLOAD_DIR)
    for cb in list(folder_change_listeners):
        try:
            cb(UPLOAD_DIR)
        except Exception:
            try:
                folder_change_listeners.remove(cb)
            except ValueError:
                pass
    return True


def _probe_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def _probe_network_name(current_ip):
    system = platform.system()
    try:
        if system == "Windows":
            out = subprocess.check_output(
                ["netsh", "wlan", "show", "interfaces"],
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=3,
            ).decode("utf-8", errors="ignore")
            m = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.MULTILINE)
            if m and m.group(1).strip():
                return m.group(1).strip()
            if current_ip.startswith("192.168.137."):
                return "Mobile Hotspot"
            return "Local Network"
        elif system == "Darwin":
            out = subprocess.check_output(
                ["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-I"],
                stderr=subprocess.DEVNULL,
                timeout=3,
            ).decode("utf-8", errors="ignore")
            m = re.search(r"\s*SSID:\s*(.+)$", out, re.MULTILINE)
            if m:
                return m.group(1).strip()
        elif system == "Linux":
            if shutil.which("nmcli"):
                out = subprocess.check_output(
                    ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"],
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                ).decode("utf-8", errors="ignore")
                for line in out.splitlines():
                    if line.startswith("yes:"):
                        ssid = line.split(":", 1)[1].strip()
                        if ssid:
                            return ssid
            if shutil.which("iwgetid"):
                out = subprocess.check_output(["iwgetid", "-r"], stderr=subprocess.DEVNULL, timeout=3).decode().strip()
                if out:
                    return out
    except Exception:
        pass
    return "Local Wi-Fi"


def start_network_monitor():
    ip0 = _probe_local_ip()
    net0 = _probe_network_name(ip0)
    with net_cache_lock:
        net_cache["ip"] = ip0
        net_cache["network"] = net0

    def _loop():
        while True:
            time.sleep(5.0)
            ip = _probe_local_ip()
            net = _probe_network_name(ip)
            with net_cache_lock:
                net_cache["ip"] = ip
                net_cache["network"] = net

    threading.Thread(target=_loop, daemon=True).start()


def get_local_ip():
    with net_cache_lock:
        return net_cache["ip"]


def get_connected_network_name():
    with net_cache_lock:
        return net_cache["network"]


def get_available_drives():
    if platform.system() == "Windows":
        if hasattr(os, "listdrives"):
            try:
                drives = sorted(os.listdrives())
                if drives:
                    return drives
            except Exception:
                pass
        return [f"{chr(c)}:\\" for c in range(65, 91) if os.path.exists(f"{chr(c)}:\\")]

    drives = ["/"]
    user = os.environ.get("USER") or os.path.basename(os.path.expanduser("~"))
    for base in (f"/media/{user}", f"/run/media/{user}", "/mnt"):
        if os.path.isdir(base):
            try:
                for entry in sorted(os.scandir(base), key=lambda e: e.name.lower()):
                    if entry.is_dir(follow_symlinks=False) and os.path.ismount(entry.path):
                        drives.append(entry.path)
            except OSError:
                pass
    return drives


def get_quick_locations():
    home = os.path.expanduser("~")
    candidates = [
        ("Save Folder", os.path.abspath(UPLOAD_DIR)),
        ("Desktop", os.path.join(home, "Desktop")),
        ("Downloads", os.path.join(home, "Downloads")),
        ("Documents", os.path.join(home, "Documents")),
        ("Videos", os.path.join(home, "Videos")),
    ]
    seen = set()
    result = []
    for label, path in candidates:
        norm = os.path.normpath(path)
        if os.path.isdir(norm) and norm.lower() not in seen:
            seen.add(norm.lower())
            result.append({"label": label, "path": norm})
    return result


def is_within_upload_dir(target_path):
    try:
        base = os.path.abspath(UPLOAD_DIR)
        real = os.path.abspath(target_path)
        return os.path.commonpath([base, real]) == base
    except ValueError:
        return False


def is_mobile_ua(user_agent):
    ua = (user_agent or "").lower()
    return any(k in ua for k in ("android", "iphone", "ipad", "mobile"))


def parse_device_name(user_agent, client_ip, explicit_name=None):
    if explicit_name and str(explicit_name).strip():
        return f"{str(explicit_name).strip()} ({client_ip})"
    if not user_agent:
        return f"Device ({client_ip})"
    m_android = re.search(r"Android[^;]*;\s*([^;)]+?)(?:\s+Build/|\))", user_agent)
    if m_android:
        model = m_android.group(1).strip()
        if model and model.lower() != "k":
            return f"{model} ({client_ip})"
        return f"Android Phone ({client_ip})"
    if "iPhone" in user_agent:
        return f"iPhone ({client_ip})"
    if "iPad" in user_agent:
        return f"iPad ({client_ip})"
    if "Windows" in user_agent:
        return f"Windows Browser ({client_ip})"
    if "Macintosh" in user_agent:
        return f"Mac Browser ({client_ip})"
    if "Linux" in user_agent:
        return f"Linux Browser ({client_ip})"
    return f"Device ({client_ip})"


def format_size(num_bytes):
    if num_bytes <= 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024 or unit == "TB":
            return f"{val:.1f} {unit}"
        val /= 1024.0


def get_session_dir(session_id):
    if session_id:
        with sessions_guard:
            sess = transfer_sessions.get(session_id)
            if sess and sess.get("dest_dir"):
                return sess["dest_dir"]
    return UPLOAD_DIR


def get_file_lock(file_key):
    with locks_guard:
        if file_key not in file_locks:
            file_locks[file_key] = threading.Lock()
        return file_locks[file_key]


def get_meta_path(target_dir, safe_rel):
    return rel_to_os_path(target_dir, safe_rel) + ".meta.json"


def load_meta(target_dir, safe_rel, total):
    key = rel_to_os_path(target_dir, safe_rel)
    if key in meta_cache and meta_cache[key].get("total") == total:
        return meta_cache[key]
    meta_path = get_meta_path(target_dir, safe_rel)
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("total") == total:
                meta_cache[key] = data
                return data
        except Exception:
            pass
    data = {"total": total, "chunks": {}}
    meta_cache[key] = data
    return data


def save_meta(target_dir, safe_rel, meta):
    key = rel_to_os_path(target_dir, safe_rel)
    meta_cache[key] = meta
    meta_path = get_meta_path(target_dir, safe_rel)
    os.makedirs(os.path.dirname(meta_path), exist_ok=True)
    tmp_path = meta_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(meta, f)
    os.replace(tmp_path, meta_path)


def cleanup_single_file_partial(target_dir, safe_rel):
    if not safe_rel:
        return
    file_key = rel_to_os_path(target_dir, safe_rel)
    lock = get_file_lock(file_key)
    with lock:
        for p in (file_key + ".part", file_key + ".meta.json"):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        meta_cache.pop(file_key, None)
        file_start_times.pop(file_key, None)


def cleanup_session_partials(session_id):
    with sessions_guard:
        sess = transfer_sessions.get(session_id)
        if not sess:
            return
        target_dir = sess.get("dest_dir", UPLOAD_DIR)
        files = list(sess.get("files", []))
    for f in files:
        if f.get("status") != "Done":
            cleanup_single_file_partial(target_dir, sanitize_rel_path(f.get("name", "")))


def _sess_file_progress_bytes(sess, f_entry):
    if f_entry["status"] == "Cancelled":
        return 0
    if f_entry["status"] == "Done":
        return f_entry["size"]
    inflight_map = sess.get("in_flight", {}).get(f_entry["name"], {})
    inflight_sum = sum(inflight_map.values())
    return min(f_entry["size"], f_entry["received"] + inflight_sum)


def cancel_incoming_single_file(session_id, raw_rel_name):
    safe_rel = sanitize_rel_path(raw_rel_name)
    with sessions_guard:
        sess = transfer_sessions.get(session_id)
        if not sess:
            return
        target_dir = sess.get("dest_dir", UPLOAD_DIR)
        sess.setdefault("cancelled_files", set()).add(safe_rel)
        sess.get("in_flight", {}).pop(safe_rel, None)
        for f in sess["files"]:
            if f["name"] == safe_rel and f["status"] != "Done":
                f["status"] = "Cancelled"
                f["received"] = 0

        active_files = [f for f in sess["files"] if f["status"] != "Cancelled"]
        done_files = [f for f in sess["files"] if f["status"] == "Done"]
        all_finished = all(f["status"] in ("Done", "Cancelled") for f in sess["files"])
        dev = sess["device"]
        tot_active_bytes = sum(f["size"] for f in active_files)
        tot_rec_bytes = sum(_sess_file_progress_bytes(sess, f) for f in active_files)
        overall_pct = min(1.0, tot_rec_bytes / tot_active_bytes) if tot_active_bytes > 0 else (1.0 if done_files else 0.0)
        if all_finished and not done_files:
            sess["status"] = "cancelled"

    cleanup_single_file_partial(target_dir, safe_rel)

    if all_finished:
        if done_files:
            ui_update_transfer(
                session_id,
                f"Saved {len(done_files)} file(s) from {dev} ({len(sess['files']) - len(done_files)} cancelled)",
                1.0,
                {safe_rel: (0.0, "Cancelled")},
                state="done",
            )
        else:
            ui_update_transfer(
                session_id,
                f"Cancelled transfer from {dev}",
                0.0,
                {safe_rel: (0.0, "Cancelled")},
                state="cancelled",
            )
    else:
        ui_update_transfer(
            session_id,
            f"Receiving from {dev} ({int(overall_pct * 100)}%)",
            overall_pct,
            {safe_rel: (0.0, "Cancelled")},
            state="active",
        )


def ui_start_transfer(transfer_id, title, files_list, cancel_all_fn, cancel_file_fn=None):
    with ui_state_lock:
        ui_pending_state["transfer_id"] = transfer_id
        ui_pending_state["header_text"] = title
        ui_pending_state["overall_pct"] = 0.0
        ui_pending_state["state"] = "active"
        ui_pending_state["file_updates"] = {}
    fn = transfer_ui_hooks.get("start")
    if callable(fn):
        try:
            fn(transfer_id, title, files_list, cancel_all_fn, cancel_file_fn)
        except Exception:
            pass


def ui_update_transfer(transfer_id, header_text, overall_pct, file_updates=None, state="active"):
    with ui_state_lock:
        if ui_pending_state["transfer_id"] != transfer_id:
            return
        ui_pending_state["header_text"] = header_text
        if overall_pct is not None:
            ui_pending_state["overall_pct"] = max(0.0, min(1.0, float(overall_pct)))
        ui_pending_state["state"] = state
        if file_updates:
            for k, v in file_updates.items():
                ui_pending_state["file_updates"][str(k)] = v


def send_pc_notification(title, message):
    def _notify():
        system = platform.system()
        if system == "Windows":
            try:
                safe_title = title.replace("'", "")
                safe_msg = message.replace("'", "")
                ps_script = (
                    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                    "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                    "$textNodes = $template.GetElementsByTagName('text');"
                    f"$textNodes.Item(0).AppendChild($template.CreateTextNode('{safe_title}')) > $null;"
                    f"$textNodes.Item(1).AppendChild($template.CreateTextNode('{safe_msg}')) > $null;"
                    "$toast = [Windows.UI.Notifications.ToastNotification]::new($template);"
                    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('PC Drop').Show($toast);"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    timeout=5,
                )
            except Exception:
                pass
        elif system == "Linux" and shutil.which("notify-send"):
            try:
                cmd = ["notify-send", "-a", "PC Drop"]
                png_bytes = get_web_icon_png()
                if png_bytes:
                    cache_dir = os.path.join(os.path.expanduser("~"), ".cache")
                    os.makedirs(cache_dir, exist_ok=True)
                    icon_png = os.path.join(cache_dir, "pc_drop_icon.png")
                    if not os.path.exists(icon_png):
                        with open(icon_png, "wb") as f:
                            f.write(png_bytes)
                    cmd.extend(["-i", icon_png])
                cmd.extend([title, message])
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            except Exception:
                pass

    threading.Thread(target=_notify, daemon=True).start()


class ChunkedZipStream:
    def __init__(self, wfile, cancel_event):
        self.wfile = wfile
        self.cancel_event = cancel_event
        self._pos = 0

    def writable(self):
        return True

    def seekable(self):
        return False

    def tell(self):
        return self._pos

    def flush(self):
        self.wfile.flush()

    def write(self, data):
        if self.cancel_event.is_set():
            raise ConnectionAbortedError("Transfer cancelled")
        if not data:
            return 0
        if isinstance(data, memoryview):
            data = data.tobytes()
        n = len(data)
        self.wfile.write(f"{n:x}\r\n".encode("ascii"))
        self.wfile.write(data)
        self.wfile.write(b"\r\n")
        self._pos += n
        return n

    def finish(self):
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


# ---- LAN DEVICE DISCOVERY ----
def start_discovery_service():
    def _listener():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", DISCOVERY_PORT))
            sock.settimeout(2.0)
        except Exception:
            return

        while True:
            try:
                data, addr = sock.recvfrom(1024)
                msg = json.loads(data.decode("utf-8", errors="ignore"))
                if msg.get("app") != "pcdrop" or msg.get("id") == DEVICE_ID:
                    continue
                peer_id = str(msg["id"])
                with peers_guard:
                    nearby_peers[peer_id] = {
                        "id": peer_id,
                        "type": "pc",
                        "name": str(msg.get("name") or addr[0]),
                        "ip": addr[0],
                        "port": int(msg.get("port", 8000)),
                        "last_seen": time.time(),
                    }
            except socket.timeout:
                pass
            except Exception:
                pass

            now = time.time()
            with peers_guard:
                stale = [pid for pid, info in nearby_peers.items() if now - info["last_seen"] > 10]
                for pid in stale:
                    nearby_peers.pop(pid, None)

    def _broadcaster():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:
            return

        while True:
            try:
                local_ip = get_local_ip()
                payload = json.dumps({
                    "app": "pcdrop",
                    "id": DEVICE_ID,
                    "name": DEVICE_NAME,
                    "port": PORT,
                }).encode("utf-8")

                targets = {"255.255.255.255", "192.168.137.255"}
                parts = local_ip.split(".")
                if len(parts) == 4:
                    targets.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")

                for tgt in targets:
                    try:
                        sock.sendto(payload, (tgt, DISCOVERY_PORT))
                    except Exception:
                        pass
            except Exception:
                pass
            time.sleep(2.0)

    threading.Thread(target=_listener, daemon=True).start()
    threading.Thread(target=_broadcaster, daemon=True).start()


def get_active_devices(exclude_client_id=None):
    now = time.time()
    my_ip = get_local_ip()
    devices = []
    with peers_guard:
        for info in nearby_peers.values():
            if now - info["last_seen"] <= 10:
                devices.append(dict(info))
    with web_clients_guard:
        stale = [cid for cid, info in web_clients.items() if now - info["last_seen"] > 35]
        for cid in stale:
            web_clients.pop(cid, None)
        for info in web_clients.values():
            if exclude_client_id and info["id"] == exclude_client_id:
                continue
            if not info.get("is_mobile", True) and info["ip"] in ("127.0.0.1", "::1", my_ip):
                continue
            devices.append({
                "id": info["id"],
                "type": "phone" if info.get("is_mobile", True) else "web",
                "name": info["name"],
                "ip": info["ip"],
                "port": PORT,
            })
    devices.sort(key=lambda d: (0 if d["type"] == "phone" else 1, d["name"].lower()))
    return devices


# ---- PC -> PHONE PUSH ENGINE (SUPPORTS FILES & WHOLE FOLDERS) ----
def cancel_push_single_file(offer_id, file_id):
    with pushes_guard:
        offer = outgoing_pushes.get(offer_id)
    if not offer:
        return

    with offer["lock"]:
        target_f = next((f for f in offer["files"] if f["id"] == str(file_id)), None)
        if not target_f or target_f["status"] == "Done":
            return
        target_f["cancel_event"].set()
        target_f["status"] = "Cancelled"
        target_f["sent"] = 0

        active_files = [f for f in offer["files"] if f["status"] != "Cancelled"]
        done_files = [f for f in offer["files"] if f["status"] == "Done"]
        all_finished = all(f["status"] in ("Done", "Cancelled") for f in offer["files"])
        tot_active = sum(f["size"] for f in active_files)
        tot_sent = sum(f["sent"] for f in active_files)
        ov_pct = min(1.0, tot_sent / tot_active) if tot_active > 0 else (1.0 if done_files else 0.0)
        if all_finished:
            offer["status"] = "done" if done_files else "cancelled"
        target_cid = offer.get("target_client_id")
        target_name = offer["target_name"]

    if target_cid:
        with web_clients_guard:
            c = web_clients.get(target_cid)
            if c:
                c["pending_offers"].append({"action": "cancel_file", "offer_id": offer_id, "file_id": str(file_id)})
                c["event"].set()

    if all_finished:
        if done_files:
            ui_update_transfer(
                offer_id,
                f"Sent {len(done_files)} file(s) to {target_name}",
                1.0,
                {str(file_id): (0.0, "Cancelled")},
                state="done",
            )
        else:
            ui_update_transfer(
                offer_id,
                f"Cancelled send to {target_name}",
                0.0,
                {str(file_id): (0.0, "Cancelled")},
                state="cancelled",
            )
    else:
        ui_update_transfer(
            offer_id,
            f"Sending to {target_name} ({int(ov_pct * 100)}%)",
            ov_pct,
            {str(file_id): (0.0, "Cancelled")},
            state="active",
        )


def create_phone_push_offer(selected_paths, target_client_id=None, target_name="Phone", on_accepted_cb=None):
    expanded = expand_paths_to_entries(selected_paths)
    files = []
    for idx, item in enumerate(expanded):
        files.append({
            "id": str(idx),
            "path": item["abs"],
            "name": item["rel"],  # preserves Folder/sub/file.ext for ZIP and display
            "size": item["size"],
            "sent": 0,
            "status": "Waiting",
            "cancel_event": threading.Event(),
        })
    if not files:
        return None

    offer_id = str(uuid.uuid4())[:10]
    cancel_ev = threading.Event()
    total_bytes = sum(f["size"] for f in files)

    offer = {
        "offer_id": offer_id,
        "sender": DEVICE_NAME,
        "target_client_id": target_client_id,
        "target_name": target_name,
        "files": files,
        "total_bytes": total_bytes,
        "status": "pending",
        "cancel_event": cancel_ev,
        "start_time": None,
        "on_accepted_cb": on_accepted_cb,
        "lock": threading.Lock(),
    }

    with pushes_guard:
        outgoing_pushes[offer_id] = offer

    def cancel_all():
        cancel_ev.set()
        with offer["lock"]:
            if offer["status"] not in ("done", "rejected"):
                offer["status"] = "cancelled"
            file_updates = {}
            for f in offer["files"]:
                if f["status"] != "Done":
                    f["cancel_event"].set()
                    f["status"] = "Cancelled"
                file_updates[f["id"]] = (
                    1.0 if f["status"] == "Done" else 0.0,
                    "Done" if f["status"] == "Done" else "Cancelled",
                )
        if target_client_id:
            with web_clients_guard:
                c = web_clients.get(target_client_id)
                if c:
                    c["pending_offers"].append({"action": "cancel", "offer_id": offer_id})
                    c["event"].set()
        ui_update_transfer(offer_id, f"Cancelled send to {target_name}", 0.0, file_updates, state="cancelled")

    ui_start_transfer(
        offer_id,
        f"Sending {len(files)} file(s) to {target_name} — waiting for Accept...",
        [{"key": f["id"], "name": f["name"], "size": f["size"], "status": "Waiting"} for f in files],
        cancel_all,
        cancel_file_fn=lambda fid: cancel_push_single_file(offer_id, fid),
    )

    if target_client_id:
        with web_clients_guard:
            c = web_clients.get(target_client_id)
            if c:
                c["pending_offers"].append({
                    "action": "offer",
                    "offer_id": offer_id,
                    "sender": DEVICE_NAME,
                    "total_bytes": total_bytes,
                    "files": [{"id": f["id"], "name": f["name"], "size": f["size"]} for f in files],
                })
                c["event"].set()

    return offer_id


# ---- NATIVE PC -> PC SENDER ENGINE (FILES + WHOLE FOLDERS) ----
def send_files_to_peer_thread(target_ip, target_port, target_name, selected_paths, on_finish=None):
    transfer_id = "send_" + str(uuid.uuid4())[:8]
    cancel_ev = threading.Event()
    session_ref = [None]

    expanded = expand_paths_to_entries(selected_paths)
    items = []
    for idx, entry in enumerate(expanded):
        items.append({
            "key": str(idx),
            "path": entry["abs"],
            "name": entry["rel"],
            "size": entry["size"],
            "sent": 0,
            "in_flight": {},
            "status": "Waiting",
            "cancel_event": threading.Event(),
        })
    if not items:
        return

    sent_lock = threading.Lock()
    session_sent_completed = [0]
    start_t_ref = [time.time()]

    def item_progress_bytes(it):
        if it["status"] == "Cancelled":
            return 0
        if it["status"] == "Done":
            return it["size"]
        return min(it["size"], it["sent"] + sum(it["in_flight"].values()))

    def compute_overall():
        active = [i for i in items if i["status"] != "Cancelled"]
        tot = sum(i["size"] for i in active)
        done = sum(item_progress_bytes(i) for i in active)
        return (done / tot) if tot > 0 else 0.0

    def total_inflight_bytes():
        return sum(sum(i["in_flight"].values()) for i in items if i["status"] != "Cancelled")

    def cancel_all():
        cancel_ev.set()
        with sent_lock:
            for i in items:
                if i["status"] != "Done":
                    i["cancel_event"].set()
                    i["status"] = "Cancelled"
                    i["in_flight"].clear()
        sid = session_ref[0]
        if sid:
            def _notify_remote():
                try:
                    c = http.client.HTTPConnection(target_ip, target_port, timeout=5)
                    c.request("POST", "/cancel_session?" + urllib.parse.urlencode({"session_id": sid}))
                    c.getresponse().read()
                    c.close()
                except Exception:
                    pass
            threading.Thread(target=_notify_remote, daemon=True).start()
        f_upd = {
            i["key"]: (1.0 if i["status"] == "Done" else 0.0, "Done" if i["status"] == "Done" else "Cancelled")
            for i in items
        }
        ui_update_transfer(transfer_id, f"Cancelled send to {target_name}", 0.0, f_upd, state="cancelled")

    def cancel_one_file(key):
        with sent_lock:
            target_item = next((i for i in items if i["key"] == str(key)), None)
            if not target_item or target_item["status"] in ("Done", "Cancelled"):
                return
            target_item["cancel_event"].set()
            target_item["status"] = "Cancelled"
            target_item["sent"] = 0
            target_item["in_flight"].clear()
            all_cancelled = all(i["status"] == "Cancelled" for i in items)
            pct = compute_overall()

        sid = session_ref[0]
        if sid:
            def _notify_remote_file():
                try:
                    qs = urllib.parse.urlencode({"session_id": sid, "filename": target_item["name"]})
                    c = http.client.HTTPConnection(target_ip, target_port, timeout=5)
                    c.request("POST", "/cancel_file?" + qs)
                    c.getresponse().read()
                    c.close()
                except Exception:
                    pass
            threading.Thread(target=_notify_remote_file, daemon=True).start()

        if all_cancelled:
            cancel_ev.set()
            ui_update_transfer(transfer_id, f"Cancelled send to {target_name}", 0.0, {str(key): (0.0, "Cancelled")}, state="cancelled")
        else:
            ui_update_transfer(
                transfer_id,
                f"Sending to {target_name} ({int(pct * 100)}%)",
                pct,
                {str(key): (0.0, "Cancelled")},
                state="active",
            )

    ui_start_transfer(
        transfer_id,
        f"Sending {len(items)} file(s) to {target_name} — waiting for Accept...",
        [{"key": i["key"], "name": i["name"], "size": i["size"], "status": "Waiting"} for i in items],
        cancel_all,
        cancel_file_fn=cancel_one_file,
    )

    try:
        total_bytes = sum(i["size"] for i in items)
        req_payload = json.dumps({
            "device": DEVICE_NAME,
            "files": [{"name": i["name"], "size": i["size"]} for i in items],
            "total_bytes": total_bytes,
        }).encode("utf-8")

        conn = http.client.HTTPConnection(target_ip, target_port, timeout=15)
        conn.request("POST", "/request_upload", body=req_payload, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        req_data = json.loads(resp.read().decode("utf-8", errors="replace"))
        conn.close()

        session_id = req_data.get("session_id")
        session_ref[0] = session_id
        status = req_data.get("status")

        while status == "pending":
            if cancel_ev.is_set():
                return
            time.sleep(0.5)
            c = http.client.HTTPConnection(target_ip, target_port, timeout=10)
            c.request("GET", "/approval_status?" + urllib.parse.urlencode({"session_id": session_id}))
            r = c.getresponse()
            st_data = json.loads(r.read().decode("utf-8", errors="replace"))
            c.close()
            status = st_data.get("status", "rejected")

        if cancel_ev.is_set():
            return

        if status != "approved":
            f_upd = {i["key"]: (0.0, "Declined") for i in items}
            ui_update_transfer(transfer_id, f"Declined by {target_name}", 0.0, f_upd, state="cancelled")
            if on_finish:
                on_finish(False, f"{target_name} declined the transfer.")
            return

        global_chunks = []
        remaining_map = {}

        for item in items:
            if cancel_ev.is_set():
                return
            if item["cancel_event"].is_set():
                continue
            c = http.client.HTTPConnection(target_ip, target_port, timeout=15)
            c.request(
                "GET",
                "/status?" + urllib.parse.urlencode({
                    "session_id": session_id,
                    "filename": item["name"],
                    "total": item["size"],
                }),
            )
            r = c.getresponse()
            body_txt = r.read().decode("utf-8", errors="replace")
            c.close()

            if r.status == 410:
                if "FILE_CANCELLED" in body_txt:
                    with sent_lock:
                        item["cancel_event"].set()
                        item["status"] = "Cancelled"
                    ui_update_transfer(transfer_id, f"Sending to {target_name}...", compute_overall(), {item["key"]: (0.0, "Skipped")}, state="active")
                    continue
                cancel_ev.set()
                return

            sv = json.loads(body_txt)
            if sv.get("complete"):
                item["sent"] = item["size"]
                item["status"] = "Done"
                ui_update_transfer(transfer_id, f"Sending to {target_name}...", compute_overall(), {item["key"]: (1.0, "Done")}, state="active")
                continue

            verified = sv.get("chunks", {})
            f_chunks = []
            if item["size"] == 0:
                f_chunks.append((item, 0, 0))
            else:
                for off in range(0, item["size"], CHUNK_SIZE):
                    end = min(off + CHUNK_SIZE, item["size"])
                    if verified.get(str(off)) == (end - off):
                        item["sent"] += (end - off)
                    else:
                        f_chunks.append((item, off, end))

            if not f_chunks:
                ok = _finalize_remote_file(target_ip, target_port, session_id, item["name"], item["size"], cancel_ev, item["cancel_event"])
                if ok:
                    item["sent"] = item["size"]
                    item["status"] = "Done"
                    ui_update_transfer(transfer_id, f"Sending to {target_name}...", compute_overall(), {item["key"]: (1.0, "Done")}, state="active")
            else:
                item["status"] = "Sending"
                remaining_map[item["key"]] = len(f_chunks)
                global_chunks.extend(f_chunks)

        start_t_ref[0] = time.time()

        def upload_one_chunk(task):
            item, off, end = task
            if cancel_ev.is_set() or item["cancel_event"].is_set():
                return
            length = end - off
            qs = urllib.parse.urlencode({
                "session_id": session_id,
                "filename": item["name"],
                "offset": off,
                "total": item["size"],
            })

            for attempt in range(5):
                if cancel_ev.is_set() or item["cancel_event"].is_set():
                    return
                c = None
                try:
                    c = http.client.HTTPConnection(target_ip, target_port, timeout=60)
                    c.putrequest("POST", "/upload_chunk?" + qs)
                    c.putheader("Content-Type", "application/octet-stream")
                    c.putheader("Content-Length", str(length))
                    c.endheaders()

                    sent_here = 0
                    last_push = 0.0
                    if length > 0:
                        with open(item["path"], "rb") as f:
                            f.seek(off)
                            rem = length
                            while rem > 0:
                                if cancel_ev.is_set() or item["cancel_event"].is_set():
                                    c.close()
                                    return
                                buf = f.read(min(STREAM_BUF, rem))
                                if not buf:
                                    break
                                c.send(buf)
                                rem -= len(buf)
                                sent_here += len(buf)

                                now = time.time()
                                if now - last_push >= 0.04:
                                    last_push = now
                                    with sent_lock:
                                        if item["cancel_event"].is_set():
                                            c.close()
                                            return
                                        item["in_flight"][off] = sent_here
                                        pct = compute_overall()
                                        f_bytes = item_progress_bytes(item)
                                        f_pct = f_bytes / item["size"] if item["size"] > 0 else 1.0
                                        elapsed = max(now - start_t_ref[0], 0.1)
                                        mbs = ((session_sent_completed[0] + total_inflight_bytes()) / 1048576) / elapsed
                                        mbps = mbs * 8
                                    ui_update_transfer(
                                        transfer_id,
                                        f"Sending to {target_name} ({int(pct * 100)}% • {mbs:.1f} MB/s / {mbps:.0f} Mbps)",
                                        pct,
                                        {item["key"]: (f_pct, f"{format_size(f_bytes)} / {format_size(item['size'])} ({int(f_pct * 100)}%)")},
                                        state="active",
                                    )

                    r = c.getresponse()
                    r_txt = r.read().decode("utf-8", errors="ignore")
                    c.close()
                    if r.status == 200:
                        break
                    if r.status == 410 and "FILE_CANCELLED" in r_txt:
                        with sent_lock:
                            item["cancel_event"].set()
                            item["status"] = "Cancelled"
                            item["sent"] = 0
                            item["in_flight"].clear()
                            pct = compute_overall()
                        ui_update_transfer(transfer_id, f"Sending to {target_name} ({int(pct * 100)}%)", pct, {item["key"]: (0.0, "Cancelled")}, state="active")
                        return
                    if r.status in (403, 410):
                        cancel_ev.set()
                        return
                except Exception:
                    with sent_lock:
                        item["in_flight"].pop(off, None)
                    if c:
                        try:
                            c.close()
                        except Exception:
                            pass
                    if cancel_ev.is_set() or item["cancel_event"].is_set() or attempt == 4:
                        raise
                    time.sleep(0.5)

            if cancel_ev.is_set() or item["cancel_event"].is_set():
                with sent_lock:
                    item["in_flight"].pop(off, None)
                return

            should_finalize = False
            with sent_lock:
                item["in_flight"].pop(off, None)
                if item["cancel_event"].is_set():
                    return
                session_sent_completed[0] += length
                item["sent"] = min(item["size"], item["sent"] + length)
                remaining_map[item["key"]] -= 1
                if remaining_map[item["key"]] == 0:
                    should_finalize = True

                elapsed = max(time.time() - start_t_ref[0], 0.1)
                mbs = ((session_sent_completed[0] + total_inflight_bytes()) / 1048576) / elapsed
                mbps = mbs * 8
                pct = compute_overall()
                f_bytes = item_progress_bytes(item)
                f_pct = f_bytes / item["size"] if item["size"] > 0 else 1.0
                ui_update_transfer(
                    transfer_id,
                    f"Sending to {target_name} ({int(pct * 100)}% • {mbs:.1f} MB/s / {mbps:.0f} Mbps)",
                    pct,
                    {item["key"]: (f_pct, f"{format_size(f_bytes)} / {format_size(item['size'])} ({int(f_pct * 100)}%)")},
                    state="active",
                )

            if should_finalize and not cancel_ev.is_set() and not item["cancel_event"].is_set():
                ok = _finalize_remote_file(target_ip, target_port, session_id, item["name"], item["size"], cancel_ev, item["cancel_event"])
                if ok:
                    with sent_lock:
                        item["status"] = "Done"
                        item["sent"] = item["size"]
                        item["in_flight"].clear()
                        pct = compute_overall()
                    ui_update_transfer(
                        transfer_id,
                        f"Sending to {target_name} ({int(pct * 100)}%)",
                        pct,
                        {item["key"]: (1.0, "Done")},
                        state="active",
                    )

        if global_chunks:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(CONCURRENCY, len(global_chunks))) as pool:
                futs = [pool.submit(upload_one_chunk, t) for t in global_chunks]
                for fut in futs:
                    fut.result()

        done_items = [i for i in items if i["status"] == "Done"]
        if cancel_ev.is_set() or not done_items:
            f_upd = {
                i["key"]: (1.0 if i["status"] == "Done" else 0.0, "Done" if i["status"] == "Done" else "Cancelled")
                for i in items
            }
            ui_update_transfer(transfer_id, "Transfer cancelled", 0.0, f_upd, state="cancelled")
            return

        elapsed = max(time.time() - start_t_ref[0], 0.1)
        avg_mbs = (session_sent_completed[0] / 1048576) / elapsed
        done_bytes = sum(i["size"] for i in done_items)
        skipped_n = len(items) - len(done_items)
        extra = f" ({skipped_n} skipped)" if skipped_n else ""
        final_map = {
            i["key"]: (1.0 if i["status"] == "Done" else 0.0, "Done" if i["status"] == "Done" else "Cancelled")
            for i in items
        }
        ui_update_transfer(
            transfer_id,
            f"Sent {len(done_items)} file(s) to {target_name}{extra} ({format_size(done_bytes)} @ {avg_mbs:.1f} MB/s)",
            1.0,
            final_map,
            state="done",
        )
        send_pc_notification("PC Drop — Sent Successfully", f"Sent {len(done_items)} file(s) to {target_name}")
        if on_finish:
            on_finish(True, f"Sent {len(done_items)} file(s) to {target_name}!")
    except Exception as e:
        if not cancel_ev.is_set():
            ui_update_transfer(transfer_id, f"Send failed: {str(e)[:40]}", 0.0, {}, state="cancelled")
            if on_finish:
                on_finish(False, f"Could not send to {target_name}:\n{e}")


def _finalize_remote_file(target_ip, target_port, session_id, filename, total, cancel_ev, file_cancel_ev):
    qs = urllib.parse.urlencode({"session_id": session_id, "filename": filename, "total": total})
    for attempt in range(5):
        if cancel_ev.is_set() or file_cancel_ev.is_set():
            return False
        try:
            c = http.client.HTTPConnection(target_ip, target_port, timeout=60)
            c.request("POST", "/finalize?" + qs)
            r = c.getresponse()
            r_txt = r.read().decode("utf-8", errors="ignore")
            c.close()
            if r.status == 200:
                return True
            if r.status == 410 and "FILE_CANCELLED" in r_txt:
                file_cancel_ev.set()
                return False
            if r.status in (403, 410):
                cancel_ev.set()
                return False
        except Exception:
            if cancel_ev.is_set() or file_cancel_ev.is_set() or attempt == 4:
                raise
            time.sleep(0.5)
    return False


def download_from_peer_thread(target_ip, target_port, remote_path, filename, total_size, dest_dir):
    transfer_id = "dl_" + str(uuid.uuid4())[:8]
    cancel_ev = threading.Event()
    safe_name = os.path.basename(filename) or "download.bin"
    dest_part = os.path.join(dest_dir, safe_name + ".part")
    dest_final = os.path.join(dest_dir, safe_name)

    def cancel_dl(_=None):
        cancel_ev.set()
        ui_update_transfer(transfer_id, f"Cancelled download: {safe_name[:26]}", 0.0, {"0": (0.0, "Cancelled")}, state="cancelled")

    ui_start_transfer(
        transfer_id,
        f"Downloading from {target_ip}...",
        [{"key": "0", "name": safe_name, "size": total_size, "status": "Starting..."}],
        cancel_dl,
        cancel_file_fn=cancel_dl,
    )

    try:
        os.makedirs(dest_dir, exist_ok=True)
        url = f"http://{target_ip}:{target_port}/download?" + urllib.parse.urlencode({"path": remote_path})
        req = urllib.request.Request(url)

        got = 0
        start_t = time.time()
        last_ui = 0.0

        with urllib.request.urlopen(req, timeout=30) as resp, open(dest_part, "wb") as out:
            expected = int(resp.headers.get("Content-Length", total_size or 0))
            while not cancel_ev.is_set():
                buf = resp.read(STREAM_BUF)
                if not buf:
                    break
                out.write(buf)
                got += len(buf)
                now = time.time()
                if now - last_ui >= 0.04:
                    last_ui = now
                    pct = got / expected if expected > 0 else 0.0
                    elapsed = max(now - start_t, 0.1)
                    mbs = (got / 1048576) / elapsed
                    mbps = mbs * 8
                    ui_update_transfer(
                        transfer_id,
                        f"Downloading ({int(pct * 100)}% • {mbs:.1f} MB/s / {mbps:.0f} Mbps)",
                        pct,
                        {"0": (pct, f"{format_size(got)} / {format_size(expected)} ({int(pct * 100)}%)")},
                        state="active",
                    )

        if cancel_ev.is_set():
            try:
                if os.path.exists(dest_part):
                    os.remove(dest_part)
            except Exception:
                pass
            return

        if os.path.exists(dest_final):
            os.remove(dest_final)
        os.rename(dest_part, dest_final)

        elapsed = max(time.time() - start_t, 0.1)
        avg_mbs = (got / 1048576) / elapsed
        ui_update_transfer(
            transfer_id,
            f"Downloaded {safe_name[:24]} ({format_size(got)} @ {avg_mbs:.1f} MB/s)",
            1.0,
            {"0": (1.0, "Done")},
            state="done",
        )
        send_pc_notification("PC Drop — Download Complete", f"{safe_name} saved to {dest_dir}")
    except Exception as e:
        try:
            if os.path.exists(dest_part):
                os.remove(dest_part)
        except Exception:
            pass
        if not cancel_ev.is_set():
            ui_update_transfer(transfer_id, f"Download failed: {str(e)[:40]}", 0.0, {"0": (0.0, "Failed")}, state="cancelled")


FALLBACK_PD_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192">
  <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#6366f1"/><stop offset="100%" stop-color="#38bdf8"/></linearGradient></defs>
  <rect width="192" height="192" rx="42" fill="#09090b"/>
  <text x="96" y="126" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="94" font-weight="800" fill="url(#g)">Pd</text>
</svg>"""


MANIFEST_JSON = """{
  "name": "PC Drop — Local File Transfer",
  "short_name": "PC Drop",
  "start_url": "/",
  "display": "standalone",
  "background_color": "#09090b",
  "theme_color": "#09090b",
  "icons": [
    {
      "src": "/icon.png",
      "sizes": "256x256",
      "type": "image/png"
    }
  ]
}"""


APP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
  <meta name="theme-color" content="#09090b">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="color-scheme" content="dark">
  <link rel="icon" type="image/png" href="/icon.png">
  <link rel="apple-touch-icon" href="/icon.png">
  <link rel="manifest" href="/manifest.json">
  <title>PC Drop</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #09090b;
      --card: #121216;
      --surface: #1a1a20;
      --border: #26262e;
      --accent: #6366f1;
      --sky: #38bdf8;
      --success: #34d399;
      --warn: #fbbf24;
      --danger: #f87171;
      --text: #f4f4f5;
      --muted: #a1a1aa;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 14px;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 22px;
      padding: 22px 18px;
      width: 100%;
      max-width: 500px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
    }
    .net-pill {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      background: rgba(16, 185, 129, 0.12);
      border: 1px solid rgba(16, 185, 129, 0.25);
      color: var(--success);
      font-size: 0.76rem;
      font-weight: 600;
      padding: 5px 13px;
      border-radius: 999px;
      margin: 0 auto 14px auto;
      width: fit-content;
    }
    .dot { width: 7px; height: 7px; background: var(--success); border-radius: 50%; }
    .header { text-align: center; margin-bottom: 16px; }
    .brand-row { display: inline-flex; align-items: center; gap: 10px; }
    .brand-icon { width: 34px; height: 34px; border-radius: 8px; display: block; }
    .header h1 { font-size: 1.4rem; font-weight: 700; letter-spacing: -0.02em; }
    .header p { color: var(--muted); font-size: 0.82rem; margin-top: 4px; }

    .tabs {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
      background: var(--bg);
      padding: 5px;
      border-radius: 14px;
      border: 1px solid var(--border);
      margin-bottom: 14px;
    }
    .tab-btn {
      padding: 10px;
      border: none;
      border-radius: 10px;
      background: transparent;
      color: var(--muted);
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s ease;
    }
    .tab-btn.active { background: var(--accent); color: white; }

    .panel { display: none; }
    .panel.active { display: block; }

    .target-section { margin-bottom: 12px; }
    .target-label { font-size: 0.72rem; font-weight: 700; letter-spacing: 0.04em; color: var(--muted); text-transform: uppercase; margin-bottom: 6px; display: block; }
    .target-bar { display: flex; flex-wrap: wrap; gap: 6px; }
    .target-chip {
      padding: 7px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.78rem;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      transition: all 0.15s ease;
    }
    .target-chip.selected {
      background: rgba(99, 102, 241, 0.22);
      border-color: var(--accent);
      color: #c7d2fe;
    }
    .target-chip.phone.selected {
      background: rgba(16, 185, 129, 0.18);
      border-color: var(--success);
      color: var(--success);
    }

    .dropzone {
      border: 1.5px dashed var(--border);
      border-radius: 14px;
      padding: 22px 16px;
      text-align: center;
      cursor: pointer;
      transition: all 0.2s ease;
      background: var(--bg);
    }
    .dropzone:hover, .dropzone.dragover { border-color: var(--accent); background: rgba(99, 102, 241, 0.1); }
    .dropzone svg { width: 36px; height: 36px; color: var(--sky); margin-bottom: 8px; }
    .dropzone span { display: block; font-weight: 600; font-size: 0.95rem; }
    .dropzone small { color: var(--muted); font-size: 0.78rem; margin-top: 4px; display: block; }
    .pick-actions { display: flex; justify-content: center; gap: 8px; margin-top: 12px; }
    .pick-pill {
      padding: 7px 13px;
      border-radius: 9px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.78rem;
      font-weight: 600;
      cursor: pointer;
    }
    .pick-pill:hover { border-color: var(--sky); color: var(--sky); }

    .quick-bar { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
    .chip {
      padding: 6px 11px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.75rem;
      font-weight: 600;
      cursor: pointer;
    }
    .chip:hover { border-color: var(--sky); color: var(--sky); }

    .nav-bar { display: flex; gap: 8px; align-items: center; margin-bottom: 10px; }
    .icon-btn {
      padding: 8px 11px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.8rem;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
    }
    .icon-btn:disabled { opacity: 0.35; cursor: not-allowed; }
    .path-box {
      flex: 1;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 10px;
      font-size: 0.78rem;
      color: var(--sky);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .search-input {
      width: 100%;
      padding: 9px 12px;
      margin-bottom: 10px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      font-size: 0.84rem;
      outline: none;
    }
    .search-input:focus { border-color: var(--accent); }

    .file-list {
      margin-top: 12px;
      max-height: 260px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .file-item {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 10px 12px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 0.85rem;
      gap: 10px;
    }
    .file-item.folder { cursor: pointer; }
    .file-item.folder:hover { border-color: var(--sky); }
    .file-info { display: flex; flex-direction: column; overflow: hidden; flex: 1; }
    .file-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-weight: 500; }
    .file-meta { color: var(--muted); font-size: 0.74rem; margin-top: 2px; }
    .mini-track { width: 100%; height: 4px; background: rgba(139,149,176,0.18); border-radius: 99px; margin-top: 5px; overflow: hidden; }
    .mini-fill { height: 100%; width: 0%; background: var(--sky); will-change: width; }

    .row-actions { display: flex; align-items: center; gap: 6px; }
    .x-btn {
      width: 28px;
      height: 28px;
      border-radius: 8px;
      border: none;
      background: transparent;
      color: var(--muted);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
    }
    .x-btn:hover { background: rgba(248, 113, 113, 0.16); color: var(--danger); }
    .x-btn svg { width: 15px; height: 15px; }

    .badge {
      font-size: 0.72rem;
      padding: 4px 9px;
      border-radius: 999px;
      font-weight: 600;
      white-space: nowrap;
      text-decoration: none;
    }
    .badge.queued { background: rgba(139, 149, 176, 0.14); color: var(--muted); }
    .badge.active { background: rgba(56, 189, 248, 0.16); color: var(--sky); }
    .badge.done { background: rgba(52, 211, 153, 0.16); color: var(--success); }
    .badge.cancelled { background: rgba(248, 113, 113, 0.16); color: var(--danger); }
    .badge.dl { background: rgba(99, 102, 241, 0.18); color: #a5b4fc; border: 1px solid rgba(99, 102, 241, 0.35); }
    .badge.open { background: rgba(251, 191, 36, 0.14); color: var(--warn); }

    .btn-row { display: flex; gap: 10px; margin-top: 14px; flex-shrink: 0; }
    .btn {
      flex: 1;
      padding: 13px;
      border: none;
      border-radius: 12px;
      background: var(--accent);
      color: white;
      font-size: 0.93rem;
      font-weight: 600;
      cursor: pointer;
    }
    .btn.secondary {
      flex: 0 0 auto;
      background: var(--surface);
      border: 1px solid var(--border);
      padding: 13px 16px;
    }
    .btn.danger { background: rgba(248, 113, 113, 0.15); color: var(--danger); border: 1px solid rgba(248, 113, 113, 0.3); }
    .btn.success { background: #10b981; }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }

    .progress-wrap {
      margin-top: 16px;
      padding: 12px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 14px;
      display: none;
    }
    .progress-stats {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 0.78rem;
      color: var(--muted);
      margin-bottom: 8px;
      font-weight: 500;
    }
    .progress-stats #pct { color: var(--sky); font-weight: 700; }
    .track { width: 100%; height: 6px; background: var(--surface); border-radius: 999px; overflow: hidden; }
    .fill { height: 100%; width: 0%; background: var(--sky); border-radius: 999px; will-change: width; }
    .status-note { margin-top: 8px; font-size: 0.76rem; color: var(--muted); text-align: center; }

    .toast {
      margin-top: 14px;
      padding: 11px;
      border-radius: 12px;
      font-size: 0.84rem;
      text-align: center;
      display: none;
      font-weight: 500;
    }
    .toast.success { display: block; background: rgba(52, 211, 153, 0.14); color: var(--success); border: 1px solid rgba(52, 211, 153, 0.25); }
    .toast.warn { display: block; background: rgba(251, 191, 36, 0.14); color: var(--warn); border: 1px solid rgba(251, 191, 36, 0.25); }
    .toast.error { display: block; background: rgba(248, 113, 113, 0.14); color: var(--danger); border: 1px solid rgba(248, 113, 113, 0.25); }

    .modal-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(10, 12, 20, 0.85);
      backdrop-filter: blur(8px);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 16px;
      z-index: 999;
    }
    .modal-backdrop.open { display: flex; }
    .modal-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 20px 18px;
      width: 100%;
      max-width: 450px;
      max-height: 90vh;
      display: flex;
      flex-direction: column;
      box-shadow: 0 25px 60px rgba(0, 0, 0, 0.65);
    }
    .modal-card h2 { font-size: 1.2rem; text-align: center; margin-bottom: 4px; flex-shrink: 0; }
    .modal-sub { font-size: 0.82rem; color: var(--sky); text-align: center; margin-bottom: 10px; font-weight: 600; flex-shrink: 0; }
    #pushFileList { flex: 1 1 auto; min-height: 60px; max-height: 45vh; margin-top: 0; }
  </style>
</head>
<body>
  <div class="card">
    <div class="net-pill">
      <span class="dot"></span>
      <span id="netLabel">Connected to PC</span>
    </div>

    <div class="header">
      <div class="brand-row">
        <img class="brand-icon" src="/icon.png" alt="Pd">
        <h1>PC Drop</h1>
      </div>
      <p>Send files or folders to PC, iPhone, iPad, or Android</p>
    </div>

    <div class="tabs">
      <button class="tab-btn active" id="tabUpload" onclick="switchTab('upload')">Send Files / Folder</button>
      <button class="tab-btn" id="tabDownload" onclick="switchTab('download')">Browse PC</button>
    </div>

    <div class="panel active" id="panelUpload">
      <div class="target-section">
        <span class="target-label">Send To Device</span>
        <div class="target-bar" id="targetBar"></div>
      </div>

      <div class="dropzone" id="dropzone" onclick="document.getElementById('fileInput').click()">
        <svg fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" d="M12 16.5V9.75m0 0l3 3m-3-3l-3 3M6.75 19.5a4.5 4.5 0 01-1.41-8.775 5.25 5.25 0 0110.233-2.33 3 3 0 013.758 3.848A3.752 3.752 0 0118 19.5H6.75z"/>
        </svg>
        <span>Drop files or a folder here</span>
        <small>Preserves folder structure • Tap ✕ to skip any file</small>
        <div class="pick-actions" onclick="event.stopPropagation()">
          <button type="button" class="pick-pill" onclick="document.getElementById('fileInput').click()">Choose Files</button>
          <button type="button" class="pick-pill" onclick="document.getElementById('folderInput').click()">Choose Folder</button>
        </div>
        <input type="file" id="fileInput" multiple hidden>
        <input type="file" id="folderInput" webkitdirectory directory multiple hidden>
      </div>

      <div class="file-list" id="fileList"></div>

      <div class="btn-row">
        <button class="btn" id="uploadBtn" onclick="startAllInOneGo()" disabled>Select Files to Send</button>
        <button class="btn secondary" id="clearBtn" onclick="clearFinished()" style="display:none;">Clear</button>
      </div>
    </div>

    <div class="panel" id="panelDownload">
      <div class="quick-bar" id="quickBar"></div>
      <div class="nav-bar">
        <button class="icon-btn" id="upBtn" onclick="goUp()">&uarr; Up</button>
        <div class="path-box" id="currentPathBox">Loading...</div>
        <button class="icon-btn" onclick="browsePath(currentBrowsePath)">&#x21bb;</button>
      </div>
      <input type="text" class="search-input" id="searchInput" placeholder="Filter files & folders..." oninput="renderBrowseEntries()">
      <div class="file-list" id="pcFileList" style="margin-top:0; max-height: 310px;"></div>
    </div>

    <div class="progress-wrap" id="progressWrap">
      <div class="progress-stats">
        <span id="pct">0%</span>
        <span id="details">0.0 / 0.0 MB • 0.0 MB/s</span>
      </div>
      <div class="track"><div class="fill" id="progressFill"></div></div>
      <div class="status-note" id="statusNote">Ready</div>
      <div class="btn-row" style="margin-top:10px;">
        <button class="btn danger" id="cancelUploadBtn" onclick="cancelActiveUpload()">Cancel All</button>
      </div>
    </div>

    <div class="toast" id="toast"></div>
  </div>

  <!-- INCOMING FILES MODAL (FROM PC OR ANOTHER PHONE) -->
  <div class="modal-backdrop" id="pushModal">
    <div class="modal-card">
      <h2 id="pushModalTitle">Incoming Files</h2>
      <div class="modal-sub" id="pushModalSub">Device wants to send files</div>
      <div class="file-list" id="pushFileList"></div>
      <div class="status-note" id="pushStatusNote" style="margin-top:10px;"></div>
      <div class="btn-row" id="pushActionRow">
        <button class="btn success" id="pushAcceptBtn" onclick="acceptIncomingPush()">Accept &amp; Save</button>
        <button class="btn danger" id="pushDeclineBtn" onclick="declineIncomingPush()">Decline</button>
      </div>
      <div class="btn-row" id="pushZipRow" style="display:none; margin-top:8px;">
        <button class="btn secondary" style="flex:1;" onclick="downloadPushAsZip()">Save Remaining as 1 ZIP</button>
      </div>
      <div class="btn-row" id="pushCloseRow" style="display:none;">
        <button class="btn secondary" style="flex:1;" onclick="closePushModal()">Close</button>
      </div>
    </div>
  </div>

  <script>
    const CHUNK_SIZE = 16 * 1024 * 1024;
    const CONCURRENCY = 6;
    const X_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>`;

    const fileInput = document.getElementById('fileInput');
    const folderInput = document.getElementById('folderInput');
    const dropzone = document.getElementById('dropzone');
    const fileListEl = document.getElementById('fileList');
    const uploadBtn = document.getElementById('uploadBtn');
    const clearBtn = document.getElementById('clearBtn');
    const progressWrap = document.getElementById('progressWrap');
    const progressFill = document.getElementById('progressFill');
    const pctText = document.getElementById('pct');
    const detailsText = document.getElementById('details');
    const statusNote = document.getElementById('statusNote');
    const toast = document.getElementById('toast');

    let hostPcName = 'Host PC';
    let selectedTarget = { id: 'host_pc', name: 'Host PC', type: 'host' };
    let availableTargets = [];

    let queue = [];
    let activeBatch = [];
    let isRunning = false;
    let cancelRequested = false;
    let currentSessionId = null;
    let currentTransferMode = 'host'; // 'host' or 'relay'
    let wakeUpTrigger = null;
    let bgAudio = null;
    let bgAudioUrl = null;
    let hideProgressTimer = null;
    let sessionBytesSent = 0;
    let sessionStartTime = 0;
    let lastMediaSessionUpdate = 0;
    let rafPending = false;

    let currentBrowsePath = '__DRIVES__';
    let currentParentPath = null;
    let browseEntries = [];

    const webClientId = 'mob_' + Math.random().toString(36).slice(2, 10);
    let activePushOffer = null;
    let pushPollTimer = null;

    function escapeHtml(str) {
      return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function formatBytes(bytes) {
      if (bytes === 0) return '0 B';
      const k = 1024, sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
      const i = Math.floor(Math.log(bytes) / Math.log(k));
      return (bytes / Math.pow(k, i)).toFixed(1) + ' ' + sizes[i];
    }

    fetch('/network_info').then(r => r.json()).then(d => {
      hostPcName = d.device || 'Host PC';
      if (selectedTarget.id === 'host_pc') selectedTarget.name = hostPcName;
      document.getElementById('netLabel').textContent = `${hostPcName} • ${d.network}`;
      renderTargetBar();
      refreshUploadBtn();
    }).catch(() => {});

    function renderTargetBar() {
      const bar = document.getElementById('targetBar');
      bar.innerHTML = '';
      const hostChip = document.createElement('button');
      hostChip.type = 'button';
      hostChip.className = 'target-chip' + (selectedTarget.id === 'host_pc' ? ' selected' : '');
      hostChip.innerHTML = `&#128187; ${escapeHtml(hostPcName)} (PC)`;
      hostChip.onclick = () => {
        selectedTarget = { id: 'host_pc', name: hostPcName, type: 'host' };
        renderTargetBar();
        refreshUploadBtn();
      };
      bar.appendChild(hostChip);

      for (const d of availableTargets) {
        if (d.type !== 'phone' && d.type !== 'web') continue;
        const chip = document.createElement('button');
        chip.type = 'button';
        const isSel = selectedTarget.id === d.id;
        chip.className = 'target-chip phone' + (isSel ? ' selected' : '');
        const icon = d.type === 'phone' ? '&#128241;' : '&#127760;';
        chip.innerHTML = `${icon} ${escapeHtml(d.name)}`;
        chip.onclick = () => {
          selectedTarget = { id: d.id, name: d.name, type: 'relay' };
          renderTargetBar();
          refreshUploadBtn();
        };
        bar.appendChild(chip);
      }
    }
    renderTargetBar();

    async function refreshTargets() {
      try {
        const res = await fetch('/api/devices?exclude=' + encodeURIComponent(webClientId), { cache: 'no-store' });
        if (res.ok) {
          const data = await res.json();
          availableTargets = data.devices || [];
          if (selectedTarget.id !== 'host_pc' && !availableTargets.some(d => d.id === selectedTarget.id)) {
            selectedTarget = { id: 'host_pc', name: hostPcName, type: 'host' };
            refreshUploadBtn();
          }
          renderTargetBar();
        }
      } catch (e) {}
    }
    setInterval(refreshTargets, 2500);
    setTimeout(refreshTargets, 400);

    async function startPhonePresence() {
      try {
        await fetch('/api/client/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ client_id: webClientId })
        });
      } catch (e) {}

      const urlOffer = new URLSearchParams(window.location.search).get('push');
      if (urlOffer) {
        try {
          const r = await fetch('/api/push/info?offer_id=' + encodeURIComponent(urlOffer), { cache: 'no-store' });
          if (r.ok) {
            const offer = await r.json();
            if (offer && (offer.status === 'pending' || offer.status === 'accepted')) showIncomingPushModal(offer, 'push');
          }
        } catch (e) {}
      }

      while (true) {
        try {
          const res = await fetch('/api/client/poll?client_id=' + encodeURIComponent(webClientId), { cache: 'no-store' });
          if (res.ok) {
            const data = await res.json();
            for (const ev of (data.events || [])) {
              if (ev.action === 'offer') {
                showIncomingPushModal(ev, 'push');
              } else if (ev.action === 'relay_offer') {
                showIncomingPushModal(ev, 'relay');
              } else if (ev.action === 'cancel_file' && activePushOffer && activePushOffer.offer_id === ev.offer_id) {
                const tf = (activePushOffer.files || []).find(f => String(f.id) === String(ev.file_id));
                if (tf) { tf.status = 'Cancelled'; tf.sent = 0; }
                renderPushFiles(activePushOffer.files, document.getElementById('pushAcceptBtn').disabled);
              } else if (ev.action === 'cancel' && activePushOffer && activePushOffer.offer_id === ev.offer_id) {
                document.getElementById('pushStatusNote').textContent = 'Cancelled by sender.';
                document.getElementById('pushActionRow').style.display = 'none';
                document.getElementById('pushZipRow').style.display = 'none';
                document.getElementById('pushCloseRow').style.display = 'flex';
                stopPushStatusPoll();
              }
            }
          }
        } catch (e) {
          await new Promise(r => setTimeout(r, 2000));
        }
      }
    }
    startPhonePresence();

    window.addEventListener('pagehide', () => {
      if (navigator.sendBeacon) navigator.sendBeacon('/api/client/unregister?client_id=' + encodeURIComponent(webClientId));
    });

    function showIncomingPushModal(offer, kind) {
      activePushOffer = Object.assign({}, offer, { kind: kind || 'push' });
      if ('vibrate' in navigator) navigator.vibrate([180, 80, 180]);
      document.getElementById('pushModalTitle').textContent = kind === 'relay' ? 'Incoming from Phone' : 'Incoming from PC';
      document.getElementById('pushModalSub').textContent =
        `${offer.sender} wants to send ${offer.files.length} file(s) (${formatBytes(offer.total_bytes)})`;
      document.getElementById('pushStatusNote').textContent = 'Tap ✕ on any file you do not want, then Accept.';
      document.getElementById('pushActionRow').style.display = 'flex';
      document.getElementById('pushZipRow').style.display = offer.files.length > 1 ? 'flex' : 'none';
      document.getElementById('pushCloseRow').style.display = 'none';
      document.getElementById('pushAcceptBtn').disabled = false;
      document.getElementById('pushAcceptBtn').textContent = offer.files.length > 1 ? 'Accept & Save All' : 'Accept & Save';
      document.getElementById('pushDeclineBtn').textContent = 'Decline';
      renderPushFiles(offer.files, false);
      document.getElementById('pushModal').classList.add('open');
    }

    function pushEndpointPrefix() {
      return (activePushOffer && activePushOffer.kind === 'relay') ? '/api/relay' : '/api/push';
    }

    async function cancelSinglePushFile(fileId) {
      if (!activePushOffer) return;
      const offerId = activePushOffer.offer_id;
      const prefix = pushEndpointPrefix();
      const tf = (activePushOffer.files || []).find(f => String(f.id) === String(fileId));
      if (tf && tf.status !== 'Done') { tf.status = 'Cancelled'; tf.sent = 0; }
      renderPushFiles(activePushOffer.files, document.getElementById('pushAcceptBtn').disabled);
      try {
        await fetch(`${prefix}/cancel_file?offer_id=${encodeURIComponent(offerId)}&file_id=${encodeURIComponent(fileId)}`, { method: 'POST' });
      } catch (e) {}
      const remaining = (activePushOffer.files || []).filter(f => f.status !== 'Cancelled');
      if (!remaining.length) {
        document.getElementById('pushStatusNote').textContent = 'All files cancelled.';
        document.getElementById('pushActionRow').style.display = 'none';
        document.getElementById('pushZipRow').style.display = 'none';
        document.getElementById('pushCloseRow').style.display = 'flex';
        stopPushStatusPoll();
      }
    }

    function renderPushFiles(files, accepted) {
      const listEl = document.getElementById('pushFileList');
      listEl.innerHTML = '';
      const prefix = pushEndpointPrefix();
      for (const f of files) {
        const div = document.createElement('div');
        div.className = 'file-item';
        const isCanc = f.status === 'Cancelled';
        const isDone = f.status === 'Done';
        const pct = f.size > 0 ? Math.round(((f.sent || 0) / f.size) * 100) : (isDone ? 100 : 0);
        const dlUrl = `${prefix}/download?offer_id=${encodeURIComponent(activePushOffer.offer_id)}&file_id=${encodeURIComponent(f.id)}`;
        let rightHtml = '';
        if (isCanc) {
          rightHtml = `<span class="badge cancelled">Cancelled</span>`;
        } else if (isDone) {
          rightHtml = `<span class="badge done">Saved</span>`;
        } else if (accepted) {
          rightHtml = `<a class="badge dl" href="${dlUrl}" download>Save (${pct}%)</a><button class="x-btn" title="Cancel this file" onclick="cancelSinglePushFile('${escapeHtml(f.id)}')">${X_SVG}</button>`;
        } else {
          rightHtml = `<span class="badge queued">${formatBytes(f.size)}</span><button class="x-btn" title="Skip this file" onclick="cancelSinglePushFile('${escapeHtml(f.id)}')">${X_SVG}</button>`;
        }
        div.innerHTML = `
          <div class="file-info">
            <span class="file-name" style="${isCanc ? 'text-decoration:line-through;opacity:0.5;' : ''}">${escapeHtml(f.name)}</span>
            <span class="file-meta">${isCanc ? 'Skipped' : `${formatBytes(f.sent || 0)} / ${formatBytes(f.size)} • ${escapeHtml(f.status || 'Ready')}`}</span>
            ${accepted && !isCanc ? `<div class="mini-track"><div class="mini-fill" style="width:${pct}%"></div></div>` : ''}
          </div>
          <div class="row-actions">${rightHtml}</div>
        `;
        listEl.appendChild(div);
      }
    }

    async function acceptIncomingPush() {
      if (!activePushOffer) return;
      const offer = activePushOffer;
      const prefix = pushEndpointPrefix();
      const wanted = (offer.files || []).filter(f => f.status !== 'Cancelled');
      if (!wanted.length) { closePushModal(); return; }

      document.getElementById('pushAcceptBtn').disabled = true;
      document.getElementById('pushDeclineBtn').textContent = 'Cancel All';
      document.getElementById('pushStatusNote').textContent = 'Downloading selected files...';

      try { await fetch(`${prefix}/respond?offer_id=${encodeURIComponent(offer.offer_id)}&action=accepted`, { method: 'POST' }); } catch (e) {}

      renderPushFiles(offer.files, true);
      startPushStatusPoll(offer.offer_id, prefix);

      wanted.forEach((f, idx) => {
        const trigger = () => {
          if (!activePushOffer || activePushOffer.offer_id !== offer.offer_id || f.status === 'Cancelled') return;
          const a = document.createElement('a');
          a.href = `${prefix}/download?offer_id=${encodeURIComponent(offer.offer_id)}&file_id=${encodeURIComponent(f.id)}`;
          a.download = f.name.split('/').pop();
          a.style.display = 'none';
          document.body.appendChild(a);
          a.click();
          setTimeout(() => a.remove(), 1000);
        };
        if (idx === 0) trigger();
        else setTimeout(trigger, idx * 350);
      });
    }

    async function downloadPushAsZip() {
      if (!activePushOffer) return;
      const offer = activePushOffer;
      const prefix = pushEndpointPrefix();
      document.getElementById('pushAcceptBtn').disabled = true;
      document.getElementById('pushDeclineBtn').textContent = 'Cancel All';
      document.getElementById('pushStatusNote').textContent = 'Streaming selected files as 1 ZIP...';
      try { await fetch(`${prefix}/respond?offer_id=${encodeURIComponent(offer.offer_id)}&action=accepted`, { method: 'POST' }); } catch (e) {}
      renderPushFiles(offer.files, true);
      startPushStatusPoll(offer.offer_id, prefix);

      const a = document.createElement('a');
      a.href = `${prefix}/download_zip?offer_id=${encodeURIComponent(offer.offer_id)}`;
      a.download = `PC_Drop_files.zip`;
      a.style.display = 'none';
      document.body.appendChild(a);
      a.click();
      setTimeout(() => a.remove(), 1000);
    }

    async function declineIncomingPush() {
      if (!activePushOffer) { closePushModal(); return; }
      const offerId = activePushOffer.offer_id;
      const prefix = pushEndpointPrefix();
      const action = document.getElementById('pushAcceptBtn').disabled ? 'cancelled' : 'rejected';
      stopPushStatusPoll();
      try { await fetch(`${prefix}/respond?offer_id=${encodeURIComponent(offerId)}&action=${action}`, { method: 'POST' }); } catch (e) {}
      closePushModal();
    }

    function startPushStatusPoll(offerId, prefix) {
      stopPushStatusPoll();
      pushPollTimer = setInterval(async () => {
        if (!activePushOffer || activePushOffer.offer_id !== offerId) { stopPushStatusPoll(); return; }
        try {
          const r = await fetch(`${prefix}/info?offer_id=` + encodeURIComponent(offerId), { cache: 'no-store' });
          if (!r.ok) return;
          const data = await r.json();
          activePushOffer.files = data.files || activePushOffer.files;
          renderPushFiles(activePushOffer.files, true);
          if (data.status === 'done' || data.status === 'cancelled') {
            document.getElementById('pushStatusNote').textContent = data.status === 'done' ? 'Transfer finished!' : 'Transfer cancelled.';
            document.getElementById('pushActionRow').style.display = 'none';
            document.getElementById('pushZipRow').style.display = 'none';
            document.getElementById('pushCloseRow').style.display = 'flex';
            stopPushStatusPoll();
          }
        } catch (e) {}
      }, 400);
    }

    function stopPushStatusPoll() { if (pushPollTimer) { clearInterval(pushPollTimer); pushPollTimer = null; } }
    function closePushModal() { stopPushStatusPoll(); activePushOffer = null; document.getElementById('pushModal').classList.remove('open'); }

    function switchTab(tab) {
      document.getElementById('tabUpload').classList.toggle('active', tab === 'upload');
      document.getElementById('tabDownload').classList.toggle('active', tab === 'download');
      document.getElementById('panelUpload').classList.toggle('active', tab === 'upload');
      document.getElementById('panelDownload').classList.toggle('active', tab === 'download');
      if (tab === 'download') browsePath(currentBrowsePath);
    }

    function showWebProgress() {
      if (hideProgressTimer) { clearTimeout(hideProgressTimer); hideProgressTimer = null; }
      document.getElementById('cancelUploadBtn').style.display = 'block';
      progressWrap.style.display = 'block';
    }

    function scheduleHideWebProgress(ms) {
      if (hideProgressTimer) clearTimeout(hideProgressTimer);
      hideProgressTimer = setTimeout(() => { if (!isRunning) progressWrap.style.display = 'none'; }, ms);
    }

    async function browsePath(targetPath) {
      const listEl = document.getElementById('pcFileList');
      listEl.innerHTML = '<div class="status-note">Loading...</div>';
      document.getElementById('searchInput').value = '';
      try {
        const res = await fetch('/api/browse?path=' + encodeURIComponent(targetPath || ''), { cache: 'no-store' });
        const data = await res.json();
        if (!res.ok) { listEl.innerHTML = `<div class="status-note">${escapeHtml(data.error || 'Access denied')}</div>`; return; }
        currentBrowsePath = data.current;
        currentParentPath = data.parent;
        browseEntries = data.entries || [];
        document.getElementById('currentPathBox').textContent = currentBrowsePath === '__DRIVES__' ? 'This PC — All Drives' : currentBrowsePath;
        document.getElementById('upBtn').disabled = !currentParentPath;

        const quickBar = document.getElementById('quickBar');
        quickBar.innerHTML = '';
        if (data.allow_all) {
          const allBtn = document.createElement('button');
          allBtn.className = 'chip';
          allBtn.textContent = 'All Drives';
          allBtn.onclick = () => browsePath('__DRIVES__');
          quickBar.appendChild(allBtn);
        }
        for (const loc of (data.quick || [])) {
          const b = document.createElement('button');
          b.className = 'chip';
          b.textContent = loc.label;
          b.onclick = () => browsePath(loc.path);
          quickBar.appendChild(b);
        }
        renderBrowseEntries();
      } catch (e) { listEl.innerHTML = '<div class="status-note">Could not reach PC.</div>'; }
    }

    function goUp() { if (currentParentPath) browsePath(currentParentPath); }

    function renderBrowseEntries() {
      const listEl = document.getElementById('pcFileList');
      const query = document.getElementById('searchInput').value.trim().toLowerCase();
      const filtered = query ? browseEntries.filter(e => e.name.toLowerCase().includes(query)) : browseEntries;
      if (!filtered.length) { listEl.innerHTML = '<div class="status-note">No matching files or folders.</div>'; return; }
      listEl.innerHTML = '';
      for (const item of filtered) {
        const div = document.createElement('div');
        if (item.is_dir) {
          div.className = 'file-item folder';
          div.onclick = () => browsePath(item.path);
          div.innerHTML = `<div class="file-info"><span class="file-name">&#128193; ${escapeHtml(item.name)}</span><span class="file-meta">${escapeHtml(item.meta || 'Folder')}</span></div><span class="badge open">Open</span>`;
        } else {
          div.className = 'file-item';
          div.innerHTML = `<div class="file-info"><span class="file-name">${escapeHtml(item.name)}</span><span class="file-meta">${formatBytes(item.size)}</span></div><a class="badge dl" href="/download?path=${encodeURIComponent(item.path)}" download>Download</a>`;
        }
        listEl.appendChild(div);
      }
    }

    function createKeepAliveWavUrl() {
      const sampleRate = 8000, numSamples = sampleRate * 2;
      const buffer = new ArrayBuffer(44 + numSamples * 2);
      const view = new DataView(buffer);
      const writeStr = (off, str) => { for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i)); };
      writeStr(0, 'RIFF'); view.setUint32(4, 36 + numSamples * 2, true); writeStr(8, 'WAVE');
      writeStr(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
      view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate * 2, true);
      view.setUint16(32, 2, true); view.setUint16(34, 16, true);
      writeStr(36, 'data'); view.setUint32(40, numSamples * 2, true);
      for (let i = 0; i < numSamples; i++) view.setInt16(44 + i * 2, Math.round(Math.sin((2 * Math.PI * 25 * i) / sampleRate) * 12), true);
      return URL.createObjectURL(new Blob([buffer], { type: 'audio/wav' }));
    }

    function startBackgroundKeepAlive() {
      try {
        if (!bgAudioUrl) bgAudioUrl = createKeepAliveWavUrl();
        if (!bgAudio) { bgAudio = new Audio(bgAudioUrl); bgAudio.loop = true; bgAudio.volume = 0.05; }
        bgAudio.play().then(() => {
          if ('mediaSession' in navigator) {
            navigator.mediaSession.metadata = new MediaMetadata({ title: 'Transferring files...', artist: 'PC Drop', album: 'Local Transfer' });
            navigator.mediaSession.playbackState = 'playing';
          }
        }).catch(() => {});
      } catch (e) {}
    }

    function stopBackgroundKeepAlive() {
      if (bgAudio) { bgAudio.pause(); bgAudio.currentTime = 0; }
      if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'none';
    }

    function notifySenderComplete(count, destLabel) {
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        [523.25, 659.25, 783.99].forEach((freq, idx) => {
          const osc = ctx.createOscillator(), gain = ctx.createGain();
          osc.type = 'sine'; osc.frequency.value = freq;
          gain.gain.setValueAtTime(0.15, ctx.currentTime + idx * 0.12);
          gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + idx * 0.12 + 0.4);
          osc.connect(gain); gain.connect(ctx.destination);
          osc.start(ctx.currentTime + idx * 0.12); osc.stop(ctx.currentTime + idx * 0.12 + 0.4);
        });
      } catch (e) {}
      if ('vibrate' in navigator) navigator.vibrate([200, 100, 200]);
      if ('Notification' in window && Notification.permission === 'granted') {
        try { new Notification('PC Drop — Transfer Complete', { body: `Sent ${count} file${count !== 1 ? 's' : ''} to ${destLabel}.` }); } catch (e) {}
      }
    }

    function triggerImmediateWake() {
      if (typeof wakeUpTrigger === 'function') { const fn = wakeUpTrigger; wakeUpTrigger = null; fn(); }
    }
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') triggerImmediateWake(); });
    window.addEventListener('online', triggerImmediateWake);
    window.addEventListener('focus', triggerImmediateWake);

    function waitInterruptible(ms) {
      return new Promise((resolve) => {
        const timer = setTimeout(() => { wakeUpTrigger = null; resolve(); }, ms);
        wakeUpTrigger = () => { clearTimeout(timer); resolve(); };
      });
    }

    function itemCurrentBytes(item) {
      if (item.cancelled || item.status === 'cancelled') return 0;
      if (item.status === 'done') return item.file.size;
      let inflight = 0;
      for (const k in item.inFlight) inflight += item.inFlight[k];
      return Math.min(item.file.size, item.uploadedBytes + inflight);
    }

    function scheduleSmoothRender() {
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        if (!activeBatch.length) return;

        let totalBytes = 0;
        let currentBytes = 0;
        let totalInFlight = 0;

        for (const item of activeBatch) {
          const cur = itemCurrentBytes(item);
          if (!item.cancelled) {
            totalBytes += item.file.size;
            currentBytes += cur;
            for (const k in item.inFlight) totalInFlight += item.inFlight[k];
          }
          const fillEl = document.getElementById('qfill_' + item.id);
          const metaEl = document.getElementById('qmeta_' + item.id);
          const badgeEl = document.getElementById('qbadge_' + item.id);
          const pctF = item.file.size > 0 ? Math.min(100, (cur / item.file.size) * 100) : (item.status === 'done' ? 100 : 0);
          if (fillEl && !item.cancelled) fillEl.style.width = pctF.toFixed(1) + '%';
          if (metaEl && !item.cancelled) metaEl.textContent = `${formatBytes(cur)} / ${formatBytes(item.file.size)}`;
          if (badgeEl && item.status === 'active') badgeEl.textContent = Math.round(pctF) + '%';
        }

        const pct = totalBytes > 0 ? Math.min(100, (currentBytes / totalBytes) * 100) : 100;
        const elapsedSec = Math.max((Date.now() - sessionStartTime) / 1000, 0.1);
        const speedMBs = ((sessionBytesSent + totalInFlight) / 1048576) / elapsedSec;
        const speedMbps = speedMBs * 8;

        progressFill.style.width = pct.toFixed(2) + '%';
        pctText.textContent = Math.round(pct) + '%';
        detailsText.textContent = `${(currentBytes / 1048576).toFixed(1)} / ${(totalBytes / 1048576).toFixed(1)} MB • ${speedMBs.toFixed(1)} MB/s (${speedMbps.toFixed(0)} Mbps)`;

        const now = Date.now();
        if (isRunning && now - lastMediaSessionUpdate >= 1000 && 'mediaSession' in navigator && navigator.mediaSession.metadata) {
          lastMediaSessionUpdate = now;
          navigator.mediaSession.metadata.title = `Transferring (${Math.round(pct)}% • ${speedMbps.toFixed(0)} Mbps)`;
        }
      });
    }

    function refreshUploadBtn() {
      if (isRunning) return;
      const pending = queue.filter(q => q.status === 'queued');
      const totalSize = pending.reduce((acc, q) => acc + q.file.size, 0);
      uploadBtn.disabled = pending.length === 0;
      uploadBtn.onclick = startAllInOneGo;
      const tgtShort = selectedTarget.name.split(' (')[0];
      uploadBtn.textContent = pending.length
        ? `Send ${pending.length} File${pending.length > 1 ? 's' : ''} (${formatBytes(totalSize)}) to ${tgtShort}`
        : `Select Files to Send to ${tgtShort}`;
    }

    function addFilesToQueue(fileEntries) {
      // fileEntries: [{ file: File, relPath: string }]
      if (!fileEntries.length) return;
      for (const entry of fileEntries) {
        const f = entry.file;
        const rel = entry.relPath || f.webkitRelativePath || f.name;
        if (!queue.some(item => item.relPath === rel && item.file.size === f.size && item.status !== 'done' && item.status !== 'cancelled')) {
          queue.push({
            id: Math.random().toString(36).slice(2),
            file: f,
            relPath: rel,
            remoteFileId: null,
            status: 'queued',
            cancelled: false,
            uploadedBytes: 0,
            inFlight: {},
            remainingChunks: 0,
            activeXhrs: new Set()
          });
        }
      }
      toast.style.display = 'none';
      renderQueue();
      refreshUploadBtn();
    }

    async function extractDroppedItems(dataTransfer) {
      const results = [];
      const items = dataTransfer.items ? Array.from(dataTransfer.items) : [];
      const entries = items.map(it => it.webkitGetAsEntry ? it.webkitGetAsEntry() : null).filter(Boolean);

      if (entries.length) {
        async function walkEntry(entry, prefix) {
          if (entry.isFile) {
            await new Promise((resolve) => {
              entry.file((file) => {
                results.push({ file, relPath: prefix ? `${prefix}/${file.name}` : file.name });
                resolve();
              }, () => resolve());
            });
          } else if (entry.isDirectory) {
            const dirReader = entry.createReader();
            const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
            let batch;
            do {
              batch = await new Promise((resolve) => dirReader.readEntries(resolve, () => resolve([])));
              for (const child of batch) {
                await walkEntry(child, nextPrefix);
              }
            } while (batch.length > 0);
          }
        }
        for (const ent of entries) {
          await walkEntry(ent, '');
        }
        return results;
      }

      for (const f of Array.from(dataTransfer.files || [])) {
        results.push({ file: f, relPath: f.webkitRelativePath || f.name });
      }
      return results;
    }

    async function cancelSingleUploadFile(itemId) {
      const item = queue.find(q => q.id === itemId);
      if (!item || item.status === 'done') return;

      if (!isRunning) {
        queue = queue.filter(q => q.id !== itemId);
        renderQueue();
        refreshUploadBtn();
        return;
      }

      item.cancelled = true;
      item.status = 'cancelled';
      item.uploadedBytes = 0;
      item.inFlight = {};
      for (const xhr of Array.from(item.activeXhrs)) {
        try { xhr.abort(); } catch (e) {}
      }
      item.activeXhrs.clear();
      renderQueue();
      scheduleSmoothRender();

      if (currentSessionId) {
        try {
          if (currentTransferMode === 'relay' && item.remoteFileId !== null) {
            await fetch(`/api/relay/cancel_file?offer_id=${encodeURIComponent(currentSessionId)}&file_id=${encodeURIComponent(item.remoteFileId)}`, { method: 'POST' });
          } else {
            const qs = new URLSearchParams({ session_id: currentSessionId, filename: item.relPath });
            await fetch('/cancel_file?' + qs.toString(), { method: 'POST' });
          }
        } catch (e) {}
      }

      if (queue.every(q => q.cancelled || q.status === 'done' || q.status === 'cancelled')) {
        triggerImmediateWake();
      }
    }

    function clearFinished() {
      queue = queue.filter(q => q.status !== 'done' && q.status !== 'cancelled');
      renderQueue();
      if (!isRunning) {
        progressWrap.style.display = 'none'; toast.style.display = 'none'; clearBtn.style.display = 'none';
        refreshUploadBtn();
      }
    }

    function renderQueue() {
      fileListEl.innerHTML = '';
      for (const item of queue) {
        const div = document.createElement('div');
        div.className = 'file-item';
        const isCanc = item.status === 'cancelled';
        const isDone = item.status === 'done';
        const cur = itemCurrentBytes(item);
        const pct = item.file.size > 0 ? Math.min(100, (cur / item.file.size) * 100) : (isDone ? 100 : 0);
        const badgeText = isDone ? 'Done' : (isCanc ? 'Cancelled' : (item.status === 'active' ? `${Math.round(pct)}%` : 'Queued'));
        const xBtn = (!isDone && !isCanc)
          ? `<button class="x-btn" title="Cancel this file" onclick="cancelSingleUploadFile('${item.id}')">${X_SVG}</button>`
          : '';
        div.innerHTML = `
          <div class="file-info">
            <span class="file-name" style="${isCanc ? 'text-decoration:line-through;opacity:0.5;' : ''}">${escapeHtml(item.relPath)}</span>
            <span class="file-meta" id="qmeta_${item.id}">${isCanc ? 'Cancelled' : `${formatBytes(cur)} / ${formatBytes(item.file.size)}`}</span>
            ${!isCanc ? `<div class="mini-track"><div class="mini-fill" id="qfill_${item.id}" style="width:${pct.toFixed(1)}%"></div></div>` : ''}
          </div>
          <div class="row-actions">
            <span class="badge ${item.status}" id="qbadge_${item.id}">${badgeText}</span>
            ${xBtn}
          </div>
        `;
        fileListEl.appendChild(div);
      }
    }

    fileInput.addEventListener('change', (e) => {
      addFilesToQueue(Array.from(e.target.files).map(f => ({ file: f, relPath: f.name })));
      fileInput.value = '';
    });
    folderInput.addEventListener('change', (e) => {
      addFilesToQueue(Array.from(e.target.files).map(f => ({ file: f, relPath: f.webkitRelativePath || f.name })));
      folderInput.value = '';
    });
    ['dragenter', 'dragover'].forEach(evt => dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.add('dragover'); }));
    ['dragleave', 'drop'].forEach(evt => dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.remove('dragover'); }));
    dropzone.addEventListener('drop', async (e) => {
      const extracted = await extractDroppedItems(e.dataTransfer);
      addFilesToQueue(extracted);
    });

    async function cancelActiveUpload() {
      cancelRequested = true;
      triggerImmediateWake();
      for (const item of queue) {
        if (item.status !== 'done') {
          item.cancelled = true;
          item.status = 'cancelled';
          item.inFlight = {};
          for (const xhr of Array.from(item.activeXhrs)) {
            try { xhr.abort(); } catch (e) {}
          }
          item.activeXhrs.clear();
        }
      }
      if (currentSessionId) {
        const sid = currentSessionId;
        const mode = currentTransferMode;
        currentSessionId = null;
        try {
          if (mode === 'relay') {
            await fetch(`/api/relay/respond?offer_id=${encodeURIComponent(sid)}&action=cancelled`, { method: 'POST' });
          } else {
            await fetch('/cancel_session?session_id=' + encodeURIComponent(sid), { method: 'POST' });
          }
        } catch (e) {}
      }
    }

    async function requestHostApproval(pendingItems) {
      const payload = { files: pendingItems.map(q => ({ name: q.relPath, size: q.file.size })), total_bytes: pendingItems.reduce((acc, q) => acc + q.file.size, 0) };
      const res = await fetch('/request_upload', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await res.json();
      currentSessionId = data.session_id;
      if (data.status === 'approved') return data.session_id;

      toast.className = 'toast warn';
      toast.textContent = 'Approval requested on PC — tap Accept on your PC screen.';
      while (true) {
        if (cancelRequested) throw new Error('Transfer cancelled.');
        await waitInterruptible(600);
        if (cancelRequested) throw new Error('Transfer cancelled.');
        try {
          const poll = await fetch('/approval_status?session_id=' + encodeURIComponent(currentSessionId), { cache: 'no-store' });
          const st = await poll.json();
          if (st.status === 'approved') { toast.style.display = 'none'; return currentSessionId; }
          if (st.status === 'rejected') throw new Error('Transfer declined by PC.');
          if (st.status === 'cancelled') throw new Error('Transfer cancelled by PC.');
        } catch (err) {
          if (err.message.includes('declined') || err.message.includes('cancelled')) throw err;
        }
      }
    }

    async function requestPhoneRelayApproval(pendingItems, targetDev) {
      pendingItems.forEach((it, idx) => { it.remoteFileId = String(idx); });
      const payload = {
        target_client_id: targetDev.id,
        files: pendingItems.map(q => ({ id: q.remoteFileId, name: q.relPath, size: q.file.size })),
        total_bytes: pendingItems.reduce((acc, q) => acc + q.file.size, 0)
      };
      const res = await fetch('/api/relay/offer', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      if (!res.ok) throw new Error('Target phone is offline.');
      const data = await res.json();
      currentSessionId = data.offer_id;

      toast.className = 'toast warn';
      toast.textContent = `Waiting for ${targetDev.name} to tap Accept...`;
      while (true) {
        if (cancelRequested) throw new Error('Transfer cancelled.');
        await waitInterruptible(600);
        if (cancelRequested) throw new Error('Transfer cancelled.');
        try {
          const poll = await fetch('/api/relay/info?offer_id=' + encodeURIComponent(currentSessionId), { cache: 'no-store' });
          if (!poll.ok) throw new Error('Relay session closed.');
          const st = await poll.json();
          if (st.status === 'accepted') { toast.style.display = 'none'; return currentSessionId; }
          if (st.status === 'rejected') throw new Error(`Declined by ${targetDev.name}.`);
          if (st.status === 'cancelled') throw new Error('Transfer cancelled.');
        } catch (err) {
          if (err.message.includes('Declined') || err.message.includes('cancelled') || err.message.includes('closed')) throw err;
        }
      }
    }

    async function getVerifiedChunks(sessionId, item) {
      while (!cancelRequested && !item.cancelled) {
        try {
          const params = new URLSearchParams({ session_id: sessionId, filename: item.relPath, total: item.file.size.toString() });
          const res = await fetch('/status?' + params.toString(), { cache: 'no-store' });
          if (res.status === 410) {
            const txt = await res.text();
            if (txt.includes('FILE_CANCELLED')) { item.cancelled = true; item.status = 'cancelled'; return null; }
            cancelRequested = true; return null;
          }
          if (res.status === 403) { cancelRequested = true; return null; }
          if (res.ok) return await res.json();
        } catch (e) {}
        await waitInterruptible(400);
      }
      return null;
    }

    function sendChunkWithRetry(sessionId, item, offset, chunkBlob) {
      return new Promise(async (resolve, reject) => {
        while (!cancelRequested && !item.cancelled) {
          try {
            await new Promise((resOk, resErr) => {
              const xhr = new XMLHttpRequest();
              item.activeXhrs.add(xhr);
              let endpoint;
              if (currentTransferMode === 'relay') {
                const params = new URLSearchParams({ offer_id: sessionId, file_id: item.remoteFileId, offset: offset.toString() });
                endpoint = '/api/relay/upload_chunk?' + params.toString();
              } else {
                const params = new URLSearchParams({ session_id: sessionId, filename: item.relPath, offset: offset.toString(), total: item.file.size.toString() });
                endpoint = '/upload_chunk?' + params.toString();
              }
              xhr.open('POST', endpoint, true);
              xhr.setRequestHeader('Content-Type', 'application/octet-stream');
              xhr.timeout = 60000;
              xhr.upload.onprogress = (e) => {
                if (e.lengthComputable && !cancelRequested && !item.cancelled) {
                  item.inFlight[offset] = e.loaded;
                  scheduleSmoothRender();
                }
              };
              xhr.onload = () => {
                item.activeXhrs.delete(xhr);
                if (xhr.status === 200) resOk();
                else if (xhr.status === 410) {
                  if ((xhr.responseText || '').includes('FILE_CANCELLED')) {
                    item.cancelled = true; item.status = 'cancelled'; item.uploadedBytes = 0; item.inFlight = {};
                    for (const ox of Array.from(item.activeXhrs)) { try { ox.abort(); } catch (e) {} }
                    item.activeXhrs.clear();
                    resErr(new Error('FILE_CANCELLED'));
                  } else {
                    cancelRequested = true; resErr(new Error('SESSION_CANCELLED'));
                  }
                } else if (xhr.status === 403) {
                  cancelRequested = true; resErr(new Error('SESSION_CANCELLED'));
                } else resErr(new Error('HTTP_' + xhr.status));
              };
              xhr.onerror = () => { item.activeXhrs.delete(xhr); resErr(new Error('NET')); };
              xhr.ontimeout = () => { item.activeXhrs.delete(xhr); resErr(new Error('TIMEOUT')); };
              xhr.onabort = () => { item.activeXhrs.delete(xhr); resErr(new Error('FILE_CANCELLED')); };
              xhr.send(chunkBlob);
            });
            toast.style.display = 'none'; resolve(); return;
          } catch (err) {
            delete item.inFlight[offset];
            scheduleSmoothRender();
            if (cancelRequested || item.cancelled || (err && (err.message === 'FILE_CANCELLED' || err.message === 'SESSION_CANCELLED'))) {
              reject(err); return;
            }
            toast.className = 'toast warn';
            toast.textContent = 'Paused at ' + pctText.textContent + ' — auto-resuming...';
            await waitInterruptible(400);
          }
        }
        reject(new Error('CANCELLED'));
      });
    }

    async function finalizeFile(sessionId, item) {
      if (currentTransferMode === 'relay') {
        try {
          const res = await fetch(`/api/relay/finalize?offer_id=${encodeURIComponent(sessionId)}&file_id=${encodeURIComponent(item.remoteFileId)}`, { method: 'POST', cache: 'no-store' });
          return res.ok;
        } catch (e) { return false; }
      }
      while (!cancelRequested && !item.cancelled) {
        try {
          const res = await fetch('/finalize?' + new URLSearchParams({ session_id: sessionId, filename: item.relPath, total: item.file.size.toString() }), { method: 'POST', cache: 'no-store' });
          if (res.status === 410) {
            const txt = await res.text();
            if (txt.includes('FILE_CANCELLED')) { item.cancelled = true; item.status = 'cancelled'; return false; }
            cancelRequested = true; return false;
          }
          if (res.status === 403) { cancelRequested = true; return false; }
          if (res.ok) return true;
        } catch (e) {}
        await waitInterruptible(400);
      }
      return false;
    }

    async function startAllInOneGo() {
      if (isRunning) return;
      const pendingItems = queue.filter(q => q.status === 'queued' && !q.cancelled);
      if (!pendingItems.length) return;
      if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission().catch(() => {});

      const targetSnap = Object.assign({}, selectedTarget);
      currentTransferMode = targetSnap.id === 'host_pc' ? 'host' : 'relay';
      isRunning = true;
      cancelRequested = false;
      currentSessionId = null;
      activeBatch = pendingItems;
      uploadBtn.disabled = true;
      uploadBtn.textContent = `Waiting for ${targetSnap.name.split(' (')[0]}...`;
      showWebProgress();
      progressFill.style.width = '0%';
      pctText.textContent = '0%';
      detailsText.textContent = 'Waiting for approval...';
      statusNote.textContent = `Waiting for ${targetSnap.name} to tap Accept...`;

      let sessionId;
      try {
        sessionId = currentTransferMode === 'relay'
          ? await requestPhoneRelayApproval(pendingItems, targetSnap)
          : await requestHostApproval(pendingItems);
      } catch (err) {
        isRunning = false;
        currentSessionId = null;
        progressWrap.style.display = 'none';
        toast.className = 'toast error'; toast.textContent = err.message;
        uploadBtn.disabled = false; uploadBtn.textContent = 'Retry Send';
        return;
      }

      startBackgroundKeepAlive();
      progressFill.style.background = 'var(--sky)';
      uploadBtn.textContent = 'Sending...';

      sessionBytesSent = 0;
      sessionStartTime = Date.now();
      lastMediaSessionUpdate = 0;

      const globalChunks = [];
      for (const item of pendingItems) {
        if (cancelRequested) break;
        if (item.cancelled) continue;
        item.status = 'active';
        item.inFlight = {};
        const file = item.file;

        if (currentTransferMode === 'relay') {
          const fileChunks = [];
          if (file.size === 0) fileChunks.push({ item, file, offset: 0, end: 0 });
          else {
            for (let off = 0; off < file.size; off += CHUNK_SIZE) {
              fileChunks.push({ item, file, offset: off, end: Math.min(off + CHUNK_SIZE, file.size) });
            }
          }
          item.uploadedBytes = 0;
          item.remainingChunks = fileChunks.length;
          globalChunks.push(...fileChunks);
          continue;
        }

        const serverState = await getVerifiedChunks(sessionId, item);
        if (!serverState || cancelRequested || item.cancelled) continue;
        if (serverState.complete) { item.uploadedBytes = file.size; item.status = 'done'; continue; }
        const verifiedMap = serverState.chunks || {};
        let alreadyBytes = 0;
        const fileChunks = [];
        if (file.size === 0) { fileChunks.push({ item, file, offset: 0, end: 0 }); }
        else {
          for (let off = 0; off < file.size; off += CHUNK_SIZE) {
            const end = Math.min(off + CHUNK_SIZE, file.size);
            if (verifiedMap[String(off)] === (end - off)) alreadyBytes += (end - off);
            else fileChunks.push({ item, file, offset: off, end });
          }
        }
        item.uploadedBytes = alreadyBytes;
        item.remainingChunks = fileChunks.length;
        if (fileChunks.length === 0) {
          const ok = await finalizeFile(sessionId, item);
          if (ok) { item.uploadedBytes = file.size; item.status = 'done'; }
        } else globalChunks.push(...fileChunks);
      }

      renderQueue();
      scheduleSmoothRender();
      statusNote.textContent = `Transferring to ${targetSnap.name}...`;

      const workerCount = currentTransferMode === 'relay' ? 1 : Math.min(CONCURRENCY, globalChunks.length);
      let nextIdx = 0;
      const workers = Array.from({ length: Math.max(1, workerCount) }, async () => {
        while (!cancelRequested) {
          const cIdx = nextIdx++;
          if (cIdx >= globalChunks.length) break;
          const { item, file, offset, end } = globalChunks[cIdx];
          if (item.cancelled) continue;
          try {
            await sendChunkWithRetry(sessionId, item, offset, file.slice(offset, end));
          } catch (e) {
            delete item.inFlight[offset];
            renderQueue();
            scheduleSmoothRender();
            if (cancelRequested) break;
            continue;
          }
          delete item.inFlight[offset];
          if (cancelRequested || item.cancelled) continue;

          const chunkLen = end - offset;
          item.uploadedBytes += chunkLen;
          sessionBytesSent += chunkLen;
          item.remainingChunks -= 1;
          if (item.remainingChunks === 0) {
            const ok = await finalizeFile(sessionId, item);
            if (ok) {
              item.uploadedBytes = file.size;
              item.status = 'done';
              renderQueue();
            }
          }
          scheduleSmoothRender();
        }
      });

      await Promise.all(workers);

      isRunning = false;
      currentSessionId = null;
      stopBackgroundKeepAlive();
      document.getElementById('cancelUploadBtn').style.display = 'none';

      const savedCount = pendingItems.filter(i => i.status === 'done').length;
      if (cancelRequested || savedCount === 0) {
        for (const item of pendingItems) { if (item.status !== 'done') { item.status = 'cancelled'; item.inFlight = {}; } }
        renderQueue();
        progressWrap.style.display = 'none';
        toast.className = 'toast error';
        toast.textContent = 'Transfer cancelled.';
      } else {
        const cancCount = pendingItems.length - savedCount;
        renderQueue();
        progressFill.style.width = '100%';
        progressFill.style.background = 'var(--success)';
        pctText.textContent = '100%';
        statusNote.textContent = cancCount ? `Sent ${savedCount} file(s), ${cancCount} cancelled.` : 'All files transferred & verified.';
        toast.className = 'toast success';
        toast.textContent = `Sent ${savedCount} file${savedCount !== 1 ? 's' : ''} to ${targetSnap.name}!`;
        notifySenderComplete(savedCount, targetSnap.name);
        scheduleHideWebProgress(2500);
      }

      uploadBtn.disabled = false;
      uploadBtn.textContent = 'Select More Files';
      uploadBtn.onclick = () => document.getElementById('fileInput').click();
      clearBtn.style.display = 'inline-block';
    }
  </script>
</body>
</html>
"""


class HighSpeedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        super().server_bind()


class FileTransferHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text, status=200):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _session_info(self, session_id):
        with sessions_guard:
            sess = transfer_sessions.get(session_id)
            if not sess:
                return "unknown", set()
            return sess["status"], set(sess.get("cancelled_files", set()))

    def _serve_relay_file(self, offer, target_f):
        file_size = target_f["size"]
        filename = os.path.basename(target_f["name"]) or "download.bin"
        ascii_name = filename.encode("ascii", "ignore").decode("ascii").replace('"', "") or "download.bin"
        utf8_name = urllib.parse.quote(filename)
        disp = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}"

        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", disp)
        self.send_header("Content-Length", str(file_size))
        self.end_headers()

        if file_size == 0:
            with offer["lock"]:
                target_f["status"] = "Done"
            return

        with offer["lock"]:
            target_f["status"] = "Sending"
        target_f["reader_ready"].set()

        sent = 0
        try:
            while sent < file_size:
                if offer["cancel_event"].is_set() or target_f["cancel_event"].is_set():
                    break
                item = target_f["queue"].get(timeout=30)
                if item is None:
                    break
                self.wfile.write(item)
                sent += len(item)
                with offer["lock"]:
                    target_f["sent"] = min(file_size, sent)
        except Exception:
            pass
        finally:
            if sent == file_size and not offer["cancel_event"].is_set() and not target_f["cancel_event"].is_set():
                with offer["lock"]:
                    target_f["sent"] = file_size
                    target_f["status"] = "Done"
                    if all(x["status"] in ("Done", "Cancelled") for x in offer["files"]):
                        offer["status"] = "done"

    def _serve_relay_zip(self, offer):
        cancel_ev = offer["cancel_event"]
        with offer["lock"]:
            wanted_files = [f for f in offer["files"] if f["status"] != "Cancelled" and not f["cancel_event"].is_set()]

        zip_name = f"PC_Drop_{len(wanted_files)}_files.zip"
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{zip_name}"')
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        stream = ChunkedZipStream(self.wfile, cancel_ev)
        completed = False
        try:
            with zipfile.ZipFile(stream, mode="w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                for f in wanted_files:
                    if cancel_ev.is_set() or f["cancel_event"].is_set():
                        continue
                    with offer["lock"]:
                        f["status"] = "Sending"
                    f["reader_ready"].set()
                    zinfo = zipfile.ZipInfo(
                        filename=sanitize_rel_path(f["name"]),
                        date_time=time.localtime()[:6],
                    )
                    zinfo.compress_type = zipfile.ZIP_STORED
                    zinfo.file_size = f["size"]

                    sent_f = 0
                    with zf.open(zinfo, "w", force_zip64=(f["size"] >= 0xFFFFFFFF)) as zout:
                        while sent_f < f["size"]:
                            if cancel_ev.is_set() or f["cancel_event"].is_set():
                                break
                            chunk = f["queue"].get(timeout=30)
                            if chunk is None:
                                break
                            zout.write(chunk)
                            sent_f += len(chunk)
                            with offer["lock"]:
                                f["sent"] = min(f["size"], sent_f)
                    if sent_f == f["size"] and not cancel_ev.is_set() and not f["cancel_event"].is_set():
                        with offer["lock"]:
                            f["sent"] = f["size"]
                            f["status"] = "Done"
            if not cancel_ev.is_set():
                stream.finish()
                completed = True
        except Exception:
            pass
        finally:
            if completed:
                with offer["lock"]:
                    offer["status"] = "done"

    def _serve_push_zip(self, offer):
        cancel_ev = offer["cancel_event"]
        with offer["lock"]:
            wanted_files = [f for f in offer["files"] if f["status"] != "Cancelled" and not f["cancel_event"].is_set()]
            if offer["start_time"] is None:
                offer["start_time"] = time.time()

        zip_name = f"PC_Drop_{len(wanted_files)}_files.zip"
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{zip_name}"')
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        stream = ChunkedZipStream(self.wfile, cancel_ev)
        start_t = offer["start_time"] or time.time()
        last_ui = 0.0
        completed = False

        try:
            with zipfile.ZipFile(stream, mode="w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                for f in wanted_files:
                    if cancel_ev.is_set() or f["cancel_event"].is_set():
                        continue
                    fpath = f["path"]
                    if not os.path.isfile(fpath):
                        continue
                    with offer["lock"]:
                        f["status"] = "Sending"
                    zinfo = zipfile.ZipInfo(
                        filename=sanitize_rel_path(f["name"]),
                        date_time=time.localtime(os.path.getmtime(fpath))[:6],
                    )
                    zinfo.compress_type = zipfile.ZIP_STORED
                    zinfo.file_size = f["size"]

                    sent_f = 0
                    with zf.open(zinfo, "w", force_zip64=(f["size"] >= 0xFFFFFFFF)) as zout, open(fpath, "rb") as fin:
                        while not cancel_ev.is_set() and not f["cancel_event"].is_set():
                            buf = fin.read(STREAM_BUF)
                            if not buf:
                                break
                            zout.write(buf)
                            sent_f += len(buf)
                            now = time.time()
                            if now - last_ui >= 0.04:
                                last_ui = now
                                with offer["lock"]:
                                    f["sent"] = min(f["size"], sent_f)
                                    act = [x for x in offer["files"] if x["status"] != "Cancelled"]
                                    tot_sent = sum(x["sent"] for x in act)
                                    tot_all = sum(x["size"] for x in act) or 1
                                    ov_pct = min(1.0, tot_sent / tot_all)
                                    elapsed = max(now - start_t, 0.1)
                                    mbs = (tot_sent / 1048576) / elapsed
                                    mbps = mbs * 8
                                    f_pct = f["sent"] / f["size"] if f["size"] > 0 else 1.0
                                    ui_update_transfer(
                                        offer["offer_id"],
                                        f"Sending ZIP to {offer['target_name']} ({int(ov_pct * 100)}% • {mbs:.1f} MB/s / {mbps:.0f} Mbps)",
                                        ov_pct,
                                        {f["id"]: (f_pct, f"{format_size(f['sent'])} / {format_size(f['size'])} ({int(f_pct * 100)}%)")},
                                        state="active",
                                    )
                    if not cancel_ev.is_set() and not f["cancel_event"].is_set():
                        with offer["lock"]:
                            f["sent"] = f["size"]
                            f["status"] = "Done"
                        ui_update_transfer(
                            offer["offer_id"],
                            f"Sending ZIP to {offer['target_name']}...",
                            min(1.0, sum(x["sent"] for x in wanted_files) / (sum(x["size"] for x in wanted_files) or 1)),
                            {f["id"]: (1.0, "Done")},
                            state="active",
                        )
            if not cancel_ev.is_set():
                stream.finish()
                completed = True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            if completed:
                with offer["lock"]:
                    offer["status"] = "done"
                    done_list = [f for f in offer["files"] if f["status"] == "Done"]
                    tot_all = sum(f["size"] for f in done_list) or 1
                    elapsed = max(time.time() - start_t, 0.1)
                    avg_mbs = (tot_all / 1048576) / elapsed
                    all_done = {f["id"]: (1.0 if f["status"] == "Done" else 0.0, "Done" if f["status"] == "Done" else "Cancelled") for f in offer["files"]}
                ui_update_transfer(
                    offer["offer_id"],
                    f"Sent {len(done_list)} file(s) as ZIP to {offer['target_name']} ({format_size(tot_all)} @ {avg_mbs:.1f} MB/s)",
                    1.0,
                    all_done,
                    state="done",
                )
                send_pc_notification("PC Drop — Sent to Phone", f"Sent {len(done_list)} file(s) to {offer['target_name']}")

    def _serve_file_with_range(self, file_path, push_offer=None, push_file=None):
        file_size = os.path.getsize(file_path)
        filename = os.path.basename(file_path)
        ascii_name = filename.encode("ascii", "ignore").decode("ascii").replace('"', "") or "download.bin"
        utf8_name = urllib.parse.quote(filename)
        disp = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}"

        range_header = self.headers.get("Range")
        start, end = 0, file_size - 1
        status = 200

        if range_header and range_header.startswith("bytes=") and file_size > 0:
            try:
                spec = range_header[6:].split(",")[0].strip()
                s_str, e_str = spec.split("-")
                if s_str:
                    start = int(s_str)
                    end = int(e_str) if e_str else file_size - 1
                else:
                    suffix = int(e_str)
                    start = max(0, file_size - suffix)
                    end = file_size - 1
                if start < 0 or start > end or end >= file_size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            except Exception:
                start, end, status = 0, file_size - 1, 200

        length = (end - start + 1) if file_size > 0 else 0
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", disp)
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()

        if length == 0:
            if push_offer and push_file:
                with push_offer["lock"]:
                    push_file["status"] = "Done"
            return

        dl_tid = None
        cancel_ev = push_offer["cancel_event"] if push_offer else threading.Event()
        file_cancel_ev = push_file["cancel_event"] if push_file else cancel_ev

        if not push_offer:
            dl_tid = "serve_" + str(uuid.uuid4())[:8]
            ui_start_transfer(
                dl_tid,
                f"Sending file to {self.client_address[0]}...",
                [{"key": "0", "name": filename, "size": file_size, "status": "Sending..."}],
                lambda: cancel_ev.set(),
                cancel_file_fn=lambda _: cancel_ev.set(),
            )
        else:
            with push_offer["lock"]:
                if push_offer["start_time"] is None:
                    push_offer["start_time"] = time.time()
                push_file["status"] = "Sending"

        sent = 0
        start_t = time.time()
        last_ui = 0.0
        completed = False

        try:
            with open(file_path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0 and not cancel_ev.is_set() and not file_cancel_ev.is_set():
                    buf = f.read(min(STREAM_BUF, remaining))
                    if not buf:
                        break
                    self.wfile.write(buf)
                    n = len(buf)
                    remaining -= n
                    sent += n

                    now = time.time()
                    if now - last_ui >= 0.04:
                        last_ui = now
                        if push_offer and push_file:
                            with push_offer["lock"]:
                                push_file["sent"] = min(file_size, start + sent)
                                act = [x for x in push_offer["files"] if x["status"] != "Cancelled"]
                                tot_sent = sum(x["sent"] for x in act)
                                tot_all = sum(x["size"] for x in act) or 1
                                overall_pct = min(1.0, tot_sent / tot_all)
                                elapsed = max(now - (push_offer["start_time"] or start_t), 0.1)
                                mbs = (tot_sent / 1048576) / elapsed
                                mbps = mbs * 8
                                f_pct = push_file["sent"] / file_size if file_size > 0 else 1.0
                                ui_update_transfer(
                                    push_offer["offer_id"],
                                    f"Sending to {push_offer['target_name']} ({int(overall_pct * 100)}% • {mbs:.1f} MB/s / {mbps:.0f} Mbps)",
                                    overall_pct,
                                    {push_file["id"]: (f_pct, f"{format_size(push_file['sent'])} / {format_size(file_size)} ({int(f_pct * 100)}%)")},
                                    state="active",
                                )
                        elif dl_tid:
                            pct = (start + sent) / file_size if file_size > 0 else 1.0
                            elapsed = max(now - start_t, 0.1)
                            mbs = (sent / 1048576) / elapsed
                            mbps = mbs * 8
                            ui_update_transfer(
                                dl_tid,
                                f"Sending to {self.client_address[0]} ({int(pct * 100)}% • {mbs:.1f} MB/s / {mbps:.0f} Mbps)",
                                pct,
                                {"0": (pct, f"{format_size(start + sent)} / {format_size(file_size)} ({int(pct * 100)}%)")},
                                state="active",
                            )
            completed = (sent == length) and not cancel_ev.is_set() and not file_cancel_ev.is_set()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            if push_offer and push_file:
                if completed:
                    with push_offer["lock"]:
                        push_file["sent"] = file_size
                        push_file["status"] = "Done"
                        all_finished = all(x["status"] in ("Done", "Cancelled") for x in push_offer["files"])
                        done_list = [x for x in push_offer["files"] if x["status"] == "Done"]
                        act = [x for x in push_offer["files"] if x["status"] != "Cancelled"]
                        tot_sent = sum(x["sent"] for x in act)
                        tot_all = sum(x["size"] for x in act) or 1
                        overall_pct = min(1.0, tot_sent / tot_all)
                        elapsed = max(time.time() - (push_offer["start_time"] or start_t), 0.1)
                        avg_mbs = (tot_sent / 1048576) / elapsed
                        if all_finished:
                            push_offer["status"] = "done"
                    if all_finished:
                        ui_update_transfer(
                            push_offer["offer_id"],
                            f"Sent {len(done_list)} file(s) to {push_offer['target_name']} ({format_size(tot_all)} @ {avg_mbs:.1f} MB/s)",
                            1.0,
                            {push_file["id"]: (1.0, "Done")},
                            state="done",
                        )
                        send_pc_notification(
                            "PC Drop — Sent to Phone",
                            f"Sent {len(done_list)} file(s) to {push_offer['target_name']}",
                        )
                    else:
                        ui_update_transfer(
                            push_offer["offer_id"],
                            f"Sending to {push_offer['target_name']} ({int(overall_pct * 100)}%)",
                            overall_pct,
                            {push_file["id"]: (1.0, "Done")},
                            state="active",
                        )
            elif dl_tid:
                if completed:
                    elapsed = max(time.time() - start_t, 0.1)
                    avg_mbs = (sent / 1048576) / elapsed
                    ui_update_transfer(
                        dl_tid,
                        f"Sent {filename[:24]} ({format_size(file_size)} @ {avg_mbs:.1f} MB/s)",
                        1.0,
                        {"0": (1.0, "Done")},
                        state="done",
                    )
                elif cancel_ev.is_set():
                    ui_update_transfer(dl_tid, f"Cancelled sending {filename[:24]}", 0.0, {"0": (0.0, "Cancelled")}, state="cancelled")
                else:
                    ui_update_transfer(dl_tid, "Transfer interrupted", 0.0, {}, state="cancelled")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if parsed.path in ("/", "/upload"):
            body = APP_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif parsed.path == "/manifest.json":
            body = MANIFEST_JSON.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/manifest+json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif parsed.path == "/icon.png":
            png_bytes = get_web_icon_png()
            if png_bytes:
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Content-Length", str(len(png_bytes)))
                self.end_headers()
                self.wfile.write(png_bytes)
            else:
                svg_bytes = FALLBACK_PD_SVG.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(svg_bytes)))
                self.end_headers()
                self.wfile.write(svg_bytes)

        elif parsed.path == "/favicon.ico":
            ico_bytes = get_web_icon_ico()
            if ico_bytes:
                self.send_response(200)
                self.send_header("Content-Type", "image/x-icon")
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Content-Length", str(len(ico_bytes)))
                self.end_headers()
                self.wfile.write(ico_bytes)
            else:
                self.send_error(404)

        elif parsed.path == "/network_info":
            self._send_json({"device": DEVICE_NAME, "network": get_connected_network_name(), "ip": get_local_ip()})

        elif parsed.path == "/api/devices":
            excl = params.get("exclude", [""])[0]
            self._send_json({"devices": get_active_devices(exclude_client_id=excl)})

        elif parsed.path == "/approval_status":
            session_id = params.get("session_id", [""])[0]
            st, _ = self._session_info(session_id)
            self._send_json({"status": st})

        elif parsed.path == "/api/client/poll":
            cid = params.get("client_id", [""])[0]
            ua = self.headers.get("User-Agent", "")
            with web_clients_guard:
                client = web_clients.get(cid)
                if not client:
                    client = {
                        "id": cid,
                        "name": parse_device_name(ua, self.client_address[0]),
                        "ip": self.client_address[0],
                        "is_mobile": is_mobile_ua(ua),
                        "last_seen": time.time(),
                        "event": threading.Event(),
                        "pending_offers": [],
                    }
                    web_clients[cid] = client
                client["last_seen"] = time.time()
                if client["pending_offers"]:
                    evts = list(client["pending_offers"])
                    client["pending_offers"].clear()
                    client["event"].clear()
                    self._send_json({"events": evts})
                    return
                ev = client["event"]

            ev.wait(timeout=15)
            with web_clients_guard:
                client = web_clients.get(cid)
                if not client:
                    self._send_json({"events": []})
                    return
                client["last_seen"] = time.time()
                evts = list(client["pending_offers"])
                client["pending_offers"].clear()
                client["event"].clear()
            self._send_json({"events": evts})

        elif parsed.path == "/api/push/info":
            offer_id = params.get("offer_id", [""])[0]
            with pushes_guard:
                offer = outgoing_pushes.get(offer_id)
            if not offer:
                self._send_json({"error": "Offer not found"}, status=404)
                return
            with offer["lock"]:
                payload = {
                    "offer_id": offer["offer_id"],
                    "sender": offer["sender"],
                    "status": offer["status"],
                    "total_bytes": offer["total_bytes"],
                    "files": [
                        {"id": f["id"], "name": f["name"], "size": f["size"], "sent": f["sent"], "status": f["status"]}
                        for f in offer["files"]
                    ],
                }
            self._send_json(payload)

        elif parsed.path == "/api/push/download":
            offer_id = params.get("offer_id", [""])[0]
            file_id = params.get("file_id", [""])[0]
            with pushes_guard:
                offer = outgoing_pushes.get(offer_id)
            if not offer or offer["status"] in ("rejected", "cancelled"):
                self._send_text("SESSION_CANCELLED", status=410)
                return
            target_f = next((f for f in offer["files"] if f["id"] == file_id), None)
            if not target_f or target_f["cancel_event"].is_set() or target_f["status"] == "Cancelled":
                self._send_text("FILE_CANCELLED", status=410)
                return
            if not os.path.isfile(target_f["path"]):
                self.send_error(404, "File not found")
                return
            self._serve_file_with_range(target_f["path"], push_offer=offer, push_file=target_f)

        elif parsed.path == "/api/push/download_zip":
            offer_id = params.get("offer_id", [""])[0]
            with pushes_guard:
                offer = outgoing_pushes.get(offer_id)
            if not offer or offer["status"] in ("rejected", "cancelled"):
                self._send_text("SESSION_CANCELLED", status=410)
                return
            self._serve_push_zip(offer)

        # ---- PHONE-TO-PHONE RELAY GET ENDPOINTS ----
        elif parsed.path == "/api/relay/info":
            offer_id = params.get("offer_id", [""])[0]
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if not offer:
                self._send_json({"error": "Offer not found"}, status=404)
                return
            with offer["lock"]:
                payload = {
                    "offer_id": offer["offer_id"],
                    "sender": offer["sender"],
                    "status": offer["status"],
                    "total_bytes": offer["total_bytes"],
                    "files": [
                        {"id": f["id"], "name": f["name"], "size": f["size"], "sent": f["sent"], "status": f["status"]}
                        for f in offer["files"]
                    ],
                }
            self._send_json(payload)

        elif parsed.path == "/api/relay/download":
            offer_id = params.get("offer_id", [""])[0]
            file_id = params.get("file_id", [""])[0]
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if not offer or offer["status"] in ("rejected", "cancelled"):
                self._send_text("SESSION_CANCELLED", status=410)
                return
            target_f = next((f for f in offer["files"] if f["id"] == file_id), None)
            if not target_f or target_f["cancel_event"].is_set() or target_f["status"] == "Cancelled":
                self._send_text("FILE_CANCELLED", status=410)
                return
            self._serve_relay_file(offer, target_f)

        elif parsed.path == "/api/relay/download_zip":
            offer_id = params.get("offer_id", [""])[0]
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if not offer or offer["status"] in ("rejected", "cancelled"):
                self._send_text("SESSION_CANCELLED", status=410)
                return
            self._serve_relay_zip(offer)

        elif parsed.path == "/api/browse":
            req_path = params.get("path", [""])[0]
            if not ALLOW_ALL_DRIVES:
                base_dir = os.path.abspath(UPLOAD_DIR)
                target = base_dir if (not req_path or req_path == "__DRIVES__") else os.path.abspath(req_path)
                if not is_within_upload_dir(target):
                    target = base_dir
                quick = [{"label": "Save Folder", "path": base_dir}]
            else:
                quick = get_quick_locations()
                if not req_path or req_path == "__DRIVES__":
                    entries = []
                    for drv in get_available_drives():
                        meta_str = "Local Drive"
                        try:
                            usage = shutil.disk_usage(drv)
                            meta_str = f"{usage.free / (1024**3):.1f} GB free of {usage.total / (1024**3):.1f} GB"
                        except Exception:
                            pass
                        entries.append({"name": drv, "path": drv, "is_dir": True, "size": 0, "meta": meta_str})
                    self._send_json({
                        "current": "__DRIVES__",
                        "parent": None,
                        "allow_all": True,
                        "quick": quick,
                        "entries": entries,
                    })
                    return
                target = os.path.abspath(req_path)

            if not os.path.isdir(target):
                self._send_json({"error": "Folder not found"}, status=404)
                return

            dirs, files = [], []
            try:
                for entry in os.scandir(target):
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            dirs.append({"name": entry.name, "path": entry.path, "is_dir": True, "size": 0, "meta": "Folder"})
                        elif entry.is_file(follow_symlinks=False):
                            if entry.name.endswith((".part", ".meta.json", ".tmp")):
                                continue
                            files.append({"name": entry.name, "path": entry.path, "is_dir": False, "size": entry.stat().st_size})
                    except OSError:
                        continue
            except PermissionError:
                self._send_json({"error": "Access denied to this system folder."}, status=403)
                return

            dirs.sort(key=lambda x: x["name"].lower())
            files.sort(key=lambda x: x["name"].lower())

            parent_dir = os.path.dirname(target.rstrip("\\/"))
            if not ALLOW_ALL_DRIVES:
                parent_val = parent_dir if (parent_dir != target and is_within_upload_dir(parent_dir)) else None
            else:
                if parent_dir == target or not parent_dir:
                    parent_val = "__DRIVES__"
                else:
                    if platform.system() == "Windows" and len(parent_dir) == 2 and parent_dir[1] == ":":
                        parent_dir += "\\"
                    parent_val = parent_dir

            self._send_json({
                "current": target,
                "parent": parent_val,
                "allow_all": ALLOW_ALL_DRIVES,
                "quick": quick,
                "entries": dirs + files,
            })

        elif parsed.path == "/download":
            req_path = params.get("path", [""])[0]
            if not req_path:
                self.send_error(400, "Missing file path")
                return
            real_path = os.path.abspath(req_path)
            if not ALLOW_ALL_DRIVES and not is_within_upload_dir(real_path):
                self.send_error(403, "Browsing outside Save Folder is disabled on PC")
                return
            if not os.path.isfile(real_path):
                self.send_error(404, "File not found")
                return
            self._serve_file_with_range(real_path)

        elif parsed.path == "/status":
            session_id = params.get("session_id", [""])[0]
            safe_rel = sanitize_rel_path(params.get("filename", ["upload.bin"])[0])
            total = int(params.get("total", ["0"])[0])

            if session_id:
                st, canc_files = self._session_info(session_id)
                if st == "cancelled":
                    self._send_text("SESSION_CANCELLED", status=410)
                    return
                if safe_rel in canc_files:
                    self._send_text("FILE_CANCELLED", status=410)
                    return

            target_dir = get_session_dir(session_id)
            final_path = rel_to_os_path(target_dir, safe_rel)
            part_path = final_path + ".part"

            lock = get_file_lock(final_path)
            with lock:
                if os.path.exists(final_path) and os.path.getsize(final_path) == total and not os.path.exists(get_meta_path(target_dir, safe_rel)):
                    payload = {"complete": True, "chunks": {}}
                elif os.path.exists(part_path):
                    meta = load_meta(target_dir, safe_rel, total)
                    payload = {"complete": False, "chunks": meta["chunks"]}
                else:
                    payload = {"complete": False, "chunks": {}}
            self._send_json(payload)

        else:
            self.send_error(404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/api/client/register":
            content_length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_length).decode("utf-8", errors="replace")
            data = json.loads(raw_body or "{}")
            cid = str(data.get("client_id", "")).strip() or str(uuid.uuid4())
            ua = self.headers.get("User-Agent", "")
            dev_name = parse_device_name(ua, self.client_address[0])
            with web_clients_guard:
                ev = web_clients[cid]["event"] if cid in web_clients else threading.Event()
                web_clients[cid] = {
                    "id": cid,
                    "name": dev_name,
                    "ip": self.client_address[0],
                    "is_mobile": is_mobile_ua(ua),
                    "last_seen": time.time(),
                    "event": ev,
                    "pending_offers": [],
                }
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/client/unregister":
            cid = params.get("client_id", [""])[0]
            with web_clients_guard:
                c = web_clients.pop(cid, None)
                if c:
                    c["event"].set()
            self._send_json({"ok": True})
            return

        # ---- PHONE-TO-PHONE RELAY POST ENDPOINTS ----
        if parsed.path == "/api/relay/offer":
            content_length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_length).decode("utf-8", errors="replace")
            data = json.loads(raw_body or "{}")
            target_cid = str(data.get("target_client_id", "")).strip()
            raw_files = data.get("files", [])
            total_bytes = int(data.get("total_bytes", 0))
            sender_name = parse_device_name(self.headers.get("User-Agent", ""), self.client_address[0])

            import queue as pyqueue
            files = []
            for idx, f in enumerate(raw_files):
                files.append({
                    "id": str(f.get("id", idx)),
                    "name": sanitize_rel_path(f.get("name", "file.bin")),
                    "size": int(f.get("size", 0)),
                    "sent": 0,
                    "status": "Waiting",
                    "queue": pyqueue.Queue(maxsize=32),
                    "reader_ready": threading.Event(),
                    "cancel_event": threading.Event(),
                })

            offer_id = "rel_" + str(uuid.uuid4())[:8]
            offer = {
                "offer_id": offer_id,
                "sender": sender_name,
                "target_client_id": target_cid,
                "files": files,
                "total_bytes": total_bytes,
                "status": "pending",
                "cancel_event": threading.Event(),
                "lock": threading.Lock(),
            }
            with relays_guard:
                phone_relays[offer_id] = offer

            with web_clients_guard:
                target_client = web_clients.get(target_cid)
                if not target_client:
                    self._send_json({"error": "Target device offline"}, status=404)
                    return
                target_client["pending_offers"].append({
                    "action": "relay_offer",
                    "offer_id": offer_id,
                    "sender": sender_name,
                    "total_bytes": total_bytes,
                    "files": [{"id": f["id"], "name": f["name"], "size": f["size"]} for f in files],
                })
                target_client["event"].set()

            self._send_json({"offer_id": offer_id, "status": "pending"})
            return

        if parsed.path == "/api/relay/respond":
            offer_id = params.get("offer_id", [""])[0]
            action = params.get("action", ["rejected"])[0]
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if offer:
                with offer["lock"]:
                    if action == "accepted":
                        offer["status"] = "accepted"
                    elif action in ("rejected", "cancelled"):
                        offer["status"] = action
                        offer["cancel_event"].set()
                        for f in offer["files"]:
                            f["cancel_event"].set()
                            f["reader_ready"].set()
                            try:
                                f["queue"].put_nowait(None)
                            except Exception:
                                pass
                if action == "cancelled":
                    with web_clients_guard:
                        tc = web_clients.get(offer["target_client_id"])
                        if tc:
                            tc["pending_offers"].append({"action": "cancel", "offer_id": offer_id})
                            tc["event"].set()
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/relay/cancel_file":
            offer_id = params.get("offer_id", [""])[0]
            file_id = params.get("file_id", [""])[0]
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if offer:
                with offer["lock"]:
                    tf = next((f for f in offer["files"] if f["id"] == file_id), None)
                    if tf:
                        tf["cancel_event"].set()
                        tf["status"] = "Cancelled"
                        tf["reader_ready"].set()
                        try:
                            tf["queue"].put_nowait(None)
                        except Exception:
                            pass
                with web_clients_guard:
                    tc = web_clients.get(offer["target_client_id"])
                    if tc:
                        tc["pending_offers"].append({"action": "cancel_file", "offer_id": offer_id, "file_id": file_id})
                        tc["event"].set()
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/relay/upload_chunk":
            offer_id = params.get("offer_id", [""])[0]
            file_id = params.get("file_id", [""])[0]
            content_length = int(self.headers.get("Content-Length", 0))
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if not offer or offer["cancel_event"].is_set() or offer["status"] in ("rejected", "cancelled"):
                self._send_text("SESSION_CANCELLED", status=410)
                return
            tf = next((f for f in offer["files"] if f["id"] == file_id), None)
            if not tf or tf["cancel_event"].is_set() or tf["status"] == "Cancelled":
                self._send_text("FILE_CANCELLED", status=410)
                return

            # Wait up to 30s for receiving phone to start downloading this file
            if not tf["reader_ready"].wait(timeout=30):
                self._send_text("FILE_CANCELLED", status=410)
                return

            remaining = content_length
            while remaining > 0:
                if offer["cancel_event"].is_set() or tf["cancel_event"].is_set():
                    self._send_text("FILE_CANCELLED", status=410)
                    return
                buf = self.rfile.read(min(STREAM_BUF, remaining))
                if not buf:
                    break
                remaining -= len(buf)
                while not offer["cancel_event"].is_set() and not tf["cancel_event"].is_set():
                    try:
                        tf["queue"].put(buf, timeout=0.5)
                        break
                    except Exception:
                        continue
            self._send_text("OK", status=200)
            return

        if parsed.path == "/api/relay/finalize":
            offer_id = params.get("offer_id", [""])[0]
            file_id = params.get("file_id", [""])[0]
            with relays_guard:
                offer = phone_relays.get(offer_id)
            if offer:
                tf = next((f for f in offer["files"] if f["id"] == file_id), None)
                if tf:
                    try:
                        tf["queue"].put(None, timeout=5)
                    except Exception:
                        pass
            self._send_text("DONE", status=200)
            return

        if parsed.path == "/api/push/cancel_file":
            offer_id = params.get("offer_id", [""])[0]
            file_id = params.get("file_id", [""])[0]
            cancel_push_single_file(offer_id, file_id)
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/push/respond":
            offer_id = params.get("offer_id", [""])[0]
            action = params.get("action", ["rejected"])[0]
            with pushes_guard:
                offer = outgoing_pushes.get(offer_id)
            if offer:
                cb = offer.get("on_accepted_cb")
                with offer["lock"]:
                    if action == "accepted":
                        offer["status"] = "accepted"
                        if offer["start_time"] is None:
                            offer["start_time"] = time.time()
                        ui_update_transfer(
                            offer_id,
                            f"Accepted by {offer['target_name']} — sending files...",
                            0.0,
                            {f["id"]: (0.0, "Starting...") for f in offer["files"] if f["status"] != "Cancelled"},
                            state="active",
                        )
                    elif action in ("rejected", "cancelled"):
                        offer["status"] = action
                        offer["cancel_event"].set()
                        lbl = "Declined" if action == "rejected" else "Cancelled"
                        ui_update_transfer(
                            offer_id,
                            f"{lbl} by {offer['target_name']}",
                            0.0,
                            {f["id"]: (0.0, lbl) for f in offer["files"] if f["status"] != "Done"},
                            state="cancelled",
                        )
                if action == "accepted" and callable(cb):
                    try:
                        cb()
                    except Exception:
                        pass
            self._send_json({"ok": True})
            return

        if parsed.path == "/cancel_file":
            session_id = params.get("session_id", [""])[0]
            raw_rel = params.get("filename", [""])[0]
            if session_id and raw_rel:
                cancel_incoming_single_file(session_id, raw_rel)
            self._send_json({"ok": True})
            return

        if parsed.path == "/cancel_session":
            session_id = params.get("session_id", [""])[0]
            with sessions_guard:
                sess = transfer_sessions.get(session_id)
                if sess:
                    sess["status"] = "cancelled"
                    sess.get("in_flight", {}).clear()
                    f_upd = {
                        f["name"]: (
                            1.0 if f.get("status") == "Done" else 0.0,
                            "Done" if f.get("status") == "Done" else "Cancelled",
                        )
                        for f in sess.get("files", [])
                    }
                    dev = sess.get("device", "Sender")
                else:
                    f_upd, dev = {}, "Sender"
            cleanup_session_partials(session_id)
            ui_update_transfer(session_id, f"Cancelled by {dev}", 0.0, f_upd, state="cancelled")
            self._send_json({"ok": True})
            return

        if parsed.path == "/request_upload":
            content_length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_length).decode("utf-8", errors="replace")
            req_data = json.loads(raw_body)
            raw_files = req_data.get("files", [])
            total_bytes = req_data.get("total_bytes", 0)

            device_name = parse_device_name(
                self.headers.get("User-Agent", ""),
                self.client_address[0],
                explicit_name=req_data.get("device"),
            )
            session_id = str(uuid.uuid4())

            tracked_files = [
                {
                    "name": sanitize_rel_path(f.get("name", "upload.bin")),
                    "size": int(f.get("size", 0)),
                    "received": 0,
                    "status": "Queued",
                }
                for f in raw_files
            ]

            with sessions_guard:
                transfer_sessions[session_id] = {
                    "status": "pending",
                    "device": device_name,
                    "files": tracked_files,
                    "in_flight": {},
                    "cancelled_files": set(),
                    "total_bytes": total_bytes,
                    "dest_dir": UPLOAD_DIR,
                    "start_time": None,
                }

            size_mb = total_bytes / 1048576
            file_summary = tracked_files[0]["name"] if len(tracked_files) == 1 else f"{len(tracked_files)} files"
            send_pc_notification(
                "PC Drop — Incoming Share Request",
                f"{device_name} wants to send {file_summary} ({size_mb:.1f} MB)",
            )

            if callable(approval_prompt_callback):
                approval_prompt_callback(session_id, device_name, tracked_files, total_bytes)

            self._send_json({"session_id": session_id, "status": "pending"})
            return

        session_id = params.get("session_id", [""])[0]
        safe_rel = sanitize_rel_path(params.get("filename", ["upload.bin"])[0])

        st, canc_files = self._session_info(session_id)
        if st == "cancelled":
            self._send_text("SESSION_CANCELLED", status=410)
            return
        if st != "approved":
            self.send_error(403, "Transfer not approved")
            return
        if safe_rel in canc_files:
            self._send_text("FILE_CANCELLED", status=410)
            return

        total = int(params.get("total", ["0"])[0])
        target_dir = get_session_dir(session_id)
        final_path = rel_to_os_path(target_dir, safe_rel)
        os.makedirs(os.path.dirname(final_path), exist_ok=True)
        part_path = final_path + ".part"
        file_key = final_path

        if parsed.path == "/upload_chunk":
            offset = int(params.get("offset", ["0"])[0])
            content_length = int(self.headers.get("Content-Length", 0))

            chunk_data = bytearray()
            remaining = content_length
            last_push = 0.0

            try:
                while remaining > 0:
                    cur_st, cur_canc = self._session_info(session_id)
                    if cur_st == "cancelled":
                        self._send_text("SESSION_CANCELLED", status=410)
                        return
                    if safe_rel in cur_canc:
                        self._send_text("FILE_CANCELLED", status=410)
                        return

                    buf = self.rfile.read(min(STREAM_BUF, remaining))
                    if not buf:
                        break
                    chunk_data.extend(buf)
                    remaining -= len(buf)

                    now = time.time()
                    if now - last_push >= 0.04:
                        last_push = now
                        with sessions_guard:
                            sess = transfer_sessions.get(session_id)
                            if sess:
                                if sess["start_time"] is None:
                                    sess["start_time"] = now
                                sess["in_flight"].setdefault(safe_rel, {})[offset] = len(chunk_data)
                                act = [f for f in sess["files"] if f["status"] != "Cancelled"]
                                f_obj = next((f for f in act if f["name"] == safe_rel), None)
                                f_bytes = _sess_file_progress_bytes(sess, f_obj) if f_obj else len(chunk_data)
                                tot_rec = sum(_sess_file_progress_bytes(sess, f) for f in act)
                                tot_all = sum(f["size"] for f in act) or 1
                                overall_pct = min(1.0, tot_rec / tot_all)
                                elapsed = max(now - sess["start_time"], 0.1)
                                speed_mbs = (tot_rec / 1048576) / elapsed
                                speed_mbps = speed_mbs * 8
                                dev = sess["device"]
                            else:
                                f_bytes, overall_pct, speed_mbs, speed_mbps, dev = len(chunk_data), 0.0, 0.0, 0.0, "Device"

                        f_pct = min(1.0, f_bytes / total) if total > 0 else 1.0
                        ui_update_transfer(
                            session_id,
                            f"Receiving from {dev} ({int(overall_pct * 100)}% • {speed_mbs:.1f} MB/s / {speed_mbps:.0f} Mbps)",
                            overall_pct,
                            {safe_rel: (f_pct, f"{format_size(f_bytes)} / {format_size(total)} ({int(f_pct * 100)}%)")},
                            state="active",
                        )

                if len(chunk_data) != content_length:
                    self.send_error(400, "Incomplete chunk")
                    return

                lock = get_file_lock(file_key)
                with lock:
                    cur_st, cur_canc = self._session_info(session_id)
                    if cur_st == "cancelled":
                        self._send_text("SESSION_CANCELLED", status=410)
                        return
                    if safe_rel in cur_canc:
                        self._send_text("FILE_CANCELLED", status=410)
                        return

                    if file_key not in file_start_times:
                        file_start_times[file_key] = time.time()

                    mode = "r+b" if os.path.exists(part_path) else "wb"
                    with open(part_path, mode) as f:
                        f.seek(offset)
                        f.write(chunk_data)

                    meta = load_meta(target_dir, safe_rel, total)
                    meta["chunks"][str(offset)] = len(chunk_data)
                    if len(meta["chunks"]) % 4 == 0:
                        save_meta(target_dir, safe_rel, meta)
                    verified_bytes = sum(meta["chunks"].values())

                with sessions_guard:
                    sess = transfer_sessions.get(session_id)
                    if sess:
                        if sess["start_time"] is None:
                            sess["start_time"] = time.time()
                        sess["in_flight"].get(safe_rel, {}).pop(offset, None)
                        for f_entry in sess["files"]:
                            if f_entry["name"] == safe_rel and f_entry["status"] != "Cancelled":
                                f_entry["received"] = verified_bytes
                                f_entry["status"] = "Receiving"
                        act = [f for f in sess["files"] if f["status"] != "Cancelled"]
                        f_obj = next((f for f in act if f["name"] == safe_rel), None)
                        f_bytes = _sess_file_progress_bytes(sess, f_obj) if f_obj else verified_bytes
                        tot_rec = sum(_sess_file_progress_bytes(sess, f) for f in act)
                        tot_all = sum(f["size"] for f in act) or 1
                        overall_pct = min(1.0, tot_rec / tot_all)
                        elapsed = max(time.time() - sess["start_time"], 0.1)
                        speed_mbs = (tot_rec / 1048576) / elapsed
                        speed_mbps = speed_mbs * 8
                        dev = sess["device"]
                    else:
                        f_bytes, overall_pct, speed_mbs, speed_mbps, dev = verified_bytes, 0.0, 0.0, 0.0, "Device"

                f_pct = min(1.0, f_bytes / total) if total > 0 else 1.0
                ui_update_transfer(
                    session_id,
                    f"Receiving from {dev} ({int(overall_pct * 100)}% • {speed_mbs:.1f} MB/s / {speed_mbps:.0f} Mbps)",
                    overall_pct,
                    {safe_rel: (f_pct, f"{format_size(f_bytes)} / {format_size(total)} ({int(f_pct * 100)}%)")},
                    state="active",
                )
                self._send_text("OK", status=200)
            finally:
                with sessions_guard:
                    sess = transfer_sessions.get(session_id)
                    if sess:
                        sess["in_flight"].get(safe_rel, {}).pop(offset, None)

        elif parsed.path == "/finalize":
            lock = get_file_lock(file_key)
            with lock:
                cur_st, cur_canc = self._session_info(session_id)
                if cur_st == "cancelled":
                    self._send_text("SESSION_CANCELLED", status=410)
                    return
                if safe_rel in cur_canc:
                    self._send_text("FILE_CANCELLED", status=410)
                    return

                meta = load_meta(target_dir, safe_rel, total)
                verified_bytes = sum(meta["chunks"].values())

                if verified_bytes != total:
                    self.send_error(409, f"Missing bytes: {verified_bytes}/{total}")
                    return

                if os.path.exists(part_path):
                    with open(part_path, "r+b") as f:
                        f.truncate(total)
                        f.flush()
                        os.fsync(f.fileno())
                    if os.path.exists(final_path):
                        os.remove(final_path)
                    os.rename(part_path, final_path)

                meta_path = get_meta_path(target_dir, safe_rel)
                if os.path.exists(meta_path):
                    os.remove(meta_path)
                meta_cache.pop(file_key, None)
                file_start_times.pop(file_key, None)

            with sessions_guard:
                sess = transfer_sessions.get(session_id)
                all_finished = True
                overall_pct = 1.0
                avg_mbs = 0.0
                dev = "Device"
                done_count = 1
                tot_all = total
                if sess:
                    sess["in_flight"].pop(safe_rel, None)
                    for f_entry in sess["files"]:
                        if f_entry["name"] == safe_rel:
                            f_entry["received"] = total
                            f_entry["status"] = "Done"
                    all_finished = all(f["status"] in ("Done", "Cancelled") for f in sess["files"])
                    act = [f for f in sess["files"] if f["status"] != "Cancelled"]
                    done_count = sum(1 for f in sess["files"] if f["status"] == "Done")
                    tot_rec = sum(_sess_file_progress_bytes(sess, f) for f in act)
                    tot_all = sum(f["size"] for f in act) or total or 1
                    overall_pct = min(1.0, tot_rec / tot_all)
                    elapsed = max(time.time() - (sess["start_time"] or time.time()), 0.1)
                    avg_mbs = (tot_rec / 1048576) / elapsed
                    dev = sess["device"]

            if all_finished:
                ui_update_transfer(
                    session_id,
                    f"Saved {done_count} file(s) from {dev} ({format_size(tot_all)} @ {avg_mbs:.1f} MB/s)",
                    1.0,
                    {safe_rel: (1.0, "Done")},
                    state="done",
                )
                send_pc_notification(
                    "PC Drop — Transfer Complete",
                    f"Saved {done_count} file(s) ({format_size(tot_all)}) to {target_dir}",
                )
            else:
                ui_update_transfer(
                    session_id,
                    f"Receiving from {dev} ({int(overall_pct * 100)}%)",
                    overall_pct,
                    {safe_rel: (1.0, "Done")},
                    state="active",
                )
            self._send_text("DONE", status=200)

        else:
            self.send_error(404)

    def log_message(self, format, *args):
        pass


# ---- MODERN MODAL WINDOWS ----
def open_peer_browser(root, peer_name, peer_ip, peer_port):
    win = ctk.CTkToplevel(root, fg_color=C_BG)
    win.title(f"Browse {peer_name} ({peer_ip})")
    win.geometry("680x560")
    win.minsize(560, 440)
    apply_window_branding(win)

    cur_path = ["__DRIVES__"]
    parent_path = [None]
    entries = []

    dest_bar = ctk.CTkFrame(win, fg_color=C_CARD, corner_radius=12, border_width=1, border_color=C_BORDER)
    dest_bar.pack(fill="x", padx=16, pady=(14, 8))

    dest_lbl = ctk.CTkLabel(
        dest_bar,
        text=f"Download to:  {short_path(UPLOAD_DIR, 48)}",
        anchor="w",
        text_color=C_GREEN,
        font=("Segoe UI", 12, "bold"),
    )
    dest_lbl.pack(side="left", padx=14, pady=9, expand=True, fill="x")

    def on_default_dir_changed(new_dir):
        if win.winfo_exists():
            dest_lbl.configure(text=f"Download to:  {short_path(new_dir, 48)}")

    folder_change_listeners.append(on_default_dir_changed)

    def change_download_folder():
        chosen = filedialog.askdirectory(parent=win, initialdir=UPLOAD_DIR, title="Choose Download Folder")
        if chosen:
            set_default_save_dir(chosen)

    ctk.CTkButton(
        dest_bar, text="Change Folder", width=112, height=30, corner_radius=8,
        fg_color=C_CARD_ALT, hover_color=C_HOVER, border_width=1, border_color=C_BORDER,
        font=("Segoe UI", 11, "bold"), command=change_download_folder,
    ).pack(side="right", padx=10, pady=6)

    top_bar = ctk.CTkFrame(win, fg_color="transparent")
    top_bar.pack(fill="x", padx=16, pady=(0, 8))

    up_btn = ctk.CTkButton(
        top_bar, text="↑ Up", width=64, height=32, corner_radius=8,
        fg_color=C_CARD, hover_color=C_HOVER, border_width=1, border_color=C_BORDER, font=("Segoe UI", 11, "bold")
    )
    up_btn.pack(side="left", padx=(0, 8))

    path_lbl = ctk.CTkLabel(
        top_bar, text="Loading...", anchor="w", fg_color=C_SIDEBAR, scrollbar_button_color=C_SCROLL, scrollbar_button_hover_color=C_SCROLL_HOV, corner_radius=8,
        padx=12, height=32, text_color=C_SKY, font=("Segoe UI", 11)
    )
    path_lbl.pack(side="left", expand=True, fill="x")

    quick_frame = ctk.CTkFrame(win, fg_color="transparent")
    quick_frame.pack(fill="x", padx=16, pady=(0, 8))

    scroll = ctk.CTkScrollableFrame(win, fg_color=C_SIDEBAR, scrollbar_button_color=C_SCROLL, scrollbar_button_hover_color=C_SCROLL_HOV, corner_radius=12, border_width=1, border_color=C_BORDER)
    scroll.pack(fill="both", expand=True, padx=16, pady=(0, 16))

    def load_path(target):
        path_lbl.configure(text="Loading...")
        for c in scroll.winfo_children():
            c.destroy()

        def _fetch():
            try:
                url = f"http://{peer_ip}:{peer_port}/api/browse?" + urllib.parse.urlencode({"path": target})
                with urllib.request.urlopen(url, timeout=10) as r:
                    data = json.loads(r.read().decode("utf-8"))
                win.after(0, lambda: _render(data))
            except Exception as e:
                win.after(0, lambda: ctk.CTkLabel(scroll, text=f"Error: {e}", text_color=C_RED).pack(pady=24))

        threading.Thread(target=_fetch, daemon=True).start()

    def _render(data):
        cur_path[0] = data.get("current", "__DRIVES__")
        parent_path[0] = data.get("parent")
        entries.clear()
        entries.extend(data.get("entries", []))

        path_lbl.configure(text="All Drives" if cur_path[0] == "__DRIVES__" else cur_path[0])
        up_btn.configure(state="normal" if parent_path[0] else "disabled")

        for c in quick_frame.winfo_children():
            c.destroy()
        if data.get("allow_all"):
            ctk.CTkButton(
                quick_frame, text="All Drives", height=28, width=80, corner_radius=14,
                fg_color=C_CARD, hover_color=C_HOVER, border_width=1, border_color=C_BORDER,
                font=("Segoe UI", 11), command=lambda: load_path("__DRIVES__")
            ).pack(side="left", padx=(0, 6))
        for q in data.get("quick", []):
            ctk.CTkButton(
                quick_frame, text=q["label"], height=28, width=80, corner_radius=14,
                fg_color=C_CARD, hover_color=C_HOVER, border_width=1, border_color=C_BORDER,
                font=("Segoe UI", 11), command=lambda p=q["path"]: load_path(p)
            ).pack(side="left", padx=(0, 6))

        for c in scroll.winfo_children():
            c.destroy()
        if not entries:
            ctk.CTkLabel(scroll, text="Folder is empty.", text_color=C_MUTED).pack(pady=28)
            return

        for item in entries[:200]:
            row = ctk.CTkFrame(scroll, fg_color=C_CARD, corner_radius=10, border_width=1, border_color=C_BORDER)
            row.pack(fill="x", pady=3, padx=4)
            if item["is_dir"]:
                lbl = f"📁  {item['name']}   ({item.get('meta', 'Folder')})"
                ctk.CTkLabel(row, text=lbl, anchor="w", text_color=C_TEXT, font=("Segoe UI", 12, "bold")).pack(
                    side="left", padx=12, pady=8, expand=True, fill="x"
                )
                ctk.CTkButton(
                    row, text="Open", width=68, height=28, corner_radius=8,
                    fg_color=C_CARD_ALT, hover_color=C_HOVER, font=("Segoe UI", 11, "bold"),
                    command=lambda p=item["path"]: load_path(p)
                ).pack(side="right", padx=8, pady=6)
            else:
                lbl = f"{item['name']}   ({format_size(item.get('size', 0))})"
                ctk.CTkLabel(row, text=lbl, anchor="w", text_color=C_TEXT, font=("Segoe UI", 12)).pack(
                    side="left", padx=12, pady=8, expand=True, fill="x"
                )
                ctk.CTkButton(
                    row, text="Download", width=88, height=28, corner_radius=8,
                    fg_color=C_ACCENT, hover_color=C_ACCENT_HOV, font=("Segoe UI", 11, "bold"),
                    command=lambda it=item: threading.Thread(
                        target=download_from_peer_thread,
                        args=(peer_ip, peer_port, it["path"], it["name"], it.get("size", 0), UPLOAD_DIR),
                        daemon=True,
                    ).start(),
                ).pack(side="right", padx=8, pady=6)

    def on_win_close():
        try:
            folder_change_listeners.remove(on_default_dir_changed)
        except ValueError:
            pass
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", on_win_close)
    up_btn.configure(command=lambda: load_path(parent_path[0]) if parent_path[0] else None)
    load_path("__DRIVES__")


def open_push_qr_modal(root, offer_id, file_count):
    modal = ctk.CTkToplevel(root, fg_color=C_BG)
    modal.title("Send to Phone")
    modal.geometry("400x410")
    modal.minsize(380, 390)
    modal.attributes("-topmost", True)
    apply_window_branding(modal)

    target_url = f"http://{get_local_ip()}:{PORT}/?push={offer_id}"

    btn_r = ctk.CTkFrame(modal, fg_color="transparent")
    btn_r.pack(side="bottom", pady=(8, 18))

    def copy_link():
        root.clipboard_clear()
        root.clipboard_append(target_url)
        copy_b.configure(text="Copied!")

    copy_b = ctk.CTkButton(btn_r, text="Copy Link", width=114, height=34, corner_radius=8, fg_color=C_ACCENT, hover_color=C_ACCENT_HOV, command=copy_link)
    copy_b.pack(side="left", padx=6)
    ctk.CTkButton(
        btn_r, text="Close", width=96, height=34, corner_radius=8,
        fg_color=C_CARD, hover_color=C_HOVER, border_width=1, border_color=C_BORDER, command=modal.destroy
    ).pack(side="right", padx=6)

    ctk.CTkLabel(modal, text=f"Scan to Receive {file_count} File(s)", text_color=C_TEXT, font=("Segoe UI", 16, "bold")).pack(pady=(18, 4))
    ctk.CTkLabel(modal, text=target_url, text_color=C_SKY, font=("Segoe UI", 11)).pack(pady=(0, 12))

    if HAS_QR:
        qr_holder = ctk.CTkFrame(modal, fg_color="#ffffff", corner_radius=14)
        qr_holder.pack(pady=4)
        qr = qrcode.QRCode(box_size=6, border=2)
        qr.add_data(target_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#09090b", back_color="#ffffff").resize((190, 190))
        ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(190, 190))
        lbl = ctk.CTkLabel(qr_holder, image=ctk_img, text="")
        lbl.image = ctk_img
        lbl.pack(padx=8, pady=8)

    return modal
def start_http_server():
    global PORT
    for candidate in range(8000, 8020):
        try:
            srv = HighSpeedHTTPServer((HOST, candidate), FileTransferHandler)
            PORT = candidate
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            return srv
        except OSError:
            continue
    raise RuntimeError("Ports 8000–8019 are all in use.")
# ---- SLEEK MODERN DESKTOP GUI (WINDOWS & LINUX) ----
def launch_gui():
    global ALLOW_ALL_DRIVES, approval_prompt_callback

    set_windows_app_id()
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    start_network_monitor()
    start_http_server()
    start_discovery_service()

    if not HAS_CTK:
        messagebox.showerror("Missing Package", "customtkinter is not bundled properly.")
        return

    ctk.set_appearance_mode("dark")
    use_tk_dnd = False
    if HAS_TK_DND and platform.system() != "Windows":
        try:
            class DnDCTk(ctk.CTk, TkinterDnD.DnDWrapper):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, **kwargs)
                    self.TkdndVersion = TkinterDnD._require(self)
            root = DnDCTk(fg_color=C_BG)
            use_tk_dnd = True
        except Exception:
            root = ctk.CTk(fg_color=C_BG)
    else:
        root = ctk.CTk(fg_color=C_BG)

    root.title("PC Drop")
    root.geometry("900x620")
    root.minsize(800, 560)
    apply_window_branding(root)

    url = f"http://{get_local_ip()}:{PORT}/"
    net_name = get_connected_network_name()

    root.grid_columnconfigure(0, weight=0, minsize=220)
    root.grid_columnconfigure(1, weight=1)
    root.grid_rowconfigure(0, weight=1)

    # ================= LEFT SIDEBAR =================
    sidebar = ctk.CTkFrame(root, width=220, corner_radius=0, fg_color=C_SIDEBAR, border_width=0)
    sidebar.grid(row=0, column=0, sticky="nsew")
    sidebar.grid_propagate(False)

    ctk.CTkFrame(sidebar, width=1, fg_color=C_BORDER, corner_radius=0).place(relx=1.0, rely=0, relheight=1.0, anchor="ne")

    brand_box = ctk.CTkFrame(sidebar, fg_color="transparent")
    brand_box.pack(fill="x", padx=20, pady=(24, 22))

    ico_path = get_icon_path()
    logo_done = False
    if ico_path and HAS_QR:
        try:
            im = Image.open(ico_path).convert("RGBA").resize((38, 38), Image.Resampling.LANCZOS)
            logo_ctk = ctk.CTkImage(light_image=im, dark_image=im, size=(38, 38))
            logo_lbl = ctk.CTkLabel(brand_box, image=logo_ctk, text="")
            logo_lbl.image = logo_ctk
            logo_lbl.pack(side="left", padx=(0, 10))
            logo_done = True
        except Exception:
            pass
    if not logo_done:
        ctk.CTkLabel(
            brand_box, text="Pd", width=38, height=38, corner_radius=10,
            fg_color=C_ACCENT, text_color="#ffffff", font=("Segoe UI", 16, "bold")
        ).pack(side="left", padx=(0, 10))

    brand_txt = ctk.CTkFrame(brand_box, fg_color="transparent")
    brand_txt.pack(side="left", fill="x")
    ctk.CTkLabel(brand_txt, text="PC Drop", anchor="w", text_color=C_TEXT, font=("Segoe UI", 17, "bold")).pack(anchor="w")
    ctk.CTkLabel(brand_txt, text=DEVICE_NAME, anchor="w", text_color=C_MUTED, font=("Segoe UI", 11)).pack(anchor="w")

    nav_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
    nav_frame.pack(fill="x", padx=14)

    def switch_view(view_name):
        if view_name == "receive":
            send_view.pack_forget()
            recv_view.pack(fill="both", expand=True)
            nav_recv_btn.configure(fg_color=C_CARD_ALT, text_color=C_TEXT)
            nav_send_btn.configure(fg_color="transparent", text_color=C_MUTED)
        else:
            recv_view.pack_forget()
            send_view.pack(fill="both", expand=True)
            nav_send_btn.configure(fg_color=C_CARD_ALT, text_color=C_TEXT)
            nav_recv_btn.configure(fg_color="transparent", text_color=C_MUTED)

    nav_recv_btn = ctk.CTkButton(
        nav_frame, text="↓   Receive", anchor="w", height=42, corner_radius=10,
        fg_color=C_CARD_ALT, hover_color=C_HOVER, text_color=C_TEXT,
        font=("Segoe UI", 13, "bold"), command=lambda: switch_view("receive"),
    )
    nav_recv_btn.pack(fill="x", pady=(0, 6))

    nav_send_btn = ctk.CTkButton(
        nav_frame, text="↑   Send", anchor="w", height=42, corner_radius=10,
        fg_color="transparent", hover_color=C_HOVER, text_color=C_MUTED,
        font=("Segoe UI", 13, "bold"), command=lambda: switch_view("send"),
    )
    nav_send_btn.pack(fill="x")

    net_card = ctk.CTkFrame(sidebar, fg_color=C_CARD, corner_radius=12, border_width=1, border_color=C_BORDER)
    net_card.pack(side="bottom", fill="x", padx=14, pady=16)

    net_top = ctk.CTkFrame(net_card, fg_color="transparent")
    net_top.pack(fill="x", padx=12, pady=(10, 2))
    ctk.CTkLabel(net_top, text="●", text_color=C_GREEN, font=("Segoe UI", 11)).pack(side="left", padx=(0, 6))
    net_name_lbl = ctk.CTkLabel(net_top, text=short_path(net_name, 20), anchor="w", text_color=C_TEXT, font=("Segoe UI", 11, "bold"))
    net_name_lbl.pack(side="left", fill="x", expand=True)

    ip_lbl = ctk.CTkLabel(net_card, text=f"{get_local_ip()}:{PORT}", anchor="w", text_color=C_SKY, font=("Segoe UI", 11))
    ip_lbl.pack(fill="x", padx=12, pady=(0, 8))

    def copy_local_url():
        u = f"http://{get_local_ip()}:{PORT}/"
        root.clipboard_clear()
        root.clipboard_append(u)
        copy_ip_btn.configure(text="Copied Link!")
        root.after(1600, lambda: copy_ip_btn.configure(text="Copy Address"))

    copy_ip_btn = ctk.CTkButton(
        net_card, text="Copy Address", height=28, corner_radius=7,
        fg_color=C_CARD_ALT, hover_color=C_HOVER, text_color=C_TEXT,
        font=("Segoe UI", 11), command=copy_local_url,
    )
    copy_ip_btn.pack(fill="x", padx=10, pady=(0, 10))

    # ================= RIGHT WORKSPACE =================
    workspace = ctk.CTkFrame(root, fg_color=C_BG, corner_radius=0)
    workspace.grid(row=0, column=1, sticky="nsew")

    content_area = ctk.CTkFrame(workspace, fg_color="transparent")
    content_area.pack(fill="both", expand=True, padx=24, pady=(20, 12))

    # ----------------- RECEIVE VIEW -----------------
    recv_view = ctk.CTkFrame(content_area, fg_color="transparent")
    recv_view.pack(fill="both", expand=True)

    ctk.CTkLabel(recv_view, text="Receive Files", anchor="w", text_color=C_TEXT, font=("Segoe UI", 22, "bold")).pack(anchor="w")
    ctk.CTkLabel(
        recv_view,
        text="Scan the QR code on iPhone/Android or send files & folders from another PC.",
        anchor="w",
        text_color=C_MUTED,
        font=("Segoe UI", 12),
    ).pack(anchor="w", pady=(2, 14))

    hero = ctk.CTkFrame(recv_view, fg_color=C_CARD, corner_radius=16, border_width=1, border_color=C_BORDER)
    hero.pack(fill="x", pady=(0, 12))

    qr_frame = ctk.CTkFrame(hero, fg_color="#ffffff", corner_radius=12)
    qr_frame.pack(side="left", padx=18, pady=18)
    qr_lbl = ctk.CTkLabel(qr_frame, text="")
    qr_lbl.pack(padx=8, pady=8)

    def update_qr(target_url):
        if not HAS_QR:
            return
        qr = qrcode.QRCode(box_size=6, border=1)
        qr.add_data(target_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#09090b", back_color="#ffffff").resize((148, 148))
        ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(148, 148))
        qr_lbl.configure(image=ctk_img)
        qr_lbl.image = ctk_img

    update_qr(url)

    hero_info = ctk.CTkFrame(hero, fg_color="transparent")
    hero_info.pack(side="left", fill="both", expand=True, padx=(4, 18), pady=18)

    ctk.CTkLabel(hero_info, text="PHONE CONNECTION LINK", anchor="w", text_color=C_DIM, font=("Segoe UI", 10, "bold")).pack(anchor="w")
    url_lbl = ctk.CTkLabel(hero_info, text=url, anchor="w", text_color=C_SKY, font=("Segoe UI", 16, "bold"))
    url_lbl.pack(anchor="w", pady=(2, 12))

    ctk.CTkLabel(hero_info, text="SAVE / DOWNLOAD LOCATION", anchor="w", text_color=C_DIM, font=("Segoe UI", 10, "bold")).pack(anchor="w")
    folder_lbl = ctk.CTkLabel(hero_info, text=short_path(UPLOAD_DIR, 44), anchor="w", text_color=C_TEXT, font=("Segoe UI", 12))
    folder_lbl.pack(anchor="w", pady=(2, 12))

    folder_change_listeners.append(lambda new_dir: folder_lbl.configure(text=short_path(new_dir, 44)))

    def open_folder():
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        if platform.system() == "Windows":
            os.startfile(UPLOAD_DIR)
        else:
            subprocess.Popen(["open" if platform.system() == "Darwin" else "xdg-open", UPLOAD_DIR])

    def change_folder():
        chosen = filedialog.askdirectory(initialdir=UPLOAD_DIR, title="Choose Save / Download Folder")
        if chosen:
            set_default_save_dir(chosen)

    folder_btns = ctk.CTkFrame(hero_info, fg_color="transparent")
    folder_btns.pack(anchor="w")
    ctk.CTkButton(
        folder_btns, text="Open Folder", width=116, height=34, corner_radius=9,
        fg_color=C_ACCENT, hover_color=C_ACCENT_HOV, font=("Segoe UI", 12, "bold"), command=open_folder
    ).pack(side="left", padx=(0, 8))
    ctk.CTkButton(
        folder_btns, text="Change Folder", width=120, height=34, corner_radius=9,
        fg_color=C_CARD_ALT, hover_color=C_HOVER, border_width=1, border_color=C_BORDER,
        font=("Segoe UI", 12, "bold"), command=change_folder
    ).pack(side="left")

    opt_card = ctk.CTkFrame(recv_view, fg_color=C_CARD, corner_radius=14, border_width=1, border_color=C_BORDER)
    opt_card.pack(fill="x")

    opt_left = ctk.CTkFrame(opt_card, fg_color="transparent")
    opt_left.pack(side="left", padx=18, pady=12, expand=True, fill="x")
    ctk.CTkLabel(opt_left, text="Allow Browsing All PC Drives", anchor="w", text_color=C_TEXT, font=("Segoe UI", 13, "bold")).pack(anchor="w")
    drives_desc = (
        "Let connected devices browse C:\\, D:\\, E:\\, Desktop & Downloads."
        if platform.system() == "Windows"
        else "Let connected devices browse /, mounted drives, Desktop & Downloads."
    )
    ctk.CTkLabel(opt_left, text=drives_desc, anchor="w", text_color=C_MUTED, font=("Segoe UI", 11)).pack(anchor="w")

    browse_var = ctk.BooleanVar(value=ALLOW_ALL_DRIVES)

    def toggle_browse_scope():
        global ALLOW_ALL_DRIVES
        ALLOW_ALL_DRIVES = bool(browse_var.get())

    ctk.CTkSwitch(
        opt_card, text="", variable=browse_var, command=toggle_browse_scope,
        progress_color=C_ACCENT, button_color="#ffffff", width=46
    ).pack(side="right", padx=18)

    # ----------------- SEND VIEW (WITH DRAG & DROP + FOLDER SUPPORT) -----------------
    send_view = ctk.CTkFrame(content_area, fg_color="transparent")

    send_head = ctk.CTkFrame(send_view, fg_color="transparent")
    send_head.pack(fill="x", pady=(0, 12))

    head_left = ctk.CTkFrame(send_head, fg_color="transparent")
    head_left.pack(side="left")
    ctk.CTkLabel(head_left, text="Send Files & Folders", anchor="w", text_color=C_TEXT, font=("Segoe UI", 22, "bold")).pack(anchor="w")
    ctk.CTkLabel(
        head_left, text="Drag & drop files or whole folders below, then send to any PC or phone.",
        anchor="w", text_color=C_MUTED, font=("Segoe UI", 12)
    ).pack(anchor="w")

    selected_send_paths = []

    def add_paths_to_selection(paths):
        added = False
        for p in paths:
            if p and os.path.exists(p):
                norm = os.path.abspath(p)
                if norm not in selected_send_paths:
                    selected_send_paths.append(norm)
                    added = True
        if added:
            switch_view("send")
            render_selected_files()

    def send_via_qr_to_phone():
        if not selected_send_paths:
            pick_native_files()
            if not selected_send_paths:
                return
        qr_modal_ref = [None]

        def _auto_close_qr():
            def _close():
                m = qr_modal_ref[0]
                if m and m.winfo_exists():
                    m.destroy()
            root.after(0, _close)

        offer_id = create_phone_push_offer(
            list(selected_send_paths),
            target_client_id=None,
            target_name="Phone (QR)",
            on_accepted_cb=_auto_close_qr,
        )
        if offer_id:
            expanded_cnt = len(expand_paths_to_entries(selected_send_paths))
            qr_modal_ref[0] = open_push_qr_modal(root, offer_id, expanded_cnt)
            clear_native_files()

    ctk.CTkButton(
        send_head, text="📱  Send via QR", width=134, height=36, corner_radius=10,
        fg_color=C_GREEN, hover_color=C_GREEN_HOV, font=("Segoe UI", 12, "bold"),
        command=send_via_qr_to_phone,
    ).pack(side="right", pady=6)

    send_grid = ctk.CTkFrame(send_view, fg_color="transparent")
    send_grid.pack(fill="both", expand=True)
    send_grid.grid_columnconfigure(0, weight=1, uniform="col")
    send_grid.grid_columnconfigure(1, weight=1, uniform="col")
    send_grid.grid_rowconfigure(0, weight=1)

    files_card = ctk.CTkFrame(send_grid, fg_color=C_CARD, corner_radius=14, border_width=1, border_color=C_BORDER)
    files_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

    fc_top = ctk.CTkFrame(files_card, fg_color="transparent")
    fc_top.pack(fill="x", padx=14, pady=(12, 8))

    selected_header = ctk.CTkLabel(fc_top, text="Selection (0)", anchor="w", text_color=C_TEXT, font=("Segoe UI", 13, "bold"))
    selected_header.pack(side="left")

    def clear_native_files():
        selected_send_paths.clear()
        render_selected_files()

    def pick_native_files():
        chosen = filedialog.askopenfilenames(title="Select Files to Send")
        if chosen:
            add_paths_to_selection(chosen)

    def pick_native_folder():
        chosen = filedialog.askdirectory(title="Select Folder to Send")
        if chosen:
            add_paths_to_selection([chosen])

    ctk.CTkButton(
        fc_top, text="+ Folder", width=70, height=28, corner_radius=8,
        fg_color=C_CARD_ALT, hover_color=C_HOVER, border_width=1, border_color=C_BORDER,
        font=("Segoe UI", 11, "bold"), command=pick_native_folder
    ).pack(side="right", padx=(4, 0))
    ctk.CTkButton(
        fc_top, text="+ Files", width=62, height=28, corner_radius=8,
        fg_color=C_ACCENT, hover_color=C_ACCENT_HOV, font=("Segoe UI", 11, "bold"), command=pick_native_files
    ).pack(side="right")
    ctk.CTkButton(
        fc_top, text="Clear", width=46, height=28, corner_radius=8,
        fg_color="transparent", hover_color=C_HOVER, text_color=C_MUTED, font=("Segoe UI", 11), command=clear_native_files
    ).pack(side="right", padx=(0, 4))

    selected_scroll = ctk.CTkScrollableFrame(files_card, fg_color=C_SIDEBAR, scrollbar_button_color=C_SCROLL, scrollbar_button_hover_color=C_SCROLL_HOV, corner_radius=10)
    selected_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    # Hook native Windows drag-and-drop or Linux tkinterdnd2
    if platform.system() == "Windows":
        enable_native_windows_drop(root, add_paths_to_selection)
    elif use_tk_dnd:
        try:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", lambda e: add_paths_to_selection(root.tk.splitlist(e.data)))
        except Exception:
            pass

    def render_selected_files():
        for c in selected_scroll.winfo_children():
            c.destroy()
        if not selected_send_paths:
            selected_header.configure(text="Selection (0)", text_color=C_TEXT)
            ctk.CTkLabel(
                selected_scroll,
                text="Drag & drop files or folders here\nor click '+ Files' / '+ Folder'.",
                text_color=C_DIM,
                font=("Segoe UI", 12),
            ).pack(pady=50)
            return

        expanded = expand_paths_to_entries(selected_send_paths)
        tot = sum(e["size"] for e in expanded)
        selected_header.configure(text=f"Selection ({len(expanded)} file(s) • {format_size(tot)})", text_color=C_SKY)
        for p in list(selected_send_paths):
            is_dir = os.path.isdir(p)
            if is_dir:
                sub_entries = expand_paths_to_entries([p])
                sz_txt = f"Folder • {len(sub_entries)} file(s) ({format_size(sum(x['size'] for x in sub_entries))})"
                icon_prefix = "📁 "
            else:
                sz = os.path.getsize(p) if os.path.isfile(p) else 0
                sz_txt = format_size(sz)
                icon_prefix = ""

            row = ctk.CTkFrame(selected_scroll, fg_color=C_CARD, corner_radius=8, border_width=1, border_color=C_BORDER)
            row.pack(fill="x", pady=3, padx=2)

            info_f = ctk.CTkFrame(row, fg_color="transparent")
            info_f.pack(side="left", padx=10, pady=6, expand=True, fill="x")
            ctk.CTkLabel(
                info_f,
                text=f"{icon_prefix}{short_path(os.path.basename(p), 26)}",
                anchor="w",
                text_color=C_SKY if is_dir else C_TEXT,
                font=("Segoe UI", 11, "bold"),
            ).pack(anchor="w")
            ctk.CTkLabel(info_f, text=sz_txt, anchor="w", text_color=C_MUTED, font=("Segoe UI", 10)).pack(anchor="w")

            ctk.CTkButton(
                row, text="✕", width=28, height=28, corner_radius=7,
                fg_color="transparent", hover_color=C_RED_HOV, text_color=C_MUTED,
                font=("Segoe UI", 12),
                command=lambda path=p: (selected_send_paths.remove(path), render_selected_files()),
            ).pack(side="right", padx=6)

    render_selected_files()

    dev_card = ctk.CTkFrame(send_grid, fg_color=C_CARD, corner_radius=14, border_width=1, border_color=C_BORDER)
    dev_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

    dc_top = ctk.CTkFrame(dev_card, fg_color="transparent")
    dc_top.pack(fill="x", padx=14, pady=(12, 8))
    ctk.CTkLabel(dc_top, text="Nearby Devices", anchor="w", text_color=C_TEXT, font=("Segoe UI", 13, "bold")).pack(side="left")
    ctk.CTkLabel(dc_top, text="Auto-scanning", text_color=C_GREEN, font=("Segoe UI", 10, "bold")).pack(side="right")

    peers_scroll = ctk.CTkScrollableFrame(dev_card, fg_color=C_SIDEBAR, scrollbar_button_color=C_SCROLL, scrollbar_button_hover_color=C_SCROLL_HOV, corner_radius=10)
    peers_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 8))

    def trigger_send_to_device(dev):
        if not selected_send_paths:
            pick_native_files()
            if not selected_send_paths:
                return
        paths_copy = list(selected_send_paths)

        if dev["type"] in ("phone", "web"):
            create_phone_push_offer(paths_copy, target_client_id=dev["id"], target_name=dev["name"])
            clear_native_files()
        else:
            def _done(ok, msg):
                if ok:
                    root.after(0, clear_native_files)
                else:
                    root.after(0, lambda: messagebox.showwarning("PC Drop", msg))

            threading.Thread(
                target=send_files_to_peer_thread,
                args=(dev["ip"], dev["port"], dev["name"], paths_copy, _done),
                daemon=True,
            ).start()

    manual_row = ctk.CTkFrame(dev_card, fg_color="transparent")
    manual_row.pack(fill="x", padx=12, pady=(0, 12))

    manual_ip_entry = ctk.CTkEntry(
        manual_row, placeholder_text="Direct PC IP...", height=32, corner_radius=8,
        fg_color=C_SIDEBAR, border_color=C_BORDER, font=("Segoe UI", 11)
    )
    manual_ip_entry.pack(side="left", expand=True, fill="x", padx=(0, 6))

    def parse_manual_target():
        raw = manual_ip_entry.get().strip().replace("http://", "").replace("https://", "").strip("/")
        if not raw:
            messagebox.showinfo("Manual Connect", "Enter the other PC's IP address shown on its Receive screen.")
            return None
        if ":" in raw:
            host_part, port_part = raw.rsplit(":", 1)
            return host_part.strip(), int(port_part.strip())
        return raw, 8000

    ctk.CTkButton(
        manual_row, text="Send", width=52, height=32, corner_radius=8,
        fg_color=C_ACCENT, hover_color=C_ACCENT_HOV, font=("Segoe UI", 11, "bold"),
        command=lambda: (t := parse_manual_target()) and trigger_send_to_device({"type": "pc", "name": t[0], "ip": t[0], "port": t[1]}),
    ).pack(side="left", padx=(0, 4))
    ctk.CTkButton(
        manual_row, text="Browse", width=58, height=32, corner_radius=8,
        fg_color=C_CARD_ALT, hover_color=C_HOVER, border_width=1, border_color=C_BORDER,
        font=("Segoe UI", 11, "bold"),
        command=lambda: (t := parse_manual_target()) and open_peer_browser(root, t[0], t[0], t[1]),
    ).pack(side="right")

    last_devices_sig = [None]

    def refresh_devices_list():
        devs = get_active_devices()
        sig = [(d["id"], d["type"], d["name"], d["ip"], d["port"]) for d in devs]
        if sig != last_devices_sig[0]:
            last_devices_sig[0] = sig
            for c in peers_scroll.winfo_children():
                c.destroy()
            if not devs:
                ctk.CTkLabel(
                    peers_scroll,
                    text="No nearby devices yet.\n\nOpen PC Drop on another PC\nor open the link on your phone.",
                    text_color=C_DIM,
                    font=("Segoe UI", 11),
                ).pack(pady=36)
            else:
                for d in devs:
                    row = ctk.CTkFrame(peers_scroll, fg_color=C_CARD, corner_radius=10, border_width=1, border_color=C_BORDER)
                    row.pack(fill="x", pady=3, padx=2)
                    icon = "📱" if d["type"] == "phone" else ("🌐" if d["type"] == "web" else "💻")
                    sub = "Phone (Live)" if d["type"] == "phone" else f"{d['ip']}:{d['port']}"

                    info_d = ctk.CTkFrame(row, fg_color="transparent")
                    info_d.pack(side="left", padx=10, pady=7, expand=True, fill="x")
                    ctk.CTkLabel(info_d, text=f"{icon}  {short_path(d['name'], 22)}", anchor="w", text_color=C_TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
                    ctk.CTkLabel(info_d, text=sub, anchor="w", text_color=C_MUTED, font=("Segoe UI", 10)).pack(anchor="w")

                    if d["type"] == "pc":
                        ctk.CTkButton(
                            row, text="Browse", width=56, height=28, corner_radius=7,
                            fg_color=C_CARD_ALT, hover_color=C_HOVER, font=("Segoe UI", 10, "bold"),
                            command=lambda peer=d: open_peer_browser(root, peer["name"], peer["ip"], peer["port"]),
                        ).pack(side="right", padx=(4, 6))

                    ctk.CTkButton(
                        row, text="Send", width=54, height=28, corner_radius=7,
                        fg_color=C_GREEN if d["type"] in ("phone", "web") else C_ACCENT,
                        hover_color=C_GREEN_HOV if d["type"] in ("phone", "web") else C_ACCENT_HOV,
                        font=("Segoe UI", 10, "bold"),
                        command=lambda dev=d: trigger_send_to_device(dev),
                    ).pack(side="right", padx=(4, 6 if d["type"] in ("phone", "web") else 0))

        root.after(1500, refresh_devices_list)

    # ================= SMOOTH 30 FPS AUTO-HIDING TRANSFER DRAWER =================
    transfer_drawer = ctk.CTkFrame(workspace, fg_color=C_CARD, corner_radius=14, border_width=1, border_color=C_BORDER)

    td_head = ctk.CTkFrame(transfer_drawer, fg_color="transparent")
    td_head.pack(fill="x", padx=16, pady=(10, 6))

    td_title = ctk.CTkLabel(td_head, text="Transferring...", anchor="w", text_color=C_SKY, font=("Segoe UI", 12, "bold"))
    td_title.pack(side="left", expand=True, fill="x")

    active_transfer = {
        "id": None,
        "cancel_all_fn": None,
        "cancel_file_fn": None,
        "rows": {},
        "disp_overall": 0.0,
        "last_header": "",
        "loop_job": None,
        "finished": False,
    }
    hide_panel_job = [None]

    def stop_render_loop():
        job = active_transfer.get("loop_job")
        if job is not None:
            try:
                root.after_cancel(job)
            except Exception:
                pass
            active_transfer["loop_job"] = None

    def hide_transfer_drawer():
        hide_panel_job[0] = None
        stop_render_loop()
        if transfer_drawer.winfo_ismapped():
            transfer_drawer.pack_forget()
        active_transfer["id"] = None
        active_transfer["cancel_all_fn"] = None
        active_transfer["cancel_file_fn"] = None

    def on_cancel_all_click():
        fn = active_transfer.get("cancel_all_fn")
        if callable(fn):
            fn()
        else:
            hide_transfer_drawer()

    td_cancel_all_btn = ctk.CTkButton(
        td_head, text="Cancel All", width=80, height=26, corner_radius=7,
        fg_color="transparent", hover_color=C_RED_HOV, text_color=C_RED,
        border_width=1, border_color="#4a2330", font=("Segoe UI", 11, "bold"),
        command=on_cancel_all_click,
    )
    td_cancel_all_btn.pack(side="right", padx=(8, 0))

    td_overall_bar = ctk.CTkProgressBar(transfer_drawer, height=5, fg_color=C_SIDEBAR, progress_color=C_SKY)
    td_overall_bar.set(0)
    td_overall_bar.pack(fill="x", padx=16, pady=(0, 8))

    td_files_scroll = ctk.CTkScrollableFrame(transfer_drawer, height=115, fg_color=C_SIDEBAR, scrollbar_button_color=C_SCROLL, scrollbar_button_hover_color=C_SCROLL_HOV, corner_radius=10)
    td_files_scroll.pack(fill="x", padx=14, pady=(0, 12))

    def render_transfer_frame():
        active_transfer["loop_job"] = None
        tid = active_transfer["id"]
        if not tid:
            return

        with ui_state_lock:
            if ui_pending_state["transfer_id"] != tid:
                return
            header_text = ui_pending_state["header_text"]
            target_overall = ui_pending_state["overall_pct"]
            state = ui_pending_state["state"]
            file_snapshot = dict(ui_pending_state["file_updates"])

        if header_text and header_text != active_transfer["last_header"]:
            active_transfer["last_header"] = header_text
            td_title.configure(text=header_text)

        if target_overall is not None:
            cur = active_transfer["disp_overall"]
            if state in ("done", "cancelled") or abs(target_overall - cur) < 0.002 or target_overall < cur:
                nxt = target_overall
            else:
                nxt = cur + (target_overall - cur) * 0.32
            if abs(nxt - cur) >= 0.001 or state in ("done", "cancelled"):
                active_transfer["disp_overall"] = nxt
                td_overall_bar.set(max(0.0, min(1.0, nxt)))

        for key, (target_pct, st_txt) in file_snapshot.items():
            w = active_transfer["rows"].get(key)
            if not w:
                continue
            is_done = st_txt in ("Done", "✔ Done")
            is_canc = st_txt in ("Cancelled", "Skipped", "Declined", "Failed")
            if st_txt != w["last_txt"]:
                w["last_txt"] = st_txt
                color = C_GREEN if is_done else (C_RED if is_canc else C_SKY)
                w["status"].configure(text=st_txt, text_color=color)
            if target_pct is not None:
                cur_f = w["disp_pct"]
                if is_done or is_canc or abs(target_pct - cur_f) < 0.002 or target_pct < cur_f:
                    nxt_f = target_pct
                else:
                    nxt_f = cur_f + (target_pct - cur_f) * 0.32
                if abs(nxt_f - cur_f) >= 0.001 or is_done or is_canc:
                    w["disp_pct"] = nxt_f
                    w["bar"].set(max(0.0, min(1.0, nxt_f)))
            if is_done and not w["sealed"]:
                w["sealed"] = True
                w["bar"].configure(progress_color=C_GREEN)
                if w["x_btn"].winfo_ismapped():
                    w["x_btn"].pack_forget()
            elif is_canc and not w["sealed"]:
                w["sealed"] = True
                w["name"].configure(text_color=C_DIM)
                w["bar"].configure(progress_color=C_RED)
                if w["x_btn"].winfo_ismapped():
                    w["x_btn"].pack_forget()

        if state == "done" and not active_transfer["finished"]:
            active_transfer["finished"] = True
            td_title.configure(text_color=C_GREEN)
            td_overall_bar.configure(progress_color=C_GREEN)
            td_overall_bar.set(1.0)
            td_cancel_all_btn.configure(
                text="Dismiss", text_color=C_MUTED, border_color=C_BORDER, hover_color=C_HOVER,
                command=hide_transfer_drawer,
            )
            hide_panel_job[0] = root.after(4000, hide_transfer_drawer)
            return
        elif state == "cancelled" and not active_transfer["finished"]:
            active_transfer["finished"] = True
            td_title.configure(text_color=C_RED)
            td_overall_bar.configure(progress_color=C_RED)
            td_cancel_all_btn.configure(
                text="Dismiss", text_color=C_MUTED, border_color=C_BORDER, hover_color=C_HOVER,
                command=hide_transfer_drawer,
            )
            hide_panel_job[0] = root.after(2500, hide_transfer_drawer)
            return

        if not active_transfer["finished"]:
            active_transfer["loop_job"] = root.after(33, render_transfer_frame)

    def _start_transfer_ui(transfer_id, title, files_list, cancel_all_fn, cancel_file_fn=None):
        def _apply():
            if hide_panel_job[0] is not None:
                try:
                    root.after_cancel(hide_panel_job[0])
                except Exception:
                    pass
                hide_panel_job[0] = None
            stop_render_loop()

            active_transfer["id"] = transfer_id
            active_transfer["cancel_all_fn"] = cancel_all_fn
            active_transfer["cancel_file_fn"] = cancel_file_fn
            active_transfer["rows"] = {}
            active_transfer["disp_overall"] = 0.0
            active_transfer["last_header"] = title
            active_transfer["finished"] = False

            td_title.configure(text=title, text_color=C_SKY)
            td_overall_bar.configure(progress_color=C_SKY)
            td_overall_bar.set(0)
            td_cancel_all_btn.configure(
                text="Cancel All", text_color=C_RED, border_color="#4a2330", hover_color=C_RED_HOV,
                command=on_cancel_all_click,
            )

            for c in td_files_scroll.winfo_children():
                c.destroy()

            for f in files_list:
                fkey = str(f["key"])
                row = ctk.CTkFrame(td_files_scroll, fg_color=C_CARD, corner_radius=8, border_width=1, border_color=C_BORDER)
                row.pack(fill="x", pady=3, padx=3)

                left_col = ctk.CTkFrame(row, fg_color="transparent")
                left_col.pack(side="left", fill="x", expand=True, padx=(10, 6), pady=6)

                top_r = ctk.CTkFrame(left_col, fg_color="transparent")
                top_r.pack(fill="x")

                name_l = ctk.CTkLabel(top_r, text=short_path(f["name"], 44), anchor="w", text_color=C_TEXT, font=("Segoe UI", 11, "bold"))
                name_l.pack(side="left", expand=True, fill="x")

                init_st = f.get("status", "Queued")
                st_l = ctk.CTkLabel(top_r, text=init_st, anchor="e", text_color=C_MUTED, font=("Segoe UI", 10))
                st_l.pack(side="right", padx=(8, 0))

                f_bar = ctk.CTkProgressBar(left_col, height=4, fg_color=C_SIDEBAR, progress_color=C_ACCENT)
                f_bar.set(0)
                f_bar.pack(fill="x", pady=(4, 0))

                x_btn = ctk.CTkButton(
                    row, text="✕", width=28, height=28, corner_radius=7,
                    fg_color="transparent", hover_color=C_RED_HOV, text_color="#cbd5e1",
                    font=("Segoe UI", 12),
                    command=lambda k=fkey: cancel_file_fn(k) if callable(cancel_file_fn) else None,
                )
                x_btn.pack(side="right", padx=(0, 8))

                active_transfer["rows"][fkey] = {
                    "name": name_l,
                    "status": st_l,
                    "bar": f_bar,
                    "x_btn": x_btn,
                    "disp_pct": 0.0,
                    "last_txt": init_st,
                    "sealed": False,
                }

            if not transfer_drawer.winfo_ismapped():
                transfer_drawer.pack(side="bottom", fill="x", padx=24, pady=(0, 14), before=content_area)

            active_transfer["loop_job"] = root.after(33, render_transfer_frame)

        root.after(0, _apply)

    transfer_ui_hooks["start"] = _start_transfer_ui

    # ================= INCOMING APPROVAL DIALOG =================
    def show_approval_dialog(session_id, device_name, files, total_bytes):
        def _open_modal():
            root.deiconify()
            root.lift()
            root.attributes("-topmost", True)
            root.after(200, lambda: root.attributes("-topmost", False))

            modal = ctk.CTkToplevel(root, fg_color=C_BG)
            modal.title("Incoming File Share")
            modal.geometry("500x460")
            modal.minsize(460, 420)
            modal.attributes("-topmost", True)
            modal.grab_set()
            apply_window_branding(modal)

            chosen_dir = [UPLOAD_DIR]
            skipped_names = set()
            decided = [False]

            def decide(choice):
                if decided[0]:
                    return
                decided[0] = True
                kept_files = [f for f in files if f["name"] not in skipped_names]
                if choice == "approved" and not kept_files:
                    choice = "rejected"

                with sessions_guard:
                    if session_id in transfer_sessions:
                        transfer_sessions[session_id]["dest_dir"] = chosen_dir[0]
                        transfer_sessions[session_id]["cancelled_files"] = set(skipped_names)
                        for f in transfer_sessions[session_id]["files"]:
                            if f["name"] in skipped_names:
                                f["status"] = "Cancelled"
                        transfer_sessions[session_id]["status"] = choice

                if choice == "approved":
                    def cancel_all_incoming():
                        with sessions_guard:
                            s = transfer_sessions.get(session_id)
                            if s:
                                s["status"] = "cancelled"
                                s.get("in_flight", {}).clear()
                                f_upd = {
                                    f["name"]: (
                                        1.0 if f["status"] == "Done" else 0.0,
                                        "Done" if f["status"] == "Done" else "Cancelled",
                                    )
                                    for f in s["files"]
                                }
                            else:
                                f_upd = {}
                        cleanup_session_partials(session_id)
                        ui_update_transfer(session_id, f"Cancelled transfer from {device_name}", 0.0, f_upd, state="cancelled")

                    ui_start_transfer(
                        session_id,
                        f"Receiving {len(kept_files)} file(s) from {device_name}...",
                        [{"key": f["name"], "name": f["name"], "size": f["size"], "status": "Queued"} for f in kept_files],
                        cancel_all_incoming,
                        cancel_file_fn=lambda fname: cancel_incoming_single_file(session_id, fname),
                    )
                if modal.winfo_exists():
                    modal.destroy()

            ctk.CTkLabel(modal, text="Incoming Transfer", text_color=C_TEXT, font=("Segoe UI", 19, "bold")).pack(side="top", pady=(16, 2))
            sub_lbl = ctk.CTkLabel(
                modal,
                text=f"{device_name}  •  {len(files)} file(s) ({format_size(total_bytes)})",
                text_color=C_SKY,
                font=("Segoe UI", 12, "bold"),
            )
            sub_lbl.pack(side="top", pady=(0, 10))

            action_row = ctk.CTkFrame(modal, fg_color="transparent")
            action_row.pack(side="bottom", fill="x", padx=20, pady=(6, 16))

            ctk.CTkButton(
                action_row, text="Accept", fg_color=C_GREEN, hover_color=C_GREEN_HOV,
                height=40, corner_radius=10, font=("Segoe UI", 13, "bold"), command=lambda: decide("approved")
            ).pack(side="left", expand=True, fill="x", padx=(0, 6))

            ctk.CTkButton(
                action_row, text="Decline", fg_color="transparent", hover_color=C_RED_HOV,
                text_color=C_RED, border_width=1, border_color="#4a2330",
                height=40, corner_radius=10, font=("Segoe UI", 13, "bold"), command=lambda: decide("rejected")
            ).pack(side="right", expand=True, fill="x", padx=(6, 0))

            save_row = ctk.CTkFrame(modal, fg_color=C_CARD, corner_radius=10, border_width=1, border_color=C_BORDER)
            save_row.pack(side="bottom", fill="x", padx=20, pady=(8, 6))

            save_lbl = ctk.CTkLabel(
                save_row, text=f"Save to:  {short_path(chosen_dir[0], 36)}", anchor="w",
                text_color=C_MUTED, font=("Segoe UI", 11)
            )
            save_lbl.pack(side="left", padx=12, pady=8, expand=True, fill="x")

            def pick_incoming_folder():
                modal.attributes("-topmost", False)
                picked = filedialog.askdirectory(parent=modal, initialdir=chosen_dir[0], title="Save Incoming Files To")
                modal.attributes("-topmost", True)
                modal.lift()
                if picked:
                    chosen_dir[0] = picked
                    save_lbl.configure(text=f"Save to:  {short_path(picked, 36)}", text_color=C_GREEN)

            ctk.CTkButton(
                save_row, text="Change", width=72, height=28, corner_radius=7,
                fg_color=C_CARD_ALT, hover_color=C_HOVER, font=("Segoe UI", 11, "bold"),
                command=pick_incoming_folder
            ).pack(side="right", padx=8, pady=5)

            preview_scroll = ctk.CTkScrollableFrame(modal, fg_color=C_SIDEBAR, scrollbar_button_color=C_SCROLL, scrollbar_button_hover_color=C_SCROLL_HOV, corner_radius=12, border_width=1, border_color=C_BORDER)
            preview_scroll.pack(side="top", fill="both", expand=True, padx=20, pady=(0, 4))

            def render_preview():
                for c in preview_scroll.winfo_children():
                    c.destroy()
                kept = [f for f in files if f["name"] not in skipped_names]
                sub_lbl.configure(text=f"{device_name}  •  {len(kept)}/{len(files)} file(s) ({format_size(sum(f['size'] for f in kept))})")
                for f in files:
                    is_skip = f["name"] in skipped_names
                    row = ctk.CTkFrame(preview_scroll, fg_color=C_CARD, corner_radius=8)
                    row.pack(fill="x", pady=3, padx=2)
                    ctk.CTkLabel(
                        row,
                        text=f"{short_path(f['name'], 36)}  ({format_size(f['size'])})",
                        anchor="w",
                        text_color=C_DIM if is_skip else C_TEXT,
                        font=("Segoe UI", 11),
                    ).pack(side="left", padx=10, pady=6, expand=True, fill="x")

                    if is_skip:
                        ctk.CTkButton(
                            row, text="Undo", width=48, height=24, corner_radius=6,
                            fg_color=C_CARD_ALT, hover_color=C_HOVER, text_color=C_SKY, font=("Segoe UI", 10),
                            command=lambda n=f["name"]: (skipped_names.discard(n), render_preview()),
                        ).pack(side="right", padx=6)
                    else:
                        ctk.CTkButton(
                            row, text="✕", width=26, height=26, corner_radius=6,
                            fg_color="transparent", hover_color=C_RED_HOV, text_color="#cbd5e1", font=("Segoe UI", 11),
                            command=lambda n=f["name"]: (skipped_names.add(n), render_preview()),
                        ).pack(side="right", padx=6)

            render_preview()

            def watch_sender_cancel():
                if decided[0] or not modal.winfo_exists():
                    return
                with sessions_guard:
                    st = transfer_sessions.get(session_id, {}).get("status", "cancelled")
                if st == "cancelled":
                    decided[0] = True
                    modal.destroy()
                    return
                modal.after(500, watch_sender_cancel)

            modal.after(500, watch_sender_cancel)
            modal.protocol("WM_DELETE_WINDOW", lambda: decide("rejected"))

        root.after(0, _open_modal)

    approval_prompt_callback = show_approval_dialog

    last_net = [get_local_ip(), get_connected_network_name()]

    def sync_network_labels():
        cur_ip = get_local_ip()
        cur_net = get_connected_network_name()
        if cur_net != last_net[1]:
            last_net[1] = cur_net
            net_name_lbl.configure(text=short_path(cur_net, 20))
        if cur_ip != last_net[0]:
            last_net[0] = cur_ip
            new_url = f"http://{cur_ip}:{PORT}/"
            ip_lbl.configure(text=f"{cur_ip}:{PORT}")
            url_lbl.configure(text=new_url)
            update_qr(new_url)
        root.after(2500, sync_network_labels)

    refresh_devices_list()
    root.after(2500, sync_network_labels)
    root.mainloop()


if __name__ == "__main__":
    try:
        launch_gui()
    except Exception:
        err_root = tk.Tk()
        err_root.withdraw()
        messagebox.showerror("PC Drop Startup Error", traceback.format_exc())