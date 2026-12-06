#!/usr/bin/env python3
"""Convert Persona 3 FES RenderWare (.rws / .RMD) into PSP GMO (.GMO) + collision h*.GMO."""

from __future__ import annotations

import argparse
import math
import os
import struct
import sys
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from gmo import (
    GMO_AMBIENT,
    GMO_ARRAYS,
    GMO_BLEND_FUNC,
    GMO_BLIND_DATA,
    GMO_BONE,
    GMO_BOUNDING_BOX,
    GMO_DIFFUSE,
    GMO_DRAW_ARRAYS,
    GMO_DRAW_PART,
    GMO_FILE,
    GMO_FILE_IMAGE,
    GMO_FILE_NAME,
    GMO_LAYER,
    GMO_MAGIC,
    GMO_MATERIAL,
    GMO_MESH,
    GMO_MODEL,
    GMO_PARENT_BONE,
    GMO_PART,
    GMO_ROTATE_ZYX,
    GMO_SCALE,
    GMO_SET_MATERIAL,
    GMO_SET_TEXTURE,
    GMO_TEXTURE,
    GMO_TRANSLATE,
    GmoChunk,
    export_gmo_obj,
    parse_gmo,
    write_gmo,
)
from ps2tex import decode_rws_tim2s
from rw import RW_CLUMP, parse_clump, parse_rw_stream
from rw_geom import compute_frame_world_matrices, decode_rw_geometry, transform_point


def _pad4(b: bytes) -> bytes:
    rem = len(b) & 3
    return b if rem == 0 else b + b"\x00" * (4 - rem)


def _cstr4(s: str) -> bytes:
    return _pad4(s.encode("ascii", errors="replace") + b"\x00")


def _make_container(ctype: int, name: str, children: List[GmoChunk]) -> GmoChunk:
    name_raw = _cstr4(name) if name else b""
    hsz = 16 + len(name_raw)
    return GmoChunk(ctype=ctype, args_off=hsz, child_off=hsz, data_off=0, name_raw=name_raw, children=children)


def _make_half(ctype: int, data: bytes) -> GmoChunk:
    return GmoChunk(ctype=ctype, args_off=0, data=_pad4(data))


def _make_arrays(name: str, vfmt: int, nverts: int, vdata: bytes) -> GmoChunk:
    name_raw = _cstr4(name)
    hsz = 16 + len(name_raw)
    body = struct.pack("<IIII", vfmt, nverts, 1, 0) + _pad4(vdata)
    total = hsz + len(body)
    return GmoChunk(
        ctype=GMO_ARRAYS,
        args_off=hsz,
        child_off=total,
        data_off=hsz + 16,
        name_raw=name_raw,
        data=body,
    )


def _bbox_chunk(pts: List[Tuple[float, float, float]]) -> GmoChunk:
    if not pts:
        return _make_half(GMO_BOUNDING_BOX, struct.pack("<6f", 0, 0, 0, 0, 0, 0))
    mn = [min(p[k] for p in pts) for k in range(3)]
    mx = [max(p[k] for p in pts) for k in range(3)]
    return _make_half(GMO_BOUNDING_BOX, struct.pack("<6f", mn[0], mn[1], mn[2], mx[0], mx[1], mx[2]))


def _tri_normal(a: Tuple[float, float, float], b: Tuple[float, float, float], c: Tuple[float, float, float]) -> Tuple[float, float, float]:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln > 1e-6:
        return (nx / ln, ny / ln, nz / ln)
    return (0.0, 1.0, 0.0)


def build_visual_gmo(
    rws_bytes: bytes,
    model_name: str,
    clump_indices: Optional[List[int]] = None,
) -> bytes:
    """Convert visual clumps of an .rws/.RMD to a PSP GMO (float32 pos/uv + RGBA8888 color + TIM2)."""
    tim2_map = decode_rws_tim2s(rws_bytes)
    chunks = parse_rw_stream(rws_bytes)
    clumps = [parse_clump(ch, i) for i, ch in enumerate(c for c in chunks if c.ctype == RW_CLUMP)]
    if not clumps:
        raise ValueError("No Clump found in RenderWare stream")

    if clump_indices is None:
        # Standard FES field .rws: Clump#0 is collision (if >=2 clumps), Clump#1..N are visual
        clump_indices = list(range(1, len(clumps))) if len(clumps) >= 2 else [0]

    # Build texture table
    tex_names: List[str] = []
    tex_index: Dict[str, int] = {}
    tex_chunks: List[GmoChunk] = []
    for tname, tm2_blob in tim2_map.items():
        tex_index[tname.lower()] = len(tex_names)
        tex_names.append(tname)
        tm2_fname = (tname[:20] + ".tm2").encode("ascii", errors="replace") + b"\x00"
        t_ch = _make_container(
            GMO_TEXTURE,
            f"tex_{len(tex_names)-1}",
            [
                _make_half(GMO_FILE_NAME, tm2_fname),
                _make_half(GMO_FILE_IMAGE, struct.pack("<I", len(tm2_blob)) + tm2_blob),
            ],
        )
        tex_chunks.append(t_ch)

    # Group triangles by (texture_idx_or_-1, rgba) into clean parts
    # Vertex format: GU_TEXTURE_32BITF (3) | GU_COLOR_8888 (7<<2=0x1C) | GU_VERTEX_32BITF (3<<7=0x180)
    # Plus GMO standard flags: 0x0000019F (stride = 8 + 4 + 12 = 24 bytes)
    VFMT_VIS = 0x0000019F

    mat_key_to_idx: Dict[Tuple[int, Tuple[int, int, int, int]], int] = {}
    mat_chunks: List[GmoChunk] = []
    buckets: Dict[int, List[Tuple[Tuple[float, float, float], Tuple[float, float], Tuple[int, int, int, int]]]] = {}
    all_pts: List[Tuple[float, float, float]] = []

    for ci in clump_indices:
        if ci >= len(clumps):
            continue
        cl = clumps[ci]
        wmats = compute_frame_world_matrices(cl.frames)
        dgeoms = [decode_rw_geometry(g) for g in cl.geometries]
        for a in cl.atomics:
            dg = dgeoms[a.geometry_index]
            wm = wmats[a.frame_index] if a.frame_index < len(wmats) else [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
            wpts = [transform_point(wm, p) for p in dg.positions]
            for sm in dg.submeshes:
                mat = dg.materials[sm.material_index] if sm.material_index < len(dg.materials) else None
                tidx = tex_index.get(mat.texture_name.lower(), -1) if (mat and mat.texture_name) else -1
                rgba = mat.rgba if mat else (255, 255, 255, 255)
                mkey = (tidx, rgba)
                if mkey not in mat_key_to_idx:
                    mi = len(mat_chunks)
                    mat_key_to_idx[mkey] = mi
                    r, g_, b_, a_ = rgba
                    m_kids = [
                        _make_half(GMO_DIFFUSE, struct.pack("<4f", r / 255.0, g_ / 255.0, b_ / 255.0, a_ / 255.0)),
                        _make_half(GMO_AMBIENT, struct.pack("<4f", 0.5, 0.5, 0.5, 1.0)),
                        _make_half(GMO_BLIND_DATA, b"transAlgo\x00\x00\x00" + struct.pack("<I", 0)),
                    ]
                    if tidx >= 0:
                        layer = _make_container(
                            GMO_LAYER,
                            f"layer_{mi}",
                            [
                                _make_half(GMO_SET_TEXTURE, struct.pack("<I", 0x000A2000 | tidx)),
                                _make_half(GMO_BLEND_FUNC, struct.pack("<III", 0, 1, 0)),
                            ],
                        )
                        m_kids.append(layer)
                    mat_chunks.append(_make_container(GMO_MATERIAL, f"mat_{mi}", m_kids))
                mi = mat_key_to_idx[mkey]
                bkt = buckets.setdefault(mi, [])
                for i0, i1, i2 in sm.triangles:
                    for vi in (i0, i1, i2):
                        wp = wpts[vi]
                        all_pts.append(wp)
                        bkt.append((wp, dg.uvs[vi], dg.colors[vi]))

    # Build Parts (1 Part per material bucket, chunked to <= 18000 verts per DrawArrays)
    part_chunks: List[GmoChunk] = []
    MAX_VERTS_PER_PART = 18000  # multiple of 3

    for mi, vlist in sorted(buckets.items()):
        for chunk_start in range(0, len(vlist), MAX_VERTS_PER_PART):
            sub = vlist[chunk_start : chunk_start + MAX_VERTS_PER_PART]
            nv = len(sub)
            if nv < 3:
                continue
            pidx = len(part_chunks)
            vbuf = bytearray(nv * 24)
            pts_part: List[Tuple[float, float, float]] = []
            for k, (wp, uv, col) in enumerate(sub):
                pts_part.append(wp)
                # GE order: UV (ff), Color RGBA8888 (BBBB), Pos (fff)
                struct.pack_into(
                    "<ffBBBBfff",
                    vbuf,
                    k * 24,
                    uv[0],
                    uv[1],
                    col[0],
                    col[1],
                    col[2],
                    col[3],
                    wp[0],
                    wp[1],
                    wp[2],
                )
            arr_ch = _make_arrays(f"part_{pidx}_Arrays", VFMT_VIS, nv, bytes(vbuf))
            # PRIM_TRIANGLES (3) | PRIM_SEQUENTIAL (0x100) = 0x103, nverts=nv, nprims=1, start=0
            draw_ch = _make_half(GMO_DRAW_ARRAYS, struct.pack("<IIIII", 0x00071000, 0x00000103, nv, 1, 0))
            mesh_ch = _make_container(
                GMO_MESH,
                f"part_{pidx}_Mesh",
                [_make_half(GMO_SET_MATERIAL, struct.pack("<I", 0x00082000 | mi)), draw_ch],
            )
            part_chunks.append(
                _make_container(GMO_PART, f"part_{pidx}", [_bbox_chunk(pts_part), mesh_ch, arr_ch])
            )

    bone_kids = [
        _make_half(GMO_TRANSLATE, struct.pack("<3f", 0.0, 0.0, 0.0)),
        _make_half(GMO_ROTATE_ZYX, struct.pack("<3f", 0.0, 0.0, 0.0)),
        _make_half(GMO_SCALE, struct.pack("<3f", 1.0, 1.0, 1.0)),
    ]
    for pi in range(len(part_chunks)):
        bone_kids.append(_make_half(GMO_DRAW_PART, struct.pack("<I", 0x00051000 | pi)))
    root_bone = _make_container(GMO_BONE, f"{model_name}_Bone", bone_kids)

    model_kids: List[GmoChunk] = [_bbox_chunk(all_pts), root_bone] + part_chunks + mat_chunks + tex_chunks
    model_ch = _make_container(GMO_MODEL, f"{model_name}_Model", model_kids)
    file_ch = _make_container(GMO_FILE, "", [model_ch])
    return write_gmo(GMO_MAGIC, [file_ch])


def build_collision_gmo(rws_bytes: bytes, model_name: str, clump_index: int = 0) -> bytes:
    """Convert FES collision Clump#0 to P3P hNNN_NNN.GMO (vfmt=0x180011E0, atari_Bone)."""
    chunks = parse_rw_stream(rws_bytes)
    clumps = [parse_clump(ch, i) for i, ch in enumerate(c for c in chunks if c.ctype == RW_CLUMP)]
    if clump_index >= len(clumps):
        raise ValueError(f"Clump {clump_index} not found")
    cl = clumps[clump_index]
    wmats = compute_frame_world_matrices(cl.frames)
    dgeoms = [decode_rw_geometry(g) for g in cl.geometries]

    # Collect flat triangles with face normals (matches h021_001.GMO vfmt=0x180011E0: normal f32 + pos f32)
    VFMT_COLI = 0x180011E0
    verts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    pts: List[Tuple[float, float, float]] = []
    for a in cl.atomics:
        dg = dgeoms[a.geometry_index]
        wm = wmats[a.frame_index] if a.frame_index < len(wmats) else [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
        wpts = [transform_point(wm, p) for p in dg.positions]
        for sm in dg.submeshes:
            for i0, i1, i2 in sm.triangles:
                p0, p1, p2 = wpts[i0], wpts[i1], wpts[i2]
                nrm = _tri_normal(p0, p1, p2)
                for p in (p0, p1, p2):
                    verts.append((nrm, p))
                    pts.append(p)

    nv = len(verts)
    vbuf = bytearray(nv * 24)
    for k, (nrm, p) in enumerate(verts):
        struct.pack_into("<6f", vbuf, k * 24, nrm[0], nrm[1], nrm[2], p[0], p[1], p[2])

    arr_ch = _make_arrays("atari_0_Arrays", VFMT_COLI, nv, bytes(vbuf))
    # Sequential triangles (0x103): nverts=nv, nprims=1, start=0
    draw_ch = _make_half(GMO_DRAW_ARRAYS, struct.pack("<IIIII", 0x00071000, 0x00000103, nv, 1, 0))
    mesh_ch = _make_container(
        GMO_MESH,
        "atari_0_Mesh",
        [_make_half(GMO_SET_MATERIAL, struct.pack("<I", 0x00082000)), draw_ch],
    )
    part_ch = _make_container(GMO_PART, "atari_0_Part", [_bbox_chunk(pts), mesh_ch, arr_ch])

    root_bone = _make_container(
        GMO_BONE,
        f"{model_name}_coli_Bone",
        [
            _make_half(GMO_TRANSLATE, struct.pack("<3f", 0.0, 0.0, 0.0)),
            _make_half(GMO_ROTATE_ZYX, struct.pack("<3f", 0.0, 0.0, 0.0)),
            _make_half(GMO_SCALE, struct.pack("<3f", 1.0, 1.0, 1.0)),
        ],
    )
    atari_bone = _make_container(
        GMO_BONE,
        "atari_Bone",
        [
            _bbox_chunk(pts),
            _make_half(GMO_PARENT_BONE, struct.pack("<I", 0x00041000)),
            _make_half(GMO_TRANSLATE, struct.pack("<3f", 0.0, 0.0, 0.0)),
            _make_half(GMO_ROTATE_ZYX, struct.pack("<3f", 0.0, 0.0, 0.0)),
            _make_half(GMO_SCALE, struct.pack("<3f", 1.0, 1.0, 1.0)),
            _make_half(GMO_DRAW_PART, struct.pack("<I", 0x00051000)),
        ],
    )
    mat_ch = _make_container(
        GMO_MATERIAL,
        f"{model_name}_coli_Model_0_Material",
        [
            _make_half(GMO_DIFFUSE, struct.pack("<4f", 0.5, 0.5, 0.5, 1.0)),
            _make_half(GMO_AMBIENT, struct.pack("<4f", 0.5, 0.5, 0.5, 1.0)),
            _make_half(GMO_BLIND_DATA, b"transAlgo\x00\x00\x00" + struct.pack("<I", 0)),
        ],
    )
    model_ch = _make_container(
        GMO_MODEL,
        f"{model_name}_coli_Model",
        [root_bone, atari_bone, part_ch, mat_ch],
    )
    file_ch = _make_container(GMO_FILE, "", [model_ch])
    return write_gmo(GMO_MAGIC, [file_ch])


def convert_rmd_to_gmo(rmd_bytes: bytes, model_name: str) -> Optional[bytes]:
    """Convert an Atlus .RMD object (0xF0F000F0 wrapper around RW chunks) to GMO."""
    # Find first standard RW chunk (TexDict=0x16 or Clump=0x10)
    off = 0
    if rmd_bytes[:4] == b"\xf0\x00\xf0\xf0":
        # Scan chunks inside RMD; Atlus RMD is a sequence of RW chunks where custom types >= 0xF0000000
        chunks = parse_rw_stream(rmd_bytes)
        clumps = [c for c in chunks if c.ctype == RW_CLUMP]
        if not clumps:
            return None
        return build_visual_gmo(rmd_bytes, model_name, clump_indices=list(range(len(clumps))))
    return build_visual_gmo(rmd_bytes, model_name, clump_indices=[0])


def _selftest() -> None:
    import rw

    # Build tiny Clump and convert to visual + collision GMO, then parse back
    def pack_c(t: int, p: bytes) -> bytes:
        return struct.pack("<III", t, len(p), 0x1C020037) + p

    fl = pack_c(
        rw.RW_FRAME_LIST,
        pack_c(rw.RW_STRUCT, struct.pack("<I12fiI", 1, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, -1, 0)),
    )
    st_data = struct.pack("<IIII", 0x0001000E, 1, 3, 1)
    st_data += bytes([255, 255, 255, 255] * 3)
    st_data += struct.pack("<6f", 0, 0, 1, 0, 0, 1)
    st_data += struct.pack("<HHHH", 1, 0, 0, 2)
    st_data += struct.pack("<ffffII9f", 0, 0, 0, 1, 1, 0, 0, 0, 0, 10, 0, 0, 0, 10, 0)
    mat = pack_c(rw.RW_MATERIAL, pack_c(rw.RW_STRUCT, struct.pack("<IBBBBIIfff", 0, 255, 255, 255, 255, 0, 0, 1, 0, 1)))
    ml = pack_c(rw.RW_MATERIAL_LIST, pack_c(rw.RW_STRUCT, struct.pack("<Ii", 1, -1)) + mat)
    geom = pack_c(rw.RW_GEOMETRY, pack_c(rw.RW_STRUCT, st_data) + ml)
    gl = pack_c(rw.RW_GEOMETRY_LIST, pack_c(rw.RW_STRUCT, struct.pack("<I", 1)) + geom)
    at = pack_c(rw.RW_ATOMIC, pack_c(rw.RW_STRUCT, struct.pack("<IIII", 0, 0, 4, 0)))
    cl = pack_c(rw.RW_CLUMP, pack_c(rw.RW_STRUCT, struct.pack("<III", 1, 0, 0)) + fl + gl + at)

    vis = build_visual_gmo(cl, "test_vis", clump_indices=[0])
    hdr, cs = parse_gmo(vis)
    assert write_gmo(hdr, cs) == vis

    col = build_collision_gmo(cl, "test_col", clump_index=0)
    hdr2, cs2 = parse_gmo(col)
    assert write_gmo(hdr2, cs2) == col
    print("rws2gmo.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Convert FES .rws/.RMD to P3P .GMO")
    ap.add_argument("input", nargs="?")
    ap.add_argument("--entry", help="Entry name inside .FPC")
    ap.add_argument("--out-vis", help="Output visual .GMO path")
    ap.add_argument("--out-col", help="Output collision h*.GMO path")
    ap.add_argument("--name", default="field")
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

    if args.out_vis:
        vis = build_visual_gmo(raw, args.name)
        os.makedirs(os.path.dirname(os.path.abspath(args.out_vis)), exist_ok=True)
        open(args.out_vis, "wb").write(vis)
        print(f"Wrote visual GMO: {args.out_vis} ({len(vis)} bytes)")
    if args.out_col:
        col = build_collision_gmo(raw, args.name)
        os.makedirs(os.path.dirname(os.path.abspath(args.out_col)), exist_ok=True)
        open(args.out_col, "wb").write(col)
        print(f"Wrote collision GMO: {args.out_col} ({len(col)} bytes)")


if __name__ == "__main__":
    main()
