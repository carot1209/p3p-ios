#!/usr/bin/env python3
"""Step 5 helper: build test f051_001.fpc (FES f021/h021 + P3P props/EPL) and mod zip."""

from __future__ import annotations

import argparse
import os
import re
import struct
import sys
import tempfile
import zipfile
from typing import Dict, List, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import gmo
import pac
import rws2gmo

EDRAM_HEAP_BYTES = 0xAC000  # 688 KB (docs/fes3d/field_heap.md)


def _sum_gmo_tim2_bytes(gmo_bytes: bytes) -> int:
    _, top = gmo.parse_gmo(gmo_bytes)
    tot = 0
    stack = list(top)
    while stack:
        ch = stack.pop()
        if ch.ctype == gmo.GMO_FILE_IMAGE:
            tot += len(ch.data)
        if ch.children:
            stack.extend(ch.children)
    return tot


def build_hybrid_f051(
    fes_fpc_bytes: bytes,
    p3p_fpc_bytes: bytes,
    verify_obj: bool = True,
) -> Tuple[bytes, Dict[str, int]]:
    """Replace f021_*.GMO and h021_*.GMO in p3p f051_001.fpc with FES-converted GMOs."""
    fes_entries: Dict[str, bytes] = {}
    for name, data in pac.read_pac(fes_fpc_bytes):
        fes_entries[name.lower()] = data

    p3p_entries = pac.read_pac(p3p_fpc_bytes)
    out_entries: List[Tuple[str, bytes]] = []
    replaced_vis = 0
    replaced_col = 0
    kept_other = 0

    for name, orig_data in p3p_entries:
        low = name.lower()
        m_vis = re.fullmatch(r"(f021_\d{3})\.gmo", low)
        m_col = re.fullmatch(r"h(021_\d{3})\.gmo", low)
        if m_vis:
            stem = m_vis.group(1)
            rws_key = f"{stem}.rws"
            if rws_key not in fes_entries:
                raise KeyError(f"Missing {rws_key} in FES F051_001.FPC")
            new_gmo = rws2gmo.build_visual_gmo(fes_entries[rws_key], stem)
            out_entries.append((name, new_gmo))
            replaced_vis += 1
        elif m_col:
            stem_col = "h" + m_col.group(1)
            rws_key = "f" + m_col.group(1) + ".rws"
            if rws_key not in fes_entries:
                raise KeyError(f"Missing {rws_key} in FES F051_001.FPC")
            new_gmo = rws2gmo.build_collision_gmo(fes_entries[rws_key], stem_col)
            out_entries.append((name, new_gmo))
            replaced_col += 1
        else:
            out_entries.append((name, orig_data))
            kept_other += 1

    fpc_bytes = pac.write_pac(out_entries)
    if len(fpc_bytes) % pac.ALIGN != 0:
        raise ValueError("Packed .fpc is not 64-byte aligned")
    if fpc_bytes[-pac.HEADER_LEN :] != b"\x00" * pac.HEADER_LEN:
        raise ValueError("Packed .fpc missing 256-byte zero terminator")

    parsed = pac.read_pac(fpc_bytes)
    if [n for n, _ in parsed] != [n for n, _ in p3p_entries]:
        raise ValueError("Entry list mismatch after pac round-trip")

    tim2_total = 0
    for name, data in parsed:
        if name.upper().endswith(".GMO"):
            gmo.parse_gmo(data)
            tim2_total += _sum_gmo_tim2_bytes(data)

    if verify_obj:
        with tempfile.TemporaryDirectory() as td:
            for name, data in parsed:
                if name.lower().startswith(("f021_", "h021_")) and name.lower().endswith(".gmo"):
                    nv, nt = gmo.export_gmo_obj(data, os.path.join(td, name + ".obj"))
                    if nv == 0 or nt == 0:
                        raise ValueError(f"Empty mesh in {name}: nv={nv}, nt={nt}")

    if tim2_total >= EDRAM_HEAP_BYTES:
        raise ValueError(f"TIM2 total {tim2_total} exceeds 688KB EDRAM heap {EDRAM_HEAP_BYTES}")

    stats = {
        "entries": len(parsed),
        "replaced_vis": replaced_vis,
        "replaced_col": replaced_col,
        "kept_other": kept_other,
        "fpc_bytes": len(fpc_bytes),
        "p3p_fpc_bytes": len(p3p_fpc_bytes),
        "tim2_bytes": tim2_total,
    }
    return fpc_bytes, stats


def write_mod_zip(fpc_bytes: bytes, zip_path: str, mod_folder: str = "FES3D-F051-Test") -> None:
    os.makedirs(os.path.dirname(os.path.abspath(zip_path)), exist_ok=True)
    pkg_xml = (
        "<Metadata>"
        "<Name>FES3D Tartarus F051_001 Test</Name>"
        "<Version>0.1</Version>"
        "</Metadata>\n"
    ).encode("utf-8")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{mod_folder}/Package.xml", pkg_xml)
        zf.writestr(f"{mod_folder}/data/field/pack/f051_001.fpc", fpc_bytes)


def _selftest() -> None:
    # Verify write_mod_zip + zero terminator check on synthetic fpc
    tiny = pac.write_pac([("dummy.bin", b"1234")])
    assert tiny[-256:] == b"\x00" * 256
    with tempfile.TemporaryDirectory() as td:
        zp = os.path.join(td, "test.zip")
        write_mod_zip(tiny, zp)
        with zipfile.ZipFile(zp, "r") as zf:
            names = set(zf.namelist())
            assert "FES3D-F051-Test/Package.xml" in names
            assert "FES3D-F051-Test/data/field/pack/f051_001.fpc" in names
            assert zf.read("FES3D-F051-Test/data/field/pack/f051_001.fpc") == tiny
    print("pack_f051_test.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build hybrid FES/P3P f051_001.fpc and iOS mod zip")
    ap.add_argument("--fes-fpc", default="data_fes/FIELD/PACK/F051_001.FPC")
    ap.add_argument("--p3p-fpc", default="data_p3p/data/field/pack/f051_001.fpc")
    ap.add_argument("--out-fpc", default="out/f051_test/f051_001.fpc")
    ap.add_argument("--out-zip", default="")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return

    with open(args.fes_fpc, "rb") as f:
        fes_b = f.read()
    with open(args.p3p_fpc, "rb") as f:
        p3p_b = f.read()

    fpc_bytes, stats = build_hybrid_f051(fes_b, p3p_b, verify_obj=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out_fpc)), exist_ok=True)
    with open(args.out_fpc, "wb") as f:
        f.write(fpc_bytes)

    if args.out_zip:
        write_mod_zip(fpc_bytes, args.out_zip)

    print("Built f051_001.fpc:", stats)


if __name__ == "__main__":
    main()
