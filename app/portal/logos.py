"""專案卡片的客戶 Logo：平台管理員在入口後台上傳，存在入口的資料目錄 logos/<專案>.png（完整備份會包含）。

圖檔不在版本庫裡。只收點陣圖（PNG / JPEG / WebP），一律用 Pillow 重新編碼成 PNG：不保留原檔的中繼資料，
也不收 SVG（SVG 可以帶指令碼）。"""

import io
import os

from flask import current_app
from PIL import Image

from . import registry

MAX_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
BOX = (640, 240)  # 卡片上最高 76px；高解析螢幕也夠用
FORMATS = ("PNG", "JPEG", "WEBP")


class LogoError(ValueError):
    pass


def path(code):
    """code 不是專案代號的格式時 None（不讓它組出其他路徑）。"""
    if not isinstance(code, str) or not registry.CODE_RE.fullmatch(code):
        return None
    return os.path.join(current_app.instance_path, "logos", code + ".png")


def version(code):
    """有 Logo 時回傳修改時間（放在網址上，換圖後瀏覽器會重新抓）；沒有時 None。"""
    p = path(code)
    try:
        return int(os.stat(p).st_mtime) if p else None
    except OSError:
        return None


def save(code, stream):
    dest = path(code)
    if dest is None:
        raise LogoError("專案代號不正確")
    data = stream.read(MAX_BYTES + 1)
    if not data:
        raise LogoError("請選擇圖檔")
    if len(data) > MAX_BYTES:
        raise LogoError("圖檔超過 2 MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in FORMATS:
                raise LogoError("只接受 PNG、JPG 或 WebP（SVG 請先轉成 PNG）")
            if im.width * im.height > MAX_PIXELS:
                raise LogoError("圖片尺寸太大")
            out = im.convert("RGBA")
    except LogoError:
        raise
    except Exception:  # noqa: BLE001  壞檔、截斷、Pillow 拒絕的超大圖
        raise LogoError("這個檔案不是可讀取的圖片") from None
    out.thumbnail(BOX)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".tmp"
    out.save(tmp, "PNG")
    os.replace(tmp, dest)


def remove(code):
    """回傳是否真的刪掉了一個檔案。"""
    p = path(code)
    if p is None or not os.path.isfile(p):
        return False
    os.remove(p)
    return True
