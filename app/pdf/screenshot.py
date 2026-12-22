"""日報截圖附件（原 Word 範本）的重現：封面、目錄（含頁碼）、
各章節標題與截圖。座標與間距取自原始 Word 輸出的 PDF；頁首、標題與書籤文字來自文件格式設定檔（profile.screenshots）。

截圖一律縮放到內容寬度 487.3pt（原範本每張都是 487.3 × 274.1）。
章節第一層一定換頁；第二層依範本設定（page_break）決定是否換頁，放不下時自動換頁。
最後可以有一節文字總結（設定檔 screenshots.summary，見 app/summary.py）：章節 → 群組 → 項目三層標題加條列。
"""

from reportlab.lib.utils import ImageReader

from . import fonts
from .cover import DOT_EM, GRAY_TEXT, HEAD_COLOR, PAGE_H, PAGE_W, dot_leader, text, wrap

H2_COLOR = (0.118, 0.369, 0.624)
CONTENT_X = 54.0
CONTENT_W = 487.3
BOTTOM = PAGE_H - 72.0
IMG_GAP = 7.73
# 文字總結的版面（取自原始 Word 輸出）：條列符號與文字的左緣、右緣、行距
BULLET_X, BULLET_TEXT_X, BULLET_RIGHT, BULLET_PITCH, BULLET_SIZE = 68.2, 82.1, 541.3, 21.97, 12
H1_TOP, NEW_PAGE_TOP = 77.36, 76.97


def F(bold=False):
    return fonts.font("Calibri", bold=bold)


def font_for(s, bold=False):
    """Calibri 沒有的字（中文）改用中文字型。"""
    return F(bold) if fonts.has_glyphs(F(bold), s) else fonts.cjk()


def bullet_lines(s):
    """一則條列依寬度換行；沒有空白可斷的長字串（中文、長檔名）逐字切開。"""
    width = BULLET_RIGHT - BULLET_TEXT_X
    fn = font_for(s)
    out = []
    for line in wrap(s, width) if fn == F() else [s]:
        cur = ""
        for ch in line:
            if cur and fonts.width(cur + ch, fn, BULLET_SIZE) > width + 1.0:
                out.append(cur.rstrip())
                cur = ch.lstrip()
            else:
                cur += ch
        out.append(cur.rstrip())
    return out


def jpeg_reader(path, max_px=1500):
    """截圖以 JPEG 嵌入（約 220 dpi、品質 82），避免 PNG 原檔讓 PDF 過大。"""
    import io

    from PIL import Image

    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, "white")
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")
    if max(im.size) > max_px:
        im.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True)
    buf.seek(0)
    return ImageReader(buf)


class ScreenshotDoc:
    def __init__(self, sections, logo_path, profile=None, fields=None, summary=None):
        """sections: [{'code','title','level','page_break','images':[path,...]}]
        profile 為 None 時用目前程式的設定檔。summary：summary.outline() 的結果，None = 沒有文字總結。
        fields：文字範本的欄位（cover.format_fields() 的結果，與封面相同）；None 時只有專案名稱、文件名稱與承攬商。"""
        if profile is None:
            from ..profile import current

            profile = current()
        self.sections = sections
        self.logo = logo_path
        self.S = profile.screenshots
        if fields is None:
            ident = profile.identity
            fields = {"project_title": ident.project_title, "document_title": ident.document_title,
                      "contractor": ident.contractor}
        self.fields = dict(fields)
        self.toc_pages = {}
        self.summary = summary

    def fmt(self, template):
        return template.format(**self.fields)

    # ---------------------------------------------------------- 版面
    def _layout_body(self, first_page_no):
        pages = []  # list of list of ops: ("h1"/"h2", code, title, top) / ("img", path, top, h)
        cur = None
        y = None
        last = None  # 上一個元素類型
        page_no = first_page_no - 1

        def new_page():
            nonlocal cur, y, last, page_no
            cur = []
            pages.append(cur)
            page_no += 1
            y = None
            last = None

        for sec in self.sections:
            lvl = sec["level"]
            if lvl == 1:
                new_page()
                cur.append(("h1", sec["code"], sec["title"], 77.36))
                last = "h1"
                y = 77.36
            else:
                if cur is None or sec.get("page_break"):
                    new_page()
                if last is None:
                    top = 76.97
                elif last == "h1":
                    top = 109.97
                elif last == "img":
                    top = y + 11.1
                else:
                    top = y + 32.61
                # 標題與第一張圖需放在同一頁
                first_h = self._img_h(sec["images"][0]) if sec["images"] else 0
                if last is not None and top + 25.95 + first_h > BOTTOM:
                    new_page()
                    top = 76.97
                cur.append(("h2", sec["code"], sec["title"], top))
                last = "h2"
                y = top
            self.toc_pages[sec["code"]] = page_no
            for path in sec["images"]:
                h = self._img_h(path)
                if last == "h1":
                    top = y + 29.26
                elif last == "h2":
                    top = y + 25.95
                elif last == "img":
                    top = y + IMG_GAP
                else:
                    top = 73.66
                if top + h > BOTTOM and last == "img":
                    new_page()
                    top = 73.66
                cur.append(("img", path, top, h))
                y = top + h
                last = "img"
        if self.summary is not None:
            self._layout_summary(pages, first_page_no)
        return pages

    def _layout_summary(self, pages, first_page_no):
        """文字總結：自成一頁起；標題和它下面的第一則條列放在同一頁，一則條列不拆頁（比一頁長才拆）。"""
        code, title, groups = self.summary
        cur = [("h1", code, title, H1_TOP)]
        pages.append(cur)
        self.toc_pages[code] = first_page_no + len(pages) - 1
        last, y = "h1", H1_TOP  # y：上一個元素的上緣

        def new_page():
            nonlocal cur, last
            cur = []
            pages.append(cur)
            last = None

        def block(lines):  # 一則條列佔的高度
            return (len(lines) - 1) * BULLET_PITCH + BULLET_SIZE

        def fits(top, height):
            return top + height <= BOTTOM

        # 整則放得進新的一頁才要求整則同頁；更長的只要求第一行跟著標題，其餘拆頁
        limit = BOTTOM - (109.97 + 28.9 + 25.05)

        def keep(lines):
            return block(lines) if block(lines) <= limit else BULLET_SIZE

        for g_code, g_title, items in groups:
            wrapped = [[bullet_lines(b) for b in bullets] for _, _, bullets in items]
            first = keep(wrapped[0][0]) if wrapped[0] else 0
            top = {None: NEW_PAGE_TOP, "h1": 109.97, "bullet": y + 22.8, "h3": y + 29.1}[last]
            if last is not None and not fits(top, 28.9 + 25.05 + first):
                new_page()
                top = NEW_PAGE_TOP
            cur.append(("h2", g_code, g_title, top))
            self.toc_pages[g_code] = first_page_no + len(pages) - 1
            last, y = "h2", top
            for (i_code, i_title, _), bullets in zip(items, wrapped):
                top = {None: NEW_PAGE_TOP, "h2": y + 28.9, "bullet": y + 22.5, "h3": y + 28.9}[last]
                if last not in (None, "h2") and not fits(top, 25.05 + (keep(bullets[0]) if bullets else 0)):
                    new_page()
                    top = NEW_PAGE_TOP
                cur.append(("h3", i_code, i_title, top))
                self.toc_pages[i_code] = first_page_no + len(pages) - 1
                last, y = "h3", top
                for lines in bullets:
                    top = {None: NEW_PAGE_TOP, "h3": y + 25.05, "bullet": y + BULLET_PITCH}[last]
                    if last is not None and not fits(top, keep(lines)):
                        new_page()
                        top = NEW_PAGE_TOP
                    for n, line in enumerate(lines):
                        if n and not fits(top, BULLET_SIZE):
                            new_page()
                            top = NEW_PAGE_TOP
                        cur.append(("bullet", line, n == 0, top))
                        last, y = "bullet", top
                        top += BULLET_PITCH

    @staticmethod
    def _img_h(path):
        iw, ih = ImageReader(path).getSize()
        return CONTENT_W * ih / iw

    def _toc_entries(self):
        entries = [(s["level"], s["code"], s["title"]) for s in self.sections]
        if self.summary is not None:
            code, title, groups = self.summary
            entries.append((1, code, title))
            for g_code, g_title, items in groups:
                entries.append((2, g_code, g_title))
                entries += [(3, i_code, i_title) for i_code, i_title, _ in items]
        return entries

    def _layout_toc(self):
        """回傳 [[(level, code, title, top), ...], ...]（每頁）。"""
        pages, cur = [], []
        prev = None
        top = 107.57
        for lvl, code, title in self._toc_entries():
            if prev is not None:
                step = {(1, 1): 23.04, (1, 2): 22.65, (2, 1): 21.1, (3, 1): 21.1}.get((prev, lvl), 14.64)
                top += step
            size = 14.04 if lvl == 1 else 12
            if top + size > 762.0:
                pages.append(cur)
                cur = []
                top = 76.1
            cur.append((lvl, code, title, top))
            prev = lvl
        pages.append(cur)
        return pages

    # ---------------------------------------------------------- 繪製
    def _header(self, cv, title_page=False):
        if title_page:
            cv.drawImage(self.logo, 384.75, PAGE_H - 25.65 - 45.05, 149.32, 45.05, mask="auto")
            return
        cv.drawImage(self.logo, 383.25, PAGE_H - 24.85 - 45.05, 149.32, 45.05, mask="auto")
        text(cv, self.fmt(self.S.header_line1), 54.0, 37.53, 9.96, color=GRAY_TEXT)
        text(cv, self.fmt(self.S.header_line2), 54.0, 49.77, 9.96, color=GRAY_TEXT)

    def _draw_toc_line(self, cv, lvl, code, title, top):
        if lvl == 1:
            size, bold = 14.04, True
            label = f"{code} {title.upper()}"
            num_right, anchor = 504.14, 494.86 - DOT_EM[True] * 14.04
        else:  # 第二、三層
            size, bold = 12, False
            label = f"{code} {title}"
            num_right, anchor = 504.9, 54.02
        num = str(self.toc_pages.get(code, ""))
        end = 54.0
        if "​" in title:
            # 原範本此兩行編號以 Times New Roman 呈現
            end += text(cv, code, 54.0, top - 0.41, size, font=fonts.font("Times New Roman"))
            end += text(cv, " " + title.replace("​", "").strip(), end, top, size, bold)
        else:
            label = label.replace("​", "")
            end += text(cv, label, 54.0, top, size, bold, font=font_for(label, bold))
        nw = fonts.width(num, F(bold), size)
        dot_leader(cv, end, num_right - nw, top, size, bold, anchor)
        text(cv, num, num_right - nw, top, size, bold)
        if num:
            from .cover import link

            link(cv, f"ss_{code}", 54.0, top, num_right, size)

    def render(self, cv):
        toc = self._layout_toc()
        body_first = 1 + len(toc) + 1
        body = self._layout_body(body_first)  # 先算頁碼
        total = 1 + len(toc) + len(body)

        # 封面（PDF 書籤：Screenshot → Contents → 各章節）
        cv.bookmarkPage("ss_cover")
        cv.addOutlineEntry(self.fmt(self.S.outline_root), "ss_cover", level=0)
        self._header(cv, title_page=True)
        title_lines = self.fmt(self.S.title).split("\n")
        contents = self.fmt(self.S.contents_title)
        first_top = 382.76 if len(title_lines) == 1 else 377.36  # 設定檔用 \n 指定換行
        for i, line in enumerate(title_lines):
            w = fonts.width(line, F(), 27.96)
            text(cv, line, (PAGE_W - w) / 2, first_top + 51.26 * i, 27.96)
        cv.showPage()

        for i, entries in enumerate(toc):
            self._header(cv)
            if i == 0:
                cv.bookmarkPage("ss_toc")
                cv.addOutlineEntry(contents, "ss_toc", level=1)
                text(cv, contents, 54.0, 77.93, 15.96, True)
            for e in entries:
                self._draw_toc_line(cv, *e)
            cv.showPage()

        prev_level = 0
        for ops in body:
            self._header(cv)
            for op in ops:
                if op[0] in ("h1", "h2", "h3"):
                    _, code, title, top = op
                    cv.bookmarkPage(f"ss_{code}", fit="XYZ", left=0, top=PAGE_H - top + 30)
                    lvl = min(int(op[0][1]), prev_level + 1)
                    cv.addOutlineEntry(f"{code} {title.replace(chr(0x200b), '').strip()}", f"ss_{code}", level=lvl)
                    prev_level = lvl
                if op[0] == "h1":
                    _, code, title, top = op
                    end = 54.0 + text(cv, code, 54.0, top, 18, True, HEAD_COLOR)
                    text(cv, title, end + 5.05, top, 18, True, HEAD_COLOR, font=font_for(title, True))
                elif op[0] in ("h2", "h3"):
                    _, code, title, top = op
                    size, x = 15.96 if op[0] == "h2" else 14.04, self.S.level2_x
                    title = title.replace("​", "").strip()
                    end = x + text(cv, code, x, top, size, False, H2_COLOR)
                    text(cv, title, end + 4.53, top, size, False, H2_COLOR, font=font_for(title))
                elif op[0] == "bullet":
                    _, line, is_first, top = op
                    if is_first:
                        text(cv, "o", BULLET_X, top, BULLET_SIZE)
                    text(cv, line, BULLET_TEXT_X, top, BULLET_SIZE, font=font_for(line))
                else:
                    _, path, top, h = op
                    cv.drawImage(jpeg_reader(path), CONTENT_X, PAGE_H - top - h, CONTENT_W, h)
            cv.showPage()
        return total
