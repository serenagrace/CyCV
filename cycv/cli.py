"""Command-line options owned by the computer-vision plugin."""


def configure_parser(parser):
    parser.add_argument("--hunt", type=str, default=None, help="Initial hunt target")


def bot_state(client):
    return {"hunt": client.args.get("hunt", None)}
