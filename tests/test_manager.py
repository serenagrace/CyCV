from types import SimpleNamespace
from unittest.mock import Mock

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
    assert dman.guardian_health["capture_no_signal"] is True
    dman.uns.ssim_scores = [("elgato_no_signal", 0.9)]
    dman._update_health(set())
    assert dman.guardian_health["capture_no_signal"] is False
    dman.uns.ssim_scores = [("elgato_no_signal", 0.99)]
    dman._update_health({"CVDaemon"})
    assert dman.guardian_health["capture_no_signal"] is None

    class BrokenProxy:
        def __getattribute__(self, name):
            raise RuntimeError("proxy unavailable")

    dman.uns = BrokenProxy()
    assert dman.guardian_health["capture_no_signal"] is None
    dman._update_health(set())
    assert dman.guardian_health["capture_no_signal"] is None
