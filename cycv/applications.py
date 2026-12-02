"""Discord commands backed by the computer-vision service."""

import logging
from contextlib import AsyncExitStack

import discord
from cynthia.utils.auth import is_owner
from cynthia.utils.embeds import error_embed
from cynthia.utils.encounters import encounter_log_name
from cynthia.utils.ipc import IPCError
from cynthia.utils.preview import preview_file
from discord import app_commands

logger = logging.getLogger(__name__)


@app_commands.command()
@app_commands.default_permissions(attach_files=True)
async def show(interaction: discord.Interaction):
    """Send the latest frame captured by the computer-vision daemon."""
    await interaction.response.defer()
    async with AsyncExitStack() as stack:
        try:
            preview = await interaction.client.dman.request(
                "CVDaemon", "preview", timeout=10
            )
            stream = await stack.enter_async_context(
                preview_file(interaction.client.dman, preview)
            )
            embed = discord.Embed.from_dict(preview["embed"])
        except (IPCError, OSError, ValueError, KeyError, TypeError):
            logger.exception("Could not retrieve the capture preview.")
            await interaction.followup.send(
                embed=error_embed("Capture preview is unavailable. Try again shortly."),
                ephemeral=True,
            )
            return
        png = discord.File(fp=stream, filename="frame.png")
        try:
            await interaction.followup.send(embed=embed, file=png)
        finally:
            png.close()


@app_commands.command()
@app_commands.default_permissions(administrator=True)
@is_owner()
async def set_hunt(
    interaction: discord.Interaction, hunt: str, self_encounter: bool = False
):
    """Set the active hunt and configure encounter logging and looping."""
    await interaction.response.defer()
    await interaction.client.dman.request("CVDaemon", "set_hunt", hunt=hunt)
    interaction.client.args.hunt = hunt
    if hunt:
        await interaction.client.dman.request(
            "CVDaemon", "set_self_encounter", self_encounter=self_encounter
        )
        if "NXBTDaemon" in interaction.client.dman.running_daemons:
            await interaction.client.dman.request("NXBTDaemon", "set_loop", loop=True)
    await interaction.followup.send(
        f"Hunt set to '{hunt}'. Logging to `{encounter_log_name(hunt)}`."
    )


@app_commands.command()
@app_commands.default_permissions(administrator=True)
@is_owner()
async def clear_hunt(interaction: discord.Interaction):
    """Clear the active hunt from the bot and computer-vision daemon."""
    await interaction.response.defer()
    await interaction.client.dman.request("CVDaemon", "set_hunt", hunt=None)
    interaction.client.args.hunt = None
    await interaction.followup.send("Hunt cleared.")


__application__ = (set_hunt, clear_hunt, show)
