"""Construct the correct messenger client for each Dkgap platform."""

from peyk import Bot as PeykBot


def create_bot(token, platform):
    if platform == "splus":
        from utils.splus_adapter import SplusBot
        return SplusBot(token)
    return PeykBot(token, platform=platform)
