"""主機上的 PDF 比對：同一台主機、同一個資料庫、同一份範本與字型，用新舊兩版程式重新產生已結案日報的正式 PDF，
逐位元比對（正規化產生時間與檔案識別碼後）。升級前確認新版程式產生的 PDF 與目前版本完全相同。

    python -I <新版>/scripts/pdf_verify.py run --base <舊版程式目錄> --cand <新版程式目錄> --out <暫存目錄>
        [--since YYYY-MM-DD] [--limit N | --all] [--archive-only] [--keep] [--assets-path <目錄>]
    python -I scripts/pdf_verify.py archive --cand <程式目錄> --out <暫存目錄> [...]   # 只與已發出的正式 PDF 比對
    python -I scripts/pdf_verify.py compare A.pdf B.pdf

以專案的服務帳號、載入專案的 app.env、用專案的 venv 執行（rallydrs pdf-verify 會處理）。
- 兩版的 requirements.txt 與 migrations/versions/ 必須完全相同（同一個環境才能比對）。
- 每份日報、每個版本各用一個子程序產生（python -I … _render），記憶體用完即還給系統；
  產生時取得該版本自己的 render_lock()，不會與線上的 PDF 產生重疊。
- 子程序的資料庫連線一律設為唯讀（SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY），
  任何寫入都會失敗並回報；除了既有的 instance/pdf_render.lock，只寫入 --out。
- 浮水印：系統建立的日報用已發出 PDF 的 /Subject（產生時間、內容 SHA-256），讀不到時用發送紀錄；
  Excel 匯入的日報用已發出 PDF 的產生日期。
- logo 以「路徑字串」命名 PDF 中的圖片物件，所以兩版都用 --assets-path 的同一個路徑字串
  （預設為舊版程式的 app/pdf/assets；主機上指定目前部署的 /opt/rallydrs/<專案>/app/pdf/assets，
  已發出的 PDF 才比對得到相同）。兩版及該目錄的圖檔必須完全相同。
- 不需要 pypdf。PDF 內容是機密：只印出摘要，--out 中的檔案結束時刪除（--keep 保留）。

結束代碼：0 = 新舊程式產生的 PDF 全部相同；1 = 有不同；2 = 無法執行（例如兩版的套件需求不同）。
"""

import argparse
import datetime as dt
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zlib

EXIT_SAME, EXIT_DIFF, EXIT_ERROR = 0, 1, 2
SUBJECT_RE = re.compile(r"generated (.+?); content SHA-256 ([0-9a-f]{64})")
STEP_RE = re.compile(r"浮水印時間 (.+?)，內容 SHA-256 ([0-9a-f]{64})")
UNKNOWN_STAMP_TIME = "1970-01-01 00:00:00 UTC+00:00"
RENDER_TIMEOUT = 900

# ---------------------------------------------------------------- normalize（tests/golden/normalize.py 的複本，兩邊要一起改）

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


# ---------------------------------------------------------------- 子程序：在指定版本的程式中執行


def _child_app(code):
    """載入 code 版本的 app（code 放在 sys.path 最前面），建立唯讀連線的 app。"""
    sys.path.insert(0, os.path.abspath(code))
    from app import create_app, db

    app = create_app()
    ctx = app.app_context()
    ctx.push()
    make_read_only(db.engine)
    return app, db


def make_read_only(engine):
    """之後的每條連線都是唯讀交易：任何寫入都會失敗（PostgreSQL：cannot execute … in a read-only transaction）。
    PGOPTIONS 會被程式自己的連線選項蓋掉，所以在 connect 事件中設定。"""
    from sqlalchemy import event

    engine.dispose()

    def on_connect(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        cur.close()
        dbapi_conn.commit()  # 交易回復時 SET 也會被回復，所以先提交

    event.listen(engine, "connect", on_connect)


def cmd_list(a):
    app, db = _child_app(a.code)
    from app.models import Report

    since = dt.date.fromisoformat(a.since) if a.since else None
    q = Report.query.filter(Report.status == "closed").order_by(Report.report_date.desc())
    if since:
        q = q.filter(Report.report_date >= since)
    out = []
    for r in q:
        d = r.delivery
        if not d or not d.pdf_path:
            continue
        path = os.path.join(app.instance_path, d.pdf_path)
        if not os.path.isfile(path):
            continue
        step = d.step_map().get("pdf", {})
        out.append({"id": r.id, "date": r.report_date.isoformat(), "doc_no": r.doc_no, "imported": r.imported,
                    "path": path, "pdf_name": d.pdf_name or "", "step_message": step.get("message", "")})
        if a.limit and len(out) >= a.limit:
            break
    print("LIST " + json.dumps(out, ensure_ascii=False))
    return 0


def cmd_render(a):
    app, db = _child_app(a.code)
    from app.models import Report
    from app.pdf import report_pdf as rp
    from app.pdf.render_proc import render_lock

    res = {"id": a.id, "error": None, "fingerprint": None, "filename": None, "pages": None, "sha256": None}
    try:
        r = db.session.get(Report, a.id)
        if r is None:
            raise LookupError(f"找不到日報 {a.id}")
        res["filename"] = rp.pdf_filename(r)
        if a.assets_path:
            rp.ASSETS = a.assets_path
        if a.today:
            rp.imported_mark_lines = functools.partial(rp.imported_mark_lines, today=dt.date.fromisoformat(a.today))
        stamp = json.loads(a.stamp) if a.stamp else None
        with render_lock():
            data = rp.render_pdf(r, preview=False, stamp=None if r.imported else stamp)
        norm = normalize_pdf(data)
        with open(a.out, "wb") as fh:
            fh.write(norm)
        res["sha256"] = hashlib.sha256(norm).hexdigest()
        res["pages"] = page_count(norm)
        res["fingerprint"] = rp.content_fingerprint(r)
    except Exception as e:  # noqa: BLE001 - 回報給上層，由上層判斷兩版是否相同
        db.session.rollback()
        res["error"] = f"{type(e).__name__}: {str(e).strip().splitlines()[0] if str(e).strip() else ''}"[:300]
    print("RESULT " + json.dumps(res, ensure_ascii=False))
    return 0


def _child(args, prefix, timeout=RENDER_TIMEOUT):
    r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), *args], capture_output=True, text=True,
                       timeout=timeout)
    lines = [ln for ln in (r.stdout or "").splitlines() if ln.startswith(prefix + " ")]
    if r.returncode != 0 or not lines:
        tail = " / ".join((r.stderr or "").strip().splitlines()[-3:])
        raise RuntimeError(f"子程序失敗（代碼 {r.returncode}）：{tail}")
    return json.loads(lines[-1][len(prefix) + 1:])


# ---------------------------------------------------------------- 比對


def _tree_files(root, rel):
    out = {}
    base = os.path.join(root, rel)
    if os.path.isfile(base):
        with open(base, "rb") as fh:
            return {rel: hashlib.sha256(fh.read()).hexdigest()}
    for d, dirs, files in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for f in sorted(files):
            if f.endswith(".pyc"):
                continue
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = hashlib.sha256(fh.read()).hexdigest()
    return out


ASSETS_REL = os.path.join("app", "pdf", "assets")


def _dir_files(d):
    """目錄中每個檔案（相對路徑）的 SHA-256。"""
    out = {}
    for root, dirs, files in os.walk(d):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for f in sorted(files):
            p = os.path.join(root, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, d)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def preflight(base, cand, assets_path):
    """兩版的 requirements.txt 與 migrations/versions/ 必須完全相同；PDF 圖檔（app/pdf/assets）也必須相同，
    而且與 assets_path 目錄中的檔案相同。回傳錯誤訊息或 None。"""
    if base:
        for rel in ("requirements.txt", os.path.join("migrations", "versions")):
            if _tree_files(base, rel) != _tree_files(cand, rel):
                return "兩個版本的套件需求或資料庫結構不同，無法在同一環境比對"
        if _dir_files(os.path.join(base, ASSETS_REL)) != _dir_files(os.path.join(cand, ASSETS_REL)):
            return "兩個版本的 PDF 圖檔（app/pdf/assets）不同，無法比對"
    if _dir_files(assets_path) != _dir_files(os.path.join(cand, ASSETS_REL)):
        return f"{assets_path} 的圖檔與新版程式的 app/pdf/assets 不同，無法比對"
    return None


def watermark_inputs(rep, archived):
    """(stamp, today, subject_sha)：系統建立的用 /Subject（或發送紀錄），Excel 匯入的用已發出 PDF 的產生日期。"""
    if rep["imported"]:
        cd = info_string(archived, "CreationDate") or ""
        m = re.match(r"D:(\d{4})(\d{2})(\d{2})", cd)
        today = f"{m[1]}-{m[2]}-{m[3]}" if m else None
        return None, today, None
    subject = info_string(archived, "Subject") or ""
    m = SUBJECT_RE.search(subject) or STEP_RE.search(rep.get("step_message") or "")
    if m:
        return {"filename": rep["pdf_name"], "generated": m[1], "sha256": m[2]}, None, m[2]
    # 讀不到浮水印資料：兩版用同一組代用值，仍可比對程式差異
    return {"filename": rep["pdf_name"], "generated": UNKNOWN_STAMP_TIME, "sha256": "0" * 64}, None, None


def compare_one(rep, base, cand, out_dir, archive_only=False, assets=None):
    with open(rep["path"], "rb") as fh:
        archived = fh.read()
    stamp, today, subject_sha = watermark_inputs(rep, archived)
    args = ["--id", str(rep["id"])] + (["--assets-path", assets] if assets else [])
    if stamp:
        args += ["--stamp", json.dumps(stamp, ensure_ascii=False)]
    if today:
        args += ["--today", today]
    row = {"date": rep["date"], "doc_no": rep["doc_no"], "code": "—", "archive": "—", "notes": []}
    trees = [("cand", cand)] + ([] if archive_only else [("base", base)])
    res = {}
    for label, code in trees:
        path = os.path.join(out_dir, f"{rep['id']}_{label}.pdf")
        try:
            res[label] = _child(["_render", "--code", code, "--out", path, *args], "RESULT")
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            res[label] = {"error": str(e)[:300]}
        res[label]["path"] = path
    c = res["cand"]
    if not archive_only:
        b = res["base"]
        if b.get("error") or c.get("error"):
            if b.get("error") and b.get("error") == c.get("error"):
                row["code"] = "兩版都無法產生"
                row["notes"].append(b["error"])
            else:
                row["code"] = "不同：" + ("新版無法產生" if c.get("error") else "舊版無法產生")
                row["notes"].append(c.get("error") or b.get("error"))
        elif b["sha256"] == c["sha256"]:
            row["code"] = "相同"
        else:
            with open(b["path"], "rb") as fa, open(c["path"], "rb") as fb:
                n = first_diff_page(fa.read(), fb.read())
            row["code"] = f"不同：第 {n} 頁起" if n else "不同"
    if not c.get("error"):
        try:
            arch_norm = normalize_pdf(archived)
        except ValueError:
            arch_norm = None
        with open(c["path"], "rb") as fh:
            cand_norm = fh.read()
        if arch_norm is not None and arch_norm == cand_norm:
            row["archive"] = "相同"
        elif subject_sha and c.get("fingerprint") and c["fingerprint"] != subject_sha:
            row["archive"] = "內容已變更"
            row["notes"].append("內容或範本在結案後已變更")
        else:
            row["archive"] = "不同"
        if rep["pdf_name"] and c.get("filename") and rep["pdf_name"] != c["filename"]:
            row["notes"].append(f"檔名不同：已發出 {rep['pdf_name']}，現在為 {c['filename']}")
    elif archive_only:
        row["archive"] = "無法產生"
        row["notes"].append(c["error"])
    return row


def _width(s):
    import unicodedata

    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def _pad(s, w):
    return s + " " * max(0, w - _width(s))


def print_table(rows, archive_only):
    head = ["日期", "文件編號", "程式比對", "與已發出 PDF"]
    data = [[r["date"], r["doc_no"], r["code"], r["archive"]] for r in rows]
    if archive_only:
        head, data = head[:2] + head[3:], [d[:2] + d[3:] for d in data]
    widths = [max(_width(x) for x in col) for col in zip(head, *data)]
    print("  ".join(_pad(h, w) for h, w in zip(head, widths)).rstrip())
    for r, d in zip(rows, data):
        print("  ".join(_pad(x, w) for x, w in zip(d, widths)).rstrip())
        for n in r["notes"]:
            print("    " + n)


def cmd_run(a, archive_only=False):
    archive_only = archive_only or a.archive_only
    cand = os.path.abspath(a.cand)
    base = os.path.abspath(a.base) if getattr(a, "base", None) else None
    if not archive_only and not base:
        print("需要 --base（舊版程式目錄）", file=sys.stderr)
        return EXIT_ERROR
    # logo 以「路徑字串」命名圖片物件：兩版（及已發出的 PDF）要用同一個路徑字串，
    # 主機上用目前部署的目錄（/opt/rallydrs/<專案>/app/pdf/assets），已發出的 PDF 才比對得到相同
    assets = a.assets_path or os.path.join(base if base and not archive_only else cand, ASSETS_REL)
    err = preflight(None if archive_only else base, cand, assets)
    if err:
        print(err, file=sys.stderr)
        return EXIT_ERROR
    out = os.path.abspath(a.out)
    pdf_dir = os.path.join(out, "pdf")
    os.makedirs(pdf_dir, mode=0o700, exist_ok=True)
    try:
        args = ["_list", "--code", cand] + (["--since", a.since] if a.since else [])
        args += ["--limit", "0" if a.all else str(a.limit)]
        try:
            reports = _child(args, "LIST", timeout=300)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            print(f"無法讀取日報清單：{e}", file=sys.stderr)
            return EXIT_ERROR
        if not reports:
            print("沒有可比對的已結案日報（找不到正式 PDF 檔案）")
            return EXIT_SAME
        rows = []
        for rep in reports:
            rows.append(compare_one(rep, base, cand, pdf_dir, archive_only, assets))
            if not a.keep:
                for f in os.listdir(pdf_dir):
                    os.remove(os.path.join(pdf_dir, f))
        print_table(rows, archive_only)
        same = sum(1 for r in rows if r["code"] == "相同")
        diff = sum(1 for r in rows if r["code"].startswith("不同"))
        both = sum(1 for r in rows if r["code"] == "兩版都無法產生")
        k = sum(1 for r in rows if r["archive"] == "相同")
        drift = sum(1 for r in rows if r["archive"] == "內容已變更")
        other = sum(1 for r in rows if r["archive"] in ("不同", "無法產生"))
        print()
        arch = f"與已發出的正式 PDF 相同 {k} 份、內容已變更 {drift} 份、其他不同 {other} 份"
        if archive_only:
            print(arch)
            return EXIT_SAME
        print(f"新舊程式產生的 PDF：相同 {same} 份、不同 {diff} 份；{arch}"
              + (f"；兩版都無法產生 {both} 份" if both else ""))
        return EXIT_DIFF if diff else EXIT_SAME
    finally:
        if not a.keep:
            shutil.rmtree(pdf_dir, ignore_errors=True)
            try:
                os.rmdir(out)
            except OSError:
                pass


def cmd_compare(a):
    with open(a.a, "rb") as fa, open(a.b, "rb") as fb:
        x, y = fa.read(), fb.read()
    try:
        x, y = normalize_pdf(x), normalize_pdf(y)
    except ValueError as e:
        print(f"無法正規化：{e}", file=sys.stderr)
        return EXIT_ERROR
    if x == y:
        print("相同")
        return EXIT_SAME
    n = first_diff_page(x, y)
    print(f"不同：第 {n} 頁起" if n else "不同")
    return EXIT_DIFF


def main(argv=None):
    ap = argparse.ArgumentParser(description="用新舊兩版程式重新產生已結案日報的正式 PDF 並比對")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "archive"):
        p = sub.add_parser(name)
        if name == "run":
            p.add_argument("--base", help="舊版（目前部署）程式目錄")
            p.add_argument("--archive-only", action="store_true", help="只與已發出的正式 PDF 比對")
        p.add_argument("--cand", required=True, help="新版程式目錄")
        p.add_argument("--out", required=True, help="暫存目錄（結束時刪除其中產生的檔案）")
        p.add_argument("--since", help="只比對這一天以後的日報（YYYY-MM-DD）")
        g = p.add_mutually_exclusive_group()
        g.add_argument("--limit", type=int, default=30, help="最多比對幾份（由新到舊，預設 30）")
        g.add_argument("--all", action="store_true", help="全部已結案日報")
        p.add_argument("--keep", action="store_true", help="保留產生的 PDF")
        p.add_argument("--assets-path", help="logo 圖檔目錄的路徑字串（預設為舊版程式的 app/pdf/assets；"
                                             "主機上用目前部署的 /opt/rallydrs/<專案>/app/pdf/assets）")
    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("_list")
    p.add_argument("--code", required=True)
    p.add_argument("--since")
    p.add_argument("--limit", type=int, default=0)
    p = sub.add_parser("_render")
    p.add_argument("--code", required=True)
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--stamp")
    p.add_argument("--today")
    p.add_argument("--assets-path")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "archive":
        return cmd_run(a, archive_only=True)
    if a.cmd == "compare":
        return cmd_compare(a)
    if a.cmd == "_list":
        return cmd_list(a)
    return cmd_render(a)


if __name__ == "__main__":
    sys.exit(main())
