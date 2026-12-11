"""Write and re-decode both formats of each QR code."""
import os
from pathlib import Path

import pymupdf
import qrcode
import zxingcpp
from PIL import Image

OUT = Path(__file__).resolve().parents[1] / 'qr'
NAVY = '#14284B'
links = {
    'github': 'https://github.com/HSandz/scientific-network',
    'data-v1': 'https://github.com/HSandz/scientific-network/releases/tag/data-v1',
    'system': os.environ['BASE'].rstrip('/'),
}
OUT.mkdir(exist_ok=True)
for name, url in links.items():
    qr = qrcode.QRCode(box_size=20, border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    qr.make()
    png = OUT / f'qr-{name}.png'
    qr.make_image(fill_color=NAVY, back_color='white').save(png)
    svg = png.with_suffix('.svg')
    matrix = qr.get_matrix()
    size = len(matrix)
    squares = ''.join(f'M{x},{y}h1v1h-1z' for y, row in enumerate(matrix) for x, dark in enumerate(row) if dark)
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{size*20}" height="{size*20}" '
                   f'viewBox="0 0 {size} {size}"><rect width="100%" height="100%" fill="white"/>'
                   f'<path d="{squares}" fill="{NAVY}"/></svg>\n')
    with pymupdf.open(svg) as doc:
        pixmap = doc[0].get_pixmap()
        raster = Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples)
        for image in (Image.open(png).convert('RGB'), raster):
            decoded = zxingcpp.read_barcode(image)
            assert decoded and decoded.text == url, (name, decoded)
    print(f'{name}: PNG + SVG → {url}')
