#!/usr/bin/env python3
"""Decode RenderWare 3.6 Geometry (positions, normals, UVs, prelit colors, BinMesh 0x50E)
and export .rws / .RMD clumps to Wavefront .obj + .mtl (with PS2 textures).
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from ps2tex import decode_rws_textures
from rw import (
    RW_BINMESH_PLG,
    RW_CLUMP,
    RW_STRUCT,
    RwClump,
    RwFrame,
    RwGeometry,
    RwMaterial,
    parse_clump,
    parse_rw_stream,
)
from tim2 import write_png_rgba


@dataclass
class SubMesh:
    material_index: int
    triangles: List[Tuple[int, int, int]]


@dataclass
class SubMeshStrips:
    material_index: int
    strips: List[List[int]]  # each strip has >=4 indices, even-parity start
    triangles: List[Tuple[int, int, int]]  # leftover single triangles


@dataclass
class DecodedGeometry:
    positions: List[Tuple[float, float, float]]
    normals: List[Tuple[float, float, float]]
    uvs: List[Tuple[float, float]]
    colors: List[Tuple[int, int, int, int]]  # RGBA8888
    submeshes: List[SubMesh]
    materials: List[RwMaterial]
    strip_submeshes: List[SubMeshStrips] = field(default_factory=list)


def decode_rw_geometry(geom: RwGeometry) -> DecodedGeometry:
    """Decode standard (non-native) RenderWare 3.6 Geometry struct + BinMeshPLG (0x50E)."""
    st = geom.raw_chunk.find_child(RW_STRUCT)
    if st is None:
        raise ValueError("Geometry missing Struct chunk")
    buf = st.data
    flags, num_tris, num_verts, num_morphs = struct.unpack_from("<IIII", buf, 0)
    if flags & 0x01000000:
        raise NotImplementedError(f"PS2 Native geometry (0x01000000) not supported: flags=0x{flags:X}")

    off = 16
    # Version < 0x34000 had ambient/specular/diffuse here; FES is 0x1C020037 (RW 3.7, >= 3.4)
    has_prelit = bool(flags & 0x00000008)
    has_tex1 = bool(flags & 0x00000004)
    has_tex2 = bool(flags & 0x00000080)
    num_uv_sets = (flags >> 16) & 0xFF
    if num_uv_sets == 0:
        if has_tex2:
            num_uv_sets = 2
        elif has_tex1:
            num_uv_sets = 1

    colors: List[Tuple[int, int, int, int]] = []
    if has_prelit:
        for _ in range(num_verts):
            r, g, b, a = buf[off : off + 4]
            colors.append((r, g, b, a))
            off += 4
    else:
        colors = [(255, 255, 255, 255)] * num_verts

    uvs: List[Tuple[float, float]] = []
    for uv_set in range(num_uv_sets):
        if uv_set == 0:
            for _ in range(num_verts):
                u, v = struct.unpack_from("<ff", buf, off)
                uvs.append((u, v))
                off += 8
        else:
            off += num_verts * 8
    if not uvs:
        uvs = [(0.0, 0.0)] * num_verts

    # Fallback triangles in Geometry Struct: (v2, v1, matId, v3) as 4x u16
    struct_tris_by_mat: Dict[int, List[Tuple[int, int, int]]] = {}
    for _ in range(num_tris):
        v2, v1, mat_id, v3 = struct.unpack_from("<HHHH", buf, off)
        off += 8
        struct_tris_by_mat.setdefault(mat_id, []).append((v1, v2, v3))

    # Morph target 0
    positions: List[Tuple[float, float, float]] = []
    normals: List[Tuple[float, float, float]] = []
    if num_morphs >= 1 and off + 24 <= len(buf):
        _bx, _by, _bz, _br, has_verts, has_norms = struct.unpack_from("<ffffII", buf, off)
        off += 24
        if has_verts:
            for _ in range(num_verts):
                positions.append(struct.unpack_from("<fff", buf, off))
                off += 12
        if has_norms:
            for _ in range(num_verts):
                normals.append(struct.unpack_from("<fff", buf, off))
                off += 12

    # Prefer BinMeshPLG (0x50E) for exact material split & winding
    submeshes: List[SubMesh] = []
    strip_submeshes: List[SubMeshStrips] = []
    if geom.binmesh_chunk is not None and len(geom.binmesh_chunk.data) >= 12:
        bdata = geom.binmesh_chunk.data
        bm_flags, num_splits, _total_indices = struct.unpack_from("<III", bdata, 0)
        is_strip = bool(bm_flags & 1)
        boff = 12
        for _ in range(num_splits):
            if boff + 8 > len(bdata):
                break
            idx_count, mat_idx = struct.unpack_from("<II", bdata, boff)
            boff += 8
            indices = struct.unpack_from(f"<{idx_count}I", bdata, boff)
            boff += idx_count * 4
            tris: List[Tuple[int, int, int]] = []
            runs: List[List[int]] = []
            leftover: List[Tuple[int, int, int]] = []
            if is_strip:
                cur_run: Optional[List[int]] = None
                for k in range(idx_count - 2):
                    a, b, c = indices[k], indices[k + 1], indices[k + 2]
                    if a == b or b == c or a == c:
                        if cur_run is not None:
                            if len(cur_run) == 3:
                                leftover.append((cur_run[0], cur_run[1], cur_run[2]))
                            else:
                                runs.append(cur_run)
                            cur_run = None
                        continue
                    tri = (a, c, b) if (k & 1) else (a, b, c)
                    tris.append(tri)
                    if cur_run is None:
                        if k & 1:
                            # Odd parity start: emit first triangle into leftover so the rest starts at even parity
                            leftover.append((a, c, b))
                        else:
                            cur_run = [a, b, c]
                    else:
                        cur_run.append(c)
                if cur_run is not None:
                    if len(cur_run) == 3:
                        leftover.append((cur_run[0], cur_run[1], cur_run[2]))
                    else:
                        runs.append(cur_run)
            else:
                for k in range(0, idx_count - 2, 3):
                    a, b, c = indices[k], indices[k + 1], indices[k + 2]
                    if a == b or b == c or a == c:
                        continue
                    tris.append((a, b, c))
                    leftover.append((a, b, c))
            if tris:
                submeshes.append(SubMesh(material_index=mat_idx, triangles=tris))
                strip_submeshes.append(SubMeshStrips(material_index=mat_idx, strips=runs, triangles=leftover))
    else:
        for mat_id, tris in sorted(struct_tris_by_mat.items()):
            submeshes.append(SubMesh(material_index=mat_id, triangles=tris))
            strip_submeshes.append(SubMeshStrips(material_index=mat_id, strips=[], triangles=tris))

    return DecodedGeometry(
        positions=positions,
        normals=normals,
        uvs=uvs,
        colors=colors,
        submeshes=submeshes,
        materials=geom.materials,
        strip_submeshes=strip_submeshes,
    )


def _frame_to_mat4(f: RwFrame) -> List[List[float]]:
    # RW Frame matrix is 3 row vectors (right, up, at) + pos -> column-major / row-major:
    # p' = p.x * right + p.y * up + p.z * at + pos
    m = f.matrix
    rx, ry, rz = m[0], m[1], m[2]
    ux, uy, uz = m[3], m[4], m[5]
    ax, ay, az = m[6], m[7], m[8]
    px, py, pz = f.pos
    return [
        [rx, ux, ax, px],
        [ry, uy, ay, py],
        [rz, uz, az, pz],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _mul4(a: List[List[float]], b: List[List[float]]) -> List[List[float]]:
    out = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            out[i][j] = sum(a[i][k] * b[k][j] for k in range(4))
    return out


def compute_frame_world_matrices(frames: List[RwFrame]) -> List[List[List[float]]]:
    locals_ = [_frame_to_mat4(f) for f in frames]
    worlds: List[Optional[List[List[float]]]] = [None] * len(frames)

    def get_world(i: int) -> List[List[float]]:
        if worlds[i] is not None:
            return worlds[i]  # type: ignore
        p = frames[i].parent
        if 0 <= p < len(frames) and p != i:
            w = _mul4(get_world(p), locals_[i])
        else:
            w = locals_[i]
        worlds[i] = w
        return w

    return [get_world(i) for i in range(len(frames))]


def transform_point(m: List[List[float]], p: Tuple[float, float, float]) -> Tuple[float, float, float]:
    x, y, z = p
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
    )


def export_rws_obj(rws_bytes: bytes, out_dir: str, prefix: str = "scene") -> dict:
    """Export all Clumps of an .rws file to .obj + .mtl + PNG textures."""
    os.makedirs(out_dir, exist_ok=True)
    texs = decode_rws_textures(rws_bytes)
    tex_files: Dict[str, str] = {}
    for name, dt in texs.items():
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name) + ".png"
        write_png_rgba(os.path.join(out_dir, safe), dt.width, dt.height, dt.rgba)
        tex_files[name.lower()] = safe

    chunks = parse_rw_stream(rws_bytes)
    clumps = [parse_clump(ch, i) for i, ch in enumerate(c for c in chunks if c.ctype == RW_CLUMP)]

    mtl_name = f"{prefix}.mtl"
    mtl_lines: List[str] = ["# Generated by tools/fes3d/rw_geom.py"]
    seen_mtls: set[str] = set()

    stats = {"clumps": len(clumps), "verts": 0, "tris": 0, "bbox_min": [1e9, 1e9, 1e9], "bbox_max": [-1e9, -1e9, -1e9]}

    obj_lines = [f"# Exported by tools/fes3d/rw_geom.py", f"mtllib {mtl_name}"]
    v_offset = 1

    for cl in clumps:
        wmats = compute_frame_world_matrices(cl.frames)
        decoded_geoms = [decode_rw_geometry(g) for g in cl.geometries]
        for a in cl.atomics:
            dg = decoded_geoms[a.geometry_index]
            wm = wmats[a.frame_index] if a.frame_index < len(wmats) else [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
            obj_lines.append(f"g clump{cl.index}_atomic{a.index}")
            for p, uv in zip(dg.positions, dg.uvs):
                wp = transform_point(wm, p)
                for axis in range(3):
                    if wp[axis] < stats["bbox_min"][axis]:
                        stats["bbox_min"][axis] = wp[axis]
                    if wp[axis] > stats["bbox_max"][axis]:
                        stats["bbox_max"][axis] = wp[axis]
                obj_lines.append(f"v {wp[0]:.4f} {wp[1]:.4f} {wp[2]:.4f}")
                obj_lines.append(f"vt {uv[0]:.5f} {1.0 - uv[1]:.5f}")
            for sm in dg.submeshes:
                mat = dg.materials[sm.material_index] if sm.material_index < len(dg.materials) else None
                tname = mat.texture_name if mat else ""
                mkey = f"mat_{tname}" if tname else f"mat_c{cl.index}_g{a.geometry_index}_m{sm.material_index}"
                mkey = "".join(c if c.isalnum() or c in "._-" else "_" for c in mkey)
                if mkey not in seen_mtls:
                    seen_mtls.add(mkey)
                    r, g_, b_, a_ = mat.rgba if mat else (255, 255, 255, 255)
                    mtl_lines.append(f"newmtl {mkey}")
                    mtl_lines.append(f"Kd {r/255.0:.4f} {g_/255.0:.4f} {b_/255.0:.4f}")
                    mtl_lines.append(f"d {a_/255.0:.4f}")
                    if tname and tname.lower() in tex_files:
                        mtl_lines.append(f"map_Kd {tex_files[tname.lower()]}")
                    mtl_lines.append("")
                obj_lines.append(f"usemtl {mkey}")
                for i0, i1, i2 in sm.triangles:
                    a0, b0, c0 = v_offset + i0, v_offset + i1, v_offset + i2
                    obj_lines.append(f"f {a0}/{a0} {b0}/{b0} {c0}/{c0}")
                    stats["tris"] += 1
            v_offset += len(dg.positions)
            stats["verts"] += len(dg.positions)

    with open(os.path.join(out_dir, mtl_name), "w", encoding="utf-8") as f:
        f.write("\n".join(mtl_lines) + "\n")
    with open(os.path.join(out_dir, f"{prefix}.obj"), "w", encoding="utf-8") as f:
        f.write("\n".join(obj_lines) + "\n")
    return stats


def _selftest() -> None:
    import rw

    # Build a 1-triangle non-native Geometry and verify decode_rw_geometry
    flags = 0x0001000E  # POS | TEX1 | PRELIT | 1 UV set
    st_data = bytearray()
    st_data += struct.pack("<IIII", flags, 1, 3, 1)
    # 3 prelit colors
    st_data += bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255])
    # 3 UVs
    st_data += struct.pack("<6f", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0)
    # 1 triangle (v2, v1, matId, v3)
    st_data += struct.pack("<HHHH", 1, 0, 0, 2)
    # morph target
    st_data += struct.pack("<ffffII", 0, 0, 0, 1, 1, 0)
    st_data += struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)

    def pack_c(t: int, p: bytes) -> bytes:
        return struct.pack("<III", t, len(p), 0x1C020037) + p

    g_chunk = rw.parse_rw_stream(pack_c(rw.RW_GEOMETRY, pack_c(rw.RW_STRUCT, bytes(st_data))))[0]
    geom = rw.parse_geometry(g_chunk, 0)
    dg = decode_rw_geometry(geom)
    assert len(dg.positions) == 3 and len(dg.submeshes) == 1 and len(dg.submeshes[0].triangles) == 1
    print("rw_geom.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Export FES .rws to .obj + .mtl + PNG")
    ap.add_argument("input", nargs="?")
    ap.add_argument("--entry", help="Entry name inside .FPC/.PAC")
    ap.add_argument("--out", default="out/test_b5")
    ap.add_argument("--prefix", default="scene")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    if not args.input:
        ap.error("input required")

    raw = open(args.input, "rb").read()
    if args.entry:
        from pac import read_pac

        raw = [d for n, d in read_pac(raw) if n.lower() == args.entry.lower()][0]

    stats = export_rws_obj(raw, args.out, prefix=args.prefix)
    print(f"Exported {args.prefix}.obj -> {args.out}: {stats}")


if __name__ == "__main__":
    main()
