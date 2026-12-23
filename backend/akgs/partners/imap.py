"""A very small read-only IMAP client. The packaged app does not contain Python's imaplib, and only five commands are needed. The mailbox is
opened with EXAMINE, so nothing in it can change, not even the 'read' mark."""
from __future__ import annotations

import re
import socket
import ssl

MAX = 30_000_000


class ImapError(Exception):
    pass


def quote(s: str) -> str:
    if re.search(r"[\r\n\0]", s) or not s.isascii():
        raise ImapError("this text cannot be sent to the mail server")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Client:
    def __init__(self, host: str, port: int = 993, timeout: float = 40, context: ssl.SSLContext | None = None):
        self.n, self.sock = 0, None
        raw = socket.create_connection((host, port), timeout)
        try:
            self.sock = (context or ssl.create_default_context()).wrap_socket(raw, server_hostname=host)
        except Exception:
            raw.close()
            raise
        self.f = self.sock.makefile("rb")
        if not self._line().startswith(b"* OK"):
            raise ImapError("the mail server is not ready")

    def _line(self) -> bytes:
        b = self.f.readline(1_000_000)
        if not b.endswith(b"\n"):
            raise ImapError("the connection to the mail server ended")
        return b.rstrip(b"\r\n")

    def _do(self, command: str) -> list:
        """The untagged answer lines; a literal (the raw mail) follows its line as a tuple (line, bytes)."""
        self.n += 1
        tag = f"A{self.n}".encode()
        self.sock.sendall(tag + b" " + command.encode("ascii") + b"\r\n")
        out = []
        while True:
            ln = self._line()
            if ln.startswith(tag + b" "):
                if not ln[len(tag) + 1:].upper().startswith(b"OK"):
                    raise ImapError(ln[len(tag) + 1:].decode("utf-8", "replace")[:200])
                return out
            m = re.search(rb"\{(\d+)\}$", ln)
            if m:
                size = int(m[1])
                if size > MAX:
                    raise ImapError("this mail is too large")
                data = self.f.read(size)
                if len(data) != size:
                    raise ImapError("the connection to the mail server ended")
                out.append((ln, data))
            elif ln.startswith(b"* "):
                out.append(ln[2:])

    def login(self, user: str, password: str) -> None:
        self._do(f"LOGIN {quote(user)} {quote(password)}")

    def folders(self) -> list[bytes]:
        return [x[5:] for x in self._do('LIST "" "*"') if isinstance(x, bytes) and x[:5].upper() == b"LIST "]

    def examine(self, folder: str) -> bool:
        try:
            self._do(f"EXAMINE {quote(folder)}")
            return True
        except ImapError:
            return False

    def search(self, *criteria: str) -> list[int]:
        out = []
        for x in self._do("SEARCH " + " ".join(criteria)):
            if isinstance(x, bytes) and x[:6].upper() == b"SEARCH":
                out += [int(i) for i in x[6:].split()]
        return out

    def fetch(self, n: int) -> bytes | None:
        return next((x[1] for x in self._do(f"FETCH {int(n)} (BODY.PEEK[])") if isinstance(x, tuple)), None)

    def logout(self) -> None:
        try:
            self._do("LOGOUT")
        except (OSError, ImapError):
            pass
        finally:
            self.sock.close()
