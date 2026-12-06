#!/usr/bin/env python3
"""CRI CPK reader and pure-Python CRILAYLA decompressor."""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


def _decrypt_utf(raw: bytes) -> bytes:
    """Decrypt XOR-obfuscated @UTF table if needed."""
    if raw[:4] == b"@UTF":
        return raw
    m = 0x0000655F
    t = 0x00004115
    out = bytearray(len(raw))
    for i, b in enumerate(raw):
        out[i] = b ^ (m & 0xFF)
        m = (m * t) & 0xFFFFFFFF
    if out[:4] != b"@UTF":
        raise ValueError(f"Not a valid @UTF table (magic={raw[:4]!r})")
    return bytes(out)


def _read_cstr(buf: bytes, offset: int) -> str:
    end = buf.find(b"\x00", offset)
    if end == -1:
        end = len(buf)
    return buf[offset:end].decode("utf-8", errors="replace")


def _read_typed(buf: bytes, pos: int, vtype: int, strings_base: int, data_base: int) -> tuple[Any, int]:
    if vtype == 0:
        return buf[pos], pos + 1
    if vtype == 1:
        return struct.unpack_from(">b", buf, pos)[0], pos + 1
    if vtype == 2:
        return struct.unpack_from(">H", buf, pos)[0], pos + 2
    if vtype == 3:
        return struct.unpack_from(">h", buf, pos)[0], pos + 2
    if vtype == 4:
        return struct.unpack_from(">I", buf, pos)[0], pos + 4
    if vtype == 5:
        return struct.unpack_from(">i", buf, pos)[0], pos + 4
    if vtype == 6:
        return struct.unpack_from(">Q", buf, pos)[0], pos + 8
    if vtype == 7:
        return struct.unpack_from(">q", buf, pos)[0], pos + 8
    if vtype == 8:
        return struct.unpack_from(">f", buf, pos)[0], pos + 4
    if vtype == 9:
        return struct.unpack_from(">d", buf, pos)[0], pos + 8
    if vtype == 10:
        str_off = struct.unpack_from(">I", buf, pos)[0]
        return _read_cstr(buf, strings_base + str_off), pos + 4
    if vtype == 11:
        d_off, d_len = struct.unpack_from(">II", buf, pos)
        return buf[data_base + d_off : data_base + d_off + d_len], pos + 8
    raise ValueError(f"Unknown @UTF column type: {vtype}")


def parse_utf_table(raw: bytes) -> List[Dict[str, Any]]:
    buf = _decrypt_utf(raw)
    if buf[:4] != b"@UTF":
        raise ValueError("Invalid @UTF magic")
    table_size = struct.unpack_from(">I", buf, 4)[0]
    base = 8
    rows_off, strings_off, data_off, _name_off = struct.unpack_from(">IIII", buf, base)
    num_cols, row_width, num_rows = struct.unpack_from(">HHI", buf, base + 16)

    strings_base = base + strings_off
    data_base = base + data_off
    rows_base = base + rows_off

    pos = base + 24
    columns = []
    for _ in range(num_cols):
        flags = buf[pos]
        pos += 1
        vtype = flags & 0x0F
        has_name = bool(flags & 0x10)
        is_const = bool(flags & 0x20)
        is_row = bool(flags & 0x40)
        if has_name:
            name_off = struct.unpack_from(">I", buf, pos)[0]
            pos += 4
            col_name = _read_cstr(buf, strings_base + name_off)
        else:
            col_name = f"col_{len(columns)}"
        const_val = None
        if is_const:
            const_val, pos = _read_typed(buf, pos, vtype, strings_base, data_base)
        columns.append((col_name, vtype, is_const, is_row, const_val))

    rows: List[Dict[str, Any]] = []
    for r in range(num_rows):
        rpos = rows_base + r * row_width
        row: Dict[str, Any] = {}
        for col_name, vtype, is_const, is_row, const_val in columns:
            if is_const:
                row[col_name] = const_val
            elif is_row:
                val, rpos = _read_typed(buf, rpos, vtype, strings_base, data_base)
                row[col_name] = val
            else:
                row[col_name] = None
        rows.append(row)
    return rows


def decompress_crilayla(data: bytes) -> bytes:
    """Decompress CRI CRILAYLA block (pure Python)."""
    if len(data) < 16 or data[:8] != b"CRILAYLA":
        return data
    uncomp_size, comp_size = struct.unpack_from("<II", data, 8)
    prefix_start = 16 + comp_size
    if prefix_start + 0x100 > len(data):
        raise ValueError(
            f"CRILAYLA truncated: len={len(data)}, comp_size={comp_size}, need={prefix_start + 0x100}"
        )

    out = bytearray(0x100 + uncomp_size)
    out[0:0x100] = data[prefix_start : prefix_start + 0x100]

    in_pos = prefix_start - 1
    out_pos = 0x100 + uncomp_size - 1
    bit_buf = 0
    bit_cnt = 0

    def get_bits(n: int) -> int:
        nonlocal in_pos, bit_buf, bit_cnt
        val = 0
        while n > 0:
            if bit_cnt == 0:
                bit_buf = data[in_pos]
                in_pos -= 1
                bit_cnt = 8
            take = n if n < bit_cnt else bit_cnt
            bit_cnt -= take
            val = (val << take) | ((bit_buf >> bit_cnt) & ((1 << take) - 1))
            n -= take
        return val

    vle_bits = (2, 3, 5, 8)
    while out_pos >= 0x100:
        if get_bits(1) == 0:
            out[out_pos] = get_bits(8)
            out_pos -= 1
        else:
            backref_off = get_bits(13) + 3
            length = 3
            for nb in vle_bits:
                part = get_bits(nb)
                length += part
                if part != (1 << nb) - 1:
                    break
            else:
                while True:
                    part = get_bits(8)
                    length += part
                    if part != 255:
                        break
            src = out_pos + backref_off
            for _ in range(length):
                out[out_pos] = out[src]
                out_pos -= 1
                src -= 1

    return bytes(out)


@dataclass
class CpkEntry:
    path: str
    offset: int
    file_size: int
    extract_size: int
    file_id: int


class CpkReader:
    def __init__(self, reader, base_offset: int = 0) -> None:
        self.reader = reader
        self.base_offset = base_offset

        hdr_prefix = self.reader.read_at(base_offset, 16)
        if hdr_prefix[:4] != b"CPK ":
            raise ValueError(f"Invalid CPK magic at 0x{base_offset:X}: {hdr_prefix[:4]!r}")
        pkt_size = struct.unpack_from("<Q", hdr_prefix, 8)[0]
        hdr_table = self.reader.read_at(base_offset + 16, pkt_size)
        hdr_rows = parse_utf_table(hdr_table)
        if not hdr_rows:
            raise ValueError("Empty CPK header table")
        self.header = hdr_rows[0]

        toc_off = self.header.get("TocOffset") or 0
        content_off = self.header.get("ContentOffset") or 0
        self.toc_offset = toc_off
        self.content_offset = content_off
        # CRI CPK rule: TOC FileOffset is relative to min(TocOffset, ContentOffset)
        if toc_off and content_off:
            self.data_base = min(toc_off, content_off)
        else:
            self.data_base = content_off or toc_off

        self.entries: List[CpkEntry] = []
        if toc_off:
            toc_prefix = self.reader.read_at(base_offset + toc_off, 16)
            if toc_prefix[:4] != b"TOC ":
                raise ValueError(f"Invalid TOC magic at 0x{toc_off:X}: {toc_prefix[:4]!r}")
            toc_pkt_size = struct.unpack_from("<Q", toc_prefix, 8)[0]
            toc_raw = self.reader.read_at(base_offset + toc_off + 16, toc_pkt_size)
            toc_rows = parse_utf_table(toc_raw)
            for idx, row in enumerate(toc_rows):
                dir_name = row.get("DirName") or ""
                file_name = row.get("FileName") or f"file_{idx}"
                full = f"{dir_name}/{file_name}" if dir_name else file_name
                file_off = row.get("FileOffset") or 0
                file_sz = row.get("FileSize") or 0
                ext_sz = row.get("ExtractSize") or file_sz
                fid = row.get("ID") if row.get("ID") is not None else idx
                self.entries.append(
                    CpkEntry(
                        path=full.replace("\\", "/"),
                        offset=self.data_base + file_off,
                        file_size=file_sz,
                        extract_size=ext_sz,
                        file_id=fid,
                    )
                )

    def read_entry(self, entry: CpkEntry, decompress: bool = True) -> bytes:
        raw = self.reader.read_at(self.base_offset + entry.offset, entry.file_size)
        if decompress and raw[:8] == b"CRILAYLA":
            out = decompress_crilayla(raw)
            if entry.extract_size and len(out) != entry.extract_size:
                raise ValueError(
                    f"CRILAYLA size mismatch for {entry.path}: got {len(out)}, expected {entry.extract_size}"
                )
            return out
        return raw


def _selftest() -> None:
    # Build a synthetic CRILAYLA block with 0x100 prefix + 4 literal bytes ('A','B','C','D')
    # Written backwards into out[0x100..0x103]: first emitted is out[0x103]='D', then 'C','B','A'
    # Each literal is 1 bit (0) + 8 bits (byte), packed MSB-first into bitstream read backwards.
    bits = []
    for ch in (ord("D"), ord("C"), ord("B"), ord("A")):
        bits.append(0)
        for shift in range(7, -1, -1):
            bits.append((ch >> shift) & 1)
    while len(bits) % 8 != 0:
        bits.append(0)
    # Stream is read from highest index down to 0, so reverse byte order
    stream_bytes = bytearray()
    for i in range(0, len(bits), 8):
        b = 0
        for j in range(8):
            b = (b << 1) | bits[i + j]
        stream_bytes.append(b)
    stream_bytes.reverse()

    prefix = bytes(range(256))
    blob = b"CRILAYLA" + struct.pack("<II", 4, len(stream_bytes)) + bytes(stream_bytes) + prefix
    dec = decompress_crilayla(blob)
    assert dec == prefix + b"ABCD", f"CRILAYLA selftest failed: {dec[256:]!r}"
    print("cpk.py selftest: OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print("Usage: python cpk.py --selftest")
