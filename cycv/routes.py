"""Optional SSIM data endpoint for Cynthia's shared API host."""

import asyncio
from contextlib import asynccontextmanager

from cycapture.timing import SnapshotHistory, configured_delays

from cycv.presentation import render_overlay


def create_router(context):
    """Expose CV data only when the optional API plugin is active."""
    from fastapi import APIRouter
    from fastapi.responses import HTMLResponse

    empty = APIRouter()
    empty.cynthia_web_config_paths = ("cycv.api_enabled", "cycv.overlay_enabled")
    if "cyapi" not in context.active_plugins:
        return empty
    api_enabled = context.config.get("cycv.api_enabled", True)
    overlay_enabled = context.config.get("cycv.overlay_enabled", True)
    if not api_enabled:
        if overlay_enabled:
            empty.cynthia_web_warnings = [
                "CyCV SSIM overlay is disabled because its API is disabled."
            ]
        return empty

    history = SnapshotHistory(
        context.uns, "ssim_scores", *configured_delays(context.config)
    )

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(history.run())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    router = APIRouter(lifespan=lifespan)

    if overlay_enabled:

        @router.get("/pane/ssim", response_class=HTMLResponse)
        async def overlay():
            return render_overlay()

    @router.get("/api/ssim_data")
    async def ssim_data(delayed: bool = False, feed: str = "web"):
        scores = history.read(delayed, feed)
        return {
            "scores": [
                {"scene": name, "score": float(score)} for name, score in scores[:5]
            ]
        }

    router.cynthia_web_config_paths = (
        "cycv.api_enabled",
        "cycv.overlay_enabled",
        "cystream.delay_ms",
        "obsfeed.delay_ms",
        "obs.overlay_lag_ms",
    )
    return router
