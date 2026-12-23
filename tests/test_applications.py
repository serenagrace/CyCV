import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest
from host_support import cynthia_host, cynthia_ipc

from cycv.applications import CVApplications, clear_hunt, set_hunt


def test_legacy_cv_process_command_is_not_registered():
    commands = CVApplications(None).apps()
    assert {command.name for command in commands} == {"hunt", "show"}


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
        expected.append(call("NXBTDaemon", "set_loop", loop=True, timeout=150))
    assert item.client.dman.request.await_args_list == expected
    assert item.client.args.hunt == "Mew"


def test_clear_hunt_keeps_previous_value_when_cv_request_fails():
    item = interaction()
    item.client.args.hunt = "Mew"
    item.client.dman.request.side_effect = RuntimeError("unavailable")
    with pytest.raises(RuntimeError, match="unavailable"):
        asyncio.run(clear_hunt.callback(item))
    assert item.client.args.hunt == "Mew"


def test_hunt_commands_use_real_host_and_ipc(cynthia_host, cynthia_ipc):
    async def run():
        set_hunt_operation = AsyncMock(return_value={})
        encounter_operation = AsyncMock(return_value={})
        loop_operation = AsyncMock(return_value={})
        async with cynthia_host() as bot:
            async with cynthia_ipc(
                bot,
                {
                    "CVDaemon": {
                        "set_hunt": set_hunt_operation,
                        "set_self_encounter": encounter_operation,
                    },
                    "NXBTDaemon": {"set_loop": loop_operation},
                },
                running={"NXBTDaemon": object()},
            ):
                event = SimpleNamespace(
                    client=bot,
                    response=SimpleNamespace(defer=AsyncMock()),
                    followup=SimpleNamespace(send=AsyncMock()),
                )
                await set_hunt.callback(event, "Mew", True)
                assert bot.args.hunt == "Mew"
                await clear_hunt.callback(event)
                assert bot.args.hunt is None
        assert set_hunt_operation.await_args_list == [call(hunt="Mew"), call(hunt=None)]
        encounter_operation.assert_awaited_once_with(self_encounter=True)
        loop_operation.assert_awaited_once_with(loop=True)

    asyncio.run(run())
