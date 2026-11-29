"""The example programs, shipped with the package so a fresh install can run them."""

import pathlib


def directory() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent
