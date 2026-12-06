#!/usr/bin/env python3
"""Extract /FIELD, /MODEL, /SCRIPT, /EVENT from Persona 3 FES ISO (DATA.CVM)."""

from __future__ import annotations

import argparse
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from iso9660 import Iso9660Reader
from parts import SplitFileReader

CVM_HEADER_SIZE = 0x1800
DEFAULT_DIRS = ("FIELD", "SCRIPT", "EVENT")


def extract_fes(iso_path: str, out_dir: str, dirs=DEFAULT_DIRS) -> dict:
    want = tuple(d.strip("/").upper() for d in dirs)
    stats = {"files": 0, "bytes": 0, "per_dir": {d: 0 for d in want}}

    with SplitFileReader.open_auto(iso_path) as r:
        print(f"Opened FES ISO: {iso_path} ({r.size} bytes, {len(r.paths)} part(s))")
        outer_iso = Iso9660Reader(r, base_offset=0)
        cvm_entry = outer_iso.find("DATA.CVM")
        if cvm_entry is None:
            raise FileNotFoundError("DATA.CVM not found in FES ISO")
        cvm_off = cvm_entry.byte_offset(0)
        magic = r.read_at(cvm_off, 4)
        print(f"Found DATA.CVM at offset {cvm_off} (0x{cvm_off:X}), magic={magic!r}, size={cvm_entry.size}")
        if magic != b"CVMH":
            raise ValueError(f"Expected CVMH header at 0x{cvm_off:X}, got {magic!r}")

        cvm_iso = Iso9660Reader(r, base_offset=cvm_off + CVM_HEADER_SIZE)
        entries = cvm_iso.walk()
        print(f"DATA.CVM contains {len(entries)} ISO entries")

        for e in entries:
            if e.is_dir:
                continue
            top = e.path.split("/", 1)[0].upper()
            if top not in want:
                continue
            rel = e.path.replace("\\", "/").lstrip("/")
            dst = os.path.join(out_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            data = cvm_iso.read_entry(e)
            with open(dst, "wb") as f:
                f.write(data)
            stats["files"] += 1
            stats["bytes"] += len(data)
            stats["per_dir"][top] += 1

    print(
        f"Extracted {stats['files']} files ({stats['bytes'] / (1024*1024):.1f} MB) -> {out_dir}"
    )
    for d in want:
        print(f"  /{d}: {stats['per_dir'][d]} files")
    return stats


def _selftest() -> None:
    import parts
    import iso9660

    parts._selftest()
    iso9660._selftest()
    print("extract_fes.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract FES assets from DATA.CVM")
    ap.add_argument("--iso", help="Path to FES .iso or .iso.001")
    ap.add_argument("--out", default="data_fes", help="Output directory (default: data_fes)")
    ap.add_argument(
        "--dirs",
        nargs="+",
        default=list(DEFAULT_DIRS),
        help="Top-level CVM directories to extract",
    )
    ap.add_argument("--selftest", action="store_true", help="Run self-test")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    if not args.iso:
        ap.error("--iso is required unless --selftest is set")
    extract_fes(args.iso, args.out, dirs=args.dirs)


if __name__ == "__main__":
    main()
