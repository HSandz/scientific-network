"""Build the per-file inventory, contact sheet, and archive for the slide assets."""
import io
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pymupdf
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = 'https://scientific-network-explorer.pages.dev'
ANALYSIS = 'reports/final-exam/analysis-v3/'
PIPELINE = 'docs/final-exam/ask-pipeline-diagram.html'
FIGURES = {
    'slide06-relations': ('reports/enrichment-v3/graph-summary.json', 'Tất cả quan hệ của lớp làm giàu.'),
    'slide07-ablation': ('reports/enrichment-v1/quality.json + quality.md', 'Precision trên mục đã phân xử, AI đánh giá. KTC Wilson 95%.'),
    'slide08-kg-schema': ('reports/enrichment-v3/graph-summary.json + docs/graph-schema.md', 'Các quan hệ được chọn. Organization ghi số nút v4 + số nút bổ sung trong v3.'),
    'slide09-path-length': (ANALYSIS+'smallworld/smallworld.json', 'Tỉ lệ cặp trong thành phần liên thông lớn nhất (LCC). Chung trục y.'),
    'slide10-degree-ccdf': (ANALYSIS+'smallworld/degree-tail.json', 'CCDF trên các nút có bậc dương.'),
    'slide10-evolution': (ANALYSIS+'smallworld/evolution.json', 'L và C tích lũy hằng năm.'),
    'slide11-pagerank': (ANALYSIS+'ranking/ranking-N{1,2}.json', 'Top 10 theo PageRank có trọng số. Bậc nút ghi cạnh thanh.'),
    'slide13-core-profile': (ANALYSIS+'cores/cores-N{1,2}.json', 'Mọi cạnh và strict. Trục số nút theo thang log.'),
    'slide13-rich-club': (ANALYSIS+'cores/rich-club-N{1,2}.csv + cores/cores-N{1,2}.json', 'ρ quan sát, trung bình ± 2 SD và cực đại của 20 lần rewiring. CSV chỉ lưu trung bình, SD và cực đại. Cận dưới dải được chặn tại 0.'),
    'slide14-trends': (ANALYSIS+'trends/trends-{topic,method}.csv', 'Mẫu số là tổng số bài theo từng năm.'),
    'slide15-k1': ('reports/final-exam/k1-answer/results.json + reports/enrichment-v1/k1-model-selection.json + docs/final-exam/specification.md', 'F1 thực thể của GLiNER-Relex + SLM và điểm QA của S4 trên tập dev. Mô hình 9.65B chỉ dùng tham chiếu.'),
    'slide17-ask-pipeline': (PIPELINE, 'Nội dung HTML gốc bằng tiếng Anh. Bản toàn bộ.'),
    'slide17-ask-pipeline-crop-luong-tra-loi': (PIPELINE, 'Sơ đồ luồng trả lời, bố cục ngang để đưa lên slide.'),
    'slide17-ask-pipeline-crop-luong-goi-cong-cu': (PIPELINE, 'Sơ đồ luồng xử lý một lần gọi công cụ.'),
    'slide19-qa-by-hop': ('reports/final-exam/qa-eval-v1/results.json', 'Điểm khớp với đồ thị trên câu hỏi thực chứng. KTC bootstrap 95%.'),
}
PAGES = {
    'slide18-ask-tsinghua': ('/ask', {
        'full': 'Viewport với Plan mở và Graph được chọn.',
        'evidence': 'Panel Evidence ở tab Graph.',
        'plan': 'Câu hỏi và toàn bộ Plan.',
        'chart': 'Panel Evidence ở tab Chart.',
        'table': 'Panel Evidence ở tab Table.',
        'crop-answer': 'Đoạn trả lời gốc hiển thị trong hội thoại.',
        'crop-chart': 'Biểu đồ số bài hợp tác.',
        'crop-table': 'Bảng tổ chức hợp tác trực tiếp.',
        'crop-share': 'Bảng của bước tính thay đổi tỉ trọng.',
    }),
    'slide20-pulse': ('/', {
        '': 'Trang chủ hiện là Ask. Tên file theo yêu cầu.',
        'crop-hoi-thoai': 'Cột hội thoại ở trang chủ.',
        'crop-do-thi': 'Đồ thị tổng quan ở trang chủ.',
    }),
    'slide20-topic-diffusion': ('/topics/method:Q114617315', {
        '': 'Viewport trang diffusion models.',
        'full': 'Toàn trang diffusion models.',
        'crop-ti-trong': 'Tỉ trọng bài báo theo năm.',
        'crop-nhom-nghien-cuu': 'Các nhóm nghiên cứu tiêu biểu.',
    }),
    'slide20-map': ('/map', {
        '': 'Viewport Research clusters, URL chuẩn là /communities.',
        'crop-ban-do': 'Bản đồ cụm nghiên cứu.',
        'crop-cum-nghien-cuu': 'Danh sách cụm nghiên cứu.',
    }),
    'slide20-groups-tsinghua': ('/groups/organization:I99065089', {
        '': 'Hồ sơ Tsinghua University. ID từ groups-organizations.csv.',
        'crop-chuyen-mon': 'Các chủ đề chuyên môn nổi bật của Tsinghua.',
        'crop-ma-tran': 'Tab Topic matrix có hàng Tsinghua University.',
    }),
    'slide20-trends': ('/trends', {
        '': 'Viewport nghiên cứu xu hướng.',
        'crop-ti-trong': 'Đường tỉ trọng của các phương pháp.',
        'crop-heat-table': 'Bảng nhiệt tỉ trọng theo năm.',
        'crop-pulse': 'Pulse thermal strip thay cho trang Pulse cũ.',
    }),
    'slide22-network': ('/network', {
        '': 'Viewport với bảng kiểm thử small world.',
        'full': 'Toàn trang Network dùng làm ảnh tham chiếu.',
        'crop-small-world': 'Bảng chỉ số và đối chứng small world của N1.',
        'crop-duong-di': 'Phân phối độ dài đường đi.',
        'crop-bac': 'Phân phối bậc.',
        'crop-dien-tien-l': 'L theo năm.',
        'crop-dien-tien-c': 'C theo năm.',
        'crop-pagerank': 'Bảng PageRank của N1.',
    }),
}
QR = {
    'qr-github': 'https://github.com/HSandz/scientific-network',
    'qr-data-v1': 'https://github.com/HSandz/scientific-network/releases/tag/data-v1',
    'qr-system': PRODUCTION,
}

def metadata(file):
    if file.stem in FIGURES:
        source, note = FIGURES[file.stem]
    elif file.stem in QR:
        return 'Liên kết cuối', QR[file.stem], 'QR đã giải mã lại ở cả PNG và SVG.'
    else:
        stem, (route, notes) = next((stem, value) for stem, value in PAGES.items()
                                    if file.stem.startswith(stem))
        source = PRODUCTION + route
        note = 'Production 09/12/2026. ' + notes[file.stem[len(stem):].lstrip('-')]
        if stem == 'slide18-ask-tsinghua':
            note += ' Demo ghi sẵn.'
    return f"Slide {int(re.match(r'slide(\d+)', file.stem)[1])}", source, note

def inventory(files):
    lines = [
        '# Tài sản slide cuối kỳ · Research Trend Navigator', '',
        'INT3235E 1 · Bộ slide tiếng Việt, 16:9.', '',
        '## Danh mục', '',
        '| Tệp | Slide | Nguồn | Ghi chú |', '| --- | --- | --- | --- |',
    ]
    for file in files:
        slide, source, note = metadata(file)
        name = file.relative_to(ROOT).as_posix()
        lines.append(f'| [`{name}`]({name}) | {slide} | `{source}` | {note} |')
    lines.extend([
        '| [`contact-sheet.pdf`](contact-sheet.pdf) | Duyệt | Tất cả mục ở trên | Mỗi trang một tệp. |',
        '| [`capture.log`](capture.log) | — | Playwright | Route, ảnh, cảnh báo demo và lỗi trình duyệt. |',
        '| [`work-log.md`](work-log.md) | — | Phiên chuẩn bị slide | Các kiểm tra và kết quả. |',
        '| [`slides-assets.zip`](slides-assets.zip) | Bàn giao | Toàn bộ tài sản và script | Ảnh chia theo png/, svg/, screenshots/, qr/. |',
        *[f'| [`scripts/{p.name}`](scripts/{p.name}) | Tạo lại | Script | Mã nguồn kèm gói. |'
          for p in sorted((ROOT / 'scripts').iterdir()) if p.suffix in {'.mjs', '.py'}],

        '',
        '## Khác biệt cần lưu ý', '',
        '- **Pulse.** Production hiện mở Ask ở `/`. Route Pulse cũ chuyển sang Trends. Tệp `slide20-pulse.png` ghi lại trang chủ thực tế. Dùng `slide20-trends-crop-pulse.png` nếu slide cần nội dung Pulse.',
        '- **Demo Tsinghua.** Ảnh giữ nguyên cảnh báo của câu trả lời ghi sẵn. Một nhánh tìm kiếm cho viện tại Shenzhen không có kết quả. Phần văn bản gán mức +1.9 điểm phần trăm cho Tencent, trong khi bảng của bước tính tỉ trọng hiển thị mức này ở hàng Tsinghua University. Ảnh ghi lại sự khác biệt của demo. Tab Chart mặc định hiển thị số bài hợp tác.',
        '- **Mốc số liệu.** L của N1/N2/N4 là 8.81 / 3.25 / 3.36. Precision thực thể là 0.610 / 0.720 / 0.927. S4 theo số bước là 0.419 / 0.253 / 0.647. Multimodal learning tăng 8.0% → 16.1%. K_max N1 = 16 và N2 = 31 với 72 tổ chức.',
        '- **Console.** Không có console error, lỗi JavaScript chưa bắt hoặc HTTP lỗi trong loạt chụp cuối. Bản xuất HTML cũng không có console error hay page error.',
        '- **Ngôn ngữ và kích thước.** Biểu đồ vẽ lại dùng tiếng Việt và DejaVu Sans. Ảnh website và HTML giữ nguyên giao diện tiếng Anh. Hai crop slide 17 và các crop website phù hợp hơn cho ô nhỏ trên slide. Các bản full-page dùng để đọc chi tiết.',
        '',
        '## Tạo lại từ gốc repo', '',
        'Môi trường repo cần extra `analysis`. Graphviz với plugin neato định vị sơ đồ lược đồ. Matplotlib xử lý cùng bố cục nếu plugin thiếu.',
        '',
        '```bash',
        'uv run --locked --no-sync --extra analysis python slides-assets/scripts/make_figures.py',
        f'BASE={PRODUCTION} node slides-assets/scripts/shot-all.mjs > slides-assets/capture.log',
        'node slides-assets/scripts/export-pipeline.mjs',
        f"BASE={PRODUCTION} uv run --no-project --with 'qrcode[pil]' --with zxing-cpp --with pymupdf python slides-assets/scripts/make_qr.py",
        'uv run --no-project --with reportlab --with pymupdf --with pillow python slides-assets/scripts/package_assets.py',
        '```',
        '',
        'Playwright dùng dependency của frontend. Đặt `CHROME_PATH` nếu Chrome nằm ở đường dẫn khác.',
        '',
    ])
    (ROOT / 'README.md').write_text('\n'.join(lines), encoding='utf-8')

def load_image(file):
    if file.suffix == '.png':
        with Image.open(file) as raw:
            return raw.convert('RGB')
    with pymupdf.open(file) as doc:
        page = doc[0]
        scale = min(2.5, 2500 / max(page.rect.width, page.rect.height))
        pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return Image.frombytes('RGB', (pixels.width, pixels.height), pixels.samples)

def contact_sheet(files):
    out = ROOT / 'contact-sheet.pdf'
    font = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    pdfmetrics.registerFont(TTFont('DejaVu', font))
    pdf = Canvas(str(out), pageCompression=1)
    pdf.setTitle('Tài sản slide cuối kỳ - Research Trend Navigator')
    for page_no, file in enumerate(files, 1):
        image = load_image(file)
        ratio = image.width / image.height
        width, height = (960, 540) if ratio >= 1.05 else (660, 940)
        pdf.setPageSize((width, height))
        pdf.setFillColor('#14284B')
        pdf.setFont('DejaVu', 15)
        pdf.drawString(24, height-29, file.relative_to(ROOT).as_posix())
        pdf.setFont('DejaVu', 11)
        pdf.drawRightString(width-24, height-29, metadata(file)[0])
        pdf.setStrokeColor('#E2E8F0')
        pdf.line(24, height-41, width-24, height-41)
        scale = min((width-48)/image.width, (height-83)/image.height)
        w, h = scale*image.width, scale*image.height
        image.thumbnail((round(w*2.2), round(h*2.2)), Image.Resampling.LANCZOS)
        jpeg = io.BytesIO()
        image.save(jpeg, format='JPEG', quality=93, subsampling=0, optimize=True)
        jpeg.seek(0)
        pdf.drawImage(ImageReader(jpeg), (width-w)/2, 31+(height-83-h)/2, w, h)
        pdf.setFont('DejaVu', 10)
        pdf.drawRightString(width-24, 15, f'{page_no} / {len(files)}')
        pdf.showPage()
    pdf.save()
    with pymupdf.open(out) as check:
        assert len(check) == len(files)
        for file, page in zip(files, check):
            assert file.name in page.get_text()
    return out

def main():
    files = [file for folder in ('png', 'svg', 'screenshots', 'qr')
             for file in (ROOT / folder).iterdir() if file.suffix in {'.png', '.svg'}]
    files.append(ROOT / 'slide17-ask-pipeline.pdf')
    files.sort(key=lambda file: (file.stem, file.suffix))
    inventory(files)
    sheet = contact_sheet(files)
    package = ROOT / 'slides-assets.zip'
    with ZipFile(package, 'w', ZIP_DEFLATED, compresslevel=6) as zip_file:
        for file in sorted([*files, sheet, ROOT/'README.md', ROOT/'capture.log',
                            ROOT/'work-log.md', *list((ROOT/'scripts').glob('*.py')),
                            *list((ROOT/'scripts').glob('*.mjs'))]):
            zip_file.write(file, file.relative_to(ROOT))
    with ZipFile(package) as zip_file:
        assert zip_file.testzip() is None
        print(f'{len(files)} contact sheet pages; {len(zip_file.namelist())} archive entries')

if __name__ == '__main__':
    main()
