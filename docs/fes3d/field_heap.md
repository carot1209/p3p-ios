# Phân tích bộ nhớ Field & GMO Heap (`game/eboot.elf`) — Bước 3

## 1. Heap gây crash `0x08ABA1E8` — EDRAM Heap (`./src/kernel/sdkEdram.c`)
- **Hàm khởi tạo:** `0x08AB2A6C` (gọi 1 lần lúc khởi động game tại `0x088045F8`).
- **Syscall truy vấn phần cứng:**
  - `sceGeEdramGetAddr()` tại `0x08B7FEB4` (NID `0xE47E40E4`) → `0x04000000`.
  - `sceGeEdramGetSize()` tại `0x08B7FE74` (NID `0x1F6752AD`) → `0x00200000` (2 MB = 2.097.152 byte).
- **Cách chia vùng nhớ (`0x08AB2AC0..0x08AB2AD4`):**
  - `0x00154000` byte đầu (`1.392.640 B = 1.360 KB`) dành cho framebuffer & depth buffer (`0x04000000..0x04154000`).
  - **Địa chỉ đầu heap EDRAM:** **`0x04154000`** (`0x04000000 + 0x00154000`).
  - **Kích thước tổng heap EDRAM:** **`0x000AC000` = 704.512 byte (688 KB)** (`0x04154000..0x04200000`).
  - Con trỏ descriptor heap lưu ở biến toàn cục offset `-11596` (`0xD2B4`, vùng `0x001B...` đã relocate).
- **Hàm cấp phát / giải phóng:**
  - `0x08AB2BAC(align, size)`: allocator lõi trên EDRAM (header block 32 byte, căn lề `align >= 8`).
  - `0x08ABA1B0(size)` (đây là nơi gọi `jal 0x08AB2BAC` với `a0=64`, `a1=size+16`): wrapper cấp phát VRAM/texture đăng ký cho thư viện GMO tại `0x08ABA324` (`jal 0x08B584A4`, free callback `0x08ABA224`). Khi biến trạng thái tại `*(g_state + 0xE4) == 3`, nó rơi về Main RAM qua `0x08ABA21C`; ngược lại luôn cấp phát trong **EDRAM 688 KB**.
  - Lưu ý dấu hiệu trong `report (4).txt`: thanh ghi `a2=0x041FFFE0, a3=0x041FF820` nằm ngay sát đáy `0x04200000` của EDRAM 2 MB, xác nhận tràn đúng heap EDRAM 688 KB này.

## 2. Heap Main RAM (`0x08ABA130` → `0x08A9B888`)
- Đăng ký tại `0x08ABA310` (`jal 0x08B58460`) bằng cặp wrapper `0x08ABA1A0` / `0x08ABA1A8` (dùng cho buffer/dữ liệu GMO trên Main RAM, bên trong vùng user RAM PSP).
- Bằng chứng tách 2 heap: file `.fpc` lớn nhất của P3P (`f024_051.fpc`) có tổng mảng đỉnh `ARRAYS = 741.804 B` (> toàn bộ 688 KB EDRAM), nhưng tổng `TIM2 = 107.368 B` (~105 KB).

## 3. Số liệu `f051_001.fpc` gốc & các `.fpc` P3P lớn nhất

| File P3P | Kích thước `.fpc` | Tổng GMO | Tổng `ARRAYS` | Tổng `TIM2` | Ghi chú |
|---|---:|---:|---:|---:|---|
| `f051_001.fpc` | 532.608 B | 510.292 B | 278.460 B (143) | **98.216 B** (74 tex) | Tartarus tầng 1: 9×`f021` (379.740 B) + 9×`h021` (19.424 B) + `fobj`/`es`/`EPL` (124.744 B) |
| `f021_000.fpc` | 587.456 B | 566.640 B | 284.644 B (144) | **107.304 B** (74 tex) | |
| `f052_001.fpc` | 659.008 B | 636.212 B | 338.392 B (145) | **121.640 B** (74 tex) | |
| `f024_051.fpc` | 999.040 B | 991.392 B | 741.804 B (142) | **107.368 B** (26 tex) | File `.fpc` lớn nhất trong P3P |

- Mức EDRAM ước tính cho 74 texture của `f051_001.fpc` gốc (cộng căn lề 64 B + 48 B header cho cả pixel và CLUT): **~100.288 B (~97,9 KB)** trên tổng **688 KB** heap EDRAM (phần còn lại ~590 KB dùng chung cho model nhân vật, Shadow, vũ khí, hiệu ứng).
- **[CHƯA THỬ]** Mức đã dùng/còn trống runtime thực tế của EDRAM heap khi đứng trong game chưa đo trực tiếp được vì Bước 2 (`host_test`) đã bỏ qua.

## 4. Ngân sách mục tiêu cho GMO chuyển từ FES
1. **Ngân sách EDRAM (TIM2 textures của cả 1 map `.fpc`):** giữ **≤ 120–150 KB** (tuyệt đối không vượt ~250 KB) bằng cách thu nhỏ texture về kích thước & bảng màu 4-bit (16 màu) như P3P (`32×32` hoặc `64×64`, tối đa `128×128` 4-bit khi cần thiết). *(Lý do bản test trước crash: `f007_002` cũ có `TIM2 = 758.700 B`, vượt cả toàn bộ 688 KB EDRAM.)*
2. **Ngân sách Main RAM (`.fpc` và `ARRAYS`):** mỗi khối `fNNN_NNN.GMO` không quá **1,3×** GMO gốc tương ứng (`f021_001`: mục tiêu ≤ ~26 KB thay vì 82 KB như cũ); tổng file `.fpc` giữ quanh **≤ 600–1.000 KB** (tương đương dải file P3P gốc).
