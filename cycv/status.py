"""Submit computer-vision status to Cynthia's status authority."""

import asyncio
import re
import time
import unicodedata

import discord
from discord.ext import commands, tasks

from cycv.encounters import (
    average_interval_ms,
    encounter_log_name,
    parse_encounter_log,
)

GAME_IMAGE_ASSETS = {
    "pokemon home": "pokemon_home_icon",
    "pokemon let s go pikachu": "pokemon_lets_go_pikachu_icon",
    "pokemon let s go eevee": "pokemon_lets_go_eevee_icon",
    "pokemon legends arceus": "pokemon_legends_arceus_icon",
    "pokemon legends z a": "pokemon_legends_za_icon",
    "pokemon scarlet": "pokemon_scarlet_icon",
    "pokemon violet": "pokemon_violet_icon",
    "pokemon sword": "pokemon_sword_icon",
    "pokemon shield": "pokemon_shield_icon",
    "pokemon brilliant diamond": "pokemon_brilliant_diamond_icon",
    "pokemon shining pearl": "pokemon_shining_pearl_icon",
    "pokemon firered version": "pokemon_firered_icon",
    "pokemon leafgreen version": "pokemon_leafgreen_icon",
}


def game_image_asset(game):
    """Return the Rich Presence image asset key for a detected game title."""
    normalized_game = unicodedata.normalize("NFKD", game.casefold())
    normalized_game = "".join(
        char for char in normalized_game if not unicodedata.combining(char)
    )
    normalized_game = re.sub(r"[^a-z0-9]+", " ", normalized_game).strip()
    for title, asset in GAME_IMAGE_ASSETS.items():
        if title in normalized_game:
            return asset
    return "nintendo_switch"


HOME_HOLD_SECONDS = 5


class CVStatusCog(commands.Cog):
    """Derive bot and rich-presence status from daemon state."""

    def __init__(self, bot):
        self.bot = bot
        self.user_activity = None
        self.home_since = None

    async def cog_load(self):
        """Start the periodic status producer."""
        self.update_status.start()

    async def cog_unload(self):
        """Stop status readers before the daemon manager is shut down."""
        task = self.update_status.get_task()
        self.update_status.cancel()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        self.bot.status_authority.remove("cycv")

    @tasks.loop(seconds=3.0)
    async def update_status(self):
        """Submit a current snapshot without modifying Discord presence."""
        if not self.bot.config.get("cycv.allow_cv_update_status", True):
            self.bot.status_authority.remove("cycv")
            return
        self.bot.status_authority.declare(
            "cycv",
            {
                "game": {"description": "Detected game."},
                "status_details": {"description": "Current hunt or manual status."},
                "status_description": {"description": "Current encounter count."},
                "hunt": {"description": "Current hunt target."},
                "hunt_total_ms": {"description": "Elapsed hunt wall time."},
                "hunt_active_ms": {"description": "Hunt time excluding pauses."},
            },
        )
        bot_activity, self.user_activity = await self.get_status()
        stats = self.get_activity_stats()
        rich = self.user_activity or {}

        def hunt_duration(active):
            start = stats.get("hunt_started")
            if start is None:
                return None
            now = int(time.time() * 1000)
            end = (stats.get("hunt_stopped_at") or now) if active else now
            correction = stats.get("hunt_correction_ms", 0) if active else 0
            return max(0, end - start - correction)

        self.bot.status_authority.set_activities(
            "cycv",
            (
                bot_activity
                if isinstance(bot_activity, list)
                else ([bot_activity] if bot_activity is not None else [])
            ),
        )
        self.bot.status_authority.update(
            "cycv",
            {
                "user_status": self.user_activity,
                "activity_stats": stats,
                "game": rich.get("name"),
                "status_details": rich.get("details"),
                "status_description": rich.get("state"),
                "hunt": stats.get("hunt"),
                "hunt_started": stats.get("hunt_started"),
                "hunt_stopped_at": stats.get("hunt_stopped_at"),
                "hunt_correction_ms": stats.get("hunt_correction_ms"),
                "hunt_total_ms": lambda: hunt_duration(False),
                "hunt_active_ms": lambda: hunt_duration(True),
                "last_encounter": stats.get("last_encounter"),
            },
        )

    def get_activity_stats(self):
        """Return raw timestamps (epoch ms) for the site to turn into durations.

        Active hunt time is (hunt_stopped_at or now) - (hunt_started + hunt_correction_ms),
        where the correction is time spent not hunting in completed stop/start pauses.
        Also carries the hunt and the custom status for the StreamElements commands.
        """
        stats = {"bot_started": self.bot.started_at_ms}
        if self.bot.args.hunt:
            stats["hunt"] = self.bot.args.hunt
            stats["self_encounter"] = self.self_encounter()
        text = self.bot.status_authority.manual()["text"]
        if text is not None:
            stats["status"] = text
        if self.bot.args.hunt and self.bot.drive.enabled:
            with self.bot.drive.open(
                encounter_log_name(self.bot.args.hunt), "r", touch=True
            ) as f:
                lines = f.readlines()
            log = parse_encounter_log(lines)
            if log.first is not None:
                stats["hunt_started"] = log.first
                stats["hunt_correction_ms"] = log.paused_ms
            if log.stopped_at is not None:
                stats["hunt_stopped_at"] = log.stopped_at
            if log.encounters:
                stats["last_encounter"] = log.encounters[-1]
            average_ms = average_interval_ms(lines)
            if average_ms is not None:
                stats["average_interval_ms"] = round(average_ms)
        return stats

    def self_encounter(self):
        """Whether the hunt is a self encounter (soft resets), from the CV daemon."""
        cv = self.bot.dman.running_daemons.get("CVDaemon", None)
        try:
            return bool(getattr(getattr(cv, "ns", None), "self_encounter", False))
        except (EOFError, OSError):
            return False

    async def get_status(self):
        """Build Discord and rich-presence status from computer-vision state."""
        bot_activity = None
        user_activity = None
        manual = self.bot.status_authority.manual()

        def tryload(bot):
            """Return the computer-vision daemon namespace when available."""
            ns = None
            cv = bot.dman.running_daemons.get("CVDaemon", None)
            if cv is not None:
                ns = getattr(cv, "ns", None)
            return ns

        ns = tryload(self.bot)
        if ns is None:
            if manual["text"] is not None:
                bot_activity = discord.CustomActivity(name=manual["text"])
            return bot_activity, user_activity

        detected_game = (ns.game or "").strip()
        if detected_game:
            self.remembered_game = detected_game
        game = getattr(self, "remembered_game", None) or "Nintendo Switch"

        # A passing HOME screen (menu transitions, quick checks) keeps the game
        # as the activity; it only shows once HOME has been up for a while
        if not ns.home:
            self.home_since = None
        elif self.home_since is None:
            self.home_since = time.monotonic()
        home_shown = (
            self.home_since is not None
            and time.monotonic() - self.home_since > HOME_HOLD_SECONDS
        )

        if home_shown:
            bot_activity = discord.Game(name="on the Home Screen")
            user_activity = {
                "type": "playing",
                "name": "Nintendo Switch",
                "details": "on the Home Screen",
                "assets": {"large_image": "nintendo_switch"},
            }

        elif ns.playing or ns.home:
            encounter_str = "No encounters yet"
            if game is not None:
                large_image = game_image_asset(game)
                if self.bot.args.hunt:
                    if ns.self_encounter:
                        hunting_str = "Looking for "
                        encounter_str = "No attempts yet"
                    else:
                        hunting_str = "Hunting "
                    hunting_str += f"shiny {self.bot.args.hunt.title()}"
                    log = parse_encounter_log([])
                    if self.bot.drive.enabled:
                        with self.bot.drive.open(
                            encounter_log_name(self.bot.args.hunt), "r", touch=True
                        ) as f:
                            log = parse_encounter_log(f.readlines())
                    count = len(log.encounters)

                    if count:
                        if ns.self_encounter:
                            encounter_str = f"{count} resets"
                        else:
                            encounter_str = f"{count} encounters"

                    bot_activity = [
                        discord.Game(name=game),
                        discord.CustomActivity(name=hunting_str),
                        discord.CustomActivity(name=encounter_str),
                    ]
                    user_activity = {
                        "type": "playing",
                        "name": game,
                        "details": hunting_str,
                        "state": encounter_str,
                        "timestamps": {
                            "start": log.first,
                            "correction": log.paused_ms,
                        },
                        "assets": {"large_image": large_image},
                    }
                elif manual["text"] is not None:
                    bot_activity = [
                        discord.Game(name=game),
                        discord.CustomActivity(name=manual["text"]),
                    ]
                    user_activity = {
                        "type": "playing",
                        "name": game,
                        "details": manual["text"],
                        "assets": {"large_image": large_image},
                    }
                    if manual["start"] is not None:
                        user_activity["timestamps"] = {
                            "start": int(manual["start"].timestamp() * 1000)
                        }
                else:
                    bot_activity = discord.Game(name=game)
                    user_activity = {
                        "type": "playing",
                        "name": game,
                        "assets": {"large_image": large_image},
                    }
        elif manual["text"] is not None:
            bot_activity = discord.CustomActivity(name=manual["text"])
        else:
            bot_activity = None
        return bot_activity, user_activity


async def setup(bot):
    """Register the CV status producer."""
    await bot.add_cog(CVStatusCog(bot))
