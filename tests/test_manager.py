import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from cynthia.daemons.dman import DMan

from cycv.manager import CVPolicy


def manager():
    dman = DMan.__new__(DMan)
    dman._DMan__running_daemons = {}
    dman._DMan__loaded_daemons = {
        "CVDaemon": type("Vision", (), {"MANAGER_POLICY": CVPolicy})
    }
    dman._contained = set()
    dman._intentional_stops = set()
    dman.uns = SimpleNamespace(ssim_scores=[])
    return dman


def worker():
    process = Mock()
    process.is_alive.return_value = True
    return SimpleNamespace(process=process, ns=SimpleNamespace(run=True))


def test_capture_no_signal_snapshot_uses_existing_threshold_and_unknown_state():
    dman = manager()
    cv = worker()
    dman.running_daemons["CVDaemon"] = cv
    dman.uns.ssim_scores = [("elgato_no_signal", 0.91)]
    dman._update_health(set())
    assert dman.rowan_health["capture_no_signal"] is True
    dman.uns.ssim_scores = [("elgato_no_signal", 0.9)]
    dman._update_health(set())
    assert dman.rowan_health["capture_no_signal"] is False
    dman.uns.ssim_scores = [("elgato_no_signal", 0.99)]
    dman._update_health({"CVDaemon"})
    assert dman.rowan_health["capture_no_signal"] is None

    class BrokenProxy:
        def __getattribute__(self, name):
            raise RuntimeError("proxy unavailable")

    dman.uns = BrokenProxy()
    assert dman.rowan_health["capture_no_signal"] is None
    dman._update_health(set())
    assert dman.rowan_health["capture_no_signal"] is None


def test_cv_pause_blocks_active_hunt_and_stops_process_when_safe():
    async def run():
        dman = manager()
        dman.manager = SimpleNamespace(Lock=threading.Lock)
        dman.pending_state = {}
        daemon = worker()
        daemon.snapshot_state = Mock(return_value={"encounter_log": "hunt"})
        dman.running_daemons.update({"CVDaemon": daemon, "NXBTDaemon": object()})
        dman.request = AsyncMock(
            return_value={"looping": True, "paused": False, "playing": True}
        )

        async def stop_daemons(*, daemons):
            assert dman.uns.cv_resource_state == "stopping"
            del dman.running_daemons[daemons[0]]
            dman._intentional_stops.update(daemons)

        dman.stop_daemons = AsyncMock(side_effect=stop_daemons)
        policy = CVPolicy(dman, "CVDaemon")
        policy.initialize()
        with pytest.raises(RuntimeError, match="active automated hunt"):
            await policy.pause()
        dman.stop_daemons.assert_not_awaited()
        dman.request.return_value = {
            "looping": True,
            "paused": True,
            "playing": True,
        }
        with pytest.raises(RuntimeError, match="active automated hunt"):
            await policy.pause()
        dman.request.return_value = {
            "looping": True,
            "paused": True,
            "playing": False,
        }
        await policy.pause()
        assert dman.uns.cv_resource_state == "paused"
        assert dman.pending_state["CVDaemon"] == {"encounter_log": "hunt"}

        dman.run_daemons = Mock(
            side_effect=lambda **_: dman.running_daemons.update({"CVDaemon": worker()})
        )
        dman.request.return_value = {"ready": True}
        await policy.resume()
        assert dman.uns.cv_resource_state == "running"
        dman.run_daemons.assert_called_once_with(daemons=["CVDaemon"])

    asyncio.run(run())


def test_cv_resume_prepares_archive_before_start():
    async def run():
        dman = manager()
        dman.manager = SimpleNamespace(Lock=threading.Lock)
        dman.running_daemons["LibrarianDaemon"] = object()
        events = []
        policy = CVPolicy(dman, "CVDaemon")
        policy.initialize()
        dman.uns.cv_resource_state = "paused"

        async def request(name, operation, **kwargs):
            events.append((name, operation))
            return {"prepared": True} if name == "LibrarianDaemon" else {"ready": True}

        def start(**kwargs):
            events.append(("CVDaemon", "start"))
            dman.running_daemons["CVDaemon"] = worker()

        dman.request = AsyncMock(side_effect=request)
        dman.run_daemons = Mock(side_effect=start)
        await policy.resume()
        assert events == [
            ("LibrarianDaemon", "prepare_gpu_workload"),
            ("CVDaemon", "start"),
            ("CVDaemon", "hunt_ready"),
        ]
        assert dman.uns.cv_resource_state == "running"

    asyncio.run(run())
