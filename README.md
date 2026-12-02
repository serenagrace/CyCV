# CyCV

[![Cynthia](https://img.shields.io/github/v/release/serenagrace/cynthia?label=Cynthia)](https://github.com/serenagrace/cynthia)
[![Tests](https://github.com/serenagrace/cycv/actions/workflows/tests.yml/badge.svg)](https://github.com/serenagrace/cycv/actions/workflows/tests.yml)

Computer vision, SSIM scene matching, and encounter tracking for Cynthia.
CyCapture is required; CyAPI is optional and enables the SSIM API and OBS
pane. The plugin also supplies `/show`, `/set_hunt`, `/clear_hunt`, and automatic
CV-related status. Manual `/set_status` remains in Cynthia.

## Installation

Install a Cynthia build with plugin support and Python 3.11, then choose one
Paddle runtime in the bot's virtual environment:

```bash
python -m pip install "paddlepaddle==3.2.2"
```

For a compatible NVIDIA CUDA 12.6 host, use this instead:

```bash
python -m pip install "paddlepaddle-gpu==3.2.2" \
  --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cu126/
```

Do not install both runtimes. Add the plugins to `plugins.toml`:

```toml
[[plugins]]
name = "cycapture"
repository = "https://github.com/serenagrace/cycapture.git"

[[plugins]]
name = "cycv"
repository = "https://github.com/serenagrace/cycv.git"
```

Optionally add CyAPI from `https://github.com/serenagrace/cyapi.git`. Install
plugins as the non-root environment owner and restart Cynthia. For development,
install `.[dev]`, run `pre-commit install`, and run `python -m pytest`.

To bump the package version, run `python bin/bump_version.py patch` (or
`minor`, `major`, or an explicit `X.Y.Z`); add `--dry-run` to preview it.

Licensed under GPL-3.0-or-later; see [LICENSE](LICENSE).
