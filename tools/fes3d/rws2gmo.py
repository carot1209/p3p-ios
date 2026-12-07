#!/usr/bin/env python3
"""Convert Persona 3 FES RenderWare (.rws / .RMD) into compact PSP GMO (.GMO) + collision h*.GMO.

Matches P3P's native GMO compression:
- 4-bit 16-color TIM2 textures (downsampled to 32x32 / 64x64 like P3P)
- 0x0C0010BA (12 B/vert, int8 pos+nrm) or 0x1200115A (18 B/vert, int16 pos+nrm) + 0x8015 VERTEX_OFFSET
- Sequential TRIANGLE_STRIP (0x104, batched by strip length) + TRIANGLES (0x103)
- Skips shadow-collision helper clumps (atari_kage / per3ShadowCollis)
"""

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
    GMO_VERTEX_OFFSET,
    GmoChunk,
    parse_gmo,
    write_gmo,
)
from ps2tex import decode_rws_textures
from rw import RW_CLUMP, RW_USERDATA_PLG, RwClump, parse_clump, parse_rw_stream
from rw_geom import compute_frame_world_matrices, decode_rw_geometry, transform_point
from tim2 import build_tim2_4bit_from_rgba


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


def _xform_normal(m: List[List[float]], n: Tuple[float, float, float]) -> Tuple[float, float, float]:
    nx = m[0][0] * n[0] + m[0][1] * n[1] + m[0][2] * n[2]
    ny = m[1][0] * n[0] + m[1][1] * n[1] + m[1][2] * n[2]
    nz = m[2][0] * n[0] + m[2][1] * n[1] + m[2][2] * n[2]
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nx / ln, ny / ln, nz / ln) if ln > 1e-6 else (0.0, 1.0, 0.0)


def _is_shadow_collision_clump(cl: RwClump) -> bool:
    for u in cl.raw_chunk.find_all(RW_USERDATA_PLG):
        if b"atari_kage" in u.data or b"per3ShadowCollis" in u.data:
            return True
    return False


def _clamp_int(v: float, lo: int, hi: int) -> int:
    r = int(round(v))
    return lo if r < lo else (hi if r > hi else r)


def _pack_rgba4444(r: int, g: int, b: int, a: int) -> int:
    return ((r >> 4) & 0xF) | (((g >> 4) & 0xF) << 4) | (((b >> 4) & 0xF) << 8) | (((a >> 4) & 0xF) << 12)


VertTuple = Tuple[
    Tuple[float, float, float],  # pos
    Tuple[float, float],         # uv
    Tuple[int, int, int, int],   # color RGBA8888
    Tuple[float, float, float],  # normal
]


def build_visual_gmo(
    rws_bytes: bytes,
    model_name: str,
    clump_indices: Optional[List[int]] = None,
    max_tex_dim: int = 64,
    min_tex_dim: int = 32,
    halve_tex_from: int = 64,
    force_16bit_pos: Optional[bool] = None,
) -> bytes:
    """Convert visual clumps of an .rws/.RMD into a compact P3P-compatible GMO."""
    decoded_texs = decode_rws_textures(rws_bytes)
    chunks = parse_rw_stream(rws_bytes)
    clumps = [parse_clump(ch, i) for i, ch in enumerate(c for c in chunks if c.ctype == RW_CLUMP)]
    if not clumps:
        raise ValueError("No Clump found in RenderWare stream")

    if clump_indices is None:
        # Standard FES field .rws: Clump#0 is collision (if >=2 clumps); skip shadow-collision clumps too
        candidates = list(range(1, len(clumps))) if len(clumps) >= 2 else [0]
        clump_indices = [ci for ci in candidates if not _is_shadow_collision_clump(clumps[ci])]
        if not clump_indices:
            clump_indices = candidates

    # Quantize & compress textures to 4-bit TIM2 matching P3P budget
    tex_index: Dict[str, int] = {}
    tex_chunks: List[GmoChunk] = []
    for tname, dt in decoded_texs.items():
        tm2_blob = build_tim2_4bit_from_rgba(
            dt.width,
            dt.height,
            dt.rgba,
            halve_from=halve_tex_from,
            max_dim=max_tex_dim,
            min_dim=min_tex_dim,
        )
        tidx = len(tex_chunks)
        tex_index[tname.lower()] = tidx
        tm2_fname = (tname[:20] + ".tm2").encode("ascii", errors="replace") + b"\x00"
        t_ch = _make_container(
            GMO_TEXTURE,
            f"tex_{tidx}",
            [
                _make_half(GMO_FILE_NAME, tm2_fname),
                _make_half(GMO_FILE_IMAGE, struct.pack("<I", len(tm2_blob)) + tm2_blob),
            ],
        )
        tex_chunks.append(t_ch)

    # Collect triangle strips & leftover triangles grouped by (tex_idx, rgba)
    mat_key_to_idx: Dict[Tuple[int, Tuple[int, int, int, int]], int] = {}
    mat_chunks: List[GmoChunk] = []
    # bucket[mi] = {"strips": List[List[VertTuple]], "tris": List[VertTuple]}
    buckets: Dict[int, dict] = {}
    all_pts: List[Tuple[float, float, float]] = []
    all_uvs: List[Tuple[float, float]] = []

    ident = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]

    for ci in clump_indices:
        if ci >= len(clumps):
            continue
        cl = clumps[ci]
        wmats = compute_frame_world_matrices(cl.frames)
        dgeoms = [decode_rw_geometry(g) for g in cl.geometries]
        for a in cl.atomics:
            dg = dgeoms[a.geometry_index]
            wm = wmats[a.frame_index] if a.frame_index < len(wmats) else ident
            wpts = [transform_point(wm, p) for p in dg.positions]
            wnrms = (
                [_xform_normal(wm, n) for n in dg.normals]
                if len(dg.normals) == len(dg.positions)
                else [(0.0, 1.0, 0.0)] * len(dg.positions)
            )

            def make_vert(vi: int) -> VertTuple:
                wx, wy, wz = wpts[vi]
                # P3P GMOs are rotated 180 deg around Y relative to FES RW world space (-x, +y, -z)
                wp = (-wx, wy, -wz)
                nx, ny, nz = wnrms[vi]
                uv = dg.uvs[vi]
                all_pts.append(wp)
                all_uvs.append(uv)
                return (wp, uv, dg.colors[vi], (-nx, ny, -nz))

            for sm in dg.strip_submeshes:
                mat = dg.materials[sm.material_index] if sm.material_index < len(dg.materials) else None
                tidx = tex_index.get(mat.texture_name.lower(), -1) if (mat and mat.texture_name) else -1
                rgba = mat.rgba if mat else (255, 255, 255, 255)
                mkey = (tidx, rgba)
                if mkey not in mat_key_to_idx:
                    mi = len(mat_chunks)
                    mat_key_to_idx[mkey] = mi
                    _r, _g, _b, a_ = rgba
                    is_trans = a_ < 255
                    # Match P3P's 0.502 base diffuse (PS2 prelit colors carry lighting)
                    m_kids = [
                        _make_half(GMO_DIFFUSE, struct.pack("<4f", 0.502, 0.502, 0.502, a_ / 255.0)),
                        _make_half(GMO_AMBIENT, struct.pack("<4f", 0.502, 0.502, 0.502, 1.0)),
                        _make_half(GMO_BLIND_DATA, b"transAlgo\x00\x00\x00" + struct.pack("<I", 1 if is_trans else 0)),
                    ]
                    if tidx >= 0:
                        blend = (0, 6, 7) if is_trans else (0, 1, 0)
                        layer = _make_container(
                            GMO_LAYER,
                            f"layer_{mi}",
                            [
                                _make_half(GMO_SET_TEXTURE, struct.pack("<I", 0x000A2000 | tidx)),
                                _make_half(GMO_BLEND_FUNC, struct.pack("<III", *blend)),
                            ],
                        )
                        m_kids.append(layer)
                    mat_chunks.append(_make_container(GMO_MATERIAL, f"mat_{mi}", m_kids))
                mi = mat_key_to_idx[mkey]
                bkt = buckets.setdefault(mi, {"strips": [], "tris": []})
                for run in sm.strips:
                    bkt["strips"].append([make_vert(vi) for vi in run])
                for i0, i1, i2 in sm.triangles:
                    bkt["tris"].append(make_vert(i0))
                    bkt["tris"].append(make_vert(i1))
                    bkt["tris"].append(make_vert(i2))

    # Global 0x8015 position & UV offset/scale
    if all_pts:
        mn_p = [min(p[k] for p in all_pts) for k in range(3)]
        mx_p = [max(p[k] for p in all_pts) for k in range(3)]
    else:
        mn_p = [0.0, 0.0, 0.0]
        mx_p = [0.0, 0.0, 0.0]
    pos_c = tuple((mn_p[k] + mx_p[k]) * 0.5 for k in range(3))
    pos_half = max((mx_p[k] - mn_p[k]) * 0.5 for k in range(3))
    pos_scale = max(pos_half * 1.005, 1.0)

    if all_uvs:
        mn_u = min(uv[0] for uv in all_uvs)
        mx_u = max(uv[0] for uv in all_uvs)
        mn_v = min(uv[1] for uv in all_uvs)
        mx_v = max(uv[1] for uv in all_uvs)
    else:
        mn_u = mn_v = 0.0
        mx_u = mx_v = 1.0
    # GE 16-bit UV is u16 / 32768.0 in [0, 1.999]
    uv_su = max((mx_u - mn_u) / 1.95, 1e-4)
    uv_sv = max((mx_v - mn_v) / 1.95, 1e-4)

    use_16bit = force_16bit_pos if force_16bit_pos is not None else (pos_scale > 850.0)
    if use_16bit:
        # 0x1200115A: tex=16b(4) col=4444(2) nrm=16b(6) pos=16b(6) = 18 B
        vfmt = 0x1200115A
        stride = 18
        pos_div = 32768.0
        pos_lim = 32767
    else:
        # 0x0C0010BA: tex=16b(4) col=4444(2) nrm=8b(3) pos=8b(3) = 12 B
        vfmt = 0x0C0010BA
        stride = 12
        pos_div = 128.0
        pos_lim = 127

    def pack_vert(vt: VertTuple) -> bytes:
        (x, y, z), (u, v), (r, g, b, a), (nx, ny, nz) = vt
        qu = _clamp_int((u - mn_u) / uv_su * 32768.0, 0, 65535)
        qv = _clamp_int((v - mn_v) / uv_sv * 32768.0, 0, 65535)
        col4444 = _pack_rgba4444(r, g, b, a)
        if use_16bit:
            qx = _clamp_int((x - pos_c[0]) / pos_scale * pos_div, -pos_lim, pos_lim)
            qy = _clamp_int((y - pos_c[1]) / pos_scale * pos_div, -pos_lim, pos_lim)
            qz = _clamp_int((z - pos_c[2]) / pos_scale * pos_div, -pos_lim, pos_lim)
            qnx = _clamp_int(nx * 32767.0, -32767, 32767)
            qny = _clamp_int(ny * 32767.0, -32767, 32767)
            qnz = _clamp_int(nz * 32767.0, -32767, 32767)
            return struct.pack("<HHHhhhhhh", qu, qv, col4444, qnx, qny, qnz, qx, qy, qz)
        qx = _clamp_int((x - pos_c[0]) / pos_scale * pos_div, -pos_lim, pos_lim)
        qy = _clamp_int((y - pos_c[1]) / pos_scale * pos_div, -pos_lim, pos_lim)
        qz = _clamp_int((z - pos_c[2]) / pos_scale * pos_div, -pos_lim, pos_lim)
        qnx = _clamp_int(nx * 127.0, -127, 127)
        qny = _clamp_int(ny * 127.0, -127, 127)
        qnz = _clamp_int(nz * 127.0, -127, 127)
        return struct.pack("<HHHbbbbbb", qu, qv, col4444, qnx, qny, qnz, qx, qy, qz)

    # Build 1 Part per material bucket; batch strips of equal length into single DrawArrays(0x104)
    part_chunks: List[GmoChunk] = []
    for mi, bkt in sorted(buckets.items()):
        strips_by_len: Dict[int, List[List[VertTuple]]] = {}
        for st in bkt["strips"]:
            strips_by_len.setdefault(len(st), []).append(st)
        tris: List[VertTuple] = bkt["tris"]
        if not strips_by_len and not tris:
            continue

        part_verts: List[VertTuple] = []
        draw_chunks: List[GmoChunk] = []

        for slen, slist in sorted(strips_by_len.items(), reverse=True):
            start_idx = len(part_verts)
            for st in slist:
                part_verts.extend(st)
            # mode=0x104 (SEQUENTIAL | TRIANGLE_STRIP), nverts=slen, nprims=len(slist), start=start_idx
            draw_chunks.append(
                _make_half(GMO_DRAW_ARRAYS, struct.pack("<IIIII", 0x00071000, 0x00000104, slen, len(slist), start_idx))
            )

        if tris:
            start_idx = len(part_verts)
            part_verts.extend(tris)
            draw_chunks.append(
                _make_half(GMO_DRAW_ARRAYS, struct.pack("<IIIII", 0x00071000, 0x00000103, len(tris), 1, start_idx))
            )

        vbuf = bytearray(len(part_verts) * stride)
        pts_part: List[Tuple[float, float, float]] = []
        for k, vt in enumerate(part_verts):
            pts_part.append(vt[0])
            vbuf[k * stride : (k + 1) * stride] = pack_vert(vt)

        pidx = len(part_chunks)
        arr_ch = _make_arrays(f"part_{pidx}_Arrays", vfmt, len(part_verts), bytes(vbuf))
        mesh_ch = _make_container(
            GMO_MESH,
            f"part_{pidx}_Mesh",
            [_make_half(GMO_SET_MATERIAL, struct.pack("<I", 0x00082000 | mi))] + draw_chunks,
        )
        part_chunks.append(_make_container(GMO_PART, f"part_{pidx}", [_bbox_chunk(pts_part), mesh_ch, arr_ch]))

    bone_kids = [
        _make_half(GMO_TRANSLATE, struct.pack("<3f", 0.0, 0.0, 0.0)),
        _make_half(GMO_ROTATE_ZYX, struct.pack("<3f", 0.0, 0.0, 0.0)),
        _make_half(GMO_SCALE, struct.pack("<3f", 1.0, 1.0, 1.0)),
    ]
    for pi in range(len(part_chunks)):
        bone_kids.append(_make_half(GMO_DRAW_PART, struct.pack("<I", 0x00051000 | pi)))
    root_bone = _make_container(GMO_BONE, f"{model_name}_Bone", bone_kids)

    vo_pos = _make_half(
        GMO_VERTEX_OFFSET,
        struct.pack("<I6f", 0x00000180, pos_c[0], pos_c[1], pos_c[2], pos_scale, pos_scale, pos_scale),
    )
    vo_uv = _make_half(
        GMO_VERTEX_OFFSET,
        struct.pack("<I4f", 0x00000003, mn_u, mn_v, uv_su, uv_sv),
    )

    model_kids: List[GmoChunk] = [vo_pos, vo_uv, _bbox_chunk(all_pts), root_bone] + part_chunks + mat_chunks + tex_chunks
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

    VFMT_COLI = 0x180011E0
    verts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    vert_map: Dict[Tuple[Tuple[float, float, float], Tuple[float, float, float]], int] = {}
    indices: List[int] = []
    pts: List[Tuple[float, float, float]] = []
    ident = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    for a in cl.atomics:
        dg = dgeoms[a.geometry_index]
        wm = wmats[a.frame_index] if a.frame_index < len(wmats) else ident
        wpts = [(p[0], -p[1], -p[2]) for p in (transform_point(wm, p) for p in dg.positions)]
        for sm in dg.submeshes:
            for i0, i1, i2 in sm.triangles:
                p0, p1, p2 = wpts[i0], wpts[i1], wpts[i2]
                nrm = _tri_normal(p0, p1, p2)
                nkey = (round(nrm[0], 4), round(nrm[1], 4), round(nrm[2], 4))
                for p in (p0, p1, p2):
                    pkey = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
                    key = (nkey, pkey)
                    idx = vert_map.get(key)
                    if idx is None:
                        idx = len(verts)
                        vert_map[key] = idx
                        verts.append((nrm, p))
                    indices.append(idx)
                    pts.append(p)

    nv = len(verts)
    vbuf = bytearray(nv * 24)
    for k, (nrm, p) in enumerate(verts):
        struct.pack_into("<6f", vbuf, k * 24, nrm[0], nrm[1], nrm[2], p[0], p[1], p[2])

    arr_ch = _make_arrays("atari_0_Arrays", VFMT_COLI, nv, bytes(vbuf))
    nprims = len(indices) // 3
    idx_bytes = struct.pack(f"<{len(indices)}H", *indices) if indices else b""
    if len(idx_bytes) % 4:
        idx_bytes += b"\x00" * (4 - (len(idx_bytes) % 4))
    draw_ch = _make_half(
        GMO_DRAW_ARRAYS,
        struct.pack("<4I", 0x00071000, 0x00000003, 3, nprims) + idx_bytes,
    )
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
            _make_half(GMO_ROTATE_ZYX, struct.pack("<3f", 0.0, 0.0, math.pi)),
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
    """Convert an Atlus .RMD object to a compact GMO."""
    chunks = parse_rw_stream(rmd_bytes)
    clumps = [c for c in chunks if c.ctype == RW_CLUMP]
    if not clumps:
        return None
    return build_visual_gmo(rmd_bytes, model_name, clump_indices=list(range(len(clumps))))


def _selftest() -> None:
    import rw

    def pack_c(t: int, p: bytes) -> bytes:
        return struct.pack("<III", t, len(p), 0x1C020037) + p

    fl = pack_c(
        rw.RW_FRAME_LIST,
        pack_c(rw.RW_STRUCT, struct.pack("<I12fiI", 1, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, -1, 0)),
    )
    st_data = struct.pack("<IIII", 0x0001000E, 2, 4, 1)
    st_data += bytes([255, 255, 255, 255] * 4)
    st_data += struct.pack("<8f", 0, 0, 1, 0, 0, 1, 1, 1)
    st_data += struct.pack("<8H", 1, 0, 0, 2, 2, 1, 0, 3)
    st_data += struct.pack("<ffffII12f", 0, 0, 0, 10, 1, 0, 0, 0, 0, 10, 0, 0, 0, 10, 0, 10, 10, 0)
    binmesh = pack_c(rw.RW_BINMESH_PLG, struct.pack("<IIIII4I", 1, 1, 4, 4, 0, 0, 1, 2, 3))
    ext = pack_c(rw.RW_EXTENSION, binmesh)
    mat = pack_c(rw.RW_MATERIAL, pack_c(rw.RW_STRUCT, struct.pack("<IBBBBIIfff", 0, 255, 255, 255, 255, 0, 0, 1, 0, 1)))
    ml = pack_c(rw.RW_MATERIAL_LIST, pack_c(rw.RW_STRUCT, struct.pack("<Ii", 1, -1)) + mat)
    geom = pack_c(rw.RW_GEOMETRY, pack_c(rw.RW_STRUCT, st_data) + ml + ext)
    gl = pack_c(rw.RW_GEOMETRY_LIST, pack_c(rw.RW_STRUCT, struct.pack("<I", 1)) + geom)
    at = pack_c(rw.RW_ATOMIC, pack_c(rw.RW_STRUCT, struct.pack("<IIII", 0, 0, 4, 0)))
    cl = pack_c(rw.RW_CLUMP, pack_c(rw.RW_STRUCT, struct.pack("<III", 1, 0, 0)) + fl + gl + at)

    vis = build_visual_gmo(cl, "test_vis", clump_indices=[0])
    hdr, cs = parse_gmo(vis)
    assert write_gmo(hdr, cs) == vis
    col = build_collision_gmo(cl, "test_col", clump_index=0)
    hdr2, cs2 = parse_gmo(col)
    assert write_gmo(hdr2, cs2) == col
    # Collision GMO must store raw (+x, -y, -z) with Bone 0 RotateZ(pi) (for 0x088FD858 RotX(pi))
    col_mdl = cs2[0].find_children(GMO_MODEL)[0]
    col_rot = col_mdl.find_children(GMO_BONE)[0].find_child(GMO_ROTATE_ZYX)
    assert abs(struct.unpack_from("<3f", col_rot.data, 0)[2] - math.pi) < 1e-4
    print("rws2gmo.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Convert FES .rws/.RMD to compact P3P .GMO")
    ap.add_argument("input", nargs="?")
    ap.add_argument("--entry", help="Entry name inside .FPC")
    ap.add_argument("--out-vis", help="Output visual .GMO path")
    ap.add_argument("--out-col", help="Output collision h*.GMO path")
    ap.add_argument("--name", default="field")
    ap.add_argument("--max-tex", type=int, default=64)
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
        vis = build_visual_gmo(raw, args.name, max_tex_dim=args.max_tex)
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
