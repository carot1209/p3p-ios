#!/usr/bin/env python3
"""Convert Persona 3 FES .ENV (v4, 512B) and .CMR (v0, 112B/512B) to P3P formats (ENV v8 896B, CMR v2 592B)."""

from __future__ import annotations

import argparse
import os
import struct
import sys
from typing import Optional

ENV_MAGIC = 0x23456789
ENV_VER_FES = 0x00010004
ENV_VER_P3P = 0x00010008
ENV_SIZE_P3P = 896

CMR_MAGIC = 0x34567890
CMR_VER_FES = 0x00010000
CMR_VER_P3P = 0x00010002
CMR_SIZE_P3P = 592


def convert_env_v4_to_v8(fes_env: bytes, p3p_template: Optional[bytes] = None) -> bytes:
    """Upgrade FES ENV v4 (512B) to P3P ENV v8 (896B)."""
    if len(fes_env) < 512:
        raise ValueError(f"FES ENV too short: {len(fes_env)}")
    magic, ver = struct.unpack_from("<II", fes_env, 0)
    if magic != ENV_MAGIC:
        raise ValueError(f"Invalid ENV magic: 0x{magic:08X}")
    if ver == ENV_VER_P3P and len(fes_env) == ENV_SIZE_P3P:
        return fes_env

    out = bytearray(ENV_SIZE_P3P)
    if p3p_template and len(p3p_template) >= ENV_SIZE_P3P:
        out[:] = p3p_template[:ENV_SIZE_P3P]
    out[:512] = fes_env[:512]
    struct.pack_into("<I", out, 4, ENV_VER_P3P)
    return bytes(out)


def convert_cmr_to_v2(fes_cmr: bytes, p3p_template: Optional[bytes] = None) -> bytes:
    """Upgrade FES CMR (112B or 512B) to P3P CMR v2 (592B)."""
    if len(fes_cmr) < 112:
        raise ValueError(f"FES CMR too short: {len(fes_cmr)}")
    magic, ver = struct.unpack_from("<II", fes_cmr, 0)
    if magic != CMR_MAGIC:
        raise ValueError(f"Invalid CMR magic: 0x{magic:08X}")
    if ver == CMR_VER_P3P and len(fes_cmr) == CMR_SIZE_P3P:
        return fes_cmr

    out = bytearray(CMR_SIZE_P3P)
    if p3p_template and len(p3p_template) >= CMR_SIZE_P3P:
        out[:] = p3p_template[:CMR_SIZE_P3P]
    copy_len = min(len(fes_cmr), CMR_SIZE_P3P)
    out[:copy_len] = fes_cmr[:copy_len]
    struct.pack_into("<I", out, 4, CMR_VER_P3P)
    return bytes(out)


def _selftest() -> None:
    env_in = bytearray(512)
    struct.pack_into("<II", env_in, 0, ENV_MAGIC, ENV_VER_FES)
    env_out = convert_env_v4_to_v8(bytes(env_in))
    assert len(env_out) == ENV_SIZE_P3P
    assert struct.unpack_from("<II", env_out, 0) == (ENV_MAGIC, ENV_VER_P3P)

    cmr_in = bytearray(112)
    struct.pack_into("<II", cmr_in, 0, CMR_MAGIC, CMR_VER_FES)
    cmr_out = convert_cmr_to_v2(bytes(cmr_in))
    assert len(cmr_out) == CMR_SIZE_P3P
    assert struct.unpack_from("<II", cmr_out, 0) == (CMR_MAGIC, CMR_VER_P3P)
    print("env_cmr.py selftest: OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print("Usage: python env_cmr.py --selftest")
