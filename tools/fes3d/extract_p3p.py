#!/usr/bin/env python3
"""Extract umd0.cpk (with CRILAYLA decompression) and loose ISO files from P3P ISO."""

from __future__ import annotations

import argparse
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from cpk import CpkReader
from iso9660 import Iso9660Reader
from parts import SplitFileReader


def _extract_cpk(r: SplitFileReader, cpk_off: int, cpk_name: str, out_dir: str, stats: dict) -> None:
    cpk = CpkReader(r, base_offset=cpk_off)
    diff_sz = sum(1 for e in cpk.entries if e.file_size != e.extract_size)
    print(
        f"CPK {cpk_name}: TocOffset={cpk.toc_offset}, ContentOffset={cpk.content_offset}, "
        f"data_base={cpk.data_base}, entries={len(cpk.entries)}, size_diff={diff_sz}"
    )

    for idx, entry in enumerate(cpk.entries):
        raw = r.read_at(cpk_off + entry.offset, entry.file_size)
        is_comp = raw[:8] == b"CRILAYLA"
        if is_comp:
            data = cpk.read_entry(entry, decompress=True)
            stats["cpk_compressed"] += 1
        else:
            data = raw
            if entry.extract_size and len(data) != entry.extract_size:
                raise ValueError(
                    f"Size mismatch without CRILAYLA for {entry.path}: "
                    f"file_size={entry.file_size}, extract_size={entry.extract_size}"
                )
        rel = entry.path.replace("\\", "/").lstrip("/")
        dst = os.path.join(out_dir, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(data)
        stats["cpk_files"] += 1
        stats["cpk_bytes"] += len(data)
        if (idx + 1) % 1000 == 0:
            print(f"  ... {idx + 1}/{len(cpk.entries)} files extracted from {cpk_name}")


def extract_p3p(iso_path: str, out_dir: str, include_iso_loose: bool = True) -> dict:
    stats = {
        "cpk_files": 0,
        "cpk_compressed": 0,
        "cpk_bytes": 0,
        "iso_loose_files": 0,
        "iso_loose_bytes": 0,
    }

    with SplitFileReader.open_auto(iso_path) as r:
        print(f"Opened P3P ISO: {iso_path} ({r.size} bytes, {len(r.paths)} part(s))")
        iso = Iso9660Reader(r, base_offset=0)
        iso_entries = iso.walk()
        cpk_entries = [
            e for e in iso_entries
            if not e.is_dir and e.path.upper().endswith((".CPK",))
        ]
        if not cpk_entries:
            raise FileNotFoundError("No .cpk archives found in P3P ISO")

        cpk_set = set(id(e) for e in cpk_entries)
        for cpk_entry in sorted(cpk_entries, key=lambda x: x.path.upper()):
            cpk_off = cpk_entry.byte_offset(0)
            print(
                f"Found {cpk_entry.path} at offset {cpk_off} (0x{cpk_off:X}), size={cpk_entry.size}"
            )
            _extract_cpk(r, cpk_off, cpk_entry.path, out_dir, stats)

        if include_iso_loose:
            iso_out = os.path.join(out_dir, "iso_loose")
            for e in iso_entries:
                if e.is_dir or id(e) in cpk_set:
                    continue
                rel = e.path.replace("\\", "/").lstrip("/")
                dst = os.path.join(iso_out, *rel.split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                data = iso.read_entry(e)
                with open(dst, "wb") as f:
                    f.write(data)
                stats["iso_loose_files"] += 1
                stats["iso_loose_bytes"] += len(data)

    print(
        f"Extracted CPK: {stats['cpk_files']} files "
        f"({stats['cpk_compressed']} CRILAYLA decompressed, "
        f"{stats['cpk_bytes'] / (1024*1024):.1f} MB)"
    )
    if include_iso_loose:
        print(
            f"Extracted ISO loose: {stats['iso_loose_files']} files "
            f"({stats['iso_loose_bytes'] / (1024*1024):.1f} MB) -> {os.path.join(out_dir, 'iso_loose')}"
        )
    return stats


def _selftest() -> None:
    import parts
    import iso9660
    import cpk

    parts._selftest()
    iso9660._selftest()
    cpk._selftest()
    print("extract_p3p.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract P3P umd0.cpk and ISO files")
    ap.add_argument("--iso", help="Path to P3P .iso or .iso.001")
    ap.add_argument("--out", default="data_p3p", help="Output directory (default: data_p3p)")
    ap.add_argument("--no-loose", action="store_true", help="Skip non-CPK ISO files")
    ap.add_argument("--selftest", action="store_true", help="Run self-test")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    if not args.iso:
        ap.error("--iso is required unless --selftest is set")
    extract_p3p(args.iso, args.out, include_iso_loose=not args.no_loose)


if __name__ == "__main__":
    main()
