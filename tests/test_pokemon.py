import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from cynthia.utils.drive import Drive

from cycv.pokemon import PokemonDB


def test_pokemon_commands_use_drive_dataset(tmp_path):
    (tmp_path / "pokemonDB_dataset.csv").write_text(
        "Pokemon,Species,Type,Abilities,Catch Rate,EV Yield\n"
        "Mr Mime,Barrier,Psychic,Soundproof,45,2 Special Defense\n"
    )
    commands = PokemonDB(SimpleNamespace(drive=Drive(tmp_path))).apps()
    interaction = SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))
    asyncio.run(commands[0].get_command("info").callback(interaction, "Mr_Mime"))
    assert (
        interaction.response.send_message.await_args.kwargs["embed"].title == "Mr Mime"
    )
    asyncio.run(commands[0].get_command("ev").callback(interaction, "Mr_Mime"))
    assert "2 Special Defense" in interaction.response.send_message.await_args.args[0]
    asyncio.run(commands[0].get_command("info").callback(interaction, "unknown"))
    assert interaction.response.send_message.await_args.args[0] == "Invalid species."


def test_missing_pokemon_dataset_leaves_empty_lookup(tmp_path):
    lookup = PokemonDB(SimpleNamespace(drive=Drive(tmp_path)))
    assert not lookup.pokemon_data.keys()
