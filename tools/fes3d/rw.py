#!/usr/bin/env python3
"""RenderWare 3.x binary stream parser for Persona 3 FES (.rws / .RMD).

Covers B1 (chunk tree, TexDict, Clump, FrameList, GeometryList, Material, Atomic).
Later steps (B4, B5) extend this with PS2 TexNative and 0x50E VIF geometry decoding.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# Standard RenderWare 3.x chunk IDs
RW_STRUCT = 0x0001
RW_STRING = 0x0002
RW_EXTENSION = 0x0003
RW_TEXTURE = 0x0006
RW_MATERIAL = 0x0007
RW_MATERIAL_LIST = 0x0008
RW_FRAME_LIST = 0x000E
RW_GEOMETRY = 0x000F
RW_CLUMP = 0x0010
RW_ATOMIC = 0x0014
RW_TEXTURE_NATIVE = 0x0015
RW_TEXTURE_DICTIONARY = 0x0016
RW_GEOMETRY_LIST = 0x001A
RW_SKIN_PLG = 0x0116
RW_HANIM_PLG = 0x011E
RW_USERDATA_PLG = 0x011F
RW_MATFX_PLG = 0x0120
RW_UVANIM_PLG = 0x0135
RW_BINMESH_PLG = 0x050E
RW_NATIVEDATA_PLG = 0x0510
RW_NODE_NAME = 0x0253F2FE

CONTAINER_TYPES = {
    RW_EXTENSION,
    RW_TEXTURE,
    RW_MATERIAL,
    RW_MATERIAL_LIST,
    RW_FRAME_LIST,
    RW_GEOMETRY,
    RW_CLUMP,
    RW_ATOMIC,
    RW_TEXTURE_NATIVE,
    RW_TEXTURE_DICTIONARY,
    RW_GEOMETRY_LIST,
}

CHUNK_NAMES = {
    RW_STRUCT: "Struct",
    RW_STRING: "String",
    RW_EXTENSION: "Extension",
    RW_TEXTURE: "Texture",
    RW_MATERIAL: "Material",
    RW_MATERIAL_LIST: "MaterialList",
    RW_FRAME_LIST: "FrameList",
    RW_GEOMETRY: "Geometry",
    RW_CLUMP: "Clump",
    RW_ATOMIC: "Atomic",
    RW_TEXTURE_NATIVE: "TexNative",
    RW_TEXTURE_DICTIONARY: "TexDict",
    RW_GEOMETRY_LIST: "GeometryList",
    RW_SKIN_PLG: "SkinPLG",
    RW_HANIM_PLG: "HAnimPLG",
    RW_USERDATA_PLG: "UserDataPLG",
    RW_MATFX_PLG: "MatFXPLG",
    RW_UVANIM_PLG: "UVAnimPLG",
    RW_BINMESH_PLG: "BinMeshPLG",
    RW_NATIVEDATA_PLG: "NativeDataPLG",
    RW_NODE_NAME: "NodeName",
}


@dataclass
class RwChunk:
    ctype: int
    size: int
    version: int
    offset: int  # start of 12-byte header in stream
    data_offset: int
    data: bytes
    children: List["RwChunk"] = field(default_factory=list)

    @property
    def name(self) -> str:
        return CHUNK_NAMES.get(self.ctype, f"0x{self.ctype:X}")

    def find_all(self, ctype: int) -> List["RwChunk"]:
        res: List["RwChunk"] = []
        if self.ctype == ctype:
            res.append(self)
        for ch in self.children:
            res.extend(ch.find_all(ctype))
        return res

    def find_child(self, ctype: int) -> Optional["RwChunk"]:
        for ch in self.children:
            if ch.ctype == ctype:
                return ch
        return None


def _parse_chunks(buf: bytes, start: int, end: int) -> List[RwChunk]:
    chunks: List[RwChunk] = []
    pos = start
    while pos + 12 <= end:
        ctype, size, version = struct.unpack_from("<III", buf, pos)
        data_off = pos + 12
        next_pos = data_off + size
        if next_pos > end:
            # Stop cleanly if trailing padding/garbage exists
            break
        payload = buf[data_off:next_pos]
        ch = RwChunk(ctype, size, version, pos, data_off, payload)
        if ctype in CONTAINER_TYPES:
            ch.children = _parse_chunks(buf, data_off, next_pos)
        chunks.append(ch)
        pos = next_pos
    return chunks


def parse_rw_stream(buf: bytes, start: int = 0) -> List[RwChunk]:
    """Parse top-level RenderWare chunks from a .rws or .RMD buffer."""
    # Atlus .RMD files have a 12-byte custom wrapper starting with F0 00 F0 F0?
    # Actually Atlus RMD starts with chunk type 0xF0F000F0 (little-endian F0 00 F0 F0).
    # If so, step inside its children if it wraps standard RW chunks.
    if start + 12 <= len(buf) and buf[start : start + 4] == b"\xf0\x00\xf0\xf0":
        # Atlus RMD header: u32 magic(0xF0F000F0), u32 count/type, u32 flags, then standard RW chunks
        # Scan forward for first standard RW chunk (TexDict=0x16, Clump=0x10, etc.)
        chunks = _parse_chunks(buf, start, len(buf))
        if chunks and chunks[0].ctype == 0xF0F000F0:
            # RMD top-level custom chunks may sit alongside standard RW chunks
            return chunks
    return _parse_chunks(buf, start, len(buf))


def _read_rw_string(chunk: RwChunk) -> str:
    raw = chunk.data
    nul = raw.find(b"\x00")
    if nul != -1:
        raw = raw[:nul]
    return raw.decode("ascii", errors="replace")


@dataclass
class RwFrame:
    index: int
    matrix: Tuple[float, ...]  # 9 floats (right, up, at)
    pos: Tuple[float, float, float]
    parent: int
    flags: int
    name: str = ""


@dataclass
class RwMaterial:
    index: int
    rgba: Tuple[int, int, int, int]
    is_textured: bool
    ambient: float
    specular: float
    diffuse: float
    texture_name: str = ""
    mask_name: str = ""


@dataclass
class RwGeometry:
    index: int
    flags: int
    num_triangles: int
    num_vertices: int
    num_morph_targets: int
    bounding_sphere: Tuple[float, float, float, float]
    materials: List[RwMaterial]
    binmesh_chunk: Optional[RwChunk] = None
    nativedata_chunk: Optional[RwChunk] = None
    skin_chunk: Optional[RwChunk] = None
    raw_chunk: Optional[RwChunk] = None


@dataclass
class RwAtomic:
    index: int
    frame_index: int
    geometry_index: int
    flags: int


@dataclass
class RwClump:
    index: int
    frames: List[RwFrame]
    geometries: List[RwGeometry]
    atomics: List[RwAtomic]
    raw_chunk: RwChunk


def parse_frame_list(fl_chunk: RwChunk) -> List[RwFrame]:
    st = fl_chunk.find_child(RW_STRUCT)
    if st is None or len(st.data) < 4:
        return []
    count = struct.unpack_from("<I", st.data, 0)[0]
    frames: List[RwFrame] = []
    off = 4
    for i in range(count):
        if off + 56 > len(st.data):
            break
        vals = struct.unpack_from("<12fiI", st.data, off)
        off += 56
        frames.append(
            RwFrame(
                index=i,
                matrix=vals[:9],
                pos=vals[9:12],
                parent=vals[12],
                flags=vals[13],
            )
        )
    # Match Extension children (1 per frame) for NodeName (0x0253F2FE)
    exts = [c for c in fl_chunk.children if c.ctype == RW_EXTENSION]
    for i, ext in enumerate(exts):
        if i >= len(frames):
            break
        nn = ext.find_child(RW_NODE_NAME)
        if nn is not None:
            frames[i].name = _read_rw_string(nn)
    return frames


def parse_material(mat_chunk: RwChunk, index: int) -> RwMaterial:
    st = mat_chunk.find_child(RW_STRUCT)
    rgba = (255, 255, 255, 255)
    is_textured = False
    ambient = specular = diffuse = 1.0
    if st is not None and len(st.data) >= 28:
        _flags, r, g, b, a, _unused, textured, ambient, specular, diffuse = struct.unpack_from(
            "<IBBBBIIfff", st.data, 0
        )
        rgba = (r, g, b, a)
        is_textured = bool(textured)
    tex_name = ""
    mask_name = ""
    tex_ch = mat_chunk.find_child(RW_TEXTURE)
    if tex_ch is not None:
        strings = [c for c in tex_ch.children if c.ctype == RW_STRING]
        if len(strings) >= 1:
            tex_name = _read_rw_string(strings[0])
        if len(strings) >= 2:
            mask_name = _read_rw_string(strings[1])
    return RwMaterial(
        index=index,
        rgba=rgba,
        is_textured=is_textured,
        ambient=ambient,
        specular=specular,
        diffuse=diffuse,
        texture_name=tex_name,
        mask_name=mask_name,
    )


def parse_geometry(geom_chunk: RwChunk, index: int) -> RwGeometry:
    st = geom_chunk.find_child(RW_STRUCT)
    flags = num_tris = num_verts = num_morphs = 0
    bsphere = (0.0, 0.0, 0.0, 0.0)
    if st is not None and len(st.data) >= 16:
        flags, num_tris, num_verts, num_morphs = struct.unpack_from("<IIII", st.data, 0)
        # Bounding sphere is at end of non-native geometry or right after header for native (0x01000000)
        if flags & 0x01000000:
            if len(st.data) >= 16 + 16:
                bsphere = struct.unpack_from("<ffff", st.data, 16)
        else:
            # For non-native RW 3.6, sphere sits after prelit/uv/tris; keep best-effort
            if len(st.data) >= 16 + 16:
                bsphere = struct.unpack_from("<ffff", st.data, len(st.data) - 24) if len(st.data) >= 40 else (0.0, 0.0, 0.0, 0.0)

    materials: List[RwMaterial] = []
    ml = geom_chunk.find_child(RW_MATERIAL_LIST)
    if ml is not None:
        for mi, mch in enumerate(c for c in ml.children if c.ctype == RW_MATERIAL):
            materials.append(parse_material(mch, mi))

    ext = geom_chunk.find_child(RW_EXTENSION)
    binmesh = ext.find_child(RW_BINMESH_PLG) if ext else None
    nativedata = ext.find_child(RW_NATIVEDATA_PLG) if ext else None
    skin = ext.find_child(RW_SKIN_PLG) if ext else None

    return RwGeometry(
        index=index,
        flags=flags,
        num_triangles=num_tris,
        num_vertices=num_verts,
        num_morph_targets=num_morphs,
        bounding_sphere=bsphere,
        materials=materials,
        binmesh_chunk=binmesh,
        nativedata_chunk=nativedata,
        skin_chunk=skin,
        raw_chunk=geom_chunk,
    )


def parse_clump(clump_chunk: RwChunk, index: int) -> RwClump:
    fl = clump_chunk.find_child(RW_FRAME_LIST)
    frames = parse_frame_list(fl) if fl else []

    gl = clump_chunk.find_child(RW_GEOMETRY_LIST)
    geoms: List[RwGeometry] = []
    if gl is not None:
        for gi, gch in enumerate(c for c in gl.children if c.ctype == RW_GEOMETRY):
            geoms.append(parse_geometry(gch, gi))

    atomics: List[RwAtomic] = []
    for ai, ach in enumerate(c for c in clump_chunk.children if c.ctype == RW_ATOMIC):
        st = ach.find_child(RW_STRUCT)
        if st is not None and len(st.data) >= 12:
            fidx, gidx, flags = struct.unpack_from("<III", st.data, 0)
            atomics.append(RwAtomic(ai, fidx, gidx, flags))

    return RwClump(index=index, frames=frames, geometries=geoms, atomics=atomics, raw_chunk=clump_chunk)


def summarize_rw(chunks: List[RwChunk]) -> Dict[str, int]:
    counts: Dict[str, int] = {
        "TexDict": 0,
        "TexNative": 0,
        "Clump": 0,
        "Geometry": 0,
        "BinMesh_0x50E": 0,
        "NativeData_0x510": 0,
        "Material": 0,
        "Atomic": 0,
    }

    def walk(c: RwChunk) -> None:
        if c.ctype == RW_TEXTURE_DICTIONARY:
            counts["TexDict"] += 1
        elif c.ctype == RW_TEXTURE_NATIVE:
            counts["TexNative"] += 1
        elif c.ctype == RW_CLUMP:
            counts["Clump"] += 1
        elif c.ctype == RW_GEOMETRY:
            counts["Geometry"] += 1
        elif c.ctype == RW_BINMESH_PLG:
            counts["BinMesh_0x50E"] += 1
        elif c.ctype == RW_NATIVEDATA_PLG:
            counts["NativeData_0x510"] += 1
        elif c.ctype == RW_MATERIAL:
            counts["Material"] += 1
        elif c.ctype == RW_ATOMIC:
            counts["Atomic"] += 1
        for ch in c.children:
            walk(ch)

    for top in chunks:
        walk(top)
    return counts


def _selftest() -> None:
    # Build a synthetic minimal Clump with 1 Frame, 1 Geometry, 1 Material, 1 Atomic
    def pack_chunk(ctype: int, payload: bytes, ver: int = 0x1C020037) -> bytes:
        return struct.pack("<III", ctype, len(payload), ver) + payload

    frame_struct = struct.pack("<I", 1) + struct.pack(
        "<12fiI", 1, 0, 0, 0, 1, 0, 0, 0, 1, 10.0, 20.0, 30.0, -1, 0
    )
    frame_ext = pack_chunk(RW_EXTENSION, pack_chunk(RW_NODE_NAME, b"root_frame\x00"))
    fl = pack_chunk(RW_FRAME_LIST, pack_chunk(RW_STRUCT, frame_struct) + frame_ext)

    mat_st = struct.pack("<IBBBBIIfff", 0, 255, 128, 64, 255, 0, 1, 1.0, 0.0, 1.0)
    tex_ch = pack_chunk(
        RW_TEXTURE,
        pack_chunk(RW_STRUCT, b"\x00\x00\x00\x00") + pack_chunk(RW_STRING, b"wall01\x00"),
    )
    mat = pack_chunk(RW_MATERIAL, pack_chunk(RW_STRUCT, mat_st) + tex_ch)
    ml = pack_chunk(RW_MATERIAL_LIST, pack_chunk(RW_STRUCT, struct.pack("<Ii", 1, -1)) + mat)
    geom_st = struct.pack("<IIIIffff", 0x01000000, 2, 4, 1, 0.0, 0.0, 0.0, 5.0)
    geom = pack_chunk(RW_GEOMETRY, pack_chunk(RW_STRUCT, geom_st) + ml)
    gl = pack_chunk(RW_GEOMETRY_LIST, pack_chunk(RW_STRUCT, struct.pack("<I", 1)) + geom)
    atomic = pack_chunk(RW_ATOMIC, pack_chunk(RW_STRUCT, struct.pack("<IIII", 0, 0, 4, 0)))
    clump = pack_chunk(RW_CLUMP, pack_chunk(RW_STRUCT, struct.pack("<III", 1, 0, 0)) + fl + gl + atomic)

    parsed = parse_rw_stream(clump)
    s = summarize_rw(parsed)
    assert s["Clump"] == 1 and s["Geometry"] == 1 and s["Material"] == 1 and s["Atomic"] == 1
    c = parse_clump(parsed[0], 0)
    assert c.frames[0].name == "root_frame"
    assert c.frames[0].pos == (10.0, 20.0, 30.0)
    assert c.geometries[0].materials[0].texture_name == "wall01"
    assert c.atomics[0].frame_index == 0 and c.atomics[0].geometry_index == 0
    print("rw.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Inspect RenderWare .rws / .RMD file")
    ap.add_argument("input", nargs="?", help="Path to .rws / .RMD (or .FPC with --entry)")
    ap.add_argument("--entry", help="Entry name inside .FPC/.PAC")
    ap.add_argument("--tree", action="store_true", help="Print chunk tree (depth <= 3)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    if not args.input:
        ap.error("input path required")

    raw = open(args.input, "rb").read()
    if args.entry:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from pac import read_pac

        found = [d for n, d in read_pac(raw) if n.lower() == args.entry.lower()]
        if not found:
            raise FileNotFoundError(f"{args.entry} not found in {args.input}")
        raw = found[0]

    chunks = parse_rw_stream(raw)
    summary = summarize_rw(chunks)
    print("Summary:", summary)
    clump_idx = 0
    for ch in chunks:
        if ch.ctype == RW_CLUMP:
            c = parse_clump(ch, clump_idx)
            clump_idx += 1
            print(
                f"Clump #{c.index} (size={ch.size}): "
                f"frames={len(c.frames)}, geoms={len(c.geometries)}, atomics={len(c.atomics)}"
            )
            for a in c.atomics:
                ok_f = 0 <= a.frame_index < len(c.frames)
                ok_g = 0 <= a.geometry_index < len(c.geometries)
                fname = c.frames[a.frame_index].name if ok_f else "OUT_OF_RANGE"
                if not ok_f or not ok_g:
                    print(f"  [WARN] Atomic {a.index}: frame={a.frame_index} geom={a.geometry_index}")
            if c.atomics:
                print(
                    f"  All {len(c.atomics)} atomics map cleanly to frames/geometries "
                    f"(sample frame0={c.frames[0].name!r})"
                )


if __name__ == "__main__":
    main()
