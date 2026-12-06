#!/usr/bin/env python3
"""SplitFileReader: read a single file or .001/.002/... split parts seamlessly."""

from __future__ import annotations

import os
import re
import sys
import tempfile
from typing import List, Optional, Tuple


class SplitFileReader:
    """File-like binary reader across one file or sequentially numbered split parts."""

    def __init__(self, paths: List[str]) -> None:
        if not paths:
            raise ValueError("No input paths provided")
        self.paths = list(paths)
        self._handles = [open(p, "rb") for p in self.paths]
        self._ranges: List[Tuple[int, int, int]] = []  # (start, end, index)
        offset = 0
        for idx, p in enumerate(self.paths):
            sz = os.path.getsize(p)
            self._ranges.append((offset, offset + sz, idx))
            offset += sz
        self.size = offset
        self._pos = 0

    @classmethod
    def open_auto(cls, path: str) -> "SplitFileReader":
        """Open a single ISO or auto-discover .001, .002, ... parts."""
        if os.path.isfile(path):
            # If caller explicitly passed .001, collect all consecutive numbered parts.
            m = re.match(r"^(.*)\.(\d{3})$", path)
            if m and m.group(2) == "001":
                base = m.group(1)
                parts = cls._discover_parts(base)
                if parts:
                    return cls(parts)
            return cls([path])

        # If path doesn't exist directly, try path.001, path.002, ...
        parts = cls._discover_parts(path)
        if parts:
            return cls(parts)
        raise FileNotFoundError(f"File or split parts not found: {path}")

    @staticmethod
    def _discover_parts(base: str) -> List[str]:
        parts: List[str] = []
        i = 1
        while True:
            cand = f"{base}.{i:03d}"
            if not os.path.isfile(cand):
                break
            parts.append(cand)
            i += 1
        return parts

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        if whence == os.SEEK_SET:
            new_pos = offset
        elif whence == os.SEEK_CUR:
            new_pos = self._pos + offset
        elif whence == os.SEEK_END:
            new_pos = self.size + offset
        else:
            raise ValueError(f"Invalid whence: {whence}")
        if new_pos < 0:
            raise ValueError("Negative seek position")
        self._pos = min(new_pos, self.size)
        return self._pos

    def read(self, n: int = -1) -> bytes:
        if n == 0 or self._pos >= self.size:
            return b""
        if n < 0:
            n = self.size - self._pos
        end_target = min(self._pos + n, self.size)
        chunks: List[bytes] = []
        while self._pos < end_target:
            # Find part containing self._pos
            part_info: Optional[Tuple[int, int, int]] = None
            for start, end, idx in self._ranges:
                if start <= self._pos < end:
                    part_info = (start, end, idx)
                    break
            if part_info is None:
                break
            start, end, idx = part_info
            local_off = self._pos - start
            to_read = min(end_target - self._pos, end - self._pos)
            fh = self._handles[idx]
            fh.seek(local_off)
            data = fh.read(to_read)
            if not data:
                break
            chunks.append(data)
            self._pos += len(data)
        return b"".join(chunks)

    def read_at(self, offset: int, n: int) -> bytes:
        self.seek(offset)
        return self.read(n)

    def close(self) -> None:
        for fh in self._handles:
            try:
                fh.close()
            except Exception:
                pass
        self._handles.clear()

    def __enter__(self) -> "SplitFileReader":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def _selftest() -> None:
    with tempfile.TemporaryDirectory() as td:
        base = os.path.join(td, "sample.bin")
        payload = bytes(range(256)) * 4  # 1024 bytes
        with open(base + ".001", "wb") as f:
            f.write(payload[:400])
        with open(base + ".002", "wb") as f:
            f.write(payload[400:850])
        with open(base + ".003", "wb") as f:
            f.write(payload[850:])

        with SplitFileReader.open_auto(base) as r:
            assert r.size == len(payload)
            assert r.read_at(390, 30) == payload[390:420]
            assert r.read_at(840, 25) == payload[840:865]
            r.seek(0)
            assert r.read() == payload

        with SplitFileReader.open_auto(base + ".001") as r:
            assert r.size == len(payload)
            assert r.read_at(0, 16) == payload[:16]
    print("parts.py selftest: OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print("Usage: python parts.py --selftest")
