"""First in PYTHONPATH: the program and its workers behave as on a computer without internet. Every attempt is written into PRINTIVO_OFFLINE_LOG."""
import os
import socket
import sys

_connect, _ask = socket.socket.connect, socket.getaddrinfo


def _refuse(where):
    with open(os.environ["PRINTIVO_OFFLINE_LOG"], "a", encoding="utf-8") as f:
        f.write(f"{os.getpid()} {where} {sys.argv[:2]}\n")
    raise OSError(10051, "A socket operation was attempted to an unreachable network")


def connect(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1", "localhost"):
        _refuse(address)
    return _connect(self, address)


def getaddrinfo(host, *a, **k):
    if host not in (None, "127.0.0.1", "::1", "localhost"):
        _refuse(host)
    return _ask(host, *a, **k)


if os.environ.get("PRINTIVO_OFFLINE_LOG"):
    socket.socket.connect, socket.getaddrinfo = connect, getaddrinfo
    with open(os.environ["PRINTIVO_OFFLINE_LOG"], "a", encoding="utf-8") as f:
        f.write(f"{os.getpid()} started without internet {sys.argv[:2]}\n")
