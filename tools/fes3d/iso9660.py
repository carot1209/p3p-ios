#!/usr/bin/env python3
"""Minimal ISO9660 reader (supports base_offset for CRI CVM embedded ISOs)."""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional


SECTOR_SIZE = 2048


@dataclass
class IsoEntry:
    path: str
    lba: int
    size: int
    is_dir: bool

    def byte_offset(self, base_offset: int = 0) -> int:
        return base_offset + self.lba * SECTOR_SIZE


class Iso9660Reader:
    def __init__(self, reader, base_offset: int = 0) -> None:
        self.reader = reader
        self.base_offset = base_offset
        pvd = self._read_sector(16)
        if pvd[0] != 1 or pvd[1:6] != b"CD001":
            raise ValueError(
                f"Invalid ISO9660 PVD at base_offset=0x{base_offset:X}: {pvd[:8]!r}"
            )
        self.volume_id = pvd[40:72].decode("ascii", errors="replace").strip()
        root_rec = pvd[156 : 156 + 34]
        self.root_lba = struct.unpack_from("<I", root_rec, 2)[0]
        self.root_size = struct.unpack_from("<I", root_rec, 10)[0]

    def _read_sector(self, lba: int) -> bytes:
        return self.reader.read_at(self.base_offset + lba * SECTOR_SIZE, SECTOR_SIZE)

    def _read_bytes(self, lba: int, size: int) -> bytes:
        return self.reader.read_at(self.base_offset + lba * SECTOR_SIZE, size)

    def list_dir(self, lba: int, size: int, prefix: str = "") -> List[IsoEntry]:
        data = self._read_bytes(lba, size)
        entries: List[IsoEntry] = []
        pos = 0
        while pos < len(data):
            rec_len = data[pos]
            if rec_len == 0:
                # Advance to next 2048-byte sector boundary
                next_sec = ((pos // SECTOR_SIZE) + 1) * SECTOR_SIZE
                if next_sec >= len(data):
                    break
                pos = next_sec
                continue
            rec = data[pos : pos + rec_len]
            pos += rec_len
            if len(rec) < 34:
                continue
            ext_lba = struct.unpack_from("<I", rec, 2)[0]
            data_len = struct.unpack_from("<I", rec, 10)[0]
            flags = rec[25]
            name_len = rec[32]
            raw_name = rec[33 : 33 + name_len]
            if raw_name in (b"\x00", b"\x01"):
                continue
            name = raw_name.decode("ascii", errors="replace")
            if ";" in name:
                name = name.split(";", 1)[0]
            if name.endswith("."):
                name = name[:-1]
            is_dir = bool(flags & 0x02)
            full_path = f"{prefix}/{name}" if prefix else name
            entries.append(IsoEntry(full_path, ext_lba, data_len, is_dir))
        return entries

    def walk(self) -> List[IsoEntry]:
        result: List[IsoEntry] = []
        stack = [(self.root_lba, self.root_size, "")]
        while stack:
            lba, size, prefix = stack.pop()
            items = self.list_dir(lba, size, prefix)
            for item in items:
                result.append(item)
                if item.is_dir:
                    stack.append((item.lba, item.size, item.path))
        return result

    def index(self) -> Dict[str, IsoEntry]:
        return {e.path.upper(): e for e in self.walk()}

    def find(self, path: str) -> Optional[IsoEntry]:
        target = path.strip("/").upper()
        for e in self.walk():
            if e.path.upper() == target:
                return e
        return None

    def read_entry(self, entry: IsoEntry) -> bytes:
        return self._read_bytes(entry.lba, entry.size)


def _selftest() -> None:
    import io

    # Build a tiny in-memory ISO9660 image with 1 file: HELLO.TXT
    img = bytearray(20 * SECTOR_SIZE)
    pvd_off = 16 * SECTOR_SIZE
    img[pvd_off] = 1
    img[pvd_off + 1 : pvd_off + 6] = b"CD001"
    img[pvd_off + 6] = 1
    img[pvd_off + 40 : pvd_off + 46] = b"TESTIS"
    # Root dir at LBA 18, size 2048
    struct.pack_into("<I", img, pvd_off + 156 + 2, 18)
    struct.pack_into("<I", img, pvd_off + 156 + 10, SECTOR_SIZE)
    img[pvd_off + 156 + 25] = 0x02

    # Root directory record at LBA 18: HELLO.TXT;1 at LBA 19
    payload = b"hello iso9660"
    img[19 * SECTOR_SIZE : 19 * SECTOR_SIZE + len(payload)] = payload
    name = b"HELLO.TXT;1"
    rec_len = 33 + len(name) + (len(name) % 2)
    d_off = 18 * SECTOR_SIZE
    img[d_off] = rec_len
    struct.pack_into("<I", img, d_off + 2, 19)
    struct.pack_into("<I", img, d_off + 10, len(payload))
    img[d_off + 25] = 0x00
    img[d_off + 32] = len(name)
    img[d_off + 33 : d_off + 33 + len(name)] = name

    class MemReader:
        def __init__(self, buf: bytes) -> None:
            self.buf = buf

        def read_at(self, off: int, n: int) -> bytes:
            return self.buf[off : off + n]

    iso = Iso9660Reader(MemReader(bytes(img)))
    entry = iso.find("hello.txt")
    assert entry is not None
    assert iso.read_entry(entry) == payload
    print("iso9660.py selftest: OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print("Usage: python iso9660.py --selftest")
