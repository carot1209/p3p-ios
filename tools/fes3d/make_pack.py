#!/usr/bin/env python3
"""Convert and package a FES field (FNNN_NNN.PAC + .FPC) into P3P-ready fNNN_NNN.pac + .fpc (Step D4)."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from bf_remap import remap_bf_comms
from env_cmr import convert_cmr_to_v2, convert_env_v4_to_v8
from pac import read_pac, write_pac
from rws2gmo import build_collision_gmo, build_visual_gmo, convert_rmd_to_gmo


def convert_field_pack(
    fes_pac_path: str,
    fes_fpc_path: str,
    out_dir: str,
    p3p_template_pac: Optional[str] = None,
    strip_npc: bool = False,
    comm_map: Optional[Dict[int, int]] = None,
) -> Tuple[str, str]:
    """Convert FES FNNN_NNN.PAC/.FPC into P3P fNNN_NNN.pac/.fpc."""
    env_tpl = cmr_tpl = None
    if p3p_template_pac and os.path.isfile(p3p_template_pac):
        for n, d in read_pac(open(p3p_template_pac, "rb").read()):
            if n.upper().endswith(".ENV") and env_tpl is None:
                env_tpl = d
            elif n.upper().endswith(".CMR") and cmr_tpl is None:
                cmr_tpl = d

    base_name = os.path.splitext(os.path.basename(fes_pac_path))[0].lower()  # e.g., f004_002
    os.makedirs(out_dir, exist_ok=True)

    # 1. Convert .PAC (logic, ENV, CMR, HBN, FBN, optional NPC)
    pac_in = read_pac(open(fes_pac_path, "rb").read())
    pac_out: List[Tuple[str, bytes]] = []
    for name, data in pac_in:
        up = name.upper()
        if strip_npc and (up.startswith(("N0", "NM0", "NS0"))):
            continue
        if up.endswith(".ENV"):
            pac_out.append((name, convert_env_v4_to_v8(data, env_tpl)))
        elif up.endswith(".CMR"):
            pac_out.append((name, convert_cmr_to_v2(data, cmr_tpl)))
        elif up.endswith(".BF") and comm_map is not None:
            pac_out.append((name, remap_bf_comms(data, comm_map)))
        else:
            pac_out.append((name, data))

    out_pac_path = os.path.join(out_dir, f"{base_name}.pac")
    open(out_pac_path, "wb").write(write_pac(pac_out))

    # 2. Convert .FPC (visual .rws -> f*.GMO + h*.GMO, loose .RMD -> m*.GMO)
    fpc_in = read_pac(open(fes_fpc_path, "rb").read())
    vis_entries: List[Tuple[str, bytes]] = []
    col_entries: List[Tuple[str, bytes]] = []
    obj_entries: List[Tuple[str, bytes]] = []

    for name, data in fpc_in:
        low = name.lower()
        stem = os.path.splitext(name)[0]
        if low.endswith(".rws"):
            vis_entries.append((f"{stem}.GMO", build_visual_gmo(data, stem)))
            # Collision hNNN_NNN.GMO from Clump#0
            h_stem = "h" + stem[1:] if stem.lower().startswith("f") else "h_" + stem
            col_entries.append((f"{h_stem}.GMO", build_collision_gmo(data, h_stem)))
        elif low.endswith(".rmd"):
            gmo = convert_rmd_to_gmo(data, stem)
            if gmo:
                obj_entries.append((f"{stem}.GMO", gmo))
        elif low.endswith(".epl"):
            obj_entries.append((name, data))

    # P3P order: f*.GMO first, then h*.GMO, then objects
    fpc_out = vis_entries + col_entries + obj_entries
    out_fpc_path = os.path.join(out_dir, f"{base_name}.fpc")
    open(out_fpc_path, "wb").write(write_pac(fpc_out))

    # Verify round-trip readable
    assert len(read_pac(open(out_pac_path, "rb").read())) == len(pac_out)
    assert len(read_pac(open(out_fpc_path, "rb").read())) == len(fpc_out)
    print(
        f"Packed {base_name}: .pac={os.path.getsize(out_pac_path)}B ({len(pac_out)} entries), "
        f".fpc={os.path.getsize(out_fpc_path)}B ({len(fpc_out)} entries)"
    )
    return out_pac_path, out_fpc_path


def _selftest() -> None:
    import env_cmr
    import rws2gmo

    env_cmr._selftest()
    rws2gmo._selftest()
    print("make_pack.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Convert FES field PAC+FPC to P3P format")
    ap.add_argument("--fes-pac")
    ap.add_argument("--fes-fpc")
    ap.add_argument("--p3p-template", default="data_p3p/data/field/pack/f051_001.pac")
    ap.add_argument("--out", default="out/packs")
    ap.add_argument("--strip-npc", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    if not args.fes_pac or not args.fes_fpc:
        ap.error("--fes-pac and --fes-fpc are required")
    convert_field_pack(args.fes_pac, args.fes_fpc, args.out, args.p3p_template, strip_npc=args.strip_npc)


if __name__ == "__main__":
    main()
