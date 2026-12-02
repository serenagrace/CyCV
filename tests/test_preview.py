import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cynthia.utils.ipc import DaemonUnavailable
from cynthia.utils.preview import PNG_SIGNATURE

from cycv.applications import show
from cycv.cv import CVDaemon


def fixture_preview(tmp_path):
    token = "a" * 32
    folder = tmp_path / "cv-previews"
    folder.mkdir()
    path = folder / f"{token}.png"
    path.write_bytes(PNG_SIGNATURE + b"test")
    dman = SimpleNamespace(
        endpoints={"CVDaemon": str(tmp_path / "cv.sock")}, request=AsyncMock()
    )
    return dman, {"artifact": {"id": token, "path": str(path)}}, path


def test_cv_service_rejects_empty_preview():
    daemon = CVDaemon.__new__(CVDaemon)
    daemon._cv_lock = threading.Lock()
    daemon._cv_state = {"preview": {"png": b""}}
    with pytest.raises(DaemonUnavailable, match="No CV preview"):
        asyncio.run(daemon.preview())


def test_show_releases_artifact_when_discord_send_fails(tmp_path):
    dman, preview, _ = fixture_preview(tmp_path)
    preview["embed"] = {"title": "UVC Data:"}
    dman.request.return_value = preview
    interaction = SimpleNamespace(
        client=SimpleNamespace(dman=dman),
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(
            send=AsyncMock(side_effect=RuntimeError("send failed"))
        ),
    )
    with pytest.raises(RuntimeError, match="send failed"):
        asyncio.run(show.callback(interaction))
    assert dman.request.await_args_list[0].args == ("CVDaemon", "preview")
    assert dman.request.await_args_list[-1].args == ("CVDaemon", "release_preview")


@pytest.mark.parametrize("failure", ["unavailable", "invalid_artifact", "empty"])
def test_show_reports_unavailable_preview(tmp_path, failure):
    dman, preview, path = fixture_preview(tmp_path)
    if failure == "unavailable":
        dman.request.side_effect = DaemonUnavailable(
            "No CV preview frame is available yet."
        )
    elif failure == "invalid_artifact":
        path.write_bytes(b"invalid")
        dman.request.return_value = preview
    else:
        dman.request.return_value = {"png": b"", "embed": {"title": "UVC Data:"}}
    interaction = SimpleNamespace(
        client=SimpleNamespace(dman=dman),
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
    )

    asyncio.run(show.callback(interaction))
    interaction.response.defer.assert_awaited_once()
    message = interaction.followup.send.await_args.kwargs
    assert message["ephemeral"] is True
    assert "file" not in message
    assert "preview is unavailable" in message["embed"].description
    if failure == "invalid_artifact":
        assert dman.request.await_args_list[-1].args == (
            "CVDaemon",
            "release_preview",
        )
