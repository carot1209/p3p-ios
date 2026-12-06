# Báo cáo khả thi MVP (Mốc F3) — Port 3D Overworld FES vào P3P iOS

Ngày: 07/12/2026 | Nhánh: `claude/fes3d`

## 1. Những gì đã hoàn thành và kiểm chứng (A → E)
- **Định dạng đồ họa FES tốt hơn dự kiến:** Quét 104 file `.rws` (3.126 geometry) của FES xác nhận **100% là RenderWare 3.6 chuẩn (float32, non-native)**, không cần giải mã DMA/VIF PS2.
- **Texture PS2 (`ps2tex.py`):** Giải chính xác cả 8-bit (`PSMT8` + CSM1 CLUT) lẫn 4-bit (`PSMT4` unpack → `unswizzle8`) + thang alpha PS2 (`0..0x80` → `0..0xFF`). Đã kiểm mắt ảnh PNG (`door01`, `window_LT`) sắc nét, không sọc.
- **Chuyển đổi sang GMO + Va chạm (`rws2gmo.py`):**
  - Hệ trục và tỉ lệ FES ↔ P3P **khớp 1:1** (sai lệch X/Z trên cặp đối chiếu `f021_001` < 0,7%).
  - **Va chạm `hNNN_NNN.GMO` lấy trực tiếp từ `Clump#0` của `.rws` FES**, trùng khít 100% kích thước (1.044 byte) và tọa độ với `h021_001.GMO` gốc của P3P.
  - Đóng gói hoàn chỉnh:
    - `f004_002` (Ký túc xá The Answer): `.pac` 29,7 KB + `.fpc` **1,62 MB** (15 GMO: map + va chạm + 13 đồ vật `.RMD`).
    - `f007_002` (Ký túc xá The Journey — đính chính so với mục 2.4): `.pac` 910 KB + `.fpc` **1,73 MB** (29 GMO).
  - Kích thước ~1,6–1,7 MB (do giữ nguyên texture 4/8-bit indexed dạng TIM2) **nằm gọn trong giới hạn RAM 32 MB của PSP**.
- **Logic PAC (`env_cmr.py`, `script_audit.py`, `make_pack.py`):**
  - Đã nâng cấp `ENV` v4 (512 B) → v8 (896 B) và `CMR` (112 B) → v2 (592 B).
  - Kiểm toán `f004.bf`: 22/32 COMM ID có sẵn trong P3P, 10 ID cần kiểm trong bảng COMM của `eboot.elf`; `ns004_002.bf` khớp 3/3.
- **Dò EBOOT (`docs/fes3d/eboot_field.md`):**
  - Đã định vị chính xác `load_field_pac` (`0x088A368C`), `load_field_fpc` (`0x088A3844`), và `field_2d_panel` (`0x0882AA00`, chỉ 2 callers).
  - Đã viết sẵn patch 4 dòng `patches/fes3d_mvp_f004.txt` để ép nạp `f004_002`.

## 2. Phần chưa kiểm chứng được trên máy chạy thật (F1–F2)
- Máy Windows hiện tại chưa cài `g++`/`clang++` và WSL chưa cài distro Linux nên **chưa biên dịch và chạy được `host_test` cục bộ** để chụp ảnh khung hình `f004_002` và kiểm tra va chạm/camera thực tế.
- File gói mod MVP đã tạo sẵn ở local: `out/FES3D-MVP-P3P-iOS.zip` (chứa `Package.xml`, `f004_002.pac/.fpc`, `f007_002.pac/.fpc`, không commit lên GitHub).

## 3. Đánh giá khả thi & Ước lượng cho G–J
- **Khả thi kỹ thuật (đồ họa + va chạm + RAM): CAO.** Đường ống chuyển đổi `.rws`/`.RMD`/`.ENV`/`.CMR` hoàn toàn tự động hóa được cho toàn bộ map FES-only.
- **Rủi ro chính ở G–H:** Gộp script 2D (`field2d/bg/bNN_NN.abin` chứa `nNN_NN.bf`) với script 3D FES để không mất Social Link và nội dung tuyến nữ.
- **Cần Syn chọn bước tiếp theo:**
  1. **Chạy kiểm chứng F1–F2 trước** (chọn 1 trong 2: build 1 bản IPA thử nghiệm trên CI `claude/fes3d` kèm `patches/fes3d_mvp_f004.txt` để Syn cài test trực tiếp trên iPhone cùng `out/FES3D-MVP-P3P-iOS.zip`, HOẶC cài WSL Ubuntu trên PC để chạy `host_test` chụp ảnh tại máy).
  2. Hoặc đi tiếp sang **Giai đoạn G (chuyển hướng 2D → 3D cho `F007` ký túc xá The Journey)** ngay sau khi F1–F2 hiển thị ổn.
