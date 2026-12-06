#!/usr/bin/env python3
"""TIM2 (.tm2) reader/writer + pure-Python PNG encoder for PSP/PS2 textures."""

from __future__ import annotations

import struct
import sys
import zlib
from dataclasses import dataclass
from typing import List, Tuple


def write_png_rgba(path: str, width: int, height: int, rgba: bytes) -> None:
    """Write an RGBA8888 buffer to PNG using only Python stdlib (zlib)."""
    assert len(rgba) == width * height * 4

    def png_chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw_rows = bytearray()
    stride = width * 4
    for y in range(height):
        raw_rows.append(0)  # filter type 0 (None)
        raw_rows.extend(rgba[y * stride : (y + 1) * stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), 6)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(png_chunk(b"IHDR", ihdr))
        f.write(png_chunk(b"IDAT", idat))
        f.write(png_chunk(b"IEND", b""))


@dataclass
class Tim2Image:
    width: int
    height: int
    image_type: int  # 1=RGB16, 2=RGB24, 3=RGBA32, 4=IDTEX4, 5=IDTEX8
    clut_type: int
    clut_colors: int
    mipmaps: int
    pict_format: int
    gs_tex0: int
    gs_tex1: int
    gs_regs: int
    gs_tex_clut: int
    image_data: bytes
    clut_data: bytes
    user_data: bytes = b""
    version: int = 3
    alignment: int = 0  # 0=16B, 1=128B


def _unswizzle_csm1_clut(clut_rgba: List[Tuple[int, int, int, int]]) -> List[Tuple[int, int, int, int]]:
    """Reorder 256-entry PS2/TIM2 CSM1 CLUT (swaps blocks of 8 inside each 32 entries)."""
    if len(clut_rgba) < 32:
        return clut_rgba
    out = list(clut_rgba)
    for base in range(0, len(clut_rgba), 32):
        if base + 32 <= len(clut_rgba):
            out[base + 8 : base + 16] = clut_rgba[base + 16 : base + 24]
            out[base + 16 : base + 24] = clut_rgba[base + 8 : base + 16]
    return out


def _decode_clut(clut_data: bytes, clut_type: int, clut_colors: int) -> List[Tuple[int, int, int, int]]:
    fmt = clut_type & 0x07
    linear = bool(clut_type & 0x80)
    colors: List[Tuple[int, int, int, int]] = []
    if fmt == 3:  # RGBA32
        for i in range(clut_colors):
            r, g, b, a = clut_data[i * 4 : i * 4 + 4]
            colors.append((r, g, b, a))
    elif fmt == 2:  # RGB24
        for i in range(clut_colors):
            r, g, b = clut_data[i * 3 : i * 3 + 3]
            colors.append((r, g, b, 255))
    elif fmt == 1:  # RGBA5551 (ABGR1555)
        for i in range(clut_colors):
            v = struct.unpack_from("<H", clut_data, i * 2)[0]
            r = ((v >> 0) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x1F) * 255 // 31
            b = ((v >> 10) & 0x1F) * 255 // 31
            a = 255 if (v & 0x8000) else 0
            colors.append((r, g, b, a))
    else:
        raise ValueError(f"Unsupported TIM2 CLUT format: {clut_type:#x}")
    if not linear and clut_colors == 256:
        colors = _unswizzle_csm1_clut(colors)
    return colors


def parse_tim2(data: bytes) -> Tim2Image:
    if len(data) < 64 or data[:4] != b"TIM2":
        raise ValueError(f"Invalid TIM2 header: {data[:4]!r}")
    version = data[4]
    alignment = data[5]
    pics = struct.unpack_from("<H", data, 6)[0]
    if pics < 1:
        raise ValueError("TIM2 contains 0 pictures")

    pic_off = 128 if alignment == 1 else 16
    (
        total_size,
        clut_size,
        image_size,
        header_size,
        clut_colors,
        pict_format,
        mipmaps,
        clut_type,
        image_type,
        width,
        height,
        gs_tex0,
        gs_tex1,
        gs_regs,
        gs_tex_clut,
    ) = struct.unpack_from("<IIIHHBBBBHHQQII", data, pic_off)

    user_data = data[pic_off + 48 : pic_off + header_size]
    img_start = pic_off + header_size
    img_end = img_start + image_size
    clut_end = img_end + clut_size
    return Tim2Image(
        width=width,
        height=height,
        image_type=image_type,
        clut_type=clut_type,
        clut_colors=clut_colors,
        mipmaps=mipmaps,
        pict_format=pict_format,
        gs_tex0=gs_tex0,
        gs_tex1=gs_tex1,
        gs_regs=gs_regs,
        gs_tex_clut=gs_tex_clut,
        image_data=data[img_start:img_end],
        clut_data=data[img_end:clut_end],
        user_data=user_data,
        version=version,
        alignment=alignment,
    )


def write_tim2(img: Tim2Image) -> bytes:
    """Serialize Tim2Image back to exact TIM2 binary format."""
    pic_off = 128 if img.alignment == 1 else 16
    file_hdr = bytearray(pic_off)
    file_hdr[0:4] = b"TIM2"
    file_hdr[4] = img.version
    file_hdr[5] = img.alignment
    struct.pack_into("<H", file_hdr, 6, 1)

    header_size = 48 + len(img.user_data)
    image_size = len(img.image_data)
    clut_size = len(img.clut_data)
    total_size = header_size + image_size + clut_size

    pic_hdr = struct.pack(
        "<IIIHHBBBBHHQQII",
        total_size,
        clut_size,
        image_size,
        header_size,
        img.clut_colors,
        img.pict_format,
        img.mipmaps,
        img.clut_type,
        img.image_type,
        img.width,
        img.height,
        img.gs_tex0,
        img.gs_tex1,
        img.gs_regs,
        img.gs_tex_clut,
    )
    return bytes(file_hdr) + pic_hdr + img.user_data + img.image_data + img.clut_data


def build_tim2_rgba32(width: int, height: int, rgba: bytes) -> bytes:
    """Create a standard linear RGBA32 TIM2 (image_type=3) for PSP GMO embedding."""
    assert len(rgba) == width * height * 4
    img = Tim2Image(
        width=width,
        height=height,
        image_type=3,
        clut_type=0,
        clut_colors=0,
        mipmaps=1,
        pict_format=0,
        gs_tex0=0,
        gs_tex1=0,
        gs_regs=0,
        gs_tex_clut=0,
        image_data=rgba,
        clut_data=b"",
        version=4,
        alignment=0,
    )
    return write_tim2(img)


def decode_tim2_rgba(img: Tim2Image) -> bytes:
    """Decode TIM2 image pixels to RGBA8888 bytes."""
    w, h = img.width, img.height
    out = bytearray(w * h * 4)
    it = img.image_type
    if it == 3:  # RGBA32
        return img.image_data[: w * h * 4]
    if it == 2:  # RGB24
        for i in range(w * h):
            out[i * 4 : i * 4 + 3] = img.image_data[i * 3 : i * 3 + 3]
            out[i * 4 + 3] = 255
        return bytes(out)
    if it == 1:  # RGBA5551
        for i in range(w * h):
            v = struct.unpack_from("<H", img.image_data, i * 2)[0]
            out[i * 4 + 0] = ((v >> 0) & 0x1F) * 255 // 31
            out[i * 4 + 1] = ((v >> 5) & 0x1F) * 255 // 31
            out[i * 4 + 2] = ((v >> 10) & 0x1F) * 255 // 31
            out[i * 4 + 3] = 255 if (v & 0x8000) else 0
        return bytes(out)
    if it == 4:  # 4-bit indexed (low nibble first)
        clut = _decode_clut(img.clut_data, img.clut_type, img.clut_colors)
        n_pix = w * h
        for i in range(n_pix):
            b = img.image_data[i >> 1]
            idx = (b & 0x0F) if (i & 1) == 0 else (b >> 4)
            r, g, b_, a = clut[idx] if idx < len(clut) else (255, 0, 255, 255)
            out[i * 4 : i * 4 + 4] = bytes((r, g, b_, a))
        return bytes(out)
    if it == 5:  # 8-bit indexed
        clut = _decode_clut(img.clut_data, img.clut_type, img.clut_colors)
        for i in range(w * h):
            idx = img.image_data[i]
            r, g, b_, a = clut[idx] if idx < len(clut) else (255, 0, 255, 255)
            out[i * 4 : i * 4 + 4] = bytes((r, g, b_, a))
        return bytes(out)
    raise ValueError(f"Unsupported TIM2 image_type: {it}")


def _selftest() -> None:
    rgba = bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 128])
    blob = build_tim2_rgba32(2, 2, rgba)
    parsed = parse_tim2(blob)
    assert write_tim2(parsed) == blob
    assert decode_tim2_rgba(parsed) == rgba
    print("tim2.py selftest: OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print("Usage: python tim2.py --selftest")
