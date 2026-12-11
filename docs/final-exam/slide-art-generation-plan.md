# Kế hoạch làm lại hình cho Research Trend Navigator

Đã rà [deck HTML](../../slides-assets/Research%20Trend%20Navigator.html) trong Chromium ở 1920 × 1080. Deck có 27 slide chính và 22 slide phụ lục. Cả 37 ảnh nhúng đều tải được. Vấn đề chính là cách trình bày hình trên màn chiếu.

## Hai slide dùng Sunburst

| Slide | Hiện trạng | Hình đề xuất | Khung trong deck |
| --- | --- | --- | --- |
| **01 · Bản đồ của nghiên cứu AI** | Bốn cụm dạt ra bốn góc, nhiều cạnh chéo nhau và khoảng giữa trống. Hình ở nửa phải thiếu một điểm nhìn rõ. | Một minh họa bản đồ mạng có tâm rõ, ba cụm nhỏ và vài đường nối. Giữ nền than, một điểm nhấn hổ phách và các nút xanh ngọc, tím nhạt. | Ô phải **656 × 608 px**. Xin ảnh vuông, căn lại theo khung. Tiêu đề, logo trường và chú thích minh họa dùng phần tử HTML hiện tại. |
| **04 · Từ danh sách bài báo đến một hệ thống hỏi đáp** | Bốn vòng tròn gần giống nhau. Người xem phải đọc nhãn để nhận ra từng trạm. | Bốn biểu tượng theo thứ tự **bài báo → đồ thị tri thức → phân tích → hỏi đáp**. Cắt từ cùng một tờ ảnh để thống nhất nét và tỷ lệ. | Khối **1.696 × 470 px**. Đặt mỗi biểu tượng khoảng **96 × 96 px**, thay bốn vòng tròn trên đường nối hiện có. Giữ đường nối, căn cột, mã mục rubric và số liệu bằng HTML/CSS hoặc SVG hiện có. |

### Prompt 01 · Mô-típ bìa

> Square editorial illustration for the right-side panel of a Vietnamese university research presentation. Draw an abstract map of relationships among AI research papers: one clearly recognizable amber focal hub, three compact satellite communities, a few deliberate bridges, and sparse fine slate links. Use teal and soft lavender as restrained accents. Flat, precise, map-like linework on a uniform charcoal #0E1217 background. Keep the network entirely inside the middle 80% of the canvas with generous edge clearance. The image is an artistic motif. Exclude writing, numbers, logos, axes, dashboard panels, glow and three-dimensional effects.

Sinh hai phương án, mỗi lần một ảnh `1024x1024` nếu router chấp nhận khổ này. Bản A dùng bố cục tỏa quanh một tâm. Bản B dùng bố cục chéo nhẹ từ dưới trái lên trên phải nhưng vẫn giữ tâm trong vùng an toàn. Chọn một bản theo độ rõ ở kích thước thu nhỏ. Tệp chọn `slide01-research-network.webp`.

### Prompt 04 · Bộ bốn biểu tượng

> A square 2 by 2 contact sheet of four standalone icons for an academic research presentation. Top left: a stack of two papers with simple horizontal marks. Top right: a connected knowledge graph with five round nodes. Bottom left: a magnifying glass over three analytical bars. Bottom right: a speech bubble with a small linked node for evidence-based question answering. Use the same clean, medium-weight stroke and equal optical size for every icon. Dark slate and a restrained teal accent, on a uniform pale gray #F6F7F9 background. Center each icon in its own quadrant and keep it inside the middle 60% of that quadrant. Leave the gutters blank. Exclude letters, digits, labels, cell dividers, shadows and borders.

Sinh một ảnh `1024x1024` nếu router hỗ trợ. Cắt theo bốn góc, chuẩn hóa hộp bao và kiểm tra nét ở 96 px. Xuất `slide04-papers.webp`, `slide04-knowledge-graph.webp`, `slide04-analysis.webp` và `slide04-qa.webp`. Ưu tiên alpha thật nếu model hỗ trợ. Nếu dùng nền đặc, xem ở khung slide và chỉ chọn bản có nền hòa với `#F6F7F9`.

## Sửa bố cục và nguồn hình

| Slide | Lỗi quan sát được | Cách xử lý |
| --- | --- | --- |
| **13 · Cộng đồng Leiden** | Khối chú thích N1 xuống dòng và đè lên footer. Hai hình xếp vòng tròn rất dày nên trông giống họa tiết ở kích thước nhỏ. | Dùng hai hình thật, đưa nhãn N1/N2 và modularity lên cùng hàng, dành đủ chiều cao cho chú thích. Giữ cách mã hóa diện tích và ghi chú về vị trí. |
| **21 · Planner và công cụ** | Nhãn “gọi” và “kết quả” nằm trên hai cung mũi tên. | Dịch nhãn ra khỏi nét, giữ hướng mũi tên và bảng dấu vết. |
| **22 · Đồ thị bằng chứng** | Khi chuyển từ slide 21, toàn bộ mạng đã hiện từ đầu. Hai lần bấm liên tiếp cho cùng một khung hình. | Kiểm tra lớp đồ thị và thứ tự hiện, để bốn lần nhấn lần lượt làm nổi hai thực thể, nhóm đối tác, cạnh tính toán và lỗi gán Tencent. So với `demo-cache-v4`. |
| **24 · Demo Topics** | Crop dưới sát đường biểu diễn, mất hàng nhãn năm. | Chụp lại đúng trang Topics hoặc cắt lại từ ảnh gốc để giữ trục năm và mốc cuối. Giữ nhận dạng đây là ảnh chụp ứng dụng. |
| **45 · P17, luồng Ask** | Chữ nhỏ và nhạt trong ảnh sơ đồ đặt ở nửa trái. | Xuất lại từ [sơ đồ nguồn](ask-pipeline-diagram.html), ưu tiên SVG hoặc bố cục phóng theo chiều ngang. Giữ đúng nhánh trả lời sớm và vòng lặp công cụ. |
| **48 · P20, ma trận tổ chức × chủ đề** | Nhãn cột xoay dọc và các ô nhỏ. | Phóng vùng có hàng và cột sẽ trình bày, ghi rõ đây là phần trích. Giữ toàn ảnh làm nguồn đối chiếu. |
| **49 · P21, Trends và Ask** | Ba ảnh có tỷ lệ khác nhau nằm trong ba khung cao bằng nhau. Bảng nhiệt và graph bị thu nhỏ, tạo nhiều khoảng trắng. | Cắt bỏ lề trong ảnh chụp thật, dùng khung riêng theo tỷ lệ ảnh. Ưu tiên không gian cho bảng Trends và Evidence, giữ phần Plan đủ đọc ở kích thước chiếu. |

Các sơ đồ định danh và schema (06, 05, 30), biểu đồ, ảnh ứng dụng, logo và mã QR tiếp tục lấy từ SVG, số liệu, ảnh chụp hoặc tệp chính thức tương ứng.

## Trình tự sinh và nghiệm thu

1. Khám phá chỉ đọc qua `/v1/models/image` và `/v1/models/info?id=cx%2Fgpt-image-2.6-sunburst`. Model dự kiến là `cx/gpt-image-2.6-sunburst`. Phiên rà soát thiếu `NINEROUTER_URL` nên khả dụng và tham số hiện tại cần xác nhận ở phiên sinh ảnh.
2. Dùng skill `9router-image`, gọi `POST /v1/images/generations?response_format=binary` với model đã xác nhận, `prompt`, `n: 1` và khổ phù hợp. Lô đầu có ba lượt gọi, gồm hai bản bìa và một tờ biểu tượng. Chỉ yêu cầu `background` hoặc `quality` nếu endpoint thông tin model xác nhận hỗ trợ.
3. Giữ ảnh trả về và prompt dưới `slides-assets/generated/` kèm model, khổ yêu cầu, kích thước thực và bản được chọn. Kiểm tra magic bytes và giải mã ảnh trước khi cắt, giữ tỷ lệ, xuất WebP từ ảnh gốc với đủ pixel cho khung đích. Chỉ dùng prompt văn bản cho lô này.
4. Gắn năm ảnh vào bản HTML thử, giữ ảnh nhúng để deck tiếp tục mở được dưới dạng một tệp. So sánh trước/sau ở 1920 × 1080 và 1280 × 720. Kiểm tra bìa liền nền, biểu tượng phân biệt được, số và nhãn ở slide 04 khớp nguyên văn, các bước slide 22 hiện theo thứ tự sau khi sửa, và ba QR vẫn mở đúng đích.
