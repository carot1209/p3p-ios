#!/usr/bin/env python3
"""PSP GMO (OMG.00.1PSP) parser, byte-exact round-trip writer, and OBJ exporter."""

from __future__ import annotations

import argparse
import math
import os
import struct
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tim2 import decode_tim2_rgba, parse_tim2, write_png_rgba, write_tim2


GMO_MAGIC = b"OMG.00.1PSP\x00\x00\x00\x00\x00"

# GMO chunk types
GMO_FILE = 0x0002
GMO_MODEL = 0x0003
GMO_BONE = 0x0004
GMO_PART = 0x0005
GMO_MESH = 0x0006
GMO_ARRAYS = 0x0007
GMO_MATERIAL = 0x0008
GMO_LAYER = 0x0009
GMO_TEXTURE = 0x000A
GMO_MOTION = 0x000B
GMO_FCURVE = 0x000C

GMO_FILE_NAME = 0x8012
GMO_FILE_IMAGE = 0x8013
GMO_BOUNDING_BOX = 0x8014
GMO_VERTEX_OFFSET = 0x8015
GMO_PARENT_BONE = 0x8041
GMO_TRANSLATE = 0x8048
GMO_ROTATE_ZYX = 0x8049
GMO_ROTATE_Q = 0x804B
GMO_SCALE = 0x804C
GMO_DRAW_PART = 0x804E
GMO_SET_MATERIAL = 0x8061
GMO_DRAW_ARRAYS = 0x8066
GMO_DIFFUSE = 0x8082
GMO_AMBIENT = 0x8085
GMO_SET_TEXTURE = 0x8091
GMO_BLEND_FUNC = 0x8094
GMO_BLIND_DATA = 0x80F1

CONTAINER_CHUNKS = {
    GMO_FILE,
    GMO_MODEL,
    GMO_BONE,
    GMO_PART,
    GMO_MESH,
    GMO_MATERIAL,
    GMO_LAYER,
    GMO_TEXTURE,
    GMO_MOTION,
}


@dataclass
class GmoChunk:
    ctype: int
    args_off: int  # header size for containers, 0 for half-chunks (0x8000+)
    child_off: int = 0
    data_off: int = 0
    name_raw: bytes = b""
    data: bytes = b""  # payload for half-chunks or raw body for ARRAYS/FCURVE
    children: List["GmoChunk"] = field(default_factory=list)

    @property
    def is_half(self) -> bool:
        return bool(self.ctype & 0x8000)

    @property
    def name(self) -> str:
        nul = self.name_raw.find(b"\x00")
        raw = self.name_raw[:nul] if nul != -1 else self.name_raw
        return raw.decode("ascii", errors="replace")

    def find_children(self, ctype: int) -> List["GmoChunk"]:
        return [c for c in self.children if c.ctype == ctype]

    def find_child(self, ctype: int) -> Optional["GmoChunk"]:
        for c in self.children:
            if c.ctype == ctype:
                return c
        return None


def _parse_gmo_chunks(buf: bytes, start: int, end: int) -> List[GmoChunk]:
    chunks: List[GmoChunk] = []
    pos = start
    while pos + 8 <= end:
        ctype, args_off, next_off = struct.unpack_from("<HHI", buf, pos)
        if next_off == 0 or pos + next_off > end:
            break
        if ctype & 0x8000:
            chunks.append(GmoChunk(ctype=ctype, args_off=args_off, data=buf[pos + 8 : pos + next_off]))
        else:
            child_off, data_off = struct.unpack_from("<II", buf, pos + 8)
            name_raw = buf[pos + 16 : pos + args_off]
            if ctype in CONTAINER_CHUNKS:
                kids = _parse_gmo_chunks(buf, pos + args_off, pos + next_off)
                chunks.append(
                    GmoChunk(
                        ctype=ctype,
                        args_off=args_off,
                        child_off=child_off,
                        data_off=data_off,
                        name_raw=name_raw,
                        children=kids,
                    )
                )
            else:
                # Non-container full chunk (e.g., 0x0007 ARRAYS, 0x000C FCURVE)
                chunks.append(
                    GmoChunk(
                        ctype=ctype,
                        args_off=args_off,
                        child_off=child_off,
                        data_off=data_off,
                        name_raw=name_raw,
                        data=buf[pos + args_off : pos + next_off],
                    )
                )
        pos += next_off
    return chunks


def parse_gmo(data: bytes) -> Tuple[bytes, List[GmoChunk]]:
    if len(data) < 16 or data[:11] != b"OMG.00.1PSP":
        raise ValueError(f"Invalid GMO magic: {data[:16]!r}")
    return data[:16], _parse_gmo_chunks(data, 16, len(data))


def _serialize_chunk(ch: GmoChunk) -> bytes:
    if ch.is_half:
        total = 8 + len(ch.data)
        return struct.pack("<HHI", ch.ctype, ch.args_off, total) + ch.data
    header_size = 16 + len(ch.name_raw)
    if ch.ctype in CONTAINER_CHUNKS:
        body = b"".join(_serialize_chunk(k) for k in ch.children)
        total = header_size + len(body)
        # Preserve original child_off/data_off if matching, else standard header_size
        child_off = ch.child_off if ch.child_off else header_size
        data_off = ch.data_off
        return struct.pack("<HHIII", ch.ctype, header_size, total, child_off, data_off) + ch.name_raw + body
    body = ch.data
    total = header_size + len(body)
    child_off = ch.child_off if ch.child_off else total
    data_off = ch.data_off if ch.data_off else header_size + 16
    return struct.pack("<HHIII", ch.ctype, header_size, total, child_off, data_off) + ch.name_raw + body


def write_gmo(header: bytes, chunks: List[GmoChunk]) -> bytes:
    assert len(header) == 16
    return header + b"".join(_serialize_chunk(c) for c in chunks)


def _align(offset: int, align: int) -> int:
    if align <= 1:
        return offset
    rem = offset % align
    return offset if rem == 0 else offset + (align - rem)


def decode_gmo_arrays(
    arr_chunk: GmoChunk,
    pos_offset_scale: Optional[Tuple[float, ...]] = None,
    uv_offset_scale: Optional[Tuple[float, ...]] = None,
) -> Tuple[List[Tuple[float, float, float]], List[Tuple[float, float]]]:
    """Decode PSP GE vertex array inside a 0x0007 ARRAYS chunk."""
    buf = arr_chunk.data
    vfmt, nverts, _nmorphs, _unk = struct.unpack_from("<IIII", buf, 0)
    vdata = buf[16:]

    tex_t = (vfmt >> 0) & 3
    col_t = (vfmt >> 2) & 7
    nrm_t = (vfmt >> 5) & 3
    pos_t = (vfmt >> 7) & 3
    wgt_t = (vfmt >> 9) & 3
    nweights = (((vfmt >> 14) & 7) + 1) if wgt_t else 0

    type_size = {0: 0, 1: 1, 2: 2, 3: 4}
    col_size = {0: 0, 4: 2, 5: 2, 6: 2, 7: 4}

    # Build vertex layout (PSP GE alignment rules)
    off = 0
    max_align = 1
    if wgt_t:
        ws = type_size[wgt_t]
        off = _align(off, ws)
        off += ws * nweights
        max_align = max(max_align, ws)

    uv_off = -1
    if tex_t:
        ts = type_size[tex_t]
        off = _align(off, ts)
        uv_off = off
        off += ts * 2
        max_align = max(max_align, ts)

    if col_t:
        cs = col_size.get(col_t, 0)
        ca = 4 if col_t == 7 else 2
        off = _align(off, ca)
        off += cs
        max_align = max(max_align, ca)

    if nrm_t:
        ns = type_size[nrm_t]
        off = _align(off, ns)
        off += ns * 3
        max_align = max(max_align, ns)

    pos_off = -1
    if pos_t:
        ps = type_size[pos_t]
        off = _align(off, ps)
        pos_off = off
        off += ps * 3
        max_align = max(max_align, ps)

    stride = _align(off, max_align)
    positions: List[Tuple[float, float, float]] = []
    uvs: List[Tuple[float, float]] = []

    for i in range(nverts):
        base = i * stride
        if base + stride > len(vdata):
            break
        # Position
        if pos_t == 3:
            x, y, z = struct.unpack_from("<fff", vdata, base + pos_off)
        elif pos_t == 2:
            x, y, z = struct.unpack_from("<hhh", vdata, base + pos_off)
            x, y, z = x / 32768.0, y / 32768.0, z / 32768.0
        elif pos_t == 1:
            x, y, z = struct.unpack_from("<bbb", vdata, base + pos_off)
            x, y, z = x / 128.0, y / 128.0, z / 128.0
        else:
            x = y = z = 0.0

        if pos_offset_scale and pos_t in (1, 2):
            ox, oy, oz, sx, sy, sz = pos_offset_scale
            # GMO 0x8015 stores (offset, scale) applied to signed normalized or [-1..1]
            # Wait: for signed int8/16 in GMO, v_real = ox + v_norm * sx (with v_norm in [-1,1] or [0,1])
            x = ox + x * sx
            y = oy + y * sy
            z = oz + z * sz
        positions.append((x, y, z))

        # UV
        if tex_t == 3:
            u, v = struct.unpack_from("<ff", vdata, base + uv_off)
        elif tex_t == 2:
            u, v = struct.unpack_from("<HH", vdata, base + uv_off)
            u, v = u / 32768.0, v / 32768.0
        elif tex_t == 1:
            u, v = struct.unpack_from("<BB", vdata, base + uv_off)
            u, v = u / 128.0, v / 128.0
        else:
            u = v = 0.0
        if uv_offset_scale and tex_t in (1, 2):
            ou, ov, su, sv = uv_offset_scale
            u = ou + u * su
            v = ov + v * sv
        uvs.append((u, v))

    return positions, uvs


def _mul_mat4(a: List[List[float]], b: List[List[float]]) -> List[List[float]]:
    out = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            out[i][j] = sum(a[i][k] * b[k][j] for k in range(4))
    return out


def _bone_local_matrix(bone: GmoChunk) -> List[List[float]]:
    tx = ty = tz = 0.0
    rx = ry = rz = 0.0
    sx = sy = sz = 1.0
    t_ch = bone.find_child(GMO_TRANSLATE)
    if t_ch and len(t_ch.data) >= 12:
        tx, ty, tz = struct.unpack_from("<fff", t_ch.data, 0)
    r_ch = bone.find_child(GMO_ROTATE_ZYX)
    if r_ch and len(r_ch.data) >= 12:
        rx, ry, rz = struct.unpack_from("<fff", r_ch.data, 0)
    s_ch = bone.find_child(GMO_SCALE)
    if s_ch and len(s_ch.data) >= 12:
        sx, sy, sz = struct.unpack_from("<fff", s_ch.data, 0)

    cx, sx_ = math.cos(rx), math.sin(rx)
    cy, sy_ = math.cos(ry), math.sin(ry)
    cz, sz_ = math.cos(rz), math.sin(rz)
    # ZYX Euler rotation matrix * scale + translate
    r00 = (cy * cz) * sx
    r01 = (cz * sx_ * sy_ - cx * sz_) * sy
    r02 = (cx * cz * sy_ + sx_ * sz_) * sz
    r10 = (cy * sz_) * sx
    r11 = (cx * cz + sx_ * sy_ * sz_) * sy
    r12 = (cx * sy_ * sz_ - cz * sx_) * sz
    r20 = (-sy_) * sx
    r21 = (cy * sx_) * sy
    r22 = (cx * cy) * sz
    return [
        [r00, r01, r02, tx],
        [r10, r11, r12, ty],
        [r20, r21, r22, tz],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _xform_pt(m: List[List[float]], p: Tuple[float, float, float]) -> Tuple[float, float, float]:
    x, y, z = p
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
    )


def export_gmo_obj(gmo_bytes: bytes, out_obj: str) -> Tuple[int, int]:
    """Export all parts/meshes of a GMO to Wavefront .obj. Returns (verts, tris)."""
    _, top = parse_gmo(gmo_bytes)
    file_ch = top[0]
    models = file_ch.find_children(GMO_MODEL)
    if not models:
        raise ValueError("No MODEL chunk in GMO")
    model = models[0]

    pos_os = None
    uv_os = None
    for vo in model.find_children(GMO_VERTEX_OFFSET):
        fmt_flag = struct.unpack_from("<I", vo.data, 0)[0]
        if (fmt_flag & 0x180) and len(vo.data) >= 28:
            pos_os = struct.unpack_from("<6f", vo.data, 4)
        elif (fmt_flag & 0x03) and len(vo.data) >= 20:
            uv_os = struct.unpack_from("<4f", vo.data, 4)

    bones = model.find_children(GMO_BONE)
    parts = model.find_children(GMO_PART)

    # Compute world matrices per bone
    world_mats: List[List[List[float]]] = []
    part_to_mat: Dict[int, List[List[float]]] = {}
    for bi, b in enumerate(bones):
        local = _bone_local_matrix(b)
        p_ch = b.find_child(GMO_PARENT_BONE)
        if p_ch and len(p_ch.data) >= 4:
            pidx = struct.unpack_from("<I", p_ch.data, 0)[0] & 0xFFF
            if 0 <= pidx < len(world_mats):
                wm = _mul_mat4(world_mats[pidx], local)
            else:
                wm = local
        else:
            wm = local
        world_mats.append(wm)
        for dp in b.find_children(GMO_DRAW_PART):
            part_idx = struct.unpack_from("<I", dp.data, 0)[0] & 0xFFF
            part_to_mat[part_idx] = wm

    ident = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    lines = ["# Exported by tools/fes3d/gmo.py"]
    v_total = 0
    t_total = 0

    for pi, part in enumerate(parts):
        wm = part_to_mat.get(pi, ident)
        arrays = part.find_children(GMO_ARRAYS)
        decoded_arrs = [decode_gmo_arrays(a, pos_os, uv_os) for a in arrays]
        meshes = part.find_children(GMO_MESH)
        lines.append(f"g part_{pi}_{part.name}")
        for mesh in meshes:
            for da in mesh.find_children(GMO_DRAW_ARRAYS):
                arr_ref, mode, nverts, nprims = struct.unpack_from("<IIII", da.data, 0)
                arr_idx = arr_ref & 0xFFF
                if arr_idx >= len(decoded_arrs):
                    continue
                positions, uvs = decoded_arrs[arr_idx]
                prim_type = mode & 0x0F  # 3=TRIANGLES, 4=TRIANGLE_STRIP
                is_seq = bool(mode & 0x100)
                base_v = v_total + 1

                if is_seq:
                    start_idx = struct.unpack_from("<I", da.data, 16)[0]
                    count = nverts * nprims
                    sub_pos = positions[start_idx : start_idx + count]
                    sub_uv = uvs[start_idx : start_idx + count]
                    for p, uv in zip(sub_pos, sub_uv):
                        wp = _xform_pt(wm, p)
                        lines.append(f"v {wp[0]:.4f} {wp[1]:.4f} {wp[2]:.4f}")
                        lines.append(f"vt {uv[0]:.5f} {1.0 - uv[1]:.5f}")
                    v_total += len(sub_pos)
                    for pr in range(nprims):
                        off = pr * nverts
                        if prim_type == 3:  # triangles
                            for k in range(0, nverts - 2, 3):
                                a, b, c = base_v + off + k, base_v + off + k + 1, base_v + off + k + 2
                                lines.append(f"f {a}/{a} {b}/{b} {c}/{c}")
                                t_total += 1
                        elif prim_type == 4:  # triangle strip
                            for k in range(nverts - 2):
                                i0, i1, i2 = base_v + off + k, base_v + off + k + 1, base_v + off + k + 2
                                if k & 1:
                                    lines.append(f"f {i0}/{i0} {i2}/{i2} {i1}/{i1}")
                                else:
                                    lines.append(f"f {i0}/{i0} {i1}/{i1} {i2}/{i2}")
                                t_total += 1
                else:
                    # Explicit index list
                    indices = struct.unpack_from(f"<{nverts * nprims}H", da.data, 16)
                    for p, uv in zip(positions, uvs):
                        wp = _xform_pt(wm, p)
                        lines.append(f"v {wp[0]:.4f} {wp[1]:.4f} {wp[2]:.4f}")
                        lines.append(f"vt {uv[0]:.5f} {1.0 - uv[1]:.5f}")
                    v_total += len(positions)
                    for pr in range(nprims):
                        off = pr * nverts
                        if prim_type == 3:
                            for k in range(0, nverts - 2, 3):
                                a, b, c = base_v + indices[off + k], base_v + indices[off + k + 1], base_v + indices[off + k + 2]
                                lines.append(f"f {a}/{a} {b}/{b} {c}/{c}")
                                t_total += 1
                        elif prim_type == 4:
                            for k in range(nverts - 2):
                                i0, i1, i2 = base_v + indices[off + k], base_v + indices[off + k + 1], base_v + indices[off + k + 2]
                                if k & 1:
                                    lines.append(f"f {i0}/{i0} {i2}/{i2} {i1}/{i1}")
                                else:
                                    lines.append(f"f {i0}/{i0} {i1}/{i1} {i2}/{i2}")
                                t_total += 1

    os.makedirs(os.path.dirname(os.path.abspath(out_obj)), exist_ok=True)
    with open(out_obj, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return v_total, t_total


def extract_gmo_textures(gmo_bytes: bytes, out_dir: str) -> List[str]:
    """Extract all TIM2 textures inside a GMO as PNGs and verify TIM2 round-trip."""
    _, top = parse_gmo(gmo_bytes)
    model = top[0].find_children(GMO_MODEL)[0]
    os.makedirs(out_dir, exist_ok=True)
    saved: List[str] = []
    for ti, tex in enumerate(model.find_children(GMO_TEXTURE)):
        fn_ch = tex.find_child(GMO_FILE_NAME)
        img_ch = tex.find_child(GMO_FILE_IMAGE)
        if not img_ch:
            continue
        name = (
            fn_ch.data.split(b"\x00", 1)[0].decode("ascii", errors="replace")
            if fn_ch
            else f"tex_{ti:02d}.tm2"
        )
        img_sz = struct.unpack_from("<I", img_ch.data, 0)[0]
        tm2_raw = img_ch.data[4 : 4 + img_sz]
        tm2 = parse_tim2(tm2_raw)
        assert write_tim2(tm2) == tm2_raw, f"TIM2 round-trip mismatch on {name}"
        rgba = decode_tim2_rgba(tm2)
        out_png = os.path.join(out_dir, os.path.splitext(name)[0] + ".png")
        write_png_rgba(out_png, tm2.width, tm2.height, rgba)
        saved.append(out_png)
    return saved


def _selftest() -> None:
    # Minimal synthetic GMO round-trip test
    leaf = GmoChunk(ctype=GMO_BOUNDING_BOX, args_off=0, data=struct.pack("<6f", -1, -1, -1, 1, 1, 1))
    model = GmoChunk(ctype=GMO_MODEL, args_off=24, child_off=24, data_off=0, name_raw=b"mdl\x00\x00\x00\x00\x00", children=[leaf])
    fch = GmoChunk(ctype=GMO_FILE, args_off=16, child_off=16, data_off=0, name_raw=b"", children=[model])
    blob = write_gmo(GMO_MAGIC, [fch])
    hdr, chunks = parse_gmo(blob)
    assert write_gmo(hdr, chunks) == blob
    print("gmo.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Inspect/export PSP GMO")
    ap.add_argument("input", nargs="?")
    ap.add_argument("--entry", help="Entry name inside .fpc/.pac")
    ap.add_argument("--roundtrip", action="store_true", help="Verify byte-exact round-trip")
    ap.add_argument("--obj", help="Export mesh to .obj")
    ap.add_argument("--tex-dir", help="Extract TIM2 textures to PNG directory")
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

    hdr, chunks = parse_gmo(raw)
    if args.roundtrip:
        rebuilt = write_gmo(hdr, chunks)
        assert rebuilt == raw, f"Round-trip mismatch: {len(rebuilt)} vs {len(raw)}"
        print(f"GMO round-trip: EXACT MATCH ({len(raw)} bytes)")
    if args.obj:
        nv, nt = export_gmo_obj(raw, args.obj)
        print(f"Exported OBJ: {args.obj} ({nv} verts, {nt} tris)")
    if args.tex_dir:
        saved = extract_gmo_textures(raw, args.tex_dir)
        print(f"Extracted {len(saved)} TIM2 textures -> {args.tex_dir} (all TIM2 round-trip EXACT)")


if __name__ == "__main__":
    main()
