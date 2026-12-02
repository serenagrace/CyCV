import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest

from cycv.applications import clear_hunt, set_hunt


def interaction(controllers=()):
    daemon = SimpleNamespace(
        running_daemons={name: object() for name in controllers}, request=AsyncMock()
    )
    return SimpleNamespace(
        client=SimpleNamespace(args=SimpleNamespace(hunt=None), dman=daemon),
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
    )


@pytest.mark.parametrize("with_controller", [False, True])
def test_set_hunt_works_with_optional_controller(with_controller):
    item = interaction(["NXBTDaemon"] if with_controller else [])
    asyncio.run(set_hunt.callback(item, "Mew", True))
    expected = [
        call("CVDaemon", "set_hunt", hunt="Mew"),
        call("CVDaemon", "set_self_encounter", self_encounter=True),
    ]
    if with_controller:
        expected.append(call("NXBTDaemon", "set_loop", loop=True))
    assert item.client.dman.request.await_args_list == expected
    assert item.client.args.hunt == "Mew"


def test_clear_hunt_keeps_previous_value_when_cv_request_fails():
    item = interaction()
    item.client.args.hunt = "Mew"
    item.client.dman.request.side_effect = RuntimeError("unavailable")
    with pytest.raises(RuntimeError, match="unavailable"):
        asyncio.run(clear_hunt.callback(item))
    assert item.client.args.hunt == "Mew"
