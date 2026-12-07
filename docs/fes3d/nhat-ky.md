# Nhật ký dự án `claude/fes3d`

| Ngày | Bước | Kết quả | Commit | Ghi chú |
|---|---|---|---|---|
| 07/12/2026 | Phân tích + A1–F3 MVP (đợt đầu) | Đã dừng để sửa hướng | `4c5d190`..`4e09dcd` | Đã phát hiện `F007` mới là ký túc xá The Journey, `0x50E` là BinMesh PLG chuẩn, `pac.py` cần 256 byte `0x00` cuối file (`4e09dcd`). Bản test `f7788ff` crash heap ở `0x08ABA1E8` vì GMO float32 quá nặng và patch ép nạp mù đụng trận đánh. |
| 07/12/2026 | Bước 1 — Dọn nhánh | **[ĐÃ THỬ]** Đạt | `3406ed1` | Gỡ `patches/fes3d_mvp_f004.txt` khỏi `scripts/build_ios.sh` (giữ file tham khảo); push `4e09dcd` + `3406ed1`; CI `Build P3P IPA` (#47761591537) `success`, AOT khớp cache `49060c7d4bdc68f7`, `build-info.txt` xác nhận `patches: cwcheat_patches + fmv_unhardcode + music (no fes3d)`. |
