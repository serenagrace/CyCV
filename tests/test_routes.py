import builtins
import importlib
import time
from types import SimpleNamespace

from cynthia.utils.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cycv.routes import create_router


def test_overlay_works_without_streaming_plugin(monkeypatch):
    import cycv.routes as routes

    original = builtins.__import__

    def reject_streaming(name, *args, **kwargs):
        if name == "cystream" or name.startswith("cystream."):
            raise ImportError("streaming plugin unavailable")
        return original(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", reject_streaming)
        importlib.reload(routes)
        html = routes.render_overlay()
    assert 'id="DPAD_UP"' in html
    assert "<!--PAD-->" not in html and "<!--VERSION-->" not in html


def test_ssim_endpoint_requires_api_and_preserves_video_delay():
    uns = SimpleNamespace(ssim_scores=[("home", 0.9)])
    context = SimpleNamespace(
        active_plugins={"cycv"},
        uns=uns,
        config=Config({"cystream": {"delay_ms": 100}, "obsfeed": {"delay_ms": 600}}),
    )
    app = FastAPI()
    app.include_router(create_router(context))
    with TestClient(app) as client:
        assert client.get("/api/ssim_data").status_code == 404
        assert client.get("/pane/ssim").status_code == 404

    context.active_plugins.add("cyapi")
    app = FastAPI()
    app.include_router(create_router(context))
    with TestClient(app) as client:
        assert client.get("/pane/ssim").status_code == 200
        time.sleep(0.7)
        uns.ssim_scores = [("map", 0.8)]
        time.sleep(0.25)
        assert client.get("/api/ssim_data?delayed=true").json() == {
            "scores": [{"scene": "map", "score": 0.8}]
        }
        assert client.get("/api/ssim_data?delayed=true&feed=obs").json() == {
            "scores": [{"scene": "home", "score": 0.9}]
        }
