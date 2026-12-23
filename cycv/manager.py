"""CV-owned capture health reporting for the independent Rowan supervisor."""

import asyncio
import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace

from cycapture.streamcfg import shows_no_signal

logger = logging.getLogger(__name__)


class CVPolicy:
    PROCESS_TARGET = "cv"
    PROCESS_REQUIRES = ("capture",)

    def __init__(self, manager, name):
        self.manager = manager
        self.name = name

    def initialize(self):
        self.manager.uns.cv_resource_gate = self.manager.manager.Lock()
        self.manager.uns.cv_resource_managed = True
        state = getattr(self.manager, "process_state", None)
        self.manager.uns.cv_resource_state = (
            "paused" if state is not None and "cv" in state.stopped else "running"
        )
        self.manager.uns.cv_resume_requested = False

    @asynccontextmanager
    async def gate(self):
        lock = self.manager.uns.cv_resource_gate
        async with asyncio.timeout(60):
            while not lock.acquire(False):
                await asyncio.sleep(0.05)
        try:
            yield
        finally:
            lock.release()

    async def pause(self):
        async with self.gate():
            manager = self.manager
            daemon = manager.running_daemons.get(self.name)
            if daemon is None:
                if self.name in manager._intentional_stops:
                    manager.uns.cv_resource_state = "paused"
                    return
                raise RuntimeError("CV is unavailable; its state is unknown.")
            await self.process_can_stop()
            manager.uns.cv_resource_state = "stopping"
            try:
                result = await manager.request(
                    self.name, "suspend_workload", timeout=30
                )
                if result != {"suspended": True}:
                    raise RuntimeError("CV worker suspension was not confirmed.")
                manager.uns.cv_frame_time = 0
                manager.uns.ssim_scores = []
                daemon.ns.home = False
                daemon.ns.playing = False
                daemon.ns.game = None
            except BaseException:
                manager.uns.cv_resource_state = "unknown"
                raise
            manager.uns.cv_resource_state = "paused"

    async def process_can_stop(self):
        manager = self.manager
        if "NXBTDaemon" in manager.running_daemons:
            status = await manager.request("NXBTDaemon", "status", timeout=5)
            if (
                type(status.get("looping")) is not bool
                or type(status.get("paused")) is not bool
                or type(status.get("playing")) is not bool
            ):
                raise RuntimeError("Controller hunt state is unavailable.")
            if status["looping"] and (not status["paused"] or status["playing"]):
                raise RuntimeError("Stop the active automated hunt first.")

    async def process_status(self):
        daemon = self.manager.running_daemons.get(self.name)
        if daemon is None:
            if self.name in self.manager._intentional_stops:
                return {"running": False}
            raise RuntimeError("CV is unavailable; its state is unknown.")
        if not daemon.process.is_alive():
            raise RuntimeError("CV is unavailable; its state is unknown.")
        result = await self.manager.request(self.name, "workload_status", timeout=5)
        if type(result.get("running")) is not bool:
            raise RuntimeError("CV worker state is unknown.")
        return {"running": result["running"]}

    async def process_stop(self):
        await self.pause()

    async def process_start(self):
        await self.resume(allow_intent=True)

    async def resume(self, *, allow_intent=False):
        controller = getattr(self.manager, "process_control", None)
        if not allow_intent and controller is not None:
            async with controller.guarded_start(("capture",)):
                return await self._resume(allow_intent=allow_intent)
        return await self._resume(allow_intent=allow_intent)

    async def _resume(self, *, allow_intent=False):
        async with self.gate():
            manager = self.manager
            if getattr(manager, "_shutting_down", False):
                raise RuntimeError("Cynthia is shutting down.")
            state = getattr(manager, "process_state", None)
            if not allow_intent and state is not None and "cv" in state.stopped:
                raise RuntimeError("Start cv before resuming its worker.")
            if state is not None and "capture" in state.stopped:
                raise RuntimeError("Start capture before resuming CV.")
            daemon = manager.running_daemons.get(self.name)
            if daemon is not None and daemon.process.is_alive():
                try:
                    ready = await manager.request(self.name, "hunt_ready", timeout=2)
                    if ready.get("ready") is True:
                        manager.uns.cv_resource_state = "running"
                        return
                except Exception:
                    pass
            manager.uns.cv_resource_state = "starting"
            try:
                if "LibrarianDaemon" in manager.running_daemons:
                    prepared = await manager.request(
                        "LibrarianDaemon", "prepare_gpu_workload", timeout=15
                    )
                    if prepared != {"prepared": True}:
                        raise RuntimeError(
                            "GPU resource preparation was not confirmed."
                        )
                if daemon is None:
                    manager.run_daemons(daemons=[self.name])
                async with asyncio.timeout(120):
                    while True:
                        try:
                            status = await manager.request(
                                self.name, "workload_status", timeout=2
                            )
                            if status.get("suspended") is True:
                                result = await manager.request(
                                    self.name, "resume_workload", timeout=15
                                )
                                if result != {"suspended": False}:
                                    raise RuntimeError(
                                        "CV worker resume was not confirmed."
                                    )
                            ready = await manager.request(
                                self.name, "hunt_ready", timeout=2
                            )
                            if ready.get("ready") is True:
                                break
                        except Exception as error:
                            logger.debug("Waiting for CV readiness: %s", error)
                        await asyncio.sleep(0.25)
            except BaseException:
                manager.uns.cv_resource_state = "failed"
                raise
            manager.uns.cv_resource_state = "running"

    def health(self, failures):
        manager = self.manager
        result = {"capture_no_signal": None}
        try:
            daemon = manager.running_daemons.get(self.name)
            if (
                daemon is None
                or self.name in failures
                or self.name in manager._contained
                or self.name in manager._intentional_stops
                or not daemon.process.is_alive()
                or not daemon.ns.run
                or getattr(daemon.ns, "workload_suspended", False)
            ):
                return result
            scores = list(getattr(manager.uns, "ssim_scores", None) or [])
            if scores:
                result["capture_no_signal"] = shows_no_signal(
                    SimpleNamespace(ssim_scores=scores)
                )
        except Exception:
            logger.exception("Could not update capture no-signal health.")
        return result
