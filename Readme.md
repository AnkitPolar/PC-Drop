# PC Drop

A fast, zero-cloud local Wi-Fi and hotspot file transfer app for **Windows PCs** and **Android / iOS phones** — featuring a modern obsidian dark desktop UI, automatic LAN discovery, 6-stream parallel chunking, per-file cancellation, and a built-in PC drive explorer.

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Android%20%7C%20iOS-6366f1?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-38bdf8?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-10b981?style=flat-square)

---

## Key Features

* **6-Stream Parallel Transfers:** Splits files into 16 MB chunks across 6 concurrent TCP streams to maximize 5 GHz Wi-Fi and PC Mobile Hotspot speeds.
* **Bit-Verified Integrity for Large Files:** Stages uploads in `.part` files with a `.meta.json` verified-chunk map, applying atomic truncation and `os.fsync()` on completion to prevent corrupted 1 GB+ videos.
* **Granular Per-File Cancel (`✕`):** Skip or abort any individual file before or during transfer without interrupting the rest of the batch; automatically deletes leftover `.part` data.
* **PC ↔ PC Auto-Discovery:** Detects nearby Windows PCs running PC Drop automatically over UDP (`port 53318`) with direct **Send** and **Browse** actions plus a manual IP fallback.
* **PC → Phone Push & Streaming ZIP:** Connected phones appear live in the **Send** view. Push files directly to a phone's screen or via **Send via QR**, with options to save files individually or stream everything as a single uncompressed ZIP.
* **Share Approval & On-the-Spot Folder Routing:** Shows sender device name, full file list, and a destination folder picker (`Accept` / `Decline`) before any data is written to disk.
* **PC Drive Explorer & Resumable Downloads:** Browse drives (`C:\`, `D:\`, `E:\`), Desktop, Downloads, Documents, and Videos from a phone or peer PC with `HTTP 206` byte-range resumable downloads and a toggle to restrict access to the Save Folder.
* **Mobile Lock-Screen Keep-Alive & PWA:** Keeps transfers alive on mobile browsers and installs to Android's Home Screen via Chrome (**Add to Home Screen**) with no APK required.

---

## Installation (Windows)

1. Download **`PC_Drop_Setup.exe`** from the **[Releases](https://github.com/<your-username>/PC-Drop/releases)** page.
2. Run the setup wizard (keep **Allow PC Drop through Windows Firewall** checked so nearby devices can discover your PC).
3. Launch **PC Drop** from the Desktop or Start Menu.

> **Note:** On a fresh Windows PC without Python installed, you may need the [Microsoft Visual C++ Redistributable (x64)](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

---

## Usage

### Phone ↔ PC
1. Connect both devices to the same Wi-Fi network (or a **5 GHz Windows Mobile Hotspot** for peak transfer speeds).
2. Open **PC Drop** on Windows and scan the QR code in the **Receive** view with your phone.
3. **Phone → PC:** Pick files on your phone → tap **Send** → click **Accept** on your PC.
4. **PC → Phone:** Open the **Send** view on your PC → click **+ Add** → click **Send** next to your live phone (or click **Send via QR**).
5. **Browse PC from Phone:** Open the **Download from PC** tab on your phone to browse drives and download any file.

### PC ↔ PC
1. Open **PC Drop** on both PCs on the same Wi-Fi/hotspot.
2. Go to the **Send** view — the other PC appears automatically under **Nearby Devices**.
3. Click **+ Add** and hit **Send**, or click **Browse** to pull files directly from the other PC.

---

## Build from Source

### Prerequisites
* Python 3.10+ on Windows 10/11
* [Inno Setup 6](https://jrsoftware.org/isinfo.php) *(for building `PC_Drop_Setup.exe`)*

### Run Directly
```powershell
git clone [https://github.com/](https://github.com/)<your-username>/PC-Drop.git
cd PC-Drop
pip install -r requirements.txt
pythonw PC_Drop.pyw
```

### Compile Portable `.exe` & Windows Installer
Install Inno Setup 6 once:
```powershell
winget install -e --id JRSoftware.InnoSetup
```

Run the build script:
```powershell
.\build_release.bat
```

Outputs:
* Portable binary: `dist\PC Drop.exe`
* Windows Setup wizard: `Output\PC_Drop_Setup.exe`

---

## Architecture

| Component | Details |
| :--- | :--- |
| **HTTP Server** | `ThreadingHTTPServer` on TCP `8000` (auto-fallback `8000–8019`), `SO_RCVBUF=4MB`, `TCP_NODELAY` |
| **Upload Protocol** | 6 concurrent workers × 16 MB chunks (`/request_upload` → `/status` → `/upload_chunk` → `/finalize`) |
| **Download Protocol** | `HTTP 206` byte-range streaming + zero-temp-disk chunked `ZIP_STORED` bundles |
| **LAN Discovery** | UDP broadcast beacon on port `53318` every 2 seconds |
| **Desktop UI** | `CustomTkinter` obsidian dark theme (`#11131c`) with native Windows DWM dark title bar and WinRT toasts |
| **Settings Storage** | Per-user JSON at `~/.pc_drop_config.json` (defaults to `Downloads\PC Drop`) |

---

## Troubleshooting

* **Nearby PC not showing up:** Confirm both PCs are on the same network and allowed through Windows Firewall (TCP `8000–8019`, UDP `53318`). You can also type the IP shown in the sidebar into the **Direct PC IP** field.
* **Speeds capped around ~13 MB/s:** Switch your router or Windows Mobile Hotspot band from **2.4 GHz** to **5 GHz** in Windows Settings.
* **Android Chrome blocks multi-file download:** Tap **Allow** when Chrome prompts for multiple downloads, or choose **Save Remaining as 1 ZIP** in the incoming transfer modal.

---

## License

Licensed under the [MIT License](LICENSE).