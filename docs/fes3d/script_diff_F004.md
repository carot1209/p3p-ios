# Kiểm toán script FLW0 — `F004_002.PAC` vs P3P (Bước D3)

- Tổng số COMM ID quan sát thấy trong toàn bộ `.bf` của P3P: **269**

## `f004.bf`
- Số thủ tục: **49**
- Tổng COMM ID gọi: **32** (có trong P3P: **22**, chưa thấy trong P3P: **10**)
- COMM ID chưa thấy trong `.bf` P3P (**[CẦN KIỂM]** trong `eboot.elf` bảng COMM): `0x0021` (33), `0x00D1` (209), `0x00D3` (211), `0x00D7` (215), `0x00E9` (233), `0x011A` (282), `0x011B` (283), `0x0137` (311), `0x0138` (312), `0x019E` (414)

## `ns004_002.bf`
- Số thủ tục: **1**
- Tổng COMM ID gọi: **3** (có trong P3P: **3**, chưa thấy trong P3P: **0**)
- Tất cả COMM ID đều xuất hiện trong script P3P.

