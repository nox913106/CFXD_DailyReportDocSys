"""日報封面（原 Word 範本）的重現。

所有座標取自原始 Word 輸出的 PDF（A4，單位 pt，自頁面頂端起算的 top）。
Calibri 基線 = top + 0.75 × 字級。
記錄筆數變多時表格會自動換頁，目錄頁碼與「Page x of N」跟著更新。

文字（標題、表頭、欄位名稱與每列高度）來自文件格式設定檔（profile.cover、profile.records）；
版面座標仍寫在這裡。
"""

from dataclasses import dataclass, field

from . import fonts

PAGE_W, PAGE_H = 595.32, 841.92
BOTTOM_LIMIT = PAGE_H - 72  # 下邊界 1440 twips
HEAD_COLOR = (0.216, 0.298, 0.502)
GRAY_TEXT = (0.349, 0.349, 0.349)
SHADE = (0.922, 0.91, 0.925)
LINE_W = 0.48
ROW_H = 15.12
TEXT_DY = 2.64  # 列上框線到文字 top
CELL_PAD = 5.4
TITLE_TOPS = (223.5, 274.8)  # 封面標題各行的 top（多於兩行時再往下 51.3）
COUNT_TOPS = (132.86, 147.5, 162.14)  # New / Known / False Alarm 各行的 top（多於三行時再往下 14.64）


def _nth(tops, i, pitch):
    """第 i 行的 top：先用量測值，超出時依最後一行加上固定間距。"""
    return tops[i] if i < len(tops) else tops[-1] + pitch * (i - len(tops) + 1)


def F(bold=False):
    return fonts.font("Calibri", bold=bold)


def text(cv, s, x, top, size=12, bold=False, color=(0, 0, 0), font=None):
    fn = font or F(bold)
    cv.setFillColorRGB(*color)
    cv.setFont(fn, size)
    asc = 0.75 if fn.startswith("Calibri") else 0.7896
    cv.drawString(x, PAGE_H - (top + asc * size), s)
    return fonts.width(s, fn, size)


def ctext(cv, s, cx, top, size=12, bold=False, color=(0, 0, 0)):
    w = fonts.width(s, F(bold), size)
    text(cv, s, cx - w / 2, top, size, bold, color)


def hline(cv, y, x0, x1, w=LINE_W):
    cv.setLineWidth(w)
    cv.setStrokeColorRGB(0, 0, 0)
    cv.line(x0, PAGE_H - y, x1, PAGE_H - y)


def vline(cv, x, y0, y1, w=LINE_W):
    cv.setLineWidth(w)
    cv.setStrokeColorRGB(0, 0, 0)
    cv.line(x, PAGE_H - y0, x, PAGE_H - y1)


def shade(cv, x0, y0, x1, y1):
    cv.setFillColorRGB(*SHADE)
    cv.rect(x0, PAGE_H - y1, x1 - x0, y1 - y0, stroke=0, fill=1)


def wrap(s, width, size=12, bold=False):
    import re

    out = []
    for para in (s or "").split("\n"):
        words = re.split(r"(\s+)", para)
        cur = ""
        for w in words:
            trial = cur + w
            if cur and fonts.width(trial.rstrip(), F(bold), size) > width + 1.0:
                out.append(cur.rstrip())
                cur = w.lstrip()
            else:
                cur = trial
        out.append(cur.rstrip())
    return out or [""]


DOT_EM = {False: 0.25, True: 0.26502}  # Calibri「.」字寬（em），點狀定位點以此為間距


def dot_leader(cv, text_end, num_start, top, size, bold, anchor):
    """Word 點狀定位點：點落在以 anchor 為基準的固定格線上，逐點繪製。"""
    d = DOT_EM[bold] * size
    first = anchor - ((anchor - (text_end + 1.3)) // d) * d
    while first < text_end + 1.3:
        first += d
    n = int((num_start - 0.5 - first) // d)
    fn = F(bold)
    cv.setFont(fn, size)
    cv.setFillColorRGB(0, 0, 0)
    base = PAGE_H - (top + 0.75 * size)
    for k in range(max(n, 0)):
        cv.drawString(first + k * d, base, ".")


@dataclass
class Page:
    ops: list = field(default_factory=list)  # callables(cv, page_no, total)
    kind: str = "body"  # cover / body


def format_fields(data, profile):
    """封面文字範本可用的欄位（fmt.TEXT_FIELDS）：cover_data() 的值加上設定檔的專案名稱等。"""
    ident = profile.identity
    return {
        "doc_no": data["doc_no"],
        "contractor_doc_no": data["contractor_doc_no"],
        "issue_purpose": data["issue_purpose"],
        "revision": data["revision"],
        "date_dot": data["date_dot"],
        "author": data["author"],
        "approver": data["approver"],
        "month_label": data["month_label"],
        "month_label_upper": data["month_label"].upper(),
        "project_title": ident.project_title,
        "document_title": ident.document_title,
        "contractor": ident.contractor,
        "alarm_new": data["alarm_new"],
        "alarm_known": data["alarm_known"],
        "alarm_false": data["alarm_false"],
    }


class CoverDoc:
    """data 欄位見 report_pdf.cover_data()。profile 為 None 時用目前程式的設定檔。"""

    def __init__(self, data, logo_path, profile=None):
        if profile is None:
            from ..profile import current

            profile = current()
        self.d = data
        self.logo = logo_path
        self.P = profile
        self.C = profile.cover
        self.f = format_fields(data, profile)
        self.pages = []
        self.toc = {}  # key -> page number

    def fmt(self, template):
        return self.P.fmt(template, **self.f)

    # ------------------------------------------------------------ 共用
    def _header_footer(self, cv, n, total, first):
        d = self.d
        if first:
            cv.drawImage(self.logo, 384.75, PAGE_H - 25.65 - 45.05, 149.32, 45.05, mask="auto")
            return
        cv.drawImage(self.logo, 383.25, PAGE_H - 24.85 - 45.05, 149.32, 45.05, mask="auto")
        text(cv, self.fmt(self.C.header_line1), 54.0, 37.53, 9.96, color=GRAY_TEXT)
        text(cv, self.fmt(self.C.header_line2), 54.0, 49.77, 9.96, color=GRAY_TEXT)
        top = 782.02
        text(cv, d["doc_no"], 59.42, top)
        text(cv, f"Rev. {d['revision']}", 247.01, top)
        text(cv, d["date_dot"], 346.87, top)
        x = 470.86
        x += text(cv, "Page ", x, top)
        x += text(cv, str(n), x, top, bold=True)
        x += text(cv, " of ", x, top)
        text(cv, str(total), x, top, bold=True)

    def _heading(self, page, num, title, top):
        def op(cv, n, total):
            text(cv, str(num), 54.0, top, 18, True, HEAD_COLOR)
            text(cv, title, 68.18, top, 18, True, HEAD_COLOR)

        page.ops.append(op)

    def new_page(self, kind="body"):
        p = Page(kind=kind)
        self.pages.append(p)
        return p

    # ------------------------------------------------------------ 版面
    def layout(self):
        self.pages = []
        self._cover()
        self._contents()
        self._list_of_tables()
        self._revision_control()
        self._reports_control()
        self._inspection_record()
        self._onsite_record()
        self._true_alarm()

    def _opt(self, name, default):
        """cover.layout 的可選座標；沒有設定時用內建版面。"""
        value = getattr(self.C.layout, name)
        return default if value is None else value

    @property
    def _head_shift(self):
        """section_heading_top 讓第 2–4 章的標題移動時，跟著固定位置走的文字與表格一起移動。"""
        return self._opt("section_heading_top", 99.32) - 99.32

    def _cover(self):
        p = self.new_page("cover")
        titles = [self.fmt(t) for t in self.C.title_lines]
        rows = [(r.label, self.fmt(r.value)) for r in self.C.identity_rows]

        def op(cv, n, total):
            for i, title in enumerate(titles):
                ctext(cv, title, PAGE_W / 2, _nth(TITLE_TOPS, i, 51.3), 27.96)
            y = 397.49
            for label, value in rows:
                text(cv, label, 79.94, y + 3.84)
                text(cv, value, 193.13, y + 3.84)
                y += 17.52
            for i in range(len(rows) + 1):
                hline(cv, 397.49 + 17.52 * i, 74.78 - 0.24, 520.66 + 0.24)
            for x in (74.54, 187.73, 520.9):
                vline(cv, x, 397.49, 397.49 + 17.52 * len(rows))

        p.ops.append(op)

    def _toc_line(self, cv, top, prefix, title, key, size, bold, end_x, num_end):
        x = 54.0
        if prefix:
            text(cv, prefix, x, top, size, bold)
            x = 64.19 if size > 13 else x
        x += text(cv, title, x, top, size, bold)
        num = str(self.toc.get(key, ""))
        nw = fonts.width(num, F(bold), size)
        anchor = end_x - DOT_EM[bold] * size
        dot_leader(cv, x, min(num_end - nw, end_x + 0.5), top, size, bold, anchor)
        text(cv, num, num_end - nw, top, size, bold)
        if num:  # 目錄可點：連到該頁
            link(cv, f"cov{num}", 54.0, top, num_end, size)

    def _contents(self):
        p = self.new_page()
        entries = [(e.prefix, self.fmt(e.title), e.key) for e in self.C.contents]
        tops = [107.57, 130.61, 153.77, 176.81, 199.85, 223.01]
        heading = self.C.contents_title

        def op(cv, n, total):
            text(cv, heading, 54.0, 77.93, 15.96, True)
            for (prefix, title, key), top in zip(entries, tops):
                self._toc_line(cv, top, prefix, title, key, 14.04, True, 494.86, 504.14)

        p.ops.append(op)

    def _list_of_tables(self):
        p = self.toc_page_lot = self.new_page()
        self.toc["lot"] = len(self.pages)
        items = [(self.fmt(t), f"t{i}") for i, t in enumerate(self.C.tables, 1)]
        heading = self.C.tables_title

        def op(cv, n, total):
            text(cv, heading, 54.0, 94.49, 15.96, True)
            for i, (title, key) in enumerate(items):
                self._toc_line(cv, 119.06 + 14.68 * i, None, title, key, 12, False, 498.12, 505.14)

        p.ops.append(op)

    def _revision_control(self):
        p = self.new_page()
        self.toc["rev"] = len(self.pages)
        d = self.d
        xs = [54.24, 107.18, 194.21, 236.09, 383.83, 462.1, 541.18]
        rows = d["revisions"]
        table_top = self._opt("revision_table_top", 138.14)
        heading, heads, bullet = self.C.revision_title, self.C.revision_heads, self.C.revision_bullet

        def op(cv, n, total):
            text(cv, heading, 54.0, 94.49, 15.96, True)
            y = table_top
            for i, h in enumerate(heads):
                ctext(cv, h, (xs[i] + xs[i + 1]) / 2, y + 2.64, bold=True)
            for r in rows:
                y += 16.32
                vals = [str(r["rev"]), r["date"], r["status"], None, r["author"], r["approval"]]
                for i, v in enumerate(vals):
                    if v is not None:
                        ctext(cv, v, (xs[i] + xs[i + 1]) / 2, y + 2.96)
                text(cv, bullet, 242.2, y + 2.1, 12)
                text(cv, r["changes"], 255.65, y + 2.96)
            bottom = table_top + 16.32 * (len(rows) + 1)
            for i in range(len(rows) + 2):
                hline(cv, table_top + 16.32 * i, 54.48 - 0.24, 540.94 + 0.24)
            for x in xs:
                vline(cv, x, table_top, bottom)

        p.ops.append(op)

    def _reports_control(self):
        p = self.new_page()
        self.toc["s1"] = self.toc["t1"] = len(self.pages)
        d = self.d
        xs = [74.54, 123.98, 216.05, 322.51, 520.9]
        n_rows = max(self._opt("reports_min_rows", 30), len(d["reports"]))
        heading_top = self._opt("section_heading_top", 98.48)
        table_top = self._opt("reports_table_top", 128.06)
        head_h = self._opt("reports_header_height", 29.16)
        # 原始列高：15.24 / 15.12 交錯
        base = [15.24, 15.12, 15.12, 15.12, 15.12, 15.24, 15.15, 15.12, 15.12, 15.24, 15.12, 15.12, 15.12, 15.24,
                15.12, 15.12, 15.12, 15.24, 15.14, 15.12, 15.12, 15.24, 15.12, 15.12, 15.12, 15.12, 15.24, 15.12,
                15.12, 15.24]
        pitches = [base[i] if i < len(base) else 15.15 for i in range(n_rows)]
        heading, heads = self.fmt(self.C.headings[0]), self.C.reports_control_heads
        caption = self.fmt(self.C.tables[0])

        def op(cv, n, total):
            self._heading_draw(cv, 1, heading, heading_top)
            top = table_top
            shade(cv, xs[0] + 0.24, top + 0.24, xs[-1] - 0.24, top + head_h - 0.24)
            # 表頭文字垂直置中（內建高度 29.16 時與原範本座標相同）
            label_top = 137.78 if head_h == 29.16 and top == 128.06 else top + (head_h - 15.12) / 2 + 2.64
            for i, h in enumerate(heads):
                ctext(cv, h, (xs[i] + xs[i + 1]) / 2, label_top)
            y = top + head_h
            lines = [top, y]
            for i in range(n_rows):
                vals = [str(i + 1)] + (list(d["reports"][i]) if i < len(d["reports"]) else ["", "", ""])
                for k, v in enumerate(vals):
                    if v:
                        ctext(cv, v, (xs[k] + xs[k + 1]) / 2, y + 2.64)
                y += pitches[i]
                lines.append(y)
            for ly in lines:
                hline(cv, ly, xs[0] + 0.24 - 0.24, xs[-1] + 0.24 - 0.24)
            for x in xs:
                vline(cv, x, top, y)
            ctext(cv, caption, PAGE_W / 2, y + 2.91)

        p.ops.append(op)

    def _heading_draw(self, cv, num, title, top):
        text(cv, str(num), 54.0, top, 18, True, HEAD_COLOR)
        text(cv, title, 68.18, top, 18, True, HEAD_COLOR)

    # ---- 表格流（可跨頁）
    def _flow_table(self, page, start_top, x0, split, x1, rows, caption, caption_key, label_pad=5.4):
        """rows: [("section", 標題) | ("row", 標籤, 值, 最小列高) | ("image", 標籤, [路徑], 高度)]"""
        y = start_top
        cur = page
        segs = []  # (page, [(kind, y0, y1, payload)])
        seg = []
        for row in rows:
            kind = row[0]
            if kind == "section":
                h = row[2] if len(row) > 2 else ROW_H
            elif kind == "row":
                lines = wrap(row[2], x1 - split - 2 * CELL_PAD)
                llines = wrap(row[1], split - x0 - 2 * CELL_PAD)
                h = max(row[3], 14.64 * max(len(lines), len(llines)) + 0.48)
            else:
                h = row[3]
            if y + h > BOTTOM_LIMIT and seg:
                segs.append((cur, seg, y))
                cur = self.new_page()
                seg = []
                y = 76.1
            seg.append((kind, y, y + h, row))
            y += h
        segs.append((cur, seg, y))
        last_page = cur
        self.toc[caption_key] = self.pages.index(last_page) + 1

        for pg, seg, bottom in segs:
            def op(cv, n, total, seg=seg, bottom=bottom, is_last=(pg is last_page)):
                if not seg:
                    return
                top = seg[0][1]
                for kind, y0, y1, row in seg:
                    if kind == "section":
                        shade(cv, x0 + 0.24, y0 + 0.24, x1 - 0.24, y1 - 0.24)
                        text(cv, row[1], x0 + label_pad, y0 + TEXT_DY, bold=True)
                    elif kind == "row":
                        shade(cv, x0 + 0.24, y0 + 0.24, split - 0.24, y1 - 0.24)
                        llines = wrap(row[1], split - x0 - 2 * CELL_PAD)
                        vlines_ = wrap(row[2], x1 - split - 2 * CELL_PAD)
                        if len(llines) < len(vlines_):
                            ltop = y0 + (y1 - y0 - 14.64 * len(llines)) / 2
                        else:
                            ltop = y0 + TEXT_DY + max(0.0, (y1 - y0 - 15.12 - 14.64 * (len(vlines_) - 1)) / 2)
                        for i, s in enumerate(llines):
                            text(cv, s, x0 + label_pad, ltop + 14.64 * i)
                        for i, s in enumerate(vlines_):
                            text(cv, s, split + CELL_PAD, y0 + TEXT_DY + 14.64 * i)
                    else:
                        shade(cv, x0 + 0.24, y0 + 0.24, split - 0.24, y1 - 0.24)
                        text(cv, row[1], x0 + label_pad, (y0 + y1) / 2 - 4.91)
                        imgs = row[2]
                        if not imgs:
                            text(cv, self.C.na_text, split + CELL_PAD, y0 + TEXT_DY)
                        else:
                            _draw_images(cv, imgs, split + CELL_PAD, y0 + 3, x1 - split - 2 * CELL_PAD, y1 - y0 - 6)
                    hline(cv, y0, x0 + 0.24 - 0.24, x1)
                hline(cv, bottom, x0, x1)
                vline(cv, x0, top, bottom)
                vline(cv, x1, top, bottom)
                for kind, y0, y1, row in seg:
                    if kind != "section":
                        vline(cv, split, y0, y1)
                if is_last:
                    ctext(cv, caption, PAGE_W / 2, bottom + 2.91)

            pg.ops.append(op)
        return last_page

    def _narrative_page(self, key, num, top, summary):
        """章節標題（與報告說明文字）的頁面；回傳 (頁面, 表格開始的 top)。
        report.narrative = false 時不畫說明文字，表格從 cover.layout.record_table_top_without_narrative 開始。"""
        p = self.new_page()
        self.toc[key] = len(self.pages)
        heading = self.fmt(self.C.headings[num - 1])
        narrative = self.P.report.narrative

        shift = self._head_shift

        def op(cv, n, total):
            self._heading_draw(cv, num, heading, top + shift)
            if narrative:
                for i, s in enumerate(wrap(summary, 487.18)):
                    text(cv, s, 54.0, 131.06 + shift + 14.64 * i)

        p.ops.append(op)
        if not narrative:
            return p, self.C.layout.record_table_top_without_narrative
        extra = 14.64 * (len(wrap(summary, 487.18)) - 1)
        return p, 158.18 + shift + extra

    def _record_rows(self, block, records, photo=None):
        """一個紀錄區塊（每筆一個區段標題 + 各欄位）的表格列；沒有紀錄時畫一筆全部 N/A。
        photo(i)：第 i 筆的照片清單（kind = "photo" 的欄位）。"""
        na = self.C.na_text
        rows = []
        for i, rec in enumerate(records or [None]):
            rows.append(("section", block.section_title, block.section_height))
            for f in block.fields:
                if f.kind == "photo":
                    imgs = photo(i) if photo else []
                    if imgs:
                        rows.append(("image", f.label, imgs, f.image_height))
                    else:
                        rows.append(("row", f.label, na, f.height))
                    continue
                rows.append(("row", f.label, (rec or {}).get(f.key) or na, f.height))
        return rows

    def _inspection_record(self):
        d = self.d
        p, start = self._narrative_page("s2", 2, 99.32, d["inspection_summary"])
        shift = self.P.records.shift
        rows = [("section", shift.section_title, shift.section_height)]
        rows += [("row", r.label, d[r.value], r.height) for r in shift.rows]
        rows += self._record_rows(self.P.records.issue, d["issues"])
        self._flow_table(p, start, 67.46, 216.05, 527.98, rows, self.fmt(self.C.tables[1]), "t2")

    def _onsite_record(self):
        d = self.d
        p, start = self._narrative_page("s3", 3, 99.32, d["onsite_summary"])
        # 照片只放在第一筆現場作業；沒有照片時是一列 N/A
        rows = self._record_rows(self.P.records.onsite, d["onsite"],
                                 photo=lambda i: d["onsite_images"] if i == 0 else [])
        rows += self._record_rows(self.P.records.system_update, d["system_updates"])
        self._flow_table(p, start, 70.94, 184.1, 524.38, rows, self.fmt(self.C.tables[2]), "t3")

    def _true_alarm(self):
        d = self.d
        block = self.P.records.true_alarm
        na = self.C.na_text
        heading = self.fmt(self.C.headings[3])
        count_lines = [self.fmt(s) for s in self.C.alarm_count_lines]
        if self.P.report.alarm_counts:
            first_top = 174.62 + self._head_shift
        else:  # 沒有 New / Known / False 計數：表格從 cover.layout 指定的位置開始
            first_top = self.C.layout.true_alarm_table_top_without_counts
        records = d["true_alarms"] or [None]
        first = True
        for idx, rec in enumerate(records):
            p = self.new_page()
            if first:
                self.toc["s4"] = len(self.pages)

            def op(cv, n, total, first=first):
                if first:
                    self._heading_draw(cv, 4, heading, self._opt("section_heading_top", 101.12))
                    for i, s in enumerate(count_lines):
                        text(cv, s, 54.0, _nth(COUNT_TOPS, i, 14.64) + self._head_shift)

            p.ops.append(op)
            r = rec or {}
            # 截圖列一定畫（只有第一筆放圖，其餘 N/A）
            imgs = d["alarm_images"] if idx == 0 else []
            rows = [("section", block.section_title, block.section_height)]
            for f in block.fields:
                if f.kind == "photo":
                    rows.append(("image", f.label, imgs, f.image_height))
                else:
                    rows.append(("row", f.label, r.get(f.key) or na, f.height))
            caption = self.fmt(self.C.tables[3]) if idx == len(records) - 1 else ""
            self._flow_table(p, first_top if first else 76.1, 54.24, 153.26, 541.18, rows, caption, "t4")
            first = False

    # ------------------------------------------------------------ 輸出
    def render(self, cv, page_offset=0, total_override=None):
        self.layout()
        self.layout()  # 第二次：目錄頁碼已知
        total = len(self.pages)
        # PDF 書籤：目錄、表目錄、修訂紀錄與第 1–4 章（順序與 cover.outline 相同）
        pages = [2] + [self.toc.get(k) for k in ("lot", "rev", "s1", "s2", "s3", "s4")]
        names = list(zip((self.fmt(t) for t in self.C.outline), pages, strict=True))
        root = self.fmt(self.C.outline_root)
        for i, p in enumerate(self.pages, 1):
            cv.bookmarkPage(f"cov{i}")
            if i == 1:
                cv.addOutlineEntry(root, "cov1", level=0)
            for title, page in names:
                if page == i:
                    cv.addOutlineEntry(title, f"cov{i}", level=1)
            self._header_footer(cv, i, total, p.kind == "cover")
            for op in p.ops:
                op(cv, i, total)
            cv.showPage()
        return total


def link(cv, dest, x0, top, x1, size):
    """目錄的一行做成連結（top 是文字頂端，與 text() 相同的座標）。"""
    cv.linkRect("", dest, (x0, PAGE_H - top - size * 1.25, x1, PAGE_H - top + 1), relative=0, thickness=0)


def _draw_images(cv, paths, x, top, w, h):
    from .screenshot import jpeg_reader

    n = len(paths)
    each_h = (h - 4 * (n - 1)) / n
    y = top
    for p in paths:
        img = jpeg_reader(p)
        iw, ih = img.getSize()
        s = min(w / iw, each_h / ih)
        dw, dh = iw * s, ih * s
        cv.drawImage(img, x, PAGE_H - y - dh, dw, dh)
        y += dh + 4

