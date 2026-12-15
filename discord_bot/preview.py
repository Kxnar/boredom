"""Local, unranked Activity preview. No Discord connection, secrets or D1."""

import secrets
import time

from aiohttp import web

from .activity import Activity, Session
from .arcade import Arcade
from .boards import TITLES


class Practice:
    def __init__(self):
        self.seed = secrets.token_hex(12)
        self.attempts = {}

    def daily_seed(self, day):
        return self.seed

    def player(self, uid, day, username=None):
        return {"day": day}

    async def post(self, path, data):
        if path == "session":
            return {
                "alias": "Practice",
                "day": data["day"],
                "attempts": self.attempts,
                "boards": {k: {"top": [], "me": None} for k in ("overall", *TITLES)},
            }
        if path == "attempts/start":
            self.attempts[data["game"]] = {"status": "started"}
            return data
        if path == "attempts/finish":
            self.attempts[data["game"]] = data
            return {}
        raise ValueError(path)


if __name__ == "__main__":
    preview = Activity(Arcade(Practice()), "practice", None, "", "")
    preview.sessions["local"] = Session(1, "preview", time.monotonic() + 86400, True)
    web.run_app(preview.application(), host="127.0.0.1", port=8878, access_log=None)
