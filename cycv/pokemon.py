"""Pokémon lookup applications backed by the drive dataset."""

import csv
import logging

import discord
from cynthia.utils.namespace import Namespace
from discord import app_commands

logger = logging.getLogger(__name__)
POKEMON_DATASET = "pokemonDB_dataset.csv"


def allowed_lookup(legacy_name):
    async def predicate(interaction):
        if interaction.guild is None or any(
            interaction.client.perms_check(
                interaction, perm="allowed_commands", command=name
            )
            for name in (interaction.command.qualified_name, legacy_name)
        ):
            return True
        raise app_commands.CheckFailure("This Pokémon command is not allowed here.")

    def decorate(func):
        func.__legacy_command_name__ = legacy_name
        return app_commands.check(predicate)(func)

    return decorate


class SerebiiParser:
    """Reserved parser type for Serebii reference data."""


class PokemonDB:
    """Load Pokémon reference data and expose species lookup commands."""

    def __init__(self, client=None):
        """Load the Pokémon CSV dataset into a name-indexed mapping."""
        self.pokemon_data = Namespace()

        drive = getattr(client, "drive", None)
        if drive is None or not drive.exists(POKEMON_DATASET, is_file=True):
            logger.warning(
                "%s not found on the drive; lookups are empty.", POKEMON_DATASET
            )
            return

        with open(drive.path(POKEMON_DATASET), newline="", encoding="utf-8") as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                name = row["Pokemon"].lower()
                self.pokemon_data[name] = Namespace(row)

    def apps(self):
        """Return Pokémon lookup commands and their species autocomplete."""
        pokemon_group = app_commands.Group(
            name="pokemon",
            description="Look up Pokémon information.",
            default_permissions=discord.Permissions(send_messages=True),
        )

        @pokemon_group.command(name="info")
        @allowed_lookup("pokemon")
        async def pokemon(interaction: discord.Interaction, species: str):
            """Show type, abilities, catch rate, and EV yield for a species."""
            species = species.replace("_", " ")
            if species.lower() not in self.pokemon_data:
                await interaction.response.send_message("Invalid species.")
                return
            pokemon_info = self.pokemon_data[species.lower()]
            embed = discord.Embed(
                title=pokemon_info.Pokemon, description=pokemon_info.Species
            )
            embed.add_field(name="Type", value=pokemon_info.Type)
            embed.add_field(name="Abilities", value=pokemon_info.Abilities)
            embed.add_field(name="Catch Rate", value=pokemon_info.Catch_Rate)
            embed.add_field(name="EV Yield", value=pokemon_info.EV_Yield)

            await interaction.response.send_message(embed=embed)

        @pokemon_group.command(name="ev")
        @allowed_lookup("ev")
        async def ev(interaction: discord.Interaction, species: str):
            """Show the EV yield for a Pokémon species."""
            species = species.replace("_", " ")
            if species.lower() not in self.pokemon_data:
                await interaction.response.send_message("Invalid species.")
                return
            pokemon_info = self.pokemon_data[species.lower()]
            await interaction.response.send_message(
                f"**{pokemon_info.Pokemon}** yields {pokemon_info.EV_Yield}"
            )

        @pokemon.autocomplete("species")
        @ev.autocomplete("species")
        async def pokemon_autocomplete(interaction: discord.Interaction, current: str):
            """Suggest Pokémon species matching the query."""
            current = current.replace("_", " ")
            choices = [
                app_commands.Choice(
                    name=self.pokemon_data[species].Pokemon, value=species
                )
                for species in self.pokemon_data.keys()
                if current.lower() in species
            ]
            return choices[:10]

        return (pokemon_group,)


__application__ = [PokemonDB]
