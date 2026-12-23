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
    cv.ns.workload_suspended = True
    dman._update_health(set())
    assert dman.rowan_health["capture_no_signal"] is None

    class BrokenProxy:
        def __getattribute__(self, name):
            raise RuntimeError("proxy unavailable")

    dman.uns = BrokenProxy()
    assert dman.rowan_health["capture_no_signal"] is None
    dman._update_health(set())
    assert dman.rowan_health["capture_no_signal"] is None


def test_cv_pause_blocks_active_hunt_and_suspends_worker_when_safe():
    async def run():
        dman = manager()
        dman.manager = SimpleNamespace(Lock=threading.Lock)
        daemon = worker()
        dman.running_daemons.update({"CVDaemon": daemon, "NXBTDaemon": object()})
        dman.request = AsyncMock(
            return_value={"looping": True, "paused": False, "playing": True}
        )

        policy = CVPolicy(dman, "CVDaemon")
        policy.initialize()
        with pytest.raises(RuntimeError, match="active automated hunt"):
            await policy.pause()
        assert all(
            call.args[1] != "suspend_workload" for call in dman.request.await_args_list
        )
        dman.request.return_value = {
            "looping": True,
            "paused": True,
            "playing": True,
        }
        with pytest.raises(RuntimeError, match="active automated hunt"):
            await policy.pause()
        state = {"paused": True}

        async def request(name, operation, **kwargs):
            if operation == "status":
                return {"looping": True, "paused": True, "playing": False}
            if operation == "suspend_workload":
                assert dman.uns.cv_resource_state == "stopping"
                return {"suspended": True}
            if operation == "workload_status":
                return {"running": False, "suspended": True}
            if operation == "resume_workload":
                state["paused"] = False
                return {"suspended": False}
            return {"ready": not state["paused"]}

        dman.request.side_effect = request
        await policy.pause()
        assert dman.uns.cv_resource_state == "paused"
        assert dman.running_daemons["CVDaemon"] is daemon
        await policy.resume()
        assert dman.uns.cv_resource_state == "running"
        dman.request.assert_any_await("CVDaemon", "resume_workload", timeout=15)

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
            if name == "LibrarianDaemon":
                return {"prepared": True}
            if operation == "workload_status":
                return {"running": True, "suspended": False}
            return {"ready": True}

        def start(**kwargs):
            events.append(("CVDaemon", "start"))
            dman.running_daemons["CVDaemon"] = worker()

        dman.request = AsyncMock(side_effect=request)
        dman.run_daemons = Mock(side_effect=start)
        await policy.resume()
        assert events == [
            ("LibrarianDaemon", "prepare_gpu_workload"),
            ("CVDaemon", "start"),
            ("CVDaemon", "workload_status"),
            ("CVDaemon", "hunt_ready"),
        ]
        assert dman.uns.cv_resource_state == "running"

    asyncio.run(run())


def test_cv_automatic_resume_respects_process_stop_intent():
    async def run():
        dman = manager()
        dman.manager = SimpleNamespace(Lock=threading.Lock)
        dman.process_state = SimpleNamespace(stopped={"cv"})
        dman.request = AsyncMock()
        policy = CVPolicy(dman, "CVDaemon")
        policy.initialize()
        with pytest.raises(RuntimeError, match="Start cv"):
            await policy.resume()
        dman.process_state.stopped = {"capture"}
        with pytest.raises(RuntimeError, match="Start capture"):
            await policy.resume(allow_intent=True)
        dman.request.assert_not_awaited()

    asyncio.run(run())


def test_cv_resume_serializes_with_capture_stop(tmp_path):
    process_control = pytest.importorskip("cynthia.daemons.process_control")
    process_state = pytest.importorskip("cynthia.daemons.process_state")

    async def run():
        entered, release = asyncio.Event(), asyncio.Event()
        state = {"running": False}
        capture_stopped = asyncio.Event()

        class Capture:
            PROCESS_TARGET = "capture"

            async def process_status(self):
                return {"running": not capture_stopped.is_set()}

            async def process_stop(self):
                capture_stopped.set()

        class Guard:
            async def process_stream_guard(self):
                return False

        async def request(name, operation, **kwargs):
            if operation == "hunt_ready":
                return {"ready": state["running"]}
            if operation == "workload_status":
                return {"running": state["running"], "suspended": not state["running"]}
            if operation == "resume_workload":
                entered.set()
                await release.wait()
                state["running"] = True
                return {"suspended": False}
            if operation == "suspend_workload":
                state["running"] = False
                return {"suspended": True}
            raise AssertionError(operation)

        dman = SimpleNamespace(
            manager=SimpleNamespace(Lock=threading.Lock),
            uns=SimpleNamespace(),
            process_state=process_state.ProcessState(tmp_path / "process-state.json"),
            running_daemons={"CVDaemon": worker()},
            _intentional_stops=set(),
            request=request,
        )
        policy = CVPolicy(dman, "CVDaemon")
        dman.manager_policies = {"cv": policy, "capture": Capture(), "guard": Guard()}
        dman.process_control = process_control.ProcessControl(dman)
        policy.initialize()
        resume = asyncio.create_task(policy.resume())
        await asyncio.wait_for(entered.wait(), 2)
        stop = asyncio.create_task(dman.process_control.stop("capture"))
        await asyncio.sleep(0.05)
        assert not capture_stopped.is_set()
        release.set()
        await asyncio.wait_for(resume, 2)
        await asyncio.wait_for(stop, 2)
        assert capture_stopped.is_set() and not state["running"]

    asyncio.run(run())
