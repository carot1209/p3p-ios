#!/usr/bin/env python3
"""Atlus PAK (.PAC / .FPC) reader and writer (252B name + u32 size + 64B aligned data)."""

from __future__ import annotations

import struct
import sys
from typing import List, Tuple


NAME_LEN = 252
HEADER_LEN = 256
ALIGN = 64


def _align_up(n: int, align: int = ALIGN) -> int:
    rem = n % align
    return n if rem == 0 else n + (align - rem)


def read_pac(data: bytes) -> List[Tuple[str, bytes]]:
    """Parse Atlus 256-byte-header PAK format (.PAC / .FPC)."""
    entries: List[Tuple[str, bytes]] = []
    pos = 0
    total = len(data)
    while pos + HEADER_LEN <= total:
        raw_name = data[pos : pos + NAME_LEN]
        if raw_name[0] == 0:
            break
        nul = raw_name.find(b"\x00")
        name_bytes = raw_name[:nul] if nul != -1 else raw_name
        name = name_bytes.decode("ascii", errors="replace")
        size = struct.unpack_from("<I", data, pos + NAME_LEN)[0]
        pos += HEADER_LEN
        if pos + size > total:
            raise ValueError(
                f"PAC entry {name!r} overflows buffer: pos={pos}, size={size}, total={total}"
            )
        entries.append((name, data[pos : pos + size]))
        pos = _align_up(pos + size, ALIGN)
    return entries


def write_pac(entries: List[Tuple[str, bytes]]) -> bytes:
    """Serialize entries to Atlus 256-byte-header PAK format."""
    out = bytearray()
    for name, payload in entries:
        raw_name = name.encode("ascii")
        if len(raw_name) >= NAME_LEN:
            raise ValueError(f"PAC entry name too long ({len(raw_name)} >= {NAME_LEN}): {name}")
        header = raw_name + b"\x00" * (NAME_LEN - len(raw_name)) + struct.pack("<I", len(payload))
        out.extend(header)
        out.extend(payload)
        pad = _align_up(len(out), ALIGN) - len(out)
        if pad:
            out.extend(b"\x00" * pad)
    # P3P's PAC/FPC reader (0x08AA2038) terminates on a 256-byte zero header entry
    out.extend(b"\x00" * HEADER_LEN)
    return bytes(out)


def _selftest() -> None:
    sample = [
        ("f004.bf", b"FLW0" + b"\x01\x02\x03\x04" * 5),
        ("f004_002.ENV", b"\x89\x67\x45\x23" + b"\xAA" * 60),
        ("empty.bin", b""),
    ]
    blob = write_pac(sample)
    assert len(blob) % ALIGN == 0
    parsed = read_pac(blob)
    assert parsed == sample, f"Mismatch: {parsed!r} != {sample!r}"
    print("pac.py selftest: OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print("Usage: python pac.py --selftest")
