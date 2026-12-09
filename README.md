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

## Development

Install the Python 3.11 development dependencies, then run
`env/bin/pre-commit install --install-hooks` to enable formatting checks on
commits and pushes. Activate `env` before running `bin/black.sh` to format the
project.

Licensed under GPL-3.0-or-later; see [LICENSE](LICENSE).
