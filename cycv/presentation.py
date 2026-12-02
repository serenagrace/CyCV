"""Render the locally packaged overlay without requiring the streaming plugin."""

from importlib.resources import files

from cynthia.utils.version import display_version


def render_overlay():
    directory = files("cycv").joinpath("site", "html")
    html = directory.joinpath("overlay.html").read_text(encoding="utf-8")
    pad = directory.joinpath("pad.html").read_text(encoding="utf-8")
    return html.replace("<!--VERSION-->", display_version()).replace("<!--PAD-->", pad)
