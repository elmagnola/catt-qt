"""A control GUI for Chromecasts"""

__author__ = "Scott Moreau"
__email__ = "oreaus@gmail.com"
__version__ = "6.1"


def main() -> None:
    from .app import run

    raise SystemExit(run())
