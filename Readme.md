# PC Drop

A fast, zero-cloud local Wi-Fi and hotspot file transfer app for **Windows**, **Linux**, and **Android / iOS** — featuring an obsidian dark desktop UI, automatic LAN discovery, 6-stream parallel chunking, per-file cancellation, and a built-in drive explorer.

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux%20%7C%20Android%20%7C%20iOS-6366f1?style=flat-square)
![Version](https://img.shields.io/badge/Release-v1.1.0-38bdf8?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-38bdf8?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-10b981?style=flat-square)

---

## Key Features

* **6-Stream Parallel Transfers:** Splits files into 16 MB chunks across 6 concurrent TCP streams with 256 KB streaming progress to saturate 5 GHz Wi-Fi and Mobile Hotspots.
* **Smooth Real-Time Progress:** 30 FPS interpolated desktop progress bars and 60 FPS in-place mobile updates with live `MB/s` and `Mbps` speeds and zero UI stalls.
* **Bit-Verified Integrity for 1 GB+ Files:** Stages uploads in `.part` files with a `.meta.json` verified-chunk map, applying atomic truncation and `os.fsync()` on completion so large videos never corrupt.
* **Granular Per-File Cancel (`✕`):** Skip or abort any individual file before or during transfer without interrupting the rest of the batch; automatically deletes leftover `.part` files.
* **Cross-Platform Auto-Discovery:** Automatically detects nearby Windows and Linux PCs running PC Drop over UDP (`port 53318`) with direct **Send** and **Browse** actions plus a manual IP fallback.
* **PC → Phone Push & Streaming ZIP:** Connected phones appear live in the **Send** view. Push files directly to a phone's screen or via **Send via QR**, with options to save files individually or stream everything as a single uncompressed ZIP.
* **Share Approval & Flexible Save Folder:** Incoming transfers display the sender's device name, full file list, and an on-the-spot destination folder picker (`Accept` / `Decline`) before writing any data.
* **Drive Explorer & Resumable Downloads:** Browse drives (`C:\`, `D:\`, `E:\` on Windows; `/` and mounted drives under `/media`, `/run/media`, or `/mnt` on Linux), Desktop, Downloads, Documents, and Videos with `HTTP 206` resumable downloads.
* **Native Notifications & Mobile PWA:** Supports Windows WinRT toasts, Linux `notify-send` notifications, mobile lock-screen keep-alive, and **Add to Home Screen** on Android Chrome / Safari — no APK required.

---

## Installation

### Windows (Setup Wizard)
1. Download **`PC_Drop_Setup.exe`** from the **[Releases](https://github.com/AnkitPolar/PC-Drop/releases/latest)** page.
2. Run the installer and keep **Allow PC Drop through Windows Firewall** checked so nearby devices can discover your PC.
3. Launch **PC Drop** from your Desktop or Start Menu.

> **Note:** On a fresh Windows PC without Python installed, you may need the [Microsoft Visual C++ Redistributable (x64)](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

### Linux (Universal AppImage)
1. Download **`PC_Drop-x86_64.AppImage`** from the **[Releases](https://github.com/AnkitPolar/PC-Drop/releases/latest)** page.
2. Make it executable and launch it:
   ```bash
   chmod +x PC_Drop-x86_64.AppImage
   ./PC_Drop-x86_64.AppImage
   ```
   *(If your distro does not include `libfuse2`, run `./PC_Drop-x86_64.AppImage --appimage-extract-and-run`.)*
3. If `ufw` is enabled, open the local transfer and discovery ports:
   ```bash
   sudo ufw allow 8000:8019/tcp
   sudo ufw allow 53318/udp
   ```

---

## Usage

### Phone ↔ PC
1. Connect both devices to the same Wi-Fi network (or a **5 GHz Mobile Hotspot** for maximum speed).
2. Open **PC Drop** on your computer and scan the QR code in the **Receive** view with your phone.
3. **Phone → PC:** Select files on your phone → tap **Send** → click **Accept** on your PC.
4. **PC → Phone:** Open the **Send** view on your PC → click **+ Add** → click **Send** next to your live phone (or click **Send via QR**).
5. **Browse PC from Phone:** Switch to the **Download from PC** tab on your phone to browse drives and download files.

### PC ↔ PC (Windows & Linux)
1. Open **PC Drop** on both computers on the same Wi-Fi/hotspot.
2. Switch to the **Send** view — the other computer appears automatically under **Nearby Devices**.
3. Click **+ Add** and click **Send**, or click **Browse** to pull files directly from the other computer.

---

## Run & Build from Source

### Windows
```powershell
git clone [https://github.com/AnkitPolar/PC-Drop.git](https://github.com/AnkitPolar/PC-Drop.git)
cd PC-Drop
pip install -r requirements.txt
pythonw PC_Drop.pyw
```

To build **`dist\PC Drop.exe`** and **`Output\PC_Drop_Setup.exe`** (requires [Inno Setup 6](https://jrsoftware.org/isinfo.php)):
```powershell
.\build_release.bat
```

### Linux
Install Tkinter and `venv` first (`python3-tk python3-venv` on Ubuntu/Debian, `python3-tkinter` on Fedora, `tk` on Arch):

```bash
git clone [https://github.com/AnkitPolar/PC-Drop.git](https://github.com/AnkitPolar/PC-Drop.git)
cd PC-Drop
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 PC_Drop.pyw
```

To build **`Output/PC_Drop-x86_64.AppImage`** locally:
```bash
chmod +x build_linux_appimage.sh
./build_linux_appimage.sh
```

---

## Architecture

| Component | Details |
| :--- | :--- |
| **HTTP Server** | `ThreadingHTTPServer` on TCP `8000` (auto-fallback `8000–8019`), `SO_RCVBUF=4MB`, `TCP_NODELAY` |
| **Upload Protocol** | 6 concurrent workers × 16 MB chunks with 256 KB streaming progress (`/request_upload` → `/status` → `/upload_chunk` → `/finalize`) |
| **Download Protocol** | `HTTP 206` byte-range streaming + zero-temp-disk chunked `ZIP_STORED` bundles |
| **LAN Discovery** | UDP broadcast beacon on port `53318` every 2 seconds |
| **Desktop UI** | `CustomTkinter` obsidian dark theme (`#11131c`), 30 FPS interpolated progress bars, Windows WinRT / Linux `notify-send` notifications |
| **Settings Storage** | Per-user JSON at `~/.pc_drop_config.json` (defaults to `~/Downloads/PC Drop`) |

---

## Troubleshooting

* **Nearby PC not showing up:** Confirm both computers are on the same network and allowed through the firewall (TCP `8000–8019`, UDP `53318`), or enter the IP shown in the sidebar into **Direct PC IP**.
* **Speeds capped around ~13 MB/s:** Switch your router or hotspot band from **2.4 GHz** to **5 GHz**.
* **Android Chrome blocks multi-file download:** Tap **Allow** when Chrome prompts for multiple downloads, or choose **Save Remaining as 1 ZIP** in the incoming modal.
* **Linux AppImage says `libfuse.so.2` missing:** Install `libfuse2t64` / `libfuse2`, or run `./PC_Drop-x86_64.AppImage --appimage-extract-and-run`.

---

## License

Licensed under the [MIT License](LICENSE).