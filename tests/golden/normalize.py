"""PDF 正規化與差異說明（golden 測試用；scripts/pdf_verify.py 內有同一份程式碼的複本，兩邊要一起改）。

reportlab 每次產生 PDF 只有兩處會變：
- Info 的 /CreationDate (D:…) 與 /ModDate (D:…)（長度固定）
- trailer 的 /ID [<32 hex><32 hex>]（長度固定）
換成同長度的 0，xref 的位移不變，PDF 仍然有效；同樣的內容永遠得到同樣的位元組。
"""

import hashlib
import re
import zlib

DATE_RE = re.compile(rb"/(CreationDate|ModDate) \(D:([^)]*)\)")
ID_RE = re.compile(rb"(/ID\s*\[<)([0-9a-fA-F]+)(><)([0-9a-fA-F]+)(>\])")


def normalize_pdf(data):
    """回傳正規化後的 PDF bytes（長度不變）。找不到剛好各一個 CreationDate、ModDate、/ID 時 raise ValueError。"""
    found = {b"CreationDate": 0, b"ModDate": 0}

    def date(m):
        found[m.group(1)] += 1
        return b"/" + m.group(1) + b" (D:" + b"0" * len(m.group(2)) + b")"

    out = DATE_RE.sub(date, data)
    ids = ID_RE.findall(out)
    if found != {b"CreationDate": 1, b"ModDate": 1} or len(ids) != 1:
        raise ValueError(f"不是預期的 reportlab PDF：CreationDate {found[b'CreationDate']}、"
                         f"ModDate {found[b'ModDate']}、/ID {len(ids)}")
    out = ID_RE.sub(lambda m: m.group(1) + b"0" * len(m.group(2)) + m.group(3) + b"0" * len(m.group(4)) + m.group(5), out)
    if len(out) != len(data):
        raise ValueError("正規化後長度改變")
    return out


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def _unescape(raw):
    out, i = bytearray(), 0
    while i < len(raw):
        ch = raw[i]
        if ch == 0x5C and i + 1 < len(raw):  # 反斜線
            nxt = raw[i + 1]
            if 0x30 <= nxt <= 0x37:
                j = i + 1
                while j < len(raw) and j < i + 4 and 0x30 <= raw[j] <= 0x37:
                    j += 1
                out.append(int(raw[i + 1:j], 8) & 0xFF)
                i = j
                continue
            out.append({ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return bytes(out)


def info_string(data, key):
    """Info 字典中的字串（/Title、/Subject、/CreationDate…）；沒有時為 None。不需要 pypdf。"""
    m = re.search(rb"/" + key.encode() + rb" \(((?:[^()\\]|\\.)*)\)", data, re.S)
    if not m:
        return None
    raw = _unescape(m.group(1))
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    return raw.decode("latin-1")


# ---------------------------------------------------------------- 逐頁比對（不需要 pypdf）

OBJ_RE = re.compile(rb"(?m)^(\d+) 0 obj\r?\n")


def _objects(data):
    out = {}
    starts = [(int(m.group(1)), m.end()) for m in OBJ_RE.finditer(data)]
    for k, (num, pos) in enumerate(starts):
        end = data.find(b"endobj", pos)
        out[num] = data[pos:end if end >= 0 else len(data)]
    return out


def _stream(body):
    m = re.search(rb"stream\r?\n", body)
    if not m:
        return b""
    raw = body[m.end():]
    end = raw.rfind(b"endstream")
    raw = raw[:end].rstrip(b"\r\n") if end >= 0 else raw
    if b"/FlateDecode" in body[:m.start()]:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return raw
    return raw


def page_streams(data):
    """每一頁內容串流（解壓後）的 SHA-256，依頁序。reportlab 輸出的結構簡單，用正規表示式即可。
    解析失敗時回傳 None。"""
    try:
        objs = _objects(data)
        root = re.search(rb"/Root (\d+) 0 R", data)
        cat = objs[int(root.group(1))]
        pages = int(re.search(rb"/Pages (\d+) 0 R", cat).group(1))
        out = []

        def walk(num):
            body = objs[num]
            kids = re.search(rb"/Kids\s*\[([^\]]*)\]", body)
            if kids and re.search(rb"/Type /Pages\b", body):
                for k in re.findall(rb"(\d+) 0 R", kids.group(1)):
                    walk(int(k))
                return
            parts = []
            cm = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+ 0 R)", body)
            for c in re.findall(rb"(\d+) 0 R", cm.group(1)) if cm else []:
                parts.append(_stream(objs[int(c)]))
            out.append(hashlib.sha256(b"".join(parts)).hexdigest())

        walk(pages)
        return out
    except (AttributeError, KeyError, ValueError):
        return None


def page_count(data):
    streams = page_streams(data)
    if streams is not None:
        return len(streams)
    return len(re.findall(rb"/Type /Page\b", data))


def first_diff_page(a, b):
    """第一個內容不同的頁（1 起算）；逐頁都相同但檔案不同時為 0；無法解析時為 None。"""
    pa, pb = page_streams(a), page_streams(b)
    if pa is None or pb is None:
        return None
    for i, (x, y) in enumerate(zip(pa, pb), 1):
        if x != y:
            return i
    if len(pa) != len(pb):
        return min(len(pa), len(pb)) + 1
    return 0


def manifest_entry(data):
    """正規化後的 PDF bytes → manifest 項目。"""
    return {"sha256": sha256(data), "pages": page_count(data), "page_stream_sha256": page_streams(data)}


def diff_report(a, b):
    """兩份（正規化後）PDF 的差異說明（文字）。有 pypdf 時另列第一個文字不同的頁。"""
    if a == b:
        return "相同"
    lines = [f"大小 {len(a)} / {len(b)} bytes，SHA-256 {sha256(a)[:16]} / {sha256(b)[:16]}"]
    pa, pb = page_streams(a), page_streams(b)
    if pa is not None and pb is not None:
        lines.append(f"頁數 {len(pa)} / {len(pb)}")
        diff = [i for i, (x, y) in enumerate(zip(pa, pb), 1) if x != y]
        if diff:
            lines.append("內容串流不同的頁：" + ", ".join(map(str, diff[:30])) + (" …" if len(diff) > 30 else ""))
        elif len(pa) == len(pb):
            lines.append("各頁內容串流相同（差異在字型、圖片或其他物件）")
    try:
        import io

        import pypdf

        ra, rb_ = pypdf.PdfReader(io.BytesIO(a)), pypdf.PdfReader(io.BytesIO(b))
        for i, (x, y) in enumerate(zip(ra.pages, rb_.pages), 1):
            ta, tb = x.extract_text() or "", y.extract_text() or ""
            if ta != tb:
                import difflib

                d = list(difflib.unified_diff(ta.splitlines(), tb.splitlines(), lineterm="", n=1))[:40]
                lines.append(f"第 {i} 頁文字不同：")
                lines.extend("  " + s for s in d)
                break
    except Exception as e:  # noqa: BLE001 - pypdf 只是輔助
        lines.append(f"（pypdf 無法比對文字：{type(e).__name__}）")
    return "\n".join(lines)
