"""Starts the Hub on its two doors (``modules/door.py``), one process and one routing table."""
import os
import socket

import uvicorn

from .modules.door import LAN_PORT, PORT


def _listen(port: int, address: str = "") -> socket.socket:
    # Every address of the container: who reaches it from outside is decided by the ports compose publishes. Outside
    # Docker nothing decides that, so ``HUB_LOCAL_ADDRESS=127.0.0.1`` keeps the open door inside the computer.
    s = socket.create_server((address, port), backlog=2048)
    s.set_inheritable(True)
    return s


if __name__ == "__main__":
    # Every service keeps its connections to the Hub open and uses them again: uvicorn's default (5 s) closed them
    # right while a request was leaving («connection reset by peer» → an error page now and then).
    config = uvicorn.Config("src.main:app", timeout_keep_alive=75, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[_listen(PORT, os.getenv("HUB_LOCAL_ADDRESS", "")), _listen(LAN_PORT)])
