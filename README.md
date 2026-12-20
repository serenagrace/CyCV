# CyCV

[![Cynthia](https://img.shields.io/github/v/release/serenagrace/cynthia?label=Cynthia)](https://github.com/serenagrace/cynthia)
[![Tests](https://github.com/serenagrace/cycv/actions/workflows/tests.yml/badge.svg)](https://github.com/serenagrace/cycv/actions/workflows/tests.yml)

Computer vision, SSIM scene matching, and encounter tracking for Cynthia.
CyCapture is required; CyAPI is optional and enables the SSIM API and OBS pane.
Overlay templates are included without requiring CyStream. The plugin also
supplies `/show`, `/set_hunt`, `/clear_hunt`, `/pokemon`,
`/ev`, `/cv_process`, and automatic CV-related status. The lookup commands use
`pokemonDB_dataset.csv` on the drive. Manual `/set_status` remains in Cynthia.

## Installation

Install a Cynthia build with plugin support and Python 3.11, then choose one
Paddle runtime in the bot's virtual environment. See
[CyCapture](https://github.com/serenagrace/cycapture) for its system packages.

CPU:

```bash
python -m pip install "paddlepaddle==3.2.2"
```

For a compatible NVIDIA CUDA 12.6 host, use GPU instead:

```bash
python -m pip install "paddlepaddle-gpu==3.2.2" \
  --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cu126/
```

Do not install both runtimes. Add the plugins to `plugins.toml`:

```toml
plugins = ["serenagrace/cycapture", "serenagrace/cycv"]
```

Shorthand requires Cynthia 2.0.3 or later. Merge entries into your existing
`plugins` array. Older hosts require explicitly named `[[plugins]]`
entries with full GitHub URLs.

Cynthia 2.0.4 or later can resolve required plugins from their
`dependency_repositories` metadata. On older hosts, list each required
plugin explicitly as shown above.

Optionally add `"serenagrace/cyapi"` to the same array. Install
plugins as the non-root environment owner and restart Cynthia.
Set `cycv.api_enabled` or `cycv.overlay_enabled` to false to disable the SSIM
API or its pane independently. Both default to true. Set
`cycv.allow_cv_update_status` to false to prevent CV status submissions without
disabling detection.

Owners can use `/cv_process` to stop the CV process and release its resources,
or start it again. An active or still-playing automated hunt prevents stopping
CV. Starting a hunt automatically resumes CV and waits for a fresh processed
frame. This pause does not persist across Cynthia restarts. The corresponding
CyNX and CyLibrarian changes must be installed together; older controller
versions cannot safely coordinate a CV pause.

## FireRed/LeafGreen sparkle detection

Sparkle detection runs only when the selected game is FireRed or LeafGreen,
a hunt target is set, and fresh controller status confirms a connected,
unpaused automated hunt. Controller status is refreshed every 0.25 seconds.
Unknown game titles retain the last verified title for at most one second.
Missing or stale status cannot arm a new encounter.

Once the blank box arms an encounter, unknown game/status results and brief
scene-classification blips do not discard its evidence. The validated FRLG game
and hunt remain latched until text begins or the bounded window ends. Confirmed
controller pause, stop or disconnect, a recognized game change, or clearing or
changing the hunt still cancels immediately.

The blank battle box arms a bounded enemy-area search. Newly visible bright
five-point stars must appear at distinct positions across multiple frames.
Persistent sprite colors do not count. The first text pixels end the search;
a visible enemy HP panel prevents mid-battle rearming, and blank popups shorter
than 0.5 seconds are discarded. Shiny results use
the existing controller stop and owner alert path. Cry duration, species name
and body palette are not shiny criteria.

Confirmed game/hunt changes, interrupted capture, lost battle boxes and a ten-second
window limit cancel pending evidence. A battle already showing text or an
enemy HP panel cannot arm a new search. Detection uses the supplied 1080p GBA
viewport (1560 by 1040 pixels, starting at x=180, y=5). Other layouts and games
are not calibrated. BDSP text-box, run, bag, route and roamer comparisons run
only for a recognized Brilliant Diamond or Shining Pearl title, with the same
one-second unknown-title grace. Confirmed other games disable them immediately.
Their detection behavior within BDSP is unchanged. Console
HOME, boot, grip-order and no-signal checks remain available across games.

Regression excerpts cover shiny
[Deoxys](https://www.youtube.com/watch?v=Sq6T-2C-Se8),
[Lugia](https://www.youtube.com/watch?v=oH8imzi9008) and
[Mewtwo](https://www.youtube.com/watch?v=NuMPfux0Er0), plus a complete normal
live capture. Partial normal video excerpts are negative evidence, not proof
of a fully observed encounter. This is a species-independent detector with a
small calibration sample, not a guarantee for every FRLG encounter.

## Development

Install the Python 3.11 development dependencies, then run
`env/bin/pre-commit install --install-hooks` to enable formatting checks on
commits and pushes. Activate `env` before running `bin/black.sh` to format the
project.

Licensed under GPL-3.0-or-later; see [LICENSE](LICENSE).
