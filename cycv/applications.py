"""Discord commands backed by the computer-vision service."""

import logging
from contextlib import AsyncExitStack

import discord
from cynthia.utils.auth import is_owner
from cynthia.utils.embeds import error_embed
from cynthia.utils.ipc import IPCError
from discord import app_commands

from cycv.encounters import encounter_log_name
from cycv.notices import deliver
from cycv.preview import preview_file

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
    policy = getattr(interaction.client.dman, "manager_policies", {}).get("CVDaemon")
    if hunt and policy is not None:
        await policy.resume()
    await interaction.client.dman.request("CVDaemon", "set_hunt", hunt=hunt)
    interaction.client.args.hunt = hunt
    if hunt:
        await interaction.client.dman.request(
            "CVDaemon", "set_self_encounter", self_encounter=self_encounter
        )
        if "NXBTDaemon" in interaction.client.dman.running_daemons:
            await interaction.client.dman.request(
                "NXBTDaemon", "set_loop", loop=True, timeout=150
            )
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


@app_commands.command(name="cv_process", description="Pause or resume computer vision.")
@app_commands.default_permissions(administrator=True)
@is_owner()
async def cv_process(interaction: discord.Interaction, enabled: bool):
    await interaction.response.defer(thinking=True, ephemeral=True)
    policy = interaction.client.dman.manager_policies.get("CVDaemon")
    if policy is None:
        await interaction.followup.send(
            embed=error_embed("Computer vision is unavailable."), ephemeral=True
        )
        return
    try:
        await (policy.resume() if enabled else policy.pause())
    except Exception as error:
        await interaction.followup.send(embed=error_embed(str(error)), ephemeral=True)
        return
    await interaction.followup.send(
        "Computer vision is running." if enabled else "Computer vision is paused.",
        ephemeral=True,
    )


class CVApplications:
    def __init__(self, bot):
        self.bot = bot

    async def __ainit__(self):
        handlers = self.bot.daemon_notice_handlers
        previous = getattr(self.bot, "_cycv_notice_handler", None)
        if previous is not None:
            handlers.unregister("cv.shiny", previous)

        async def handler(content, *, alert=False):
            if "cycv" in self.bot.plugins.active:
                await deliver(self.bot, content, alert=alert)

        handlers.register("cv.shiny", handler)
        self.bot._cycv_notice_handler = handler

    def apps(self):
        return (set_hunt, clear_hunt, show, cv_process)


__application__ = CVApplications
