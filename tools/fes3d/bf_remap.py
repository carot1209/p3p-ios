#!/usr/bin/env python3
"""
Remap Atlus FlowScript (.bf FLW0) OP_COMM IDs from Persona 3 FES to Persona 3 Portable.

Only modifies 2-byte s16 operands of OP_COMM (opcode 8) instructions inside FLW0
Section 2 (bytecode), stepping properly over 8-byte PUSHI/PUSHF (opcodes 0, 1)
so 32-bit immediate payloads are never mistaken for opcodes. Preserves every byte
offset, proc index, label index, jump target, and BMD message table intact.
"""
from __future__ import annotations

import struct
from typing import Dict, List, Set, Tuple

OP_PUSHI = 0
OP_PUSHF = 1
OP_COMM = 8

# Custom 0x60xx compatibility bank slots installed by patches/fes3d_f007.txt.
# Each entry maps to a dedicated exact-nargs bridge/stub in eboot.elf.
SHIM_MAP: Dict[int, int] = {
    0x0076: 0x6000,  # CALL_EVENT(0, sub, ev_id) [n=3] -> P3P 0x4000(sub, ev_id)
    0x0191: 0x6001,  # CALL_EVENT(0, 0, sub, ev_id) [n=4] -> P3P 0x4000(sub, ev_id)
    0x019E: 0x6002,  # PLAY_SE(se_id, a1, a2) [n=3] -> P3P SE helper
    0x0085: 0x6003,  # PARTY_ADD_CHK(char, mode) [n=2] -> P3P 0x0040(char)
    0x011A: 0x6004,  # ITEM_GET_CNT(item, delta) [n=2] -> P3P 0x5004(item)
    0x011B: 0x6005,  # ITEM_SET_CNT(cnt, item, delta) [n=3] -> P3P 0x5005(cnt, item)
    0x00D1: 0x6006,  # GET_MONEY() [n=0] -> P3P GetMoney()
    0x00D3: 0x6007,  # SPEND_MONEY(cost) [n=1] -> P3P SpendMoney(cost)
    0x00E0: 0x6008,  # TUUHAN_BUY_1(slot) [n=1] -> P3P TV item price/buy
    0x00E1: 0x6009,  # TUUHAN_DONE_1(a0) [n=1] -> P3P 0x3031
    0x0172: 0x600A,  # MIDNIGHT_CHK(flag) [n=1] -> ret 0
    0x014B: 0x600B,  # TUUHAN_DELIVERY_CHK(a0) [n=1] -> ret 0
    0x017D: 0x600C,  # SL_POINTS_CHK(0, sl) [n=2] -> ret 0
    0x01A8: 0x600D,  # SL_NOTES_CNT(sl) [n=1] -> ret 0
    0x01AA: 0x600E,  # ROOFTOP_PRELOAD(a0) [n=1] -> ret 1
    0x01AB: 0x600F,  # ROOFTOP_WAIT() [n=0] -> ret 1
    0x00DE: 0x6010,  # NET_SL_WAIT() [n=0] -> ret 1
    0x0144: 0x6011,  # ITEM_ADD_1(a0) [n=1] -> ret 1
    0x0145: 0x6012,  # ITEM_WAIT() [n=0] -> ret 1
    0x014C: 0x6013,  # TUUHAN_ITEM_ID() [n=0] -> ret 0
    0x014D: 0x6014,  # TUUHAN_END() [n=0] -> ret 1
    0x01D0: 0x6015,  # ARAGAKI_MEMENTO_CHK() [n=0] -> ret 0
    0x01D1: 0x6016,  # ARAGAKI_MEMENTO_OP(op, arg) [n=2] -> ret 0
    0x01D9: 0x6017,  # ARAGAKI_MEMENTO_WAIT() [n=0] -> ret 1
    0x01EB: 0x6018,  # CONSOLE_DECK_CHK(m, d, t) [n=3] -> ret 0
    0x0087: 0x6019,  # PAD_VIBRATION(4) [n=4] -> ret 1 (PS2 rumble removed on PSP)
    0x01A9: 0x600F,  # SL_NOTE_STEP() [n=0] -> ret 1
    # Command Room / Party legacy PS2 helpers (ns007_006 / check_status):
    0x0134: 0x600A,  # n=1 -> ret 0
    0x0135: 0x600A,  # n=1 -> ret 0
    0x0136: 0x600F,  # n=0 -> ret 1
    0x018A: 0x600A,  # n=1 -> ret 0
    0x00CC: 0x6016,  # n=2 -> ret 0
    0x014F: 0x601A,  # n=3 -> ret 0
    0x0150: 0x601A,  # n=3 -> ret 0
    0x0152: 0x601A,  # n=3 -> ret 0
    0x0153: 0x6016,  # n=2 -> ret 0
    0x0154: 0x601A,  # n=3 -> ret 0
    0x0155: 0x601A,  # n=3 -> ret 0
    0x0156: 0x6016,  # n=2 -> ret 0
}

# Verified 1-to-1 FES -> P3P OP_COMM ID mapping (all 96 entries match P3P eboot nargs).
DIRECT_MAP: Dict[int, int] = {
    0x0000: 0x0000,  # MSG(1)
    0x0001: 0x0001,  # MSG_WND_DSP(0)
    0x0002: 0x0002,  # MSG_WND_CLS(0)
    0x0003: 0x0003,  # SEL(1)
    0x0006: 0x0006,  # WAIT?(1)
    0x0007: 0x0007,  # BIT_CHK(1)
    0x0008: 0x0008,  # BIT_ON(1)
    0x0009: 0x0009,  # BIT_OFF(1)
    0x000A: 0x000A,  # RND(1)
    0x000C: 0x000C,  # WAIT(1)
    0x000D: 0x000D,  # FADEIN(1)
    0x000E: 0x000E,  # FADEOUT(2)
    0x0017: 0x0018,  # (2)
    0x0018: 0x0019,  # (1)
    0x0019: 0x001A,  # (1)
    0x001C: 0x001D,  # MSG_SET_VAR(3)
    0x0021: 0x4015,  # CALL_FIELD_3D(4)
    0x0026: 0x002D,  # MSG_KEY_WAIT(1)
    0x0028: 0x002C,  # SEL_DEFKEY(2)
    0x0077: 0x4003,  # GET_OUT_HERE(1)
    0x0079: 0x1000,  # FLD_OBJ(2)
    0x007A: 0x4002,  # WAIT_EVENT/NEXT_DAY(0)
    0x007B: 0x3004,  # COMMU_CALL(1)
    0x007C: 0x3005,  # COMMU_IS_STARTED(1)
    0x007E: 0x1002,  # CALL_NEXT_LEVEL(0)
    0x007F: 0x000F,  # FADE_SYNC(0)
    0x0080: 0x0030,  # GET_MONTH(0)
    0x0081: 0x0031,  # GET_DAY(0)
    0x0082: 0x0032,  # GET_DOW(0)
    0x0083: 0x0033,  # GET_TIME(0)
    0x0084: 0x0035,  # CHK_DATE_SPAN(4)
    0x0086: 0x0041,  # PARTY_OUT(1)
    0x0088: 0x003D,  # PAD_VIB_STOP(0) -> NOP(0)
    0x0089: 0x1003,  # (5)
    0x008A: 0x1004,  # (0)
    0x0091: 0x004D,  # SHAKE(2)
    0x0092: 0x004E,  # SHAKE_STOP(0)
    0x0093: 0x0049,  # (0)
    0x0094: 0x4011,  # EYECATCH(1)
    0x00A6: 0x4012,  # EYECATCH_WAIT(0)
    0x00B6: 0x0064,  # (7)
    0x00B7: 0x0065,  # (1)
    0x00B9: 0x1032,  # (2)
    0x00C1: 0x5009,  # (1)
    0x00C2: 0x500A,  # (1)
    0x00C9: 0x5015,  # (1)
    0x00CA: 0x5016,  # (2)
    0x00D4: 0x0042,  # (1)
    0x00D5: 0x0041,  # (1)
    0x00D6: 0x4016,  # (0)
    0x00D7: 0x1005,  # FLD_CAM_INIT(0)
    0x00D8: 0x1006,  # (2)
    0x00DA: 0x3006,  # COMMU_GET_RANK(1)
    0x00DB: 0x3010,  # COMMU_IS_BROKEN(1)
    0x00DC: 0x3011,  # COMMU_IS_REVERSE(1)
    0x00DD: 0x3017,  # COMMU_RANK_UP(1)
    0x00DF: 0x3025,  # TV_CHECK(0)
    0x00EA: 0x300C,  # (2)
    0x0114: 0x002E,  # (1)
    0x0115: 0x002F,  # (2)
    0x0117: 0x500B,  # (1)
    0x011D: 0x3017,  # (1)
    0x0124: 0x3014,  # COMMU_ADD_POINTS(1)
    0x0125: 0x300F,  # COMMU_IS_READY(1)
    0x0127: 0x3004,  # (1)
    0x0128: 0x4005,  # (2)
    0x0129: 0x003D,  # (0)
    0x012A: 0x003D,  # (0)
    0x0137: 0x1019,  # (1)
    0x0138: 0x101A,  # (2)
    0x0139: 0x101B,  # (2)
    0x013A: 0x101C,  # (2)
    0x014E: 0x1047,  # (1)
    0x0151: 0x104A,  # (1)
    0x0165: 0x1023,  # (2)
    0x0166: 0x1024,  # (2)
    0x0168: 0x001E,  # (2)
    0x0171: 0x5014,  # (1)
    0x0173: 0x1028,  # (1)
    0x0178: 0x3033,  # (0)
    0x0179: 0x3034,  # (1)
    0x0183: 0x0020,  # (2)
    0x0185: 0x102E,  # (1)
    0x0186: 0x0023,  # (1)
    0x018B: 0x1031,  # (1)
    0x018F: 0x4008,  # SAVE_MENU(0)
    0x0190: 0x003D,  # SAVE_WAIT(0) -> NOP(0)
    0x01A6: 0x0053,  # (1)
    0x01C2: 0x004B,  # (0)
    0x01C3: 0x004C,  # (0)
    0x01D5: 0x103A,  # (1)
    0x01D6: 0x103B,  # (1)
    0x01E2: 0x103E,  # (0)
    0x01E3: 0x103F,  # (1)
    0x01E6: 0x1050,  # (0)
    0x01E9: 0x1046,  # (0)
}

F007_COMM_MAP: Dict[int, int] = {**DIRECT_MAP, **SHIM_MAP}


def _find_flw0_code_section(bf_bytes: bytes) -> Tuple[int, int]:
    """Return (code_offset, code_insn_count) of FLW0 Section 2."""
    if len(bf_bytes) < 0x30 or bf_bytes[8:12] != b"FLW0":
        raise ValueError("Not a valid FLW0 .bf file")
    sec_cnt = struct.unpack_from("<I", bf_bytes, 0x10)[0]
    for s in range(sec_cnt):
        t, esz, cnt, off = struct.unpack_from("<IIII", bf_bytes, 0x20 + s * 16)
        if t == 2:
            if esz != 4 or off + cnt * 4 > len(bf_bytes):
                raise ValueError(f"Invalid FLW0 code section: esz={esz} cnt={cnt} off={off}")
            return off, cnt
    raise ValueError("FLW0 code section (type 2) not found")


def scan_bf_comms(bf_bytes: bytes) -> Set[int]:
    """Return all unique OP_COMM IDs (u16) present in FLW0 bytecode."""
    off, cnt = _find_flw0_code_section(bf_bytes)
    seen: Set[int] = set()
    k = 0
    while k < cnt:
        op, arg = struct.unpack_from("<Hh", bf_bytes, off + k * 4)
        if op in (OP_PUSHI, OP_PUSHF):
            k += 2
            continue
        if op == OP_COMM:
            seen.add(arg & 0xFFFF)
        k += 1
    return seen


def remap_bf_comms(bf_bytes: bytes, comm_map: Dict[int, int] = F007_COMM_MAP) -> bytes:
    """Rewrite all OP_COMM operands in bf_bytes according to comm_map.

    Raises ValueError if any OP_COMM ID in the bytecode is not in comm_map.
    """
    off, cnt = _find_flw0_code_section(bf_bytes)
    buf = bytearray(bf_bytes)
    unmapped: Set[int] = set()
    k = 0
    while k < cnt:
        op, arg = struct.unpack_from("<Hh", buf, off + k * 4)
        if op in (OP_PUSHI, OP_PUSHF):
            k += 2
            continue
        if op == OP_COMM:
            cid = arg & 0xFFFF
            if cid not in comm_map:
                unmapped.add(cid)
            else:
                new_cid = comm_map[cid] & 0xFFFF
                struct.pack_into("<H", buf, off + k * 4 + 2, new_cid)
        k += 1
    if unmapped:
        raise ValueError("Unmapped FES COMM IDs: " + ", ".join(f"0x{c:04x}" for c in sorted(unmapped)))
    return bytes(buf)


def _selftest() -> None:
    # Synthetic FLW0 header with 1 code section (5 insns):
    # [0] OP_PUSHF (op=1), payload slot [1] looks like OP_COMM(8) with bogus ID 0x1234!
    # [2] OP_COMM 0x0076 -> 0x6000
    # [3] OP_COMM 0x00d7 -> 0x1005
    # [4] END (op=9)
    insns = [
        (OP_PUSHF, 0),
        (OP_COMM, 0x1234),  # 32-bit payload of PUSHF — MUST NOT be rewritten or flagged!
        (OP_COMM, 0x0076),
        (OP_COMM, 0x00D7),
        (9, 0),
    ]
    code_off = 0x40
    hdr = bytearray(code_off)
    hdr[8:12] = b"FLW0"
    struct.pack_into("<I", hdr, 0x10, 1)  # sec_cnt = 1
    struct.pack_into("<IIII", hdr, 0x20, 2, 4, len(insns), code_off)
    body = b"".join(struct.pack("<HH", o, a) for o, a in insns)
    raw = bytes(hdr) + body

    assert scan_bf_comms(raw) == {0x0076, 0x00D7}, f"unexpected scan: {scan_bf_comms(raw)}"
    out = remap_bf_comms(raw)
    assert out[code_off + 4 : code_off + 8] == struct.pack("<HH", OP_COMM, 0x1234), "PUSHF payload modified!"
    assert struct.unpack_from("<HH", out, code_off + 8) == (OP_COMM, 0x6000)
    assert struct.unpack_from("<HH", out, code_off + 12) == (OP_COMM, 0x1005)

    # Unmapped COMM check
    bad = raw + struct.pack("<HH", OP_COMM, 0x01FF)
    struct.pack_into("<I", bad := bytearray(bad), 0x28, len(insns) + 1)
    try:
        remap_bf_comms(bytes(bad))
    except ValueError as e:
        assert "0x01ff" in str(e)
    else:
        raise AssertionError("Expected ValueError for unmapped COMM 0x01ff")
    print(f"bf_remap.py selftest: OK ({len(F007_COMM_MAP)} entries in F007_COMM_MAP)")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        _selftest()
    else:
        _selftest()
