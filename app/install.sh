#!/bin/bash
set -eu
old="$HOME/.local/share/applications/com.frogius.clips.desktop"
if test -f "$old" && grep -qx "Name=Frogius Clips" "$old"; then mv -n "$old" "$old.bak"; fi
cd "$(dirname "$0")"
app="$PWD/src-tauri/target/debug/frogius-clips"
test -x "$app"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
mkdir -p "$HOME/.local/share/icons/hicolor/256x256/apps"
install -m 644 src-tauri/icons/icon.png "$HOME/.local/share/icons/hicolor/256x256/apps/frogius-clips.png"
for size in 16 22 24 32 48 64 128; do
    dir="$HOME/.local/share/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    ffmpeg -y -v error -i src-tauri/icons/icon.png -vf "scale=$size:$size:flags=lanczos" -frames:v 1 "$dir/frogius-clips.png"
done
touch "$HOME/.local/share/icons/hicolor"
ln -sfn "$app" "$HOME/.local/bin/frogius-clips"
cat > "$HOME/.local/share/applications/frogius-clips.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Frogius Gaming Clip
Comment=Edit OBS replays
Exec="$app"
StartupWMClass=frogius-clips
Icon=$HOME/.local/share/icons/hicolor/256x256/apps/frogius-clips.png
Terminal=false
Categories=AudioVideo;Video;AudioVideoEditing;
Actions=Latest;AI;Folder;

[Desktop Action Latest]
Name=Latest clip
Exec="$app" --latest

[Desktop Action AI]
Name=Generate title
Exec="$app" --ai

[Desktop Action Folder]
Name=Clips folder
Exec="$app" --folder
EOF
if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 --noincremental; fi
