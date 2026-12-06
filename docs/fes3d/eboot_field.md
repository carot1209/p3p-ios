# Phân tích mã EBOOT (`game/eboot.elf`) — Hệ field 3D & 2D (Giai đoạn E)

Base nạp PSP của `ULUS-10512`: `0x08804000` (offset file ELF = `VA - 0x08804000 + 0xA0`).

## 1. E1 — Đường nạp file mod
- `live_runner.cpp` / `mod_paths.hpp` ánh xạ thư mục `mods/bind/data/...` làm lớp phủ VFS đọc trước `umd0.cpk` (đã xác nhận hoạt động với BGM ADX và event `.bf`; đường dẫn field là `mods/bind/data/field/pack/fNNN_NNN.pac` và `.fpc`).
- **[CẦN KIỂM thực thi]** Chưa chạy `host_test` nạp `.fpc` thay thế vì máy Windows chưa có toolchain C++/WSL.

## 2. E2 — Hàm nạp field 3D (`k_fldResource.c`)

### `load_field_pac(uint16 major, uint16 minor)`
- **Địa chỉ hàm:** `0x088A368C` (offset tương đối `0x09F68C`)
- **Chuỗi format:** `"field/pack/f%03d_%03d.pac"` tại `0x08B9DA44` (ref ở `0x088A36B4`)
- **Tham số:** `a0 = major & 0xFFFF`, `a1 = minor & 0xFFFF`
- **Biến kiểm tra đã nạp:** `lw v0, 0x6D88(0x08880000)` (`0x08886D88`)
- **Gọi `sprintf`:** `0x088A36D0: jal 0x08B751F0`
- **Callers:** `0x08888B04`, `0x08888C0C`, `0x088A38F4`, `0x088A7454`, `0x088A794C`

### `load_field_fpc(int16 major, int16 minor)`
- **Địa chỉ hàm:** `0x088A3844` (offset tương đối `0x09F844`)
- **Chuỗi format:** `"field/pack/f%03d_%03d.fpc"` tại `0x08B9DA60` (ref ở `0x088A386C`)
- **Tham số:** `a0 = (int16)major` (`seh`), `a1 = (int16)minor` (`seh`)
- **Biến kiểm tra đã nạp:** `lw v0, 0x6D84(0x08880000)` (`0x08886D84`)
- **Gọi `sprintf`:** `0x088A3888: jal 0x08B751F0`
- **Callers:** `0x088A6B10`, `0x088A6BA0`, `0x088A6BD8`, `0x088A6CE4`, `0x088A6D70`, `0x088A6DD4`, `0x088A6DF0`, `0x088A6E0C`

### Ép nạp field bất kỳ (MVP F1)
Ghi đè 4 lệnh chuẩn hóa tham số (không phá khung stack):
- `0x088A3698`: `addiu a1, zero, <minor>` (`0x24050002` cho minor=2)
- `0x088A36A0`: `addiu a0, zero, <major>` (`0x24040004` cho major=4)
- `0x088A3850`: `addiu a1, zero, <minor>` (`0x24050002`)
- `0x088A3858`: `addiu a0, zero, <major>` (`0x24040004`)

## 3. E3 — Hàm khởi tạo màn 2D (`k_fldPanel.c`)
- **Địa chỉ hàm:** `0x0882AA00` (offset tương đối `0x026A00`)
- **Chuỗi tên task:** `"field 2d panel"` (ref ở `0x0882AA40`), cấp phát struct 2388 byte, callback update `0x08826688`, destroy `0x088269F8`.
- **Callers (chỉ 2 nơi):** `0x0882ACFC` và `0x08994744`.
- **Hướng móc G1:** Chèn nhánh điều kiện tại 2 caller trên (hoặc đầu `0x0882AA00`) để chuyển hướng sang trình nạp field 3D đối với các ID đã có map 3D, giữ đường 2D cũ khi có file công tắc `tat-3d.txt`.

## 4. E4 — Thành phần phụ trong `data_p3p/data/`
| Thành phần | Tình trạng trong P3P | Ghi chú |
|---|---|---|
| `model/npc/` | **Có (10 file)** | `npc_01.GMO`..`npc_10.GMO` |
| `model/pack/` | **Có (646 file)** | Model nhân vật đi field & chiến đấu (`bc001.pac`...) |
| `field/grmd/` | **Có (6 file)** | `fobj000.GMO`..`fobj009.GMO` |
| `field/effect/` | **Có (1 file)** | `TRAEST.EPL` |
| `field/btl_effect/` | **Có (1 file)** | `btl_eff.pac` |
| `init_free.bin` | **Có** | Chứa `field/table/opmap.bin`, `field/script/field.bf`, `field/base.GMO`, `field/kage.GMO` |
| `COMUTBL.BIN` (FES) | **Không có riêng** | P3P dùng `commu/community.bin` và script trong `field2d/bg/bNN_NN.abin` |
