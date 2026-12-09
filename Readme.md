# PC Drop

A fast, zero-cloud local Wi-Fi and hotspot file transfer app for **Windows**, **Linux**, and **Android / iOS** — featuring a pitch-black dark UI, drag-and-drop file and whole-folder transfers, standalone PC-free Phone ↔ Phone sharing, automatic LAN discovery, 6-stream parallel chunking, per-file cancellation, and a built-in drive explorer.

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux%20%7C%20Android%20%7C%20iOS-6366f1?style=flat-square)
![Version](https://img.shields.io/badge/Release-v1.2.1-38bdf8?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-38bdf8?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-10b981?style=flat-square)

---

## Key Features

* **True Pitch-Black Dark UI:** Carbon-black (`#09090b`) theme across Windows, Linux, Android, and mobile web browsers with dark title bars and scrollbars.
* **Drag & Drop Files & Whole Folders:** Drop individual files or entire nested folders directly onto the desktop window (64-bit-safe Win32 hook on Windows, `tkinterdnd2` on Linux) or browser dropzone, preserving full subfolder trees.
* **PC-Free Phone ↔ Phone App (Android APK):** Install **`PC_Drop-Android.apk`** on an Android phone (Android 8+) to host a local server directly on the phone—any other Android or iPhone scans the QR code to send or download files with zero PC required.
* **6-Stream Parallel Transfers:** Splits files into 16 MB chunks across 6 concurrent TCP streams with 256 KB streaming progress to take advantage of 5 GHz Wi-Fi and Mobile Hotspots.
* **Smooth Real-Time Progress:** 30 FPS interpolated desktop progress bars and 60 FPS in-place mobile updates with live `MB/s` and `Mbps` speeds.
* **Bit-Verified Integrity for Large Files:** Stages uploads in `.part` files with a `.meta.json` verified-chunk map, applying atomic truncation and `os.fsync()` on completion.
* **Granular Per-File Cancel (`✕`):** Skip or abort any individual file before or during transfer without interrupting the rest of the batch; automatically deletes leftover `.part` files.
* **Cross-Platform Auto-Discovery & Drive Explorer:** Detects nearby Windows and Linux PCs over UDP (`port 53318`) with direct **Send**, **Browse**, and `HTTP 206` resumable downloads.

---

## Installation

### Windows (Setup Wizard)
1. Download **`PC_Drop_Setup.exe`** from the **[Releases](https://github.com/AnkitPolar/PC-Drop/releases/latest)** page.
2. Run the installer (keep **Allow PC Drop through Windows Firewall** checked).
3. Launch **PC Drop** from your Desktop or Start Menu.

### Linux (Universal AppImage)
1. Download **`PC_Drop-x86_64.AppImage`** from the **[Releases](https://github.com/AnkitPolar/PC-Drop/releases/latest)** page.
2. Make it executable and run it:
   ```bash
   chmod +x PC_Drop-x86_64.AppImage
   ./PC_Drop-x86_64.AppImage
   ```
   *(If `libfuse2` is not installed, run `./PC_Drop-x86_64.AppImage --appimage-extract-and-run`.)*
3. If `ufw` is enabled, allow local ports:
   ```bash
   sudo ufw allow 8000:8019/tcp
   sudo ufw allow 53318/udp
   ```

### Android (Standalone Phone ↔ Phone APK — No PC Required)
1. Download **`PC_Drop-Android.apk`** from the **[Releases](https://github.com/AnkitPolar/PC-Drop/releases/latest)** page.
2. Open the APK on your Android phone (Android 8.0+) and allow installation from your browser/file manager.
3. Open **PC Drop** on your phone while connected to Wi-Fi or your Mobile Hotspot—have any other phone (iPhone or Android) scan the QR code to send or receive files directly.

---

## Usage

* **Phone ↔ Phone (No PC):** Open the **PC Drop** Android app on one phone → pick files to share (or wait to receive) → scan the QR code with any iPhone or Android browser to download or upload directly to `Downloads/PC Drop`.
* **Phone ↔ PC:** Open **PC Drop** on your computer → scan the QR code in **Receive** → upload/download files or folders, or push files from the PC's **Send** view.
* **PC ↔ PC (Windows & Linux):** Open **PC Drop** on both computers on the same Wi-Fi/hotspot → drag & drop files or folders onto **Send** → click **Send** or **Browse** next to the nearby PC.

---

## Build from Source

### Windows
```powershell
git clone [https://github.com/AnkitPolar/PC-Drop.git](https://github.com/AnkitPolar/PC-Drop.git)
cd PC-Drop
pip install -r requirements.txt
.\build_release.bat
```

### Linux
```bash
git clone [https://github.com/AnkitPolar/PC-Drop.git](https://github.com/AnkitPolar/PC-Drop.git)
cd PC-Drop
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./build_linux_appimage.sh
```

### Android APK
Automated via GitHub Actions (`.github/workflows/build-android.yml`) on every release, or locally with JDK 17 + Android SDK:
```bash
cd android
gradle assembleDebug
```

---

## License

Licensed under the [MIT License](LICENSE).