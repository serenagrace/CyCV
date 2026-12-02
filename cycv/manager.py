"""CV-owned capture health reporting for the independent Rowan supervisor."""

import logging
from types import SimpleNamespace

from cycapture.streamcfg import shows_no_signal

logger = logging.getLogger(__name__)


class CVPolicy:
    def __init__(self, manager, name):
        self.manager = manager
        self.name = name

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
