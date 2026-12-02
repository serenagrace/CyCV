"""Discord presentation of computer-vision notices."""

import asyncio

import discord

from cycv.preview import preview_file


async def deliver(client, content, *, alert=False):
    if content.pop("preview_stale", False):
        try:
            preview = await client.dman.request("CVDaemon", "preview", timeout=10)
        except Exception:
            content["preview_stale"] = True
            raise
        content.pop("artifact", None)
        content.pop("png", None)
        content.update(preview)
    try:
        async with asyncio.timeout(10):
            async with preview_file(client.dman, content) as stream:
                image = discord.File(stream, filename="frame.png")
                try:
                    await client.messenger.msg_owner(
                        content["text"],
                        embed=discord.Embed.from_dict(content["embed"]),
                        file=image,
                        alert=alert,
                    )
                finally:
                    image.close()
    except Exception:
        if content.get("artifact"):
            content["preview_stale"] = True
        raise
