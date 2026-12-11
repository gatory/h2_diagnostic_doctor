"""The transport's format: a browser's command message <-> Request, and Reply -> the text sent back.

A browser sends (one JSON text message):

    {"type": "command", "id": "c12", "key": "<H2_COMMAND_KEY>", "name": "set_volume", "args": {"volume": 60}}

and gets one reply, to it alone (never broadcast):

    {"type": "reply", "protocol": 1, "id": "c12", "name": "set_volume",
     "status": "done" | "failed" | "refused", "error": "", "code": 0 | null, "seconds": 0.04}

  refused  never reached the robot: commands off (no key / a replay), wrong key, unknown name,
           bad args, or too many waiting (service.MAX_WAITING)
  failed   the robot answered with an RPC error (`code`, robot_queries.ERROR_NAMES)
  done     the robot accepted it (code 0)
"""

import json
from dataclasses import dataclass, field

from h2_bridge.server.messages import PROTOCOL

MAX_ID = 64  # characters kept of a command's id and name


@dataclass(frozen=True)
class Request:
    """One command as a browser sent it: nothing checked yet but its shape."""

    id: str | None  # the browser's id for it (echoed in the reply); None if missing or too long
    name: str  # as sent, at most MAX_ID characters
    args: object  # as sent; the service checks them
    key: object = field(repr=False)  # as sent; only auth reads it, it's never logged or shown
    who: str = ""  # the browser's address


@dataclass(frozen=True)
class Reply:
    """The answer to one Request."""

    id: str | None
    name: str
    status: str  # "done" | "failed" | "refused"
    error: str = ""
    code: int | None = None
    seconds: float | None = None

    def to_json(self):
        return json.dumps({
            "type": "reply", "protocol": PROTOCOL, "id": self.id, "name": self.name,
            "status": self.status, "error": self.error, "code": self.code, "seconds": self.seconds,
        })


def parse_command(text, who):
    """A browser's text -> Request, or None if it isn't a command message (those are ignored)."""
    try:
        message = json.loads(text)
    except ValueError:
        return None
    if not isinstance(message, dict) or message.get("type") != "command":
        return None
    cid = message.get("id")
    cid = cid if isinstance(cid, str) and len(cid) <= MAX_ID else None
    name = str(message.get("name"))[:MAX_ID]
    return Request(cid, name, message.get("args", {}), message.get("key"), who)
