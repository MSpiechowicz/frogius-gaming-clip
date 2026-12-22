# Frogius Gaming Clip desktop build

Install the [engine and Linux prerequisites](../README.md#requirements) first. From this directory run:

```sh
npm ci
npm run build
bash install.sh
```

The desktop entry and `~/.local/bin/frogius-clips` point to the debug binary in this checkout. Rebuild and reinstall after moving it. The Rust shell resolves the engine from `FROGIUS_CLIPS_ENGINE` or the sibling `engine/` directory.
