"""Pokémon lookup applications backed by the drive dataset."""

import csv
import logging

import discord
from cynthia.utils.auth import nonglobal_command
from cynthia.utils.namespace import Namespace
from discord import app_commands

logger = logging.getLogger(__name__)
POKEMON_DATASET = "pokemonDB_dataset.csv"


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

        @app_commands.command()
        @app_commands.default_permissions(send_messages=True)
        @nonglobal_command()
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

        @app_commands.command()
        @app_commands.default_permissions(send_messages=True)
        @nonglobal_command()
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

        return (pokemon, ev)


__application__ = [PokemonDB]
