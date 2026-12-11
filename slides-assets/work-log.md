# WORK-2026-12-09-001 — Tài sản slide cuối kỳ

| Trường | Giá trị |
| --- | --- |
| Trạng thái | Hoàn tất trong phạm vi nguồn hiện có |
| Thời gian | 2026-12-09, 10:53–11:06 +07:00 (Asia/Bangkok) |
| Người thực hiện | Codex |
| Git | `main`, `f69bc3f`. Giữ lại các sửa đổi có trước phiên này. |

## Phạm vi và kết quả

Chuẩn bị ảnh cho các slide kết quả, lược đồ, ứng dụng và liên kết cuối của Research Trend Navigator. Toàn bộ vật phẩm ở `slides-assets/`. Đồ thị làm giàu là `enriched-cb371912e308` và số liệu phân tích lấy từ `analysis-final-exam-v3`. Các biểu đồ chất lượng giữ nguyên phiên bản benchmark được chỉ định.

## Kiểm tra

| Kiểm tra | Kết quả |
| --- | --- |
| `uv run --locked --no-sync --extra analysis python slides-assets/scripts/make_figures.py` | 12 hình × PNG/SVG. Các assert trong script đối chiếu mọi mốc được yêu cầu. |
| `BASE=https://scientific-network-explorer.pages.dev node slides-assets/scripts/shot-all.mjs` | Desktop 1440×900, DPR 2, chế độ sáng, giảm chuyển động. Các crop lỗi chọn phần tử được chụp lại. Các lượt chụp được dùng không ghi nhận lỗi trình duyệt hay HTTP. |
| `node slides-assets/scripts/export-pipeline.mjs` | PNG 2×, PDF một trang và hai crop 2×, giữ nội dung gốc. Không ghi nhận console error hay page error. |
| `make_qr.py` qua uv với qrcode, zxing-cpp và pymupdf | Sáu lượt giải mã khớp URL, gồm PNG và bản dựng từ SVG. |
| `package_assets.py` qua uv với ReportLab và PyMuPDF | Một trang cho từng tài sản. Kiểm tra tên tệp theo từng trang và kiểm tra toàn vẹn ZIP. |
| Kiểm tra trực quan | Đã dựng và xem PNG, SVG, PDF và các trang contact sheet. Các ảnh full-page giữ độ dài trang nguồn. |
| Test ứng dụng và pipeline | Không chạy. Phiên này chỉ đọc báo cáo và chụp ứng dụng production. |

## Giới hạn và quyết định

- Production dùng Ask ở `/`. Ảnh mang tên Pulse chụp đúng trang chủ. Bản thay thế hiển thị Pulse thermal strip từ Trends.
- Demo Tsinghua trả lời một phần. Câu trả lời gán +1.9 điểm phần trăm cho Tencent, trong khi bảng kết quả cho thấy +1.9 ở hàng Tsinghua University. Giữ nguyên bằng chứng trực quan để người trình bày đối chiếu.
- Plugin neato và thư viện phụ thuộc được giải nén tạm trong thư mục tài sản để vẽ sơ đồ. Script có cùng bố cục Matplotlib khi môi trường thiếu plugin.
- Ràng buộc chỉ tạo file trong `slides-assets/` được ưu tiên, nên nhật ký của phiên ở đây. Không có thao tác ghi Neo4j, deploy, commit hay push.

## Bước tiếp theo

Duyệt `contact-sheet.pdf` và lấy bản crop theo danh mục khi đặt vào slide. Đối chiếu phần thuyết minh slide 18 với bảng của bước tính tỉ trọng.
