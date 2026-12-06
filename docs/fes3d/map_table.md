# Bảng ánh xạ ID Map — FES 3D ↔ P3P 2D

Sinh tự động bởi `tools/fes3d/build_map_table.py` (Bước A3).

- Tổng nhóm map FES: **83**
- Nhóm có ở cả FES và P3P (cặp đối chiếu): **41** (`F021, F022, F023, F024, F025, F026, F027, F031, F032, F033, F034, F035, F037, F051, F052, F053, F054, F055, F056, F221, F222, F223, F224, F225, F226, F227, F228, F230, F231, F232, F234, F235, F236, F237, F238, F251, F252, F253, F254, F255, F256`)
- Nhóm chỉ FES có (FES-only): **42**

## Lưu ý quan trọng (đính chính mục 2.4 kế hoạch)

- **`F004`** (7 map con) là ký túc xá Iwatodai bản **The Answer** (cửa chính niêm phong True Key, có cửa vào Velvet Room & Abyss of Time). Vẫn có thể dùng `F004_002` làm MVP kỹ thuật vì kích thước gọn và cấu trúc giống ký túc xá.
- **`F007`** (18 map con) mới là ký túc xá Iwatodai bản **The Journey**, khớp trực tiếp với **`b07_01`–`b07_22`** của P3P.
- Dải nhóm **`F006`–`F016`** của FES khớp trực tiếp mã số với màn 2D **`b06_xx`–`b16_xx`** trong `data/field2d/bg/` của P3P.

## Bảng 42 nhóm map FES-only

| ID FES | Tên địa điểm | Map con | PAC/FPC | Dung lượng | Màn 2D P3P tương ứng | Ghi chú |
|---|---|---|---:|---:|---|---|
| `F000` | Không rõ (khung/trống) | 000, 002 | 1/2 | 0.0 MB | — | 1 PAC, 2 FPC, không có thoại/label |
| `F001` | Không rõ (map nhỏ/event) | 000, 001 | 1/2 | 1.9 MB | — | Chỉ có nhãn `msg01` |
| `F004` | Ký túc xá Iwatodai (The Answer) | 002, 003, 004, 005, 006, 007, 010 | 7/7 | 10.4 MB | Không có ở P3P (khung giống b07_xx) | Có `entrance_to_velvetroom`, `entrance_to_dungeon`, cửa niêm phong True Key. Đính chính mục 2.4: ký túc xá The Journey là F007. |
| `F005` | Paulownia Mall (The Answer) | 001, 002, 003 | 3/3 | 4.5 MB | Không có ở P3P (khung giống b08_xx) | Có `velvet_room`, `return_to_dormitory`, `coffee_shop`, `cd_shop` |
| `F006` | Trường Gekkoukan | 001..023 (23 map) | 23/23 | 28.9 MB | b06_01..b06_26 | Lớp học, hành lang, câu lạc bộ (`student_council`, `photograph_club`, `orchestra`, `art_club`, `track_and_field`) |
| `F007` | Ký túc xá Iwatodai (The Journey) | 001..018 (18 map) | 18/18 | 27.2 MB | b07_01..b07_22 | Phòng nhân vật chính (`gointo_myroom`, `bed_in`, `check_desk`), phòng các thành viên SEES (`room_sanada`, `room_junpei`, `room_yukari`...) |
| `F008` | Paulownia Mall / Club Escapade / Đồn cảnh sát | 001..009 (9 map) | 9/9 | 11.2 MB | b08_01..b08_18 | Chagall Cafe, Be Blue V, Police Box, Mandragora, Antique Shop, Aohige Pharmacy, Power Records, Game Parade, hẻm sau (`goto_alley`) |
| `F009` | Iwatodai Strip Mall | 001, 002, 003, 004, 005, 006, 007 | 7/7 | 10.3 MB | b09_01..b09_09 | Hiệu sách Bookworms, Wild Duck Burger, Hagakure Ramen, Wakatsu, Octopia, bãi đất trống |
| `F010` | Port Island Station / Station Outskirts | 001, 002, 003 | 3/3 | 4.1 MB | b10_01..b10_02 | Rạp chiếu phim, sảnh ga, quầy bán hàng (`movie_theater`, `mahjong_room`, `out_station`) |
| `F012` | Đền Naganaki (Naganaki Shrine) | 001 | 1/1 | 2.0 MB | b12_01 | `boot_shrine_event`, `money_offering`, `fortune_slip`, `holy_tree` |
| `F013` | Ga Iwatodai / Tuyến tới trường [CẦN KIỂM chi tiết map con] | 001, 002, 003 | 3/3 | 2.9 MB | b13_01..b13_02 | Có thoại chuyển trường tới Gekkoukan High School |
| `F014` | Nhà trọ Kyoto (Kyoto Inn) | 001..010 (10 map) | 10/10 | 11.7 MB | b14_01..b14_16 | `f014_kyoto_mini_game_*`, `dunge_kyoto_to2f`, thoại mặc áo choàng tắm / đi thăm đền |
| `F015` | Khu vực sự kiện / Yakushima [CẦN KIỂM chi tiết map con] | 001..010 (10 map) | 10/10 | 6.2 MB | b15_01..b15_29 | Chỉ có nhãn `msg01`/`npc_00`; khớp dải số `b15_xx` của P3P |
| `F016` | Khu vực sự kiện [CẦN KIỂM chi tiết map con] | 001, 002, 003, 004, 005 | 5/5 | 4.3 MB | b16_01..b16_05 | Chỉ có nhãn `msg01`/`npc_00`; khớp dải số `b16_xx` của P3P |
| `F020` | Không rõ (map sự kiện / mở rộng) | 001..019 (19 map) | 19/19 | 0.1 MB | — | 19 PAC/FPC, chỉ có `msg01` |
| `F028` | Không rõ (map sự kiện / mở rộng) | 000 | 1/1 | 0.0 MB | — | 1 PAC/FPC, chỉ có `msg01` |
| `F039` | Desert of Doors (The Answer) | 001, 002, 003 | 3/3 | 4.2 MB | — (ngoài phạm vi) | `return_to_dormitory`, `entrance_to_dungeon1..4`, `dungeon*_warp_*` |
| `F041` | Abyss of Time — Khu 1 (The Answer) | 000..050 (11 map) | 11/2 | 2.2 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F042` | Abyss of Time — Khu 2 (The Answer) | 000..050 (11 map) | 11/2 | 2.4 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F043` | Abyss of Time — Khu 3 (The Answer) | 000..050 (11 map) | 11/2 | 2.6 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F044` | Abyss of Time — Khu 4 (The Answer) | 000..050 (11 map) | 11/2 | 2.4 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F045` | Abyss of Time — Khu 5 (The Answer) | 000..050 (11 map) | 11/2 | 2.6 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F046` | Abyss of Time — Khu 6 (The Answer) | 050 | 1/1 | 0.9 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F047` | Abyss of Time — Khu 7 (The Answer) | 050 | 1/1 | 0.9 MB | — (ngoài phạm vi) | Thoại quay lại Desert of Doors |
| `F071` | Abyss of Time — Tầng boss 1 (The Answer) | 001, 002, 003, 004, 005, 006 | 6/6 | 7.7 MB | — (ngoài phạm vi) | Thoại cảnh báo kẻ địch mạnh bên dưới |
| `F072` | Abyss of Time — Tầng boss 2 (The Answer) | 001, 002, 003, 004 | 4/4 | 5.8 MB | — (ngoài phạm vi) | Thoại cảnh báo kẻ địch mạnh bên dưới |
| `F073` | Abyss of Time — Tầng boss 3 (The Answer) | 001, 002, 003, 004, 005, 006 | 6/6 | 9.7 MB | — (ngoài phạm vi) | Thoại cảnh báo kẻ địch mạnh bên dưới |
| `F074` | Abyss of Time — Tầng boss 4 (The Answer) | 001, 002, 003, 004 | 4/4 | 5.7 MB | — (ngoài phạm vi) | Thoại cảnh báo kẻ địch mạnh bên dưới |
| `F075` | Abyss of Time — Tầng boss cuối (The Answer) | 001, 002, 003, 004, 005 | 5/5 | 8.2 MB | — (ngoài phạm vi) | Thoại 'The last dead end is down there...' |
| `F200` | Sân chiến đấu (tương ứng F000/event) [CẦN KIỂM] | 000 | 0/1 | 0.0 MB | — | Chỉ có 1 FPC, không có PAC |
| `F239` | Sân chiến đấu — Desert of Doors (The Answer) | 001, 004, 005 | 3/3 | 1.2 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F039 |
| `F241` | Sân chiến đấu — Abyss of Time Khu 1 (The Answer) | 001 | 1/1 | 0.4 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F041 |
| `F242` | Sân chiến đấu — Abyss of Time Khu 2 (The Answer) | 001 | 1/1 | 0.4 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F042 |
| `F243` | Sân chiến đấu — Abyss of Time Khu 3 (The Answer) | 001 | 1/1 | 0.4 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F043 |
| `F244` | Sân chiến đấu — Abyss of Time Khu 4 (The Answer) | 001 | 1/1 | 0.6 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F044 |
| `F245` | Sân chiến đấu — Abyss of Time Khu 5 (The Answer) | 001 | 1/1 | 0.6 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F045 |
| `F257` | Sân chiến đấu [CẦN KIỂM] | 001 | 1/1 | 0.4 MB | — | 1 PAC, 1 FPC, không có thoại |
| `F271` | Sân chiến đấu — Boss Abyss 1 (The Answer) | 001 | 1/1 | 0.4 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F071 |
| `F272` | Sân chiến đấu — Boss Abyss 2 (The Answer) | 001 | 1/1 | 0.4 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F072 |
| `F273` | Sân chiến đấu — Boss Abyss 3 (The Answer) | 001 | 1/1 | 0.4 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F073 |
| `F274` | Sân chiến đấu — Boss Abyss 4 (The Answer) | 001 | 1/1 | 0.6 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F074 |
| `F275` | Sân chiến đấu — Boss Abyss cuối (The Answer) | 001 | 1/1 | 0.6 MB | — (ngoài phạm vi) | Nhóm 2xx tương ứng F075 |

## Tóm tắt màn 2D trong P3P (`data/field2d/bg/*.abin`)

| Nhóm 2D P3P | Số màn `.abin` | Phạm vi | Nhóm 3D FES tương ứng |
|---|---:|---|---|
| `b00` | 1 | `b00_00`..`b00_00` | `F000` |
| `b06` | 23 | `b06_01`..`b06_23` | `F006` |
| `b07` | 17 | `b07_01`..`b07_20` | `F007` |
| `b08` | 8 | `b08_01`..`b08_18` | `F008` |
| `b09` | 8 | `b09_01`..`b09_09` | `F009` |
| `b10` | 2 | `b10_01`..`b10_02` | `F010` |
| `b12` | 1 | `b12_01`..`b12_01` | `F012` |
| `b13` | 1 | `b13_01`..`b13_01` | `F013` |
| `b14` | 16 | `b14_01`..`b14_16` | `F014` |
| `b15` | 12 | `b15_01`..`b15_28` | `F015` |
| `b16` | 5 | `b16_01`..`b16_05` | `F016` |
| `b31` | 1 | `b31_01`..`b31_01` | `F031` |
| `b33` | 1 | `b33_01`..`b33_01` | `F033` |
| `b35` | 1 | `b35_03`..`b35_03` | `F035` |
| `b37` | 1 | `b37_02`..`b37_02` | `F037` |
