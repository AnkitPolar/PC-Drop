#!/usr/bin/env bash
set -euo pipefail

echo "[1/4] Preparing clean AppDir and Output folders..."
rm -rf build dist AppDir
mkdir -p AppDir/usr/bin AppDir/usr/share/applications AppDir/usr/share/icons/hicolor/256x256/apps Output

echo "[2/4] Building Linux binary with PyInstaller..."
pyinstaller --clean --noconfirm --onedir --windowed \
  --add-data "icon.ico:." \
  --collect-all customtkinter \
  --collect-all tkinterdnd2 \
  --hidden-import PIL._tkinter_finder \
  --hidden-import PIL.ImageTk \
  --name "pc-drop" \
  PC_Drop.pyw

cp -r dist/pc-drop AppDir/usr/bin/pc-drop

echo "[3/4] Generating PNG icon, Desktop entry, and AppRun..."
python3 -c "
from PIL import Image
im = Image.open('icon.ico').convert('RGBA').resize((256, 256), Image.Resampling.LANCZOS)
im.save('AppDir/pc-drop.png', format='PNG')
im.save('AppDir/usr/share/icons/hicolor/256x256/apps/pc-drop.png', format='PNG')
"
ln -sf pc-drop.png AppDir/.DirIcon

cat > AppDir/pc-drop.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=PC Drop
Comment=Fast local Wi-Fi and hotspot file transfer
Exec=pc-drop
Icon=pc-drop
Categories=Network;FileTransfer;Utility;
Terminal=false
EOF
cp AppDir/pc-drop.desktop AppDir/usr/share/applications/pc-drop.desktop

cat > AppDir/AppRun << 'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/pc-drop/pc-drop" "$@"
EOF
chmod +x AppDir/AppRun

echo "[4/4] Packaging PC_Drop-x86_64.AppImage..."
if [ ! -f appimagetool-x86_64.AppImage ]; then
  curl -fsSL -o appimagetool-x86_64.AppImage \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x appimagetool-x86_64.AppImage
fi

ARCH=x86_64 ./appimagetool-x86_64.AppImage --appimage-extract-and-run \
  AppDir Output/PC_Drop-x86_64.AppImage
chmod +x Output/PC_Drop-x86_64.AppImage

echo "Done! Linux AppImage ready at: Output/PC_Drop-x86_64.AppImage"