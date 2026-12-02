import argparse
from types import SimpleNamespace

from cycv.cli import bot_state, configure_parser


def test_hunt_option_is_owned_by_the_vision_plugin():
    parser = argparse.ArgumentParser()
    configure_parser(parser)
    assert parser.parse_args([]).hunt is None
    assert parser.parse_args(["--hunt", "Mew"]).hunt == "Mew"


def test_hunt_state_is_owned_by_the_vision_plugin():
    assert bot_state(SimpleNamespace(args={"hunt": "Mew"})) == {"hunt": "Mew"}
    assert bot_state(SimpleNamespace(args={})) == {"hunt": None}
