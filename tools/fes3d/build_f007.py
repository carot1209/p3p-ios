#!/usr/bin/env python3
"""Convert all 18 FES Iwatodai Dormitory maps (F007_001..F007_018) to P3P-ready
f007_001..f007_018 .pac/.fpc packs with OP_COMM remapping and EDRAM budget audit.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from bf_remap import F007_COMM_MAP, scan_bf_comms
from gmo import GMO_FILE_IMAGE, parse_gmo
from make_pack import convert_field_pack
from pac import read_pac

EDRAM_HEAP_BUDGET = 688 * 1024  # Step 3 measured P3P field heap budget


def _sum_gmo_tim2_bytes(gmo_bytes: bytes) -> int:
    total = 0
    _, chunks = parse_gmo(gmo_bytes)
    stack = list(chunks)
    while stack:
        ch = stack.pop()
        if ch.ctype == GMO_FILE_IMAGE and len(ch.data) >= 4:
            total += struct.unpack_from("<I", ch.data, 0)[0]
        stack.extend(ch.children)
    return total


def build_all_f007(
    fes_pack_dir: str,
    p3p_template: str,
    out_dir: str,
    strip_npc: bool = False,
) -> None:
    os.makedirs(out_dir, exist_ok=True)
    total_pac = 0
    total_fpc = 0
    max_tm2 = 0
    for idx in range(1, 19):
        fes_pac = os.path.join(fes_pack_dir, f"F007_{idx:03d}.PAC")
        fes_fpc = os.path.join(fes_pack_dir, f"F007_{idx:03d}.FPC")
        out_pac, out_fpc = convert_field_pack(
            fes_pac,
            fes_fpc,
            out_dir,
            p3p_template_pac=p3p_template,
            strip_npc=strip_npc,
            comm_map=F007_COMM_MAP,
        )
        # Audit converted .pac and .fpc
        pac_entries = read_pac(open(out_pac, "rb").read())
        fpc_entries = read_pac(open(out_fpc, "rb").read())
        tm2_bytes = 0
        gmo_cnt = 0
        for n, d in fpc_entries:
            if n.upper().endswith(".GMO"):
                gmo_cnt += 1
                tm2_bytes += _sum_gmo_tim2_bytes(d)
        for n, d in pac_entries:
            if n.lower().endswith(".bf"):
                leftover = scan_bf_comms(d) - set(F007_COMM_MAP.values())
                assert not leftover, f"{out_pac}/{n} has unexpected COMMs: {leftover}"
        assert tm2_bytes <= EDRAM_HEAP_BUDGET, (
            f"f007_{idx:03d}.fpc TIM2 {tm2_bytes}B exceeds EDRAM budget {EDRAM_HEAP_BUDGET}B"
        )
        pac_sz = os.path.getsize(out_pac)
        fpc_sz = os.path.getsize(out_fpc)
        total_pac += pac_sz
        total_fpc += fpc_sz
        max_tm2 = max(max_tm2, tm2_bytes)
        print(
            f"  audit f007_{idx:03d}: .pac={pac_sz:7d}B .fpc={fpc_sz:7d}B "
            f"({gmo_cnt:2d} GMOs, TIM2={tm2_bytes:6d}B <= {EDRAM_HEAP_BUDGET}B)"
        )
    print(
        f"DONE: 18 F007 maps built in {out_dir} | total .pac={total_pac}B, "
        f".fpc={total_fpc}B, max_tm2={max_tm2}B"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Build F007 Dormitory 3D packs for P3P")
    ap.add_argument("--fes-dir", default="data_fes/FIELD/PACK")
    ap.add_argument("--p3p-template", default="data_p3p/data/field/pack/f032_002.pac")
    ap.add_argument("--out", default="out/f007/data/field/pack")
    ap.add_argument("--strip-npc", action="store_true")
    args = ap.parse_args()
    build_all_f007(args.fes_dir, args.p3p_template, args.out, strip_npc=args.strip_npc)


if __name__ == "__main__":
    main()
