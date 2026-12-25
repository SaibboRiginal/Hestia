"""Starts the Hub on its two doors (``modules/door.py``), one process and one routing table."""
import socket

import uvicorn

from .modules.door import LAN_PORT, PORT


def _listen(port: int) -> socket.socket:
    # Every address of the container: who reaches it from outside is decided by the ports compose publishes.
    s = socket.create_server(("", port), backlog=2048)
    s.set_inheritable(True)
    return s


if __name__ == "__main__":
    # Every service keeps its connections to the Hub open and uses them again: uvicorn's default (5 s) closed them
    # right while a request was leaving («connection reset by peer» → an error page now and then).
    config = uvicorn.Config("src.main:app", timeout_keep_alive=75, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[_listen(PORT), _listen(LAN_PORT)])
