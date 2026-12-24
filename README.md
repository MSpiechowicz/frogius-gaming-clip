# Frogius Gaming Clip

Turn finished OBS recordings and replays into 1080 × 1920 clips on Linux. A systemd user timer scans for new files even when the editor is closed. Review the cuts in the desktop editor, adjust framing and branding, correct word-timed captions, then export an MP4. YouTube uploads are optional, private and individually confirmed.

The example artwork is Frogius Gaming. Replace the avatar, wordmark and classic title font in your settings. The engine runs AI inference locally on the CPU. Downloading models and connecting to YouTube require internet access.

## Requirements

- Linux with a graphical session, systemd user services and OBS Studio.
- Python 3 with venv and pip (3.11 or newer for the tests), FFmpeg and ffprobe with libx264, libass and librsvg support, and DejaVu Sans Bold.
- For the editor, install Rust with Cargo, Node.js with npm, the [Tauri 2 Linux prerequisites](https://v2.tauri.app/start/prerequisites/), WebKitGTK 4.1 and GStreamer codecs for H.264 and AAC playback.
- Install `xdg-open` for opening files and signing in, `gio` for Trash, and `wl-copy` or `xclip` for the clipboard. The folder picker uses KDialog or Zenity. Private uploads require KDialog for confirmation.
- The optional llama.cpp installer uses curl, tar and gzip on Linux x86-64.

## Install

Run these commands from the repository root. Keep the checkout and model files in place. The launcher links to the built binary, and the timer uses absolute paths. Rebuild and reinstall after moving the checkout.

```sh
bash engine/install.sh --llama
cd app
npm ci
npm run build
bash install.sh
~/.local/bin/frogius-clips
```

Omit `--llama` to skip the [llama.cpp b13335 CPU build](https://github.com/ggml-org/llama.cpp/releases/tag/b13335). The engine installer creates `engine/.venv`, installs faster-whisper, av 16.0.1, Pillow and NumPy, creates the output folder and enables `frogius-clips.timer`. It starts the first scan immediately. Model weights are a separate download.

By default, set OBS to save in the `OBS` subfolder of your Videos folder. To use different folders, create them and choose them in **Settings → Recordings** and **Clips folder**. You can also send a settings patch from the repository root. For example, with existing `~/Recordings` and `~/Clips` directories:

```sh
echo '{"op":"settings_set","patch":{"sources":["~/Recordings"],"output":"~/Clips"}}' | engine/.venv/bin/python engine/studio.py
```

The editor defaults to English. Choose English or Polish in the header or **Settings → Language** to change both the editor and the tray menu.

## Settings

First use writes `~/.config/frogius-clips/config.json`. Set `XDG_CONFIG_HOME` to change the config base directory, or `FROGIUS_CLIPS_CONFIG` to choose an exact file. The installer records that path in the service. Start the editor with the same environment. Rerun the engine installer after changing the config path or service interpreter.

When the file is absent, the engine imports `output` from a neighboring `library.json` and caption style from `captions.json`. It leaves both files intact. Missing keys inherit defaults, including inside nested objects. Settings patches preserve unrecognized keys and replace lists. Paths accept `~` and resolve relative to the repository root.

The example below assumes `xdg-user-dir VIDEOS` returns `~/Videos`, also the fallback when the tool is unavailable. The default token file sits beside the config.

```json
{
  "language": "en",
  "sources": ["~/Videos/OBS"],
  "output": "~/Videos/FrogiusClips",
  "models": "~/.local/share/frogius-clips/models",
  "python": "",
  "llama": "",
  "brand": {
    "avatar": "assets/brand/avatar-bandana-transparent-2048.png",
    "wordmark": "assets/brand/frogius-wordmark-orange.svg",
    "titleFont": "assets/brand/Fredoka-600.ttf"
  },
  "obs": {
    "config": "~/.config/obs-studio",
    "rightSuffix": "Right",
    "scenes": {"talking": "Just Talking", "gaming": "Gaming", "coding": "Coding"},
    "replayPrefix": "Replay ",
    "camera": "~/Videos/OBS/Camera"
  },
  "youtube": {
    "clientSecrets": "",
    "token": "~/.config/frogius-clips/youtube-token.json",
    "tags": ["FrogiusGaming", "StreamHighlights"],
    "language": "en",
    "categoryId": "20",
    "madeForKids": false,
    "syntheticMedia": false
  },
  "captions": {},
  "defaults": {}
}
```

- `language` accepts `en` or `pl`. The YouTube metadata language is independent. Replace the example tags before generating social captions.
- Choose one or more existing source directories and a separate writable library. The library cannot be the filesystem root, your home directory or a source directory. Use the folder picker or `settings_set` to initialize the new folder's `.since` marker. The previous library stays on disk.
- Empty `python` tries `engine/.venv/bin/python`, `engine/.local/venv/bin/python`, then `python3` on PATH. Empty `llama` tries `<models>/llama/llama-cli`, `engine/.local/llama/llama-cli`, then PATH. Set either to an executable path to override it. The shell looks in `engine/` unless you set `FROGIUS_CLIPS_ENGINE`.
- Use a square transparent avatar, a horizontal wordmark and a TrueType font. The renderer uses `titleFont` for classic Latin titles and a DejaVu fallback for non-ASCII text. Other templates have their own fonts under `engine/fonts/`. The editor's bundled example artwork and swatches are static.
- `captions` stores the default style. Supported fields are `font`, `size` (38–132), `color` and `accent` (hex RGB), `upper` (boolean) and `effect` (words, plain, box, single, glow or pop). The editor can save these defaults.
- In **Settings → Default positions**, choose **Use current clip** for the logo, captions or title. The save icon beside each position control does the same. **Reset** restores the factory setting for that element. Saved clip positions take precedence.
- `defaults` can contain `"logo": {"x": 40, "y": 64}` and `"captions": {"y": 608}` in 1080 × 1920 pixels, and `"title": {"x": 50, "y": 25, "size": 100}` with percentage coordinates and size in pixels. Without a caption position, the editor calculates it from the framing.

## Local models

Use **Settings → Local AI models** or run the following from the repository root. The command-line downloads run in the foreground. Studio downloads run in the background and can resume partial files.

```sh
engine/.venv/bin/python engine/models.py download whisper
engine/.venv/bin/python engine/models.py download qwen
engine/.venv/bin/python engine/models.py download mmproj
```

For manual installation, place these files under the configured `models` directory.

| ID | Source | Destination | Used for |
| --- | --- | --- | --- |
| whisper | [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small/tree/main) | `whisper/` containing `config.json`, `model.bin`, `tokenizer.json`, `vocabulary.txt` | Captions, speech for titles and moments |
| qwen | [unsloth/Qwen3.5-4B-GGUF](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/tree/main) | `Qwen3.5-4B-Q4_K_M.gguf` | Titles, design, color and moment ratings |
| mmproj | [mmproj-F16.gguf](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/mmproj-F16.gguf) | Rename to `mmproj.gguf` | Image input to Qwen |
| llama | llama.cpp CLI and its shared libraries | `llama/llama-cli` and adjacent libraries | Runs Qwen |

Existing `engine/.local/whisper/` and `engine/.local/mmproj.gguf` also work. Model removal only deletes managed files in the configured model directory. Without local AI, the timer can still produce clips without titles and use audio loudness to select highlights.

## Recording and editing

The timer checks the top level of each source folder about once a minute for closed MKV and MP4 files newer than `.since`. Replays need five seconds to settle, other recordings one minute. Ordinary landscape recordings under 60 seconds are skipped. Replays and vertical recordings up to 180 seconds stay whole. For longer recordings the picker looks for up to two 60–180 second highlights. Inspect the timer with `systemctl --user status frogius-clips.timer` and the scan log with `journalctl --user -u frogius-clips.service`.

For Gaming and Coding the default OBS canvas is 1920 × 1080, with a camera in the lower left or lower right. The sampled camera rectangle is 448 × 252 at x=88 or 1384 and y=742. Scene collection names ending in `rightSuffix` select the right corner. The output uses 608 pixels for the camera above 1312 pixels of cropped gameplay. Scene names, replay filename prefix and OBS config directory are configurable. Keep OBS logs available. The scene at recording start or replay save determines the layout for the whole clip. Keep the original recording for later reframing.

For a sharp camera, add the Source Record filter (obs-source-record) to the Webcam source in the Gaming collections: record together with the recording, with its replay buffer on, into the `obs.camera` folder at the camera's native resolution. The engine pairs each recording or replay with the camera file that ended at the same time, measures the offset frame by frame and renders the top panel from the camera file with the same view as the overlay. Without a clear match it keeps the overlay crop. Camera files are never turned into Shorts of their own; keep them for later reframing.

- Close the window to hide it in the tray. Choose Quit to exit. OpenDeck can launch `~/.local/bin/frogius-clips` with `--latest`, `--ai` or `--folder`. Use OBS replay buffer controls to save replays.
- Space toggles playback and Ctrl+S saves outside text fields. The library detects folders with `cuts.json` and MP4s, preferring a `-clean` copy when available. `Studio/` stores thumbnails and project state.
- Drag a title or adjust its position and duration. AI uses four frames to choose design and color. Lock either property to keep your choice. Logo replacement crops the original top band on clips with a baked-in logo. Clips generated with a custom logo position keep a logo-free editing copy so the logo can move without cropping.
- Split layouts enable captions by default at the camera boundary. Click a time to seek, edit a word, clear it to omit it, or press Enter to split it. Inserting or deleting a word redistributes timing inside its phrase. Pauses over 0.25 seconds separate phrases. Trimming preserves source timing.
- Each export creates a new subdirectory under `Eksport/` with `clip.mp4`, `clip.txt` and `thumbnail.jpg`. Deleting a clip moves its files and exports to desktop Trash. Deleting the last clip moves the folder and records its name in `.deleted` to prevent regeneration. OBS originals stay on disk.

## YouTube

1. Create a Google Cloud project, enable **YouTube Data API v3**, configure the OAuth consent screen and add your account as a test user if needed.
2. Create an [OAuth client for a Desktop app](https://developers.google.com/identity/protocols/oauth2/native-app). Download its JSON outside the repository. Set `youtube.clientSecrets` to its path. Review tags, language, category, audience and synthetic media settings for your videos.
3. Choose Connect in Settings or run `echo '{"op":"youtube_connect"}' | engine/.venv/bin/python engine/studio.py`. Approve the upload and read-only scopes in the browser within five minutes. The app uses PKCE and a temporary loopback port on 127.0.0.1. The refresh token is stored separately with mode 0600. Keep both credential files private.
4. Export the current edit, request a private upload and verify the channel and title in KDialog. If a network failure occurs after transfer, check YouTube Studio before retrying. Opening a Studio page or marking a clip published does not upload it. Attach the MP4 manually on TikTok.

The engine prefers your client and token. It can also read existing `youtube.json` and `config.json` in `~/.config/opendeck-stream-manager/`. Disconnect deletes only the app's local token. An existing OpenDeck connection remains available. Revoke account access separately in Google if needed.

## Studio protocol

Run `engine/studio.py` with the engine interpreter. Send one JSON object with an `op` field on stdin. The process prints one JSON result or `{"error":"message"}`. For example, `echo '{"op":"settings_get"}' | engine/.venv/bin/python engine/studio.py`.

| Operation | Additional request fields | Result |
| --- | --- | --- |
| `settings_get` | none | `{config, languages, models, youtube}` |
| `settings_set` | `patch` object | Same as `settings_get` |
| `pick_folder` | `title` string | `{path}` with a string or null on cancel |
| `models_status` | none | Array of model records |
| `model_download`, `model_cancel`, `model_remove` | `id` string | Current model record. Poll for completion |
| `youtube_connect`, `youtube_disconnect` | none | `{connected, source, channel?}` with source `own`, `opendeck` or null |

Model records include `id`, `name`, `sizeBytes` when known or estimated, `installed`, `path`, `state` (idle, downloading, done or error), `bytes`, `total`, `error`, `usedFor` and `downloadable`. The llama item includes a `hint`. Cancellation keeps partial data and reports an error state once the download stops. After saving a language change, invoke the Tauri command `set_tray_language` with `{language}` or omit the argument to reload from disk.

## Tests and maintenance

```sh
source engine/.venv/bin/activate
python -m unittest discover -s engine
```

Tests use temporary settings and simulated downloads and Google responses. A live Whisper test skips when the local model is unavailable. With the editor closed and a clip available, run `~/.local/bin/frogius-clips --check-preview`. After changing title templates, run `python engine/style_samples.py` and rebuild the app.

Licensed under [GPL-3.0](LICENSE). See `engine/fonts/` for the bundled font licenses.
