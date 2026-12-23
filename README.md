# CyCV

Scene matching, supported shiny detection, hunt status, and game lookups for
Cynthia. Requires CyCapture; CyAPI enables the optional SSIM API and pane.

## Getting started

Use Cynthia 2.3+ and Python 3.11. Install exactly one Paddle runtime in the
bot's non-root virtual environment:

```bash
python -m pip install "paddlepaddle==3.2.2"
```

For a compatible NVIDIA CUDA 12.6 host, use this instead:

```bash
python -m pip install "paddlepaddle-gpu==3.2.2" \
  --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cu126/
```

Merge into `plugins.toml`, configure capture, and restart:

```toml
plugins = ["serenagrace/cycv"]
```

Cynthia resolves CyCapture automatically. Use `/hunt set` with a supported
controller macro; follow the [shiny-hunting guide](https://serenegrace.io/docs/cynthia/shiny-hunting/).

## FAQ

**Which detection is supported?** BDSP scene/timing workflows and FRLG sparkle
matching. FRLG uses the documented 1080p GBA viewport, not species palettes or
cry duration; its small calibration sample is not universal proof.

**Can a hiccup lose an armed check?** Unknown game/status and brief scene
hiccups preserve the bounded encounter window. Confirmed stops, game/hunt
changes, capture loss, or its ten-second deadline cancel it.

**Can CV be paused?** CV can release its resources when no hunt is active.
Its supervisor stays available while its isolated OCR process stops. Use
compatible Cynthia, CyNX, and CyLibrarian releases for coordinated pause/resume.

`/pokemon info` and `/pokemon ev` need `pokemonDB_dataset.csv` on the drive.
SSIM/API/status switches are documented in the [plugin guide](https://serenegrace.io/docs/cynthia/plugins/cycv/).
Licensed under [GPL-3.0-or-later](LICENSE).
