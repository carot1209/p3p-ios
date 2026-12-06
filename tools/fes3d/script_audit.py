#!/usr/bin/env python3
"""Audit FLW0 (.bf) COMM function IDs in FES field scripts against P3P's observed COMM set (Step D3)."""

from __future__ import annotations

import argparse
import os
import struct
import sys
from typing import Dict, List, Set, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from pac import read_pac


# Atlus FLW0 opcode for COMM (call native engine function) is 0x0008 (operand = u16 func_id)
OP_COMM = 0x0008


def parse_flw0_comm_ids(bf_bytes: bytes) -> Tuple[List[str], Set[int]]:
    """Parse Atlus FLW0 binary and return (procedure_names, set_of_COMM_ids)."""
    if len(bf_bytes) < 32 or bf_bytes[8:12] != b"FLW0":
        return [], set()
    sec_count = struct.unpack_from("<I", bf_bytes, 16)[0]
    procs: List[str] = []
    comms: Set[int] = set()
    off = 32
    for _ in range(sec_count):
        if off + 16 > len(bf_bytes):
            break
        stype, elem_sz, elem_cnt, data_off = struct.unpack_from("<IIII", bf_bytes, off)
        off += 16
        if stype == 0:  # Procedure labels
            for i in range(elem_cnt):
                p = data_off + i * elem_sz
                name = bf_bytes[p : p + 24].split(b"\x00", 1)[0].decode("ascii", errors="replace")
                procs.append(name)
        elif stype == 2:  # Bytecode instructions (4 bytes each: u16 opcode, u16 operand)
            for i in range(elem_cnt):
                p = data_off + i * 4
                if p + 4 > len(bf_bytes):
                    break
                op, arg = struct.unpack_from("<HH", bf_bytes, p)
                if op == OP_COMM:
                    comms.add(arg)
    return procs, comms


def collect_p3p_comm_ids(p3p_root: str) -> Set[int]:
    """Scan all .bf files (loose and inside .pac) in data_p3p/ to build the known-supported P3P COMM set."""
    known: Set[int] = set()
    for root, _, files in os.walk(p3p_root):
        for fn in files:
            low = fn.lower()
            path = os.path.join(root, fn)
            if low.endswith(".bf"):
                _, c = parse_flw0_comm_ids(open(path, "rb").read())
                known.update(c)
            elif low.endswith(".pac") or low == "init_free.bin":
                try:
                    for n, d in read_pac(open(path, "rb").read()):
                        if n.lower().endswith(".bf"):
                            _, c = parse_flw0_comm_ids(d)
                            known.update(c)
                except Exception:
                    pass
    return known


def audit_fes_pac_scripts(fes_pac_path: str, p3p_root: str, out_md: str) -> dict:
    p3p_comms = collect_p3p_comm_ids(p3p_root)
    entries = read_pac(open(fes_pac_path, "rb").read())
    lines = [
        f"# Kiểm toán script FLW0 — `{os.path.basename(fes_pac_path)}` vs P3P (Bước D3)",
        "",
        f"- Tổng số COMM ID quan sát thấy trong toàn bộ `.bf` của P3P: **{len(p3p_comms)}**",
        "",
    ]
    summary = {"p3p_known": len(p3p_comms), "scripts": {}}
    for name, data in entries:
        if not name.lower().endswith(".bf"):
            continue
        procs, comms = parse_flw0_comm_ids(data)
        present = sorted(c for c in comms if c in p3p_comms)
        missing = sorted(c for c in comms if c not in p3p_comms)
        summary["scripts"][name] = {"procs": len(procs), "total_comm": len(comms), "missing": missing}
        lines.append(f"## `{name}`")
        lines.append(f"- Số thủ tục: **{len(procs)}**")
        lines.append(f"- Tổng COMM ID gọi: **{len(comms)}** (có trong P3P: **{len(present)}**, chưa thấy trong P3P: **{len(missing)}**)")
        if missing:
            lines.append("- COMM ID chưa thấy trong `.bf` P3P (**[CẦN KIỂM]** trong `eboot.elf` bảng COMM): " + ", ".join(f"`0x{c:04X}` ({c})" for c in missing))
        else:
            lines.append("- Tất cả COMM ID đều xuất hiện trong script P3P.")
        lines.append("")

    os.makedirs(os.path.dirname(os.path.abspath(out_md)), exist_ok=True)
    open(out_md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return summary


def _selftest() -> None:
    # Minimal FLW0 with 1 proc and 1 COMM(0x1001)
    hdr = bytearray(32)
    hdr[8:12] = b"FLW0"
    struct.pack_into("<I", hdr, 16, 2)  # 2 sections
    sec_tbl = bytearray(32)
    # sec 0: 1 proc label at offset 64 (32 bytes)
    struct.pack_into("<IIII", sec_tbl, 0, 0, 32, 1, 64)
    # sec 2: 2 instructions at offset 96 (4 bytes each)
    struct.pack_into("<IIII", sec_tbl, 16, 2, 4, 2, 96)
    proc = b"test_proc\x00".ljust(32, b"\x00")
    code = struct.pack("<HHHH", OP_COMM, 0x1001, 0x0013, 0)
    procs, comms = parse_flw0_comm_ids(bytes(hdr + sec_tbl + proc + code))
    assert procs == ["test_proc"] and comms == {0x1001}
    print("script_audit.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Audit FES .bf COMM IDs against P3P")
    ap.add_argument("--fes-pac", default="data_fes/FIELD/PACK/F004_002.PAC")
    ap.add_argument("--p3p-root", default="data_p3p/data")
    ap.add_argument("--out", default="docs/fes3d/script_diff_F004.md")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    res = audit_fes_pac_scripts(args.fes_pac, args.p3p_root, args.out)
    print(f"Wrote {args.out}: {res}")


if __name__ == "__main__":
    main()
