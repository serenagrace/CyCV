import time
from types import SimpleNamespace

from cynthia.utils.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cycv.routes import create_router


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
