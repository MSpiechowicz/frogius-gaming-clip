#!/bin/bash
set -euo pipefail

if (( $# > 1 )) || [[ $# == 1 && $1 != --llama ]]; then
    echo "Usage: bash engine/install.sh [--llama]" >&2
    exit 2
fi

engine="$(dirname "$(realpath "$0")")"
python3 -m venv "$engine/.venv"
venv="$engine/.venv/bin/python"
"$venv" -m pip install faster-whisper av==16.0.1 Pillow numpy
python="$("$venv" "$engine/config.py" python)"
config="$("$venv" "$engine/config.py" file)"
out="$("$venv" "$engine/config.py" output)"

if [[ ${1:-} == --llama ]]; then
    models="$("$venv" "$engine/config.py" models)"
    release=b13335
    asset="llama-${release}-bin-ubuntu-x64.tar.gz"
    mkdir -p "$models/llama"
    archive="$(mktemp "$models/llama-XXXXXX.tar.gz")"
    trap 'rm -f -- "$archive"' EXIT
    curl -fL --retry 3 "https://github.com/ggml-org/llama.cpp/releases/download/$release/$asset" -o "$archive"
    tar -xzf "$archive" -C "$models/llama" --strip-components=1
    test -x "$models/llama/llama-cli"
fi

units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$units" "$out"
test -e "$out/.since" || touch "$out/.since"

# Preserve paths containing spaces, quotes or systemd specifiers.
unit_path() {
    local value=${1//\\/\\\\}
    value=${value//\"/\\\"}
    printf '%s' "${value//%/%%}"
}
cat > "$units/frogius-clips.service" <<EOF
[Unit]
Description=Frogius Gaming Clip
[Service]
Type=oneshot
Environment="FROGIUS_CLIPS_CONFIG=$(unit_path "$config")"
ExecStart="$(unit_path "$python")" "$(unit_path "$(realpath "$engine/shorts.py")")" --scan
Nice=15
UMask=0077
EOF
cat > "$units/frogius-clips.timer" <<EOF
[Unit]
Description=Check for completed OBS recordings
[Timer]
OnStartupSec=1min
OnUnitInactiveSec=1min
AccuracySec=5s
[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now frogius-clips.timer
systemctl --user start frogius-clips.service
systemctl --user is-active frogius-clips.timer
