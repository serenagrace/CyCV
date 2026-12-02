import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from cynthia.bot.bot import Bot

from cycv.notices import deliver


def test_shiny_notification_delivers_preview_and_releases_artifact(tmp_path):
    async def run():
        from cycv.preview import PNG_SIGNATURE

        token = "a" * 32
        directory = tmp_path / "cv-previews"
        directory.mkdir()
        path = directory / f"{token}.png"
        path.write_bytes(PNG_SIGNATURE + b"preview")
        notice = {
            "kind": "cv.shiny",
            "text": "Possible shiny found!",
            "embed": {"title": "Capture", "image": {"url": "attachment://frame.png"}},
            "artifact": {"id": token, "path": str(path)},
        }

        async def events():
            yield {"kind": "owner_notice", "text": notice, "alert": True}

        received = {}

        async def send(text, *, embed, file, alert):
            received.update(
                text=text, title=embed.title, png=file.fp.read(), alert=alert
            )

        bot = SimpleNamespace(
            wait_until_ready=AsyncMock(),
            dman=SimpleNamespace(
                endpoints={"CVDaemon": str(tmp_path / "cv.sock")},
                events=events,
                request=AsyncMock(),
            ),
            messenger=SimpleNamespace(msg_owner=AsyncMock(side_effect=send)),
        )
        bot.daemon_notice_handlers = {
            "cv.shiny": lambda content, **kwargs: deliver(bot, content, **kwargs)
        }
        await Bot.deliver_daemon_events(bot)
        assert received == {
            "text": "Possible shiny found!",
            "title": "Capture",
            "png": PNG_SIGNATURE + b"preview",
            "alert": True,
        }
        bot.dman.request.assert_awaited_once_with(
            "CVDaemon", "release_preview", artifact_id=token, timeout=2
        )

    asyncio.run(run())


def test_failed_shiny_artifact_delivery_refreshes_preview_on_retry(tmp_path):
    async def run():
        from cycv.preview import PNG_SIGNATURE

        token = "a" * 32
        folder = tmp_path / "cv-previews"
        folder.mkdir()
        path = folder / f"{token}.png"
        path.write_bytes(PNG_SIGNATURE + b"initial")
        event = {
            "kind": "owner_notice",
            "alert": True,
            "text": {
                "kind": "cv.shiny",
                "text": "Possible shiny found!",
                "embed": {"title": "Capture"},
                "artifact": {"id": token, "path": str(path)},
            },
        }
        queue = asyncio.Queue()
        queue.put_nowait(event)
        delivered = asyncio.Event()

        async def events():
            while True:
                yield await queue.get()

        async def retry(item):
            queue.put_nowait(item)

        async def request(peer, operation, **kwargs):
            if operation == "preview":
                return {"png": PNG_SIGNATURE + b"fresh", "embed": {"title": "Fresh"}}
            assert operation == "release_preview"

        async def send(text, *, embed, file, alert):
            if embed.title == "Capture":
                raise RuntimeError("Discord disconnected")
            assert file.fp.read() == PNG_SIGNATURE + b"fresh"
            delivered.set()

        bot = SimpleNamespace(
            wait_until_ready=AsyncMock(),
            dman=SimpleNamespace(
                endpoints={"CVDaemon": str(tmp_path / "cv.sock")},
                events=events,
                retry_event=retry,
                request=AsyncMock(side_effect=request),
            ),
            messenger=SimpleNamespace(msg_owner=AsyncMock(side_effect=send)),
        )
        bot.daemon_notice_handlers = {
            "cv.shiny": lambda content, **kwargs: deliver(bot, content, **kwargs)
        }
        task = asyncio.create_task(Bot.deliver_daemon_events(bot))
        try:
            await asyncio.wait_for(delivered.wait(), 1)
            assert bot.dman.request.await_count == 2
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
