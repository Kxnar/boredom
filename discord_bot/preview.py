"""Local, unranked Activity preview. No Discord connection, secrets or D1."""

import secrets
import time

from aiohttp import web

from .activity import Activity, Session, json
from .arcade import Arcade
from .boards import DAILY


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
                "boards": {k: {"top": [], "me": None} for k in ("overall", *DAILY)},
            }
        if path == "attempts/start":
            self.attempts[data["game"]] = {"status": "started"}
            return data
        if path == "attempts/finish":
            self.attempts[data["game"]] = data
            return {}
        raise ValueError(path)


class Preview(Activity):
    """An invite link can open a second independent player on this machine."""

    async def login(self, data, **kwargs):
        self.expire()
        ticket = data.get("guest")
        if not isinstance(ticket, str) or ticket not in self.sessions:
            ticket = secrets.token_urlsafe(24)
            uid = secrets.randbits(48)
            self.sessions[ticket] = Session(
                uid,
                "preview",
                time.monotonic() + 86400,
                True,
                username=f"Guest {uid % 10000:04}",
                channel=1,
            )
        return json({"ticket": ticket})


if __name__ == "__main__":
    preview = Preview(Arcade(Practice()), "practice", None, "", "")
    preview.sessions["local"] = Session(
        1, "preview", time.monotonic() + 86400, True, channel=1
    )
    try:
        web.run_app(preview.application(), host="127.0.0.1", port=8878, access_log=None)
    finally:
        preview.five.db.close()
