#!/usr/bin/env python3
"""Generate docs/fes3d/map_table.md mapping FES-only 3D field groups to P3P field2d screens."""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Dict, List, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from pac import read_pac


# Verified location metadata from FES .bf/.bmd labels & dialogue (step A3)
KNOWN_GROUPS: Dict[str, Tuple[str, str, str]] = {
    # group: (name, p3p_2d_match, notes)
    "F000": ("Không rõ (khung/trống)", "—", "1 PAC, 2 FPC, không có thoại/label"),
    "F001": ("Không rõ (map nhỏ/event)", "—", "Chỉ có nhãn `msg01`"),
    "F004": (
        "Ký túc xá Iwatodai (The Answer)",
        "Không có ở P3P (khung giống b07_xx)",
        "Có `entrance_to_velvetroom`, `entrance_to_dungeon`, cửa niêm phong True Key. Đính chính mục 2.4: ký túc xá The Journey là F007.",
    ),
    "F005": (
        "Paulownia Mall (The Answer)",
        "Không có ở P3P (khung giống b08_xx)",
        "Có `velvet_room`, `return_to_dormitory`, `coffee_shop`, `cd_shop`",
    ),
    "F006": (
        "Trường Gekkoukan",
        "b06_01..b06_26",
        "Lớp học, hành lang, câu lạc bộ (`student_council`, `photograph_club`, `orchestra`, `art_club`, `track_and_field`)",
    ),
    "F007": (
        "Ký túc xá Iwatodai (The Journey)",
        "b07_01..b07_22",
        "Phòng nhân vật chính (`gointo_myroom`, `bed_in`, `check_desk`), phòng các thành viên SEES (`room_sanada`, `room_junpei`, `room_yukari`...)",
    ),
    "F008": (
        "Paulownia Mall / Club Escapade / Đồn cảnh sát",
        "b08_01..b08_18",
        "Chagall Cafe, Be Blue V, Police Box, Mandragora, Antique Shop, Aohige Pharmacy, Power Records, Game Parade, hẻm sau (`goto_alley`)",
    ),
    "F009": (
        "Iwatodai Strip Mall",
        "b09_01..b09_09",
        "Hiệu sách Bookworms, Wild Duck Burger, Hagakure Ramen, Wakatsu, Octopia, bãi đất trống",
    ),
    "F010": (
        "Port Island Station / Station Outskirts",
        "b10_01..b10_02",
        "Rạp chiếu phim, sảnh ga, quầy bán hàng (`movie_theater`, `mahjong_room`, `out_station`)",
    ),
    "F012": (
        "Đền Naganaki (Naganaki Shrine)",
        "b12_01",
        "`boot_shrine_event`, `money_offering`, `fortune_slip`, `holy_tree`",
    ),
    "F013": (
        "Ga Iwatodai / Tuyến tới trường [CẦN KIỂM chi tiết map con]",
        "b13_01..b13_02",
        "Có thoại chuyển trường tới Gekkoukan High School",
    ),
    "F014": (
        "Nhà trọ Kyoto (Kyoto Inn)",
        "b14_01..b14_16",
        "`f014_kyoto_mini_game_*`, `dunge_kyoto_to2f`, thoại mặc áo choàng tắm / đi thăm đền",
    ),
    "F015": (
        "Khu vực sự kiện / Yakushima [CẦN KIỂM chi tiết map con]",
        "b15_01..b15_29",
        "Chỉ có nhãn `msg01`/`npc_00`; khớp dải số `b15_xx` của P3P",
    ),
    "F016": (
        "Khu vực sự kiện [CẦN KIỂM chi tiết map con]",
        "b16_01..b16_05",
        "Chỉ có nhãn `msg01`/`npc_00`; khớp dải số `b16_xx` của P3P",
    ),
    "F020": ("Không rõ (map sự kiện / mở rộng)", "—", "19 PAC/FPC, chỉ có `msg01`"),
    "F028": ("Không rõ (map sự kiện / mở rộng)", "—", "1 PAC/FPC, chỉ có `msg01`"),
    "F039": (
        "Desert of Doors (The Answer)",
        "— (ngoài phạm vi)",
        "`return_to_dormitory`, `entrance_to_dungeon1..4`, `dungeon*_warp_*`",
    ),
    "F041": ("Abyss of Time — Khu 1 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F042": ("Abyss of Time — Khu 2 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F043": ("Abyss of Time — Khu 3 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F044": ("Abyss of Time — Khu 4 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F045": ("Abyss of Time — Khu 5 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F046": ("Abyss of Time — Khu 6 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F047": ("Abyss of Time — Khu 7 (The Answer)", "— (ngoài phạm vi)", "Thoại quay lại Desert of Doors"),
    "F071": ("Abyss of Time — Tầng boss 1 (The Answer)", "— (ngoài phạm vi)", "Thoại cảnh báo kẻ địch mạnh bên dưới"),
    "F072": ("Abyss of Time — Tầng boss 2 (The Answer)", "— (ngoài phạm vi)", "Thoại cảnh báo kẻ địch mạnh bên dưới"),
    "F073": ("Abyss of Time — Tầng boss 3 (The Answer)", "— (ngoài phạm vi)", "Thoại cảnh báo kẻ địch mạnh bên dưới"),
    "F074": ("Abyss of Time — Tầng boss 4 (The Answer)", "— (ngoài phạm vi)", "Thoại cảnh báo kẻ địch mạnh bên dưới"),
    "F075": ("Abyss of Time — Tầng boss cuối (The Answer)", "— (ngoài phạm vi)", "Thoại 'The last dead end is down there...'"),
    "F200": ("Sân chiến đấu (tương ứng F000/event) [CẦN KIỂM]", "—", "Chỉ có 1 FPC, không có PAC"),
    "F239": ("Sân chiến đấu — Desert of Doors (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F039"),
    "F241": ("Sân chiến đấu — Abyss of Time Khu 1 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F041"),
    "F242": ("Sân chiến đấu — Abyss of Time Khu 2 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F042"),
    "F243": ("Sân chiến đấu — Abyss of Time Khu 3 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F043"),
    "F244": ("Sân chiến đấu — Abyss of Time Khu 4 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F044"),
    "F245": ("Sân chiến đấu — Abyss of Time Khu 5 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F045"),
    "F257": ("Sân chiến đấu [CẦN KIỂM]", "—", "1 PAC, 1 FPC, không có thoại"),
    "F271": ("Sân chiến đấu — Boss Abyss 1 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F071"),
    "F272": ("Sân chiến đấu — Boss Abyss 2 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F072"),
    "F273": ("Sân chiến đấu — Boss Abyss 3 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F073"),
    "F274": ("Sân chiến đấu — Boss Abyss 4 (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F074"),
    "F275": ("Sân chiến đấu — Boss Abyss cuối (The Answer)", "— (ngoài phạm vi)", "Nhóm 2xx tương ứng F075"),
}


def scan_field_groups(pack_dir: str) -> Dict[str, dict]:
    groups: Dict[str, dict] = {}
    for fn in sorted(os.listdir(pack_dir)):
        m = re.match(r"^(F\d{3})_(\d{3})\.(PAC|FPC)$", fn, re.IGNORECASE)
        if not m:
            continue
        gid = m.group(1).upper()
        minor = m.group(2)
        ext = m.group(3).upper()
        sz = os.path.getsize(os.path.join(pack_dir, fn))
        g = groups.setdefault(gid, {"minors": set(), "pac": 0, "fpc": 0, "bytes": 0})
        g["minors"].add(minor)
        if ext == "PAC":
            g["pac"] += 1
        else:
            g["fpc"] += 1
        g["bytes"] += sz
    return groups


def scan_p3p_field2d(bg_dir: str) -> Dict[str, List[str]]:
    by_major: Dict[str, List[str]] = {}
    for fn in sorted(os.listdir(bg_dir)):
        m = re.match(r"^b(\d{2})_(\d{2})\.abin$", fn, re.IGNORECASE)
        if not m:
            continue
        maj = f"b{m.group(1)}"
        by_major.setdefault(maj, []).append(f"b{m.group(1)}_{m.group(2)}")
    return by_major


def build_markdown(fes_pack: str, p3p_pack: str, p3p_bg: str) -> str:
    fes_groups = scan_field_groups(fes_pack)
    p3p_groups = scan_field_groups(p3p_pack)
    p3p_2d = scan_p3p_field2d(p3p_bg)

    shared = sorted(g for g in fes_groups if g in p3p_groups)
    fes_only = sorted(g for g in fes_groups if g not in p3p_groups)

    lines: List[str] = []
    lines.append("# Bảng ánh xạ ID Map — FES 3D ↔ P3P 2D")
    lines.append("")
    lines.append("Sinh tự động bởi `tools/fes3d/build_map_table.py` (Bước A3).")
    lines.append("")
    lines.append(f"- Tổng nhóm map FES: **{len(fes_groups)}**")
    lines.append(f"- Nhóm có ở cả FES và P3P (cặp đối chiếu): **{len(shared)}** (`{', '.join(shared)}`)")
    lines.append(f"- Nhóm chỉ FES có (FES-only): **{len(fes_only)}**")
    lines.append("")
    lines.append("## Lưu ý quan trọng (đính chính mục 2.4 kế hoạch)")
    lines.append("")
    lines.append("- **`F004`** (7 map con) là ký túc xá Iwatodai bản **The Answer** (cửa chính niêm phong True Key, có cửa vào Velvet Room & Abyss of Time). Vẫn có thể dùng `F004_002` làm MVP kỹ thuật vì kích thước gọn và cấu trúc giống ký túc xá.")
    lines.append("- **`F007`** (18 map con) mới là ký túc xá Iwatodai bản **The Journey**, khớp trực tiếp với **`b07_01`–`b07_22`** của P3P.")
    lines.append("- Dải nhóm **`F006`–`F016`** của FES khớp trực tiếp mã số với màn 2D **`b06_xx`–`b16_xx`** trong `data/field2d/bg/` của P3P.")
    lines.append("")
    lines.append("## Bảng 42 nhóm map FES-only")
    lines.append("")
    lines.append("| ID FES | Tên địa điểm | Map con | PAC/FPC | Dung lượng | Màn 2D P3P tương ứng | Ghi chú |")
    lines.append("|---|---|---|---:|---:|---|---|")

    for g in fes_only:
        info = fes_groups[g]
        minors = sorted(info["minors"])
        if len(minors) <= 8:
            minor_str = ", ".join(minors)
        else:
            minor_str = f"{minors[0]}..{minors[-1]} ({len(minors)} map)"
        mb = info["bytes"] / (1024 * 1024)
        name, p3p_match, note = KNOWN_GROUPS.get(g, ("Không rõ", "—", ""))
        lines.append(
            f"| `{g}` | {name} | {minor_str} | {info['pac']}/{info['fpc']} | {mb:.1f} MB | {p3p_match} | {note} |"
        )

    lines.append("")
    lines.append("## Tóm tắt màn 2D trong P3P (`data/field2d/bg/*.abin`)")
    lines.append("")
    lines.append("| Nhóm 2D P3P | Số màn `.abin` | Phạm vi | Nhóm 3D FES tương ứng |")
    lines.append("|---|---:|---|---|")
    for maj, items in sorted(p3p_2d.items()):
        num = maj[1:]
        fes_id = f"F0{num}"
        fes_ref = f"`{fes_id}`" if fes_id in fes_groups else "—"
        lines.append(f"| `{maj}` | {len(items)} | `{items[0]}`..`{items[-1]}` | {fes_ref} |")

    lines.append("")
    return "\n".join(lines)


def _selftest() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, "fes")
        pp = os.path.join(td, "p3p")
        bg = os.path.join(td, "bg")
        os.makedirs(fp)
        os.makedirs(pp)
        os.makedirs(bg)
        for name in ("F004_002.PAC", "F004_002.FPC", "F007_001.PAC", "F021_000.PAC"):
            open(os.path.join(fp, name), "wb").write(b"\x00" * 1024)
        open(os.path.join(pp, "f021_000.pac"), "wb").write(b"\x00" * 1024)
        open(os.path.join(bg, "b07_01.abin"), "wb").write(b"\x00" * 128)
        md = build_markdown(fp, pp, bg)
        assert "`F004`" in md and "`F007`" in md and "`F021`" in md and "`b07`" in md
    print("build_map_table.py selftest: OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build FES-to-P3P map ID table")
    ap.add_argument("--fes-pack", default="data_fes/FIELD/PACK")
    ap.add_argument("--p3p-pack", default="data_p3p/data/field/pack")
    ap.add_argument("--p3p-bg", default="data_p3p/data/field2d/bg")
    ap.add_argument("--out", default="docs/fes3d/map_table.md")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        _selftest()
        return
    md = build_markdown(args.fes_pack, args.p3p_pack, args.p3p_bg)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"Wrote {args.out} ({len(md)} bytes)")


if __name__ == "__main__":
    main()
