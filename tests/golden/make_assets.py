"""一次性產生 tests/golden/assets/ 的 6 張合成圖片（已提交到 git，測試不會執行這個檔案）。

    python tests/golden/make_assets.py

圖片內容是純幾何圖形（模擬截圖的色塊與照片），沒有任何真實畫面。
涵蓋 PDF 截圖處理的各種情況：RGB、RGBA（透明）、調色盤（P 模式）、超過 1500 px 的大圖（縮圖）。
重新產生後 PNG 位元組可能隨 Pillow 版本不同；golden 基準是以這些已提交的檔案記錄的，不要隨意重新產生。
"""

import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _screen(size, mode, bg, bars):
    im = Image.new(mode, size, bg)
    d = ImageDraw.Draw(im)
    w, h = size
    d.rectangle([0, h - 40, w, h], fill=bars[0])  # 工作列
    d.rectangle([0, 0, w, 32], fill=bars[1])  # 標題列
    for k in range(6):
        y = 60 + k * (h - 140) // 6
        d.rectangle([40, y, w // 3, y + 24], fill=bars[2])
        d.rectangle([w // 3 + 30, y, w - 60, y + 24], outline=bars[1], width=2)
    d.ellipse([w - 200, h - 36, w - 170, h - 6], fill=bars[2])
    return im


def main():
    os.makedirs(OUT, exist_ok=True)
    _screen((1920, 1080), "RGB", (236, 240, 244), [(30, 40, 60), (60, 90, 140), (80, 160, 90)]).save(
        os.path.join(OUT, "shot_rgb.png"), optimize=True)
    _screen((1366, 768), "RGB", (250, 250, 250), [(20, 20, 20), (150, 60, 60), (200, 160, 40)]).save(
        os.path.join(OUT, "shot_small.png"), optimize=True)
    rgba = _screen((1280, 720), "RGBA", (255, 255, 255, 0), [(10, 10, 80, 255), (40, 120, 200, 200), (220, 60, 60, 128)])
    rgba.save(os.path.join(OUT, "shot_rgba.png"), optimize=True)
    pal = _screen((1024, 576), "RGB", (245, 245, 220), [(0, 0, 0), (0, 100, 0), (200, 0, 200)]).convert(
        "P", palette=Image.ADAPTIVE, colors=8)
    pal.save(os.path.join(OUT, "shot_palette.png"), optimize=True)
    _screen((2400, 1350), "RGB", (230, 230, 230), [(0, 0, 0), (0, 70, 120), (120, 120, 0)]).save(
        os.path.join(OUT, "shot_wide.png"), optimize=True)
    photo = Image.new("RGB", (800, 600), (120, 150, 170))
    d = ImageDraw.Draw(photo)
    d.rectangle([0, 400, 800, 600], fill=(90, 110, 70))
    d.rectangle([300, 200, 520, 420], fill=(180, 180, 190), outline=(40, 40, 40), width=4)
    d.ellipse([600, 40, 700, 140], fill=(250, 220, 120))
    photo.save(os.path.join(OUT, "photo.png"), optimize=True)


if __name__ == "__main__":
    main()
