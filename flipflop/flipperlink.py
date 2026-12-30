"""Copy captures from a USB-connected Flipper Zero. Read-only on its side."""
from __future__ import annotations

import hashlib
import os
import re
import select
import time
import tty
from pathlib import Path, PurePosixPath
from typing import Callable

from .core import MAX_CAPTURE, Engagement

PROMPT = b">: "
FOLDERS = {"subghz": ".sub", "nfc": ".nfc", "lfrfid": ".rfid", "ibutton": ".ibtn", "infrared": ".ir", "badusb": ".txt"}
PORTS = Path("/dev/serial/by-id")


class LinkError(Exception):
    pass


def find() -> Path | None:
    return next(iter(sorted(PORTS.glob("*[Ff]lipper*"))), None) if PORTS.is_dir() else None


class Flipper:
    def __init__(self, port: Path):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        self._buffer = bytearray()
        try:
            tty.setraw(self.fd)
            time.sleep(0.3)  # let the banner arrive, then drop it
            self._send("")
            self._until(PROMPT)
            while self._fill(0.3):
                pass
            self._buffer.clear()
        except BaseException:
            os.close(self.fd)
            raise

    def close(self) -> None:
        os.close(self.fd)

    def _send(self, command: str) -> None:
        os.write(self.fd, command.encode() + b"\r")

    def _fill(self, timeout: float) -> bool:
        if not select.select([self.fd], [], [], timeout)[0]:
            return False
        data = os.read(self.fd, 4096)
        if not data:
            raise LinkError("플리퍼 연결이 끊겼습니다")
        self._buffer += data
        return True

    def _until(self, mark: bytes) -> bytes:
        while mark not in self._buffer:
            if not self._fill(5):
                raise LinkError("플리퍼가 응답하지 않습니다. 다른 프로그램이 쓰고 있는지 확인하세요")
        head, _, rest = bytes(self._buffer).partition(mark)
        self._buffer = bytearray(rest)
        return head

    def _command(self, verb: str, path: str) -> None:
        self._send(f'storage {verb} "{path}"')
        self._until(b"\r\n")  # echo

    def tree(self, path: str) -> list[tuple[str, int]]:
        self._command("tree", path)
        text = self._until(PROMPT).decode("utf-8", "replace")
        return [(m[1], int(m[2])) for m in re.finditer(r"^\t\[F\] (.+) (\d+)b\r?$", text, re.M)]

    def read(self, path: str) -> bytes:
        self._command("read", path)
        line = self._until(b"\r\n")
        size = re.fullmatch(rb"Size: (\d+)", line)
        if not size:
            self._until(PROMPT)
            raise LinkError(f"{path}: {line.decode('utf-8', 'replace')}")
        total = int(size[1])
        if total > MAX_CAPTURE:
            raise LinkError(f"{path}: 너무 큽니다")
        while len(self._buffer) < total:
            if not self._fill(5):
                raise LinkError(f"{path}: 전송이 중간에 멈췄습니다")
        data = bytes(self._buffer[:total])
        del self._buffer[:total]
        self._until(PROMPT)
        self._command("md5", path)
        if self._until(PROMPT).strip().decode("ascii", "replace") != hashlib.md5(data).hexdigest():
            raise LinkError(f"{path}: 전송 중 내용이 바뀌었습니다")
        return data


def pull(eng: Engagement, port: Path | None = None, progress: Callable[[int], None] = lambda n: None) -> list[Path]:
    """Save every capture into the engagement; returns the files that are new."""
    port = port or find()
    if port is None:
        raise LinkError("플리퍼를 찾지 못했습니다. USB로 연결하고 잠금을 푸세요")
    eng.captures.mkdir(exist_ok=True)
    saved: list[Path] = []
    link = Flipper(port)
    try:
        for folder, suffix in FOLDERS.items():
            for path, size in link.tree(f"/ext/{folder}"):
                # "assets" holds the firmware's own databases, not captures.
                if '"' in path or not path.lower().endswith(suffix) or "/assets/" in path or size > MAX_CAPTURE:
                    continue
                target = _store(eng.captures, path, link.read(path))
                if target:
                    eng.audit.write("capture", source=path, name=target.name,
                                    sha256=hashlib.sha256(target.read_bytes()).hexdigest())
                    saved.append(target)
                    progress(len(saved))
    finally:
        link.close()
    return saved


def _store(folder: Path, source: str, data: bytes) -> Path | None:
    """Never overwrite: same content is skipped, a different one gets a number."""
    name = PurePosixPath(source).name
    stem, suffix = os.path.splitext("".join(c if c.isprintable() and c not in "/\\" else "_" for c in name))
    for n in range(1000):
        target = folder / f"{stem}{f'-{n}' if n else ''}{suffix.lower()}"
        try:
            with target.open("xb") as fh:
                fh.write(data)
            return target
        except FileExistsError:
            if target.read_bytes() == data:
                return None
    raise LinkError(f"{name}: 같은 이름의 파일이 너무 많습니다")
