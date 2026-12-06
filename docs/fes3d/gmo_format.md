# Định dạng PSP GMO (`OMG.00.1PSP`) và TIM2 trong Persona 3 Portable

Tài liệu kết quả bước **B2 + B3** (đã kiểm chứng round-trip khớp từng byte trên `f021_001.GMO` và `h021_001.GMO`).

## 1. Cấu trúc tổng thể GMO
- **Header file (16 byte):** `OMG.00.1PSP\0\0\0\0\0`.
- **Chunk container** (`!(type & 0x8000)`):
  - `u16 type`, `u16 args_off` (kích thước header chunk), `u32 next_off` (tổng kích thước chunk)
  - `u32 child_off`, `u32 data_off`
  - `char name[args_off - 16]` (chuỗi ASCII kết thúc bằng `\0`, căn lề 4 byte)
  - Nội dung con nối tiếp từ `args_off` tới `next_off`.
- **Half-chunk (lá)** (`type & 0x8000`):
  - `u16 type`, `u16 args_off` (= 0), `u32 next_off`, dữ liệu nằm ngay tại offset `8..next_off`.

## 2. Bảng các chunk chính trong P3P

| Mã | Tên | Vai trò / Trường dữ liệu |
|---|---|---|
| `0x0002` | `FILE` | Gốc file GMO |
| `0x0003` | `MODEL` | Chứa Bone, Part, Material, Texture |
| `0x8014` | `BOUNDING_BOX` | 6 float (`min_x, min_y, min_z, max_x, max_y, max_z`) |
| `0x8015` | `VERTEX_OFFSET` | `u32 format_flags` + offset/scale float để giải nén đỉnh 8/16-bit (`0x180` = pos 6 float, `0x03` = UV 4 float) |
| `0x0004` | `BONE` | Khung biến đổi (chứa `0x8041` Parent, `0x8048` Translate, `0x8049` RotateZYX, `0x804C` Scale, `0x804E` DrawPart) |
| `0x0005` | `PART` | Nhóm hình học gồm `0x0006 MESH` + `0x0007 ARRAYS` |
| `0x0006` | `MESH` | `0x8061` SetMaterial (ref `0x00082000 | idx`), `0x8066` DrawArrays (`arr_ref, mode, nverts, nprims, indices/start`) |
| `0x0007` | `ARRAYS` | Header 16B (`u32 vformat, u32 nverts, u32 nmorphs, u32 unk`) + mảng đỉnh GE thô |
| `0x0008` | `MATERIAL` | `0x8082` Diffuse RGBA float, `0x8085` Ambient RGBA float, `0x80F1` `"transAlgo"`, `0x0009 LAYER` |
| `0x0009` | `LAYER` | `0x8091` SetTexture (ref `0x000A2000 | idx`), `0x8094` BlendFunc (`mode, src, dst`) |
| `0x000A` | `TEXTURE` | `0x8012` FileName (`.tm2`), `0x8013` FileImage (`u32 size` + toàn bộ file `TIM2`) |

## 3. Định dạng đỉnh GE (`vformat` trong `0x0007 ARRAYS`)
Ví dụ `f021_001.GMO` dùng `0x0C0010BA`:
- Bits `0..1` = `2`: `GU_TEXTURE_16BIT` (4 B)
- Bits `2..4` = `6`: `GU_COLOR_4444` (2 B)
- Bits `5..6` = `1`: `GU_NORMAL_8BIT` (3 B)
- Bits `7..8` = `1`: `GU_VERTEX_8BIT` (3 B)
- Bits `26..27` (`0x0C000000`): bật `VERTEX_OFFSET` + `TEXTURE_OFFSET` (dùng chunk `0x8015`).
- Tổng stride = `12 byte/đỉnh`.
- Ngoài ra PSP GE hỗ trợ trực tiếp đỉnh không nén float32 (`GU_TEXTURE_32BITF | GU_COLOR_8888 | GU_VERTEX_32BITF` = `0x0000019F`, stride `24 byte/đỉnh`), dùng tốt khi sinh GMO mới ở bước C2.

## 4. TIM2 bên trong `0x8013`
- Header file 16 B (`TIM2`, ver 3/4, align 0=16B / 1=128B, pics=1) + Picture header 48 B.
- P3P dùng phổ biến `image_type = 4` (4-bit indexed, 16 màu, tuyến tính không swizzle), `clut_type = 3` (RGBA8888, 64 B), kích thước 32×32 đến 128×128. Cũng hỗ trợ `image_type = 3` (RGBA32) và `5` (8-bit indexed).
