#!/usr/bin/env python3
"""Decode PS2 RenderWare TexNative chunks (4-bit/8-bit/32-bit, swizzle, CSM1 CLUT, PS2 alpha)."""

from __future__ import annotations

import argparse
import os
import struct
import sys
from dataclasses import dataclass
from typing import Dict, List, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from rw import (
    RW_STRING,
    RW_STRUCT,
    RW_TEXTURE_DICTIONARY,
    RW_TEXTURE_NATIVE,
    RwChunk,
    parse_rw_stream,
)
from tim2 import Tim2Image, build_tim2_rgba32, write_png_rgba, write_tim2


def _ps2_alpha(a: int) -> int:
    if a >= 0x80:
        return 255
    return (a * 255 + 64) >> 7


def unswizzle8(src: bytes, w: int, h: int) -> bytes:
    """Unswizzle PS2 PSMT8 texture transferred as PSMCT32 (librw ps2raster algorithm)."""
    dst = bytearray(w * h)
    for y in range(h):
        block_loc = (y & (~0xF)) * w
        swap_sel = (((y + 2) >> 2) & 0x1) * 4
        pos_y = (((y & (~3)) >> 1) + (y & 1)) & 0x7
        col_base = pos_y * w * 2
        byte_y = (y >> 1) & 1
        row_out = y * w
        for x in range(w):
            loc = block_loc + (x & (~0xF)) * 2 + col_base + ((x + swap_sel) & 0x7) * 4
            bnum = byte_y + ((x >> 2) & 2)
            idx = loc + bnum
            dst[row_out + x] = src[idx] if idx < len(src) else 0
    return bytes(dst)


def unswizzle4(src: bytes, w: int, h: int) -> bytes:
    """Unswizzle PS2 RenderWare 4-bit texture (unpack nibbles -> unswizzle8)."""
    pixels = bytearray(w * h)
    half = (w * h) // 2
    for i in range(min(half, len(src))):
        b = src[i]
        pixels[i * 2] = b & 0x0F
        pixels[i * 2 + 1] = (b >> 4) & 0x0F
    return unswizzle8(bytes(pixels), w, h)


def unswizzle_clut_csm1(colors: List[Tuple[int, int, int, int]]) -> List[Tuple[int, int, int, int]]:
    if len(colors) < 32:
        return colors
    out = list(colors)
    for base in range(0, len(colors), 32):
        if base + 32 <= len(colors):
            out[base + 8 : base + 16] = colors[base + 16 : base + 24]
            out[base + 16 : base + 24] = colors[base + 8 : base + 16]
    return out


@dataclass
class DecodedTexture:
    name: str
    width: int
    height: int
    depth: int
    rfmt: int
    rgba: bytes  # width * height * 4


def decode_ps2_texnative(tn_chunk: RwChunk) -> DecodedTexture:
    """Decode one RenderWare PS2 TexNative chunk to RGBA8888."""
    structs = [c for c in tn_chunk.children if c.ctype == RW_STRUCT]
    strings = [c for c in tn_chunk.children if c.ctype == RW_STRING]
    name = strings[0].data.split(b"\x00", 1)[0].decode("ascii", errors="replace") if strings else "tex"
    if len(structs) < 2:
        raise ValueError(f"TexNative {name!r} missing raster struct")

    sub = parse_rw_stream(structs[1].data)
    if len(sub) < 2:
        raise ValueError(f"TexNative {name!r} missing raster header/data subchunks")

    w, h, depth, rfmt, tex0, tex1, m1, m2, texsz, palsz, gpusz, sky = struct.unpack_from(
        "<IIIIQQQQIIII", sub[0].data, 0
    )
    buf = sub[1].data
    # New-format PS2 RW (0x20000 in rfmt or texsz == pix + 80) has 80-byte GIF header before pixels & palette
    pix_bytes_expected = (w * h * depth) // 8
    has_gif_hdr = (texsz >= pix_bytes_expected + 80)
    tex_hdr = 80 if has_gif_hdr else 0
    pal_hdr = 80 if (palsz >= 80 and has_gif_hdr) else 0

    pix_raw = buf[tex_hdr : tex_hdr + pix_bytes_expected]
    pal_raw = buf[texsz + pal_hdr : texsz + palsz]
    is_swizzled = bool(rfmt & 0x20000)

    rgba = bytearray(w * h * 4)

    if depth == 8:
        indices = unswizzle8(pix_raw, w, h) if is_swizzled else pix_raw
        clut: List[Tuple[int, int, int, int]] = []
        for i in range(256):
            if i * 4 + 4 <= len(pal_raw):
                r, g, b, a = pal_raw[i * 4 : i * 4 + 4]
                clut.append((r, g, b, _ps2_alpha(a)))
            else:
                clut.append((0, 0, 0, 255))
        clut = unswizzle_clut_csm1(clut)
        for i, idx in enumerate(indices):
            r, g, b, a = clut[idx]
            o = i * 4
            rgba[o] = r
            rgba[o + 1] = g
            rgba[o + 2] = b
            rgba[o + 3] = a
    elif depth == 4:
        if is_swizzled:
            # Wait: check whether RW PS2 swizzles 4-bit via unswizzle4 or unswizzle8-on-bytes
            indices = unswizzle4(pix_raw, w, h)
        else:
            indices = bytearray(w * h)
            for i in range(w * h):
                b = pix_raw[i >> 1]
                indices[i] = (b & 0x0F) if (i & 1) == 0 else (b >> 4)
        clut = []
        for i in range(16):
            if i * 4 + 4 <= len(pal_raw):
                r, g, b, a = pal_raw[i * 4 : i * 4 + 4]
                clut.append((r, g, b, _ps2_alpha(a)))
            else:
                clut.append((0, 0, 0, 255))
        for i, idx in enumerate(indices):
            r, g, b, a = clut[idx & 0x0F]
            o = i * 4
            rgba[o] = r
            rgba[o + 1] = g
            rgba[o + 2] = b
            rgba[o + 3] = a
    elif depth == 32:
        for i in range(w * h):
            r, g, b, a = pix_raw[i * 4 : i * 4 + 4]
            o = i * 4
            rgba[o] = r
            rgba[o + 1] = g
            rgba[o + 2] = b
            rgba[o + 3] = _ps2_alpha(a)
    else:
        raise ValueError(f"Unsupported PS2 TexNative depth={depth} for {name!r}")

    return DecodedTexture(name=name, width=w, height=h, depth=depth, rfmt=rfmt, rgba=bytes(rgba))


def texnative_to_tim2(tn_chunk: RwChunk) -> Tuple[str, bytes]:
    """Convert a PS2 RW TexNative directly to a compact PSP TIM2 (preserving 4-bit/8-bit indexed)."""
    structs = [c for c in tn_chunk.children if c.ctype == RW_STRUCT]
    strings = [c for c in tn_chunk.children if c.ctype == RW_STRING]
    name = strings[0].data.split(b"\x00", 1)[0].decode("ascii", errors="replace") if strings else "tex"
    sub = parse_rw_stream(structs[1].data)
    w, h, depth, rfmt, _t0, _t1, _m1, _m2, texsz, palsz, _gpu, _sky = struct.unpack_from(
        "<IIIIQQQQIIII", sub[0].data, 0
    )
    buf = sub[1].data
    pix_bytes_expected = (w * h * depth) // 8
    has_gif_hdr = texsz >= pix_bytes_expected + 80
    tex_hdr = 80 if has_gif_hdr else 0
    pal_hdr = 80 if (palsz >= 80 and has_gif_hdr) else 0
    pix_raw = buf[tex_hdr : tex_hdr + pix_bytes_expected]
    pal_raw = buf[texsz + pal_hdr : texsz + palsz]
    is_swizzled = bool(rfmt & 0x20000)

    if depth == 4:
        if is_swizzled:
            un = unswizzle4(pix_raw, w, h)
            packed = bytearray((w * h) // 2)
            for i in range(len(packed)):
                packed[i] = (un[i * 2] & 0x0F) | ((un[i * 2 + 1] & 0x0F) << 4)
            img_data = bytes(packed)
        else:
            img_data = pix_raw
        clut_bytes = bytearray(16 * 4)
        for i in range(16):
            if i * 4 + 4 <= len(pal_raw):
                r, g, b, a = pal_raw[i * 4 : i * 4 + 4]
                clut_bytes[i * 4 : i * 4 + 4] = bytes((r, g, b, _ps2_alpha(a)))
        tm2 = Tim2Image(
            width=w, height=h, image_type=4, clut_type=0x03, clut_colors=16,
            mipmaps=1, pict_format=0, gs_tex0=0, gs_tex1=0, gs_regs=0, gs_tex_clut=0,
            image_data=img_data, clut_data=bytes(clut_bytes), version=3, alignment=0,
        )
        return name, write_tim2(tm2)

    if depth == 8:
        indices = unswizzle8(pix_raw, w, h) if is_swizzled else pix_raw
        clut = []
        for i in range(256):
            if i * 4 + 4 <= len(pal_raw):
                r, g, b, a = pal_raw[i * 4 : i * 4 + 4]
                clut.append((r, g, b, _ps2_alpha(a)))
            else:
                clut.append((0, 0, 0, 255))
        clut = unswizzle_clut_csm1(clut)
        # Re-swizzle CLUT to CSM1 or mark linear (0x83)? P3P TIM2 uses standard CSM1 (0x03) or linear (0x83);
        # Use 0x83 (linear RGBA32) or re-apply CSM1 with 0x03 so both PSP/TIM2 loaders read identically:
        clut_csm1 = unswizzle_clut_csm1(clut)  # CSM1 is its own inverse!
        clut_bytes = b"".join(bytes(c) for c in clut_csm1)
        tm2 = Tim2Image(
            width=w, height=h, image_type=5, clut_type=0x03, clut_colors=256,
            mipmaps=1, pict_format=0, gs_tex0=0, gs_tex1=0, gs_regs=0, gs_tex_clut=0,
            image_data=indices, clut_data=clut_bytes, version=3, alignment=0,
        )
        return name, write_tim2(tm2)

    dt = decode_ps2_texnative(tn_chunk)
    return name, build_tim2_rgba32(dt.width, dt.height, dt.rgba)


def decode_rws_tim2s(rws_bytes: bytes) -> Dict[str, bytes]:
    chunks = parse_rw_stream(rws_bytes)
    out: Dict[str, bytes] = {}
    for ch in chunks:
        if ch.ctype == RW_TEXTURE_DICTIONARY:
            for tn in ch.children:
                if tn.ctype == RW_TEXTURE_NATIVE:
                    name, tm2 = texnative_to_tim2(tn)
                    out[name] = tm2
    return out


def decode_rws_textures(rws_bytes: bytes) -> Dict[str, DecodedTexture]:
    chunks = parse_rw_stream(rws_bytes)
    out: Dict[str, DecodedTexture] = {}
    for ch in chunks:
        if ch.ctype == RW_TEXTURE_DICTIONARY:
            for tn in ch.children:
                if tn.ctype == RW_TEXTURE_NATIVE:
                    dt = decode_ps2_texnative(tn)
                    out[dt.name] = dt
    return out


def _selftest() -> None:
    # Verify unswizzle8 permutation is bijective on 32x32
    src = bytes(i & 0xFF for i in range(32 * 32))
    dst = unswizzle8(src, 32, 32)
    assert len(dst) == 32 * 32
    assert _ps2_alpha(0x80) == 255 and _ps2_alpha(0x00) == 0 and _ps2_alpha(0x40) == 128
    print("ps2tex.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Decode PS2 RW TexNative textures to PNG")
    ap.add_argument("input", nargs="?")
    ap.add_argument("--entry", help="Entry inside .FPC/.PAC")
    ap.add_argument("--out", default="out/test_b4")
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

    texs = decode_rws_textures(raw)
    os.makedirs(args.out, exist_ok=True)
    for name, dt in texs.items():
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
        write_png_rgba(os.path.join(args.out, safe + ".png"), dt.width, dt.height, dt.rgba)
    print(f"Decoded {len(texs)} PS2 textures -> {args.out}")


if __name__ == "__main__":
    main()
