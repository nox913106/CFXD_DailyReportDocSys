"""golden 測試產生器：用指定版本的程式碼（--code）建立情境資料、產生所有 PDF 與行為傾印。

一律以 `python -I` 在獨立程序執行：--code 放在 sys.path 最前面，輔助模組以檔案路徑載入，
不會把工作目錄的 app 混進來（新舊兩版程式各跑一次，結果逐位元比對）。

    # 建立資料庫內容（結構、主檔、合成範本、情境資料）；資料庫必須是空的
    python -I tests/golden/harness.py --code <tree> --db <url> --work <dir> --build
    # 產生 PDF（正規化後）與行為傾印到 --out
    python -I tests/golden/harness.py --code <tree> --db <url> --work <dir> --out <dir> [--profile cfxd]
    # 空資料庫執行 alembic + seed 後傾印主檔
    python -I tests/golden/harness.py --code <tree> --db <url> --work <dir> --seed-dump <file>
    # 正式 PDF 存檔（pdf_verify 測試用）：minimal / imported / full 產生正式 PDF 並建立 Delivery
    python -I tests/golden/harness.py --code <tree> --db <url> --work <dir> --archive
    # 記錄基準（只在第 1 步或刻意改變 CFXD 輸出的版本）：自建資料庫，結束後刪除
    python -I tests/golden/harness.py --code . --record tests/golden/cfxd [--base-commit <commit>]

產生 PDF 時沒有子程序、沒有 datetime.now()：正式 PDF 的浮水印時間、匯入日報的重新產生日期、檢查結果的
產生時間都是固定值。字型只用系統字型（FONT_DIR 指向空目錄）；找不到 Carlito 時以代碼 77 結束（測試略過）。
"""

import argparse
import dataclasses
import datetime as dt
import functools
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
EXIT_NO_FONT = 77
OFFICIAL_NOW = (2026, 12, 31, 13, 5, 22)  # Asia/Taipei
IMPORT_TODAY = dt.date(2026, 12, 31)
CHECK_NOW = dt.datetime(2026, 12, 31, 13, 0, 0)
DOCNO_DATES = [dt.date(2025, 6, 12), dt.date(2025, 6, 13), dt.date(2025, 12, 31), dt.date(2026, 1, 1),
               dt.date(2026, 2, 28), dt.date(2026, 11, 2), dt.date(2026, 11, 3), dt.date(2026, 11, 15),
               dt.date(2026, 12, 31), dt.date(2027, 1, 4), dt.date(2028, 2, 29), dt.date(2030, 6, 12)]
EXTRA_DIR = "extra"  # 不列入新舊版比對（決策 D4：通知範例刻意改變）
PG_HOST = os.environ.get("DR_TEST_PG_HOST", "/var/run/postgresql")
_CLEAR_ENV = (
    "DATABASE_URL", "UPLOAD_DIR", "AUTH_MODE", "PDF_TEMPLATE_XLSX", "FONT_DIR", "CHECK_MD_DIR", "DR_BACKUP_DIR",
    "LDAP_URL", "AD_DOMAIN", "LDAP_BASE_DN", "LDAP_REQUIRED_GROUP", "LDAP_CA_CERT", "PUBLIC_URL", "COOKIE_SECURE",
    "BEHIND_PROXY", "MAX_UPLOAD_MB", "SECRET_KEY", "FLASK_DEBUG", "DR_PROJECT", "DR_PROJECT_NAME", "DR_INSTANCE_DIR",
    "DR_ROLE", "DR_PROXY_TOKEN", "DR_KIND", "DR_PORTAL_URL", "DR_PORTAL_PUBKEY_FILE", "DR_PORTAL_SOCKET",
    "DR_PORTAL_DOMAIN", "DR_PORTAL_KEYS_DIR", "DR_PORTAL_REGISTRY_DIR",
)


def load(name):
    spec = importlib.util.spec_from_file_location(f"golden_{name}", os.path.join(HERE, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- 環境


def setup(code, db_url, work, profile="cfxd"):
    for k in list(os.environ):
        if k in _CLEAR_ENV or k.startswith("DR_PROFILE"):
            del os.environ[k]
    paths = {k: os.path.join(work, k) for k in ("instance", "uploads", "fonts", "check_md", "backups")}
    for p in paths.values():
        os.makedirs(p, exist_ok=True)
    os.environ.update({
        "TZ": "Asia/Taipei", "LC_ALL": "C.UTF-8", "DR_NO_DOTENV": "1", "FLASK_DEBUG": "1", "AUTH_MODE": "dev",
        "SECRET_KEY": "golden-golden-golden-golden-golden", "DR_PROJECT": "golden", "DR_PROFILE": profile,
        "FONT_DIR": paths["fonts"], "PDF_TEMPLATE_XLSX": os.path.join(work, "template.xlsx"),
        "UPLOAD_DIR": paths["uploads"], "DATABASE_URL": db_url, "DR_INSTANCE_DIR": paths["instance"],
        "CHECK_MD_DIR": paths["check_md"], "DR_BACKUP_DIR": paths["backups"],
    })
    import time

    time.tzset()
    sys.path.insert(0, os.path.abspath(code))
    os.chdir(work)
    return paths


def require_carlito():
    from app.pdf import fonts

    if not any(os.path.exists(os.path.join(d, "Carlito-Regular.ttf")) for d in fonts.SYSTEM_DIRS):
        print("找不到 Carlito 字型（fonts-crosextra-carlito），無法產生可比對的 PDF", file=sys.stderr)
        sys.exit(EXIT_NO_FONT)


def env_fingerprint():
    """記錄基準時的環境：套件版本、zlib、Python、實際選到的系統字型檔 SHA-256。"""
    import hashlib
    import zlib

    import openpyxl
    import PIL
    import reportlab

    from app.pdf import fonts

    font_files = {}
    for fam, styles in sorted(fonts.FAMILIES.items()):
        for style, cands in sorted(styles.items()):
            path = next(fonts._paths(cands, fonts.SYSTEM_DIRS), None)
            if path:
                with open(path, "rb") as fh:
                    font_files[f"{fam}/{style or 'R'}"] = [os.path.basename(path), hashlib.sha256(fh.read()).hexdigest()]
            else:
                font_files[f"{fam}/{style or 'R'}"] = None
    return {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "reportlab": reportlab.Version, "pillow": PIL.__version__, "openpyxl": openpyxl.__version__,
        "zlib": zlib.ZLIB_RUNTIME_VERSION, "fonts": font_files,
    }


def _default(o):
    if isinstance(o, (dt.datetime, dt.date, dt.time)):
        return o.isoformat()
    if isinstance(o, (set, frozenset)):
        return sorted(o, key=repr)
    if dataclasses.is_dataclass(o):
        return dataclasses.asdict(o)
    return repr(o)


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True, default=_default) + "\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


# ---------------------------------------------------------------- 建立資料


def _app(skip_check=False):
    from app import create_app

    return create_app({"TESTING": True, "DR_SKIP_DB_CHECK": True} if skip_check else {"TESTING": True})


def _migrated_app():
    """產生輸出前先以這一版程式自己的 Alembic 版本升級資料庫（資料庫由 BASE 版建立；BASE 版自己執行時不會有變更），
    再做與正式啟動相同的檢查（結構是最新版、資料庫綁定的文件格式設定檔）。只執行結構升級，不改任何資料的產生方式。"""
    import flask_migrate

    from app import db

    app = _app(skip_check=True)
    with app.app_context():
        flask_migrate.upgrade()
        from app.dbcheck import verify_head

        verify_head()
        try:
            from app import profile  # BASE 版（v5.0.1）還沒有文件格式設定檔
        except ImportError:
            profile = None
        if hasattr(profile, "check_binding"):
            profile.check_binding()
        db.session.remove()
    return app


def do_build(work):
    import flask_migrate

    from app import db
    from app.seed import run_seed

    scenario = load("scenario")
    synth = load("synth_template")
    app = _app(skip_check=True)
    with app.app_context():
        flask_migrate.upgrade()
        run_seed()
        spec = scenario.template_spec()
        db.session.remove()
    write(os.path.join(work, "template_spec.json"), dumps(spec))
    sha = synth.build_template(os.path.join(work, "template.xlsx"), spec)
    info = scenario.build(app, app.config["UPLOAD_DIR"], os.path.join(work, "template.xlsx"), spec=spec, work_dir=work)
    info["template_sha256"] = sha
    write(os.path.join(work, "scenario.json"), dumps(info))
    with app.app_context():
        db.engine.dispose()


def do_seed_dump(path):
    import flask_migrate

    from app import db
    from app.seed import run_seed

    app = _app(skip_check=True)
    with app.app_context():
        flask_migrate.upgrade()
        run_seed()
        out = seed_dump()
        db.session.remove()
        db.engine.dispose()
    write(path, dumps(out))


def seed_dump():
    from app.models import ChecklistItem, ScreenshotSection

    def rows(model):
        cols = [c.name for c in model.__table__.columns]
        return [{c: getattr(o, c) for c in cols} for o in model.query.order_by(model.id)]

    return {"checklist_item": rows(ChecklistItem), "screenshot_section": rows(ScreenshotSection)}


ASSETS_REL = "golden_assets"


def pin_assets(rp, work):
    """logo 以檔名字串繪製時，reportlab 用「路徑字串」的 MD5 當圖片物件名稱：程式放在不同目錄，PDF 就不同。
    把這一版程式自己的 app/pdf/assets 複製到 <work>/golden_assets，ASSETS 改成相對路徑（目前目錄是 work），
    所以新舊兩版、不同主機的輸出都用同一個名稱，圖檔內容仍是各版本自己的。"""
    dest = os.path.join(work, ASSETS_REL)
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(rp.ASSETS, dest)
    rp.ASSETS = ASSETS_REL


def official_now():
    from zoneinfo import ZoneInfo

    return dt.datetime(*OFFICIAL_NOW, tzinfo=ZoneInfo("Asia/Taipei"))


def do_archive(work):
    """minimal / imported / full 的正式 PDF 存到 instance/final_pdf/，建立或更新 Delivery（pdf_verify 測試用）。
    系統建立的用固定浮水印時間；Excel 匯入的用當天日期（與實際發送流程相同）。"""
    import hashlib

    from app import db
    from app.models import Delivery, Report
    from app.pdf import report_pdf as rp

    info = json.load(open(os.path.join(work, "scenario.json"), encoding="utf-8"))
    pin_assets(rp, work)
    app = _migrated_app()
    with app.app_context():
        for case in ("minimal", "imported", "full"):
            r = db.session.get(Report, info["cases"][case])
            stamp = None if r.imported else rp.official_stamp(r, now=official_now())
            data = rp.render_pdf(r, preview=False, stamp=stamp)
            name = rp.pdf_filename(r)
            rel = os.path.join("final_pdf", f"{r.report_date:%Y}", f"{r.report_date:%m}", name)
            full = os.path.join(app.instance_path, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as fh:
                fh.write(data)
            d = r.delivery or Delivery(report_id=r.id, closed_at=dt.datetime(2026, 12, 31, 13, 0),
                                       run_after=dt.datetime(2026, 12, 31, 13, 1))
            d.state = "done"
            d.pdf_path, d.pdf_name, d.pdf_size = rel, name, len(data)
            d.pdf_md5, d.pdf_sha256 = hashlib.md5(data).hexdigest(), hashlib.sha256(data).hexdigest()
            mark = f"；浮水印時間 {stamp['generated']}，內容 SHA-256 {stamp['sha256']}" if stamp else ""
            msg = f"{name}（{len(data) / 1e6:.1f} MB），MD5 {d.pdf_md5}{mark}"
            d.set_step("pdf", "done", msg)
            db.session.add(d)
        db.session.commit()
        db.session.remove()
        db.engine.dispose()


# ---------------------------------------------------------------- 產生 PDF 與傾印


def _rel(obj, upload_dir):
    if isinstance(obj, str) and obj.startswith(upload_dir):
        return "UPLOAD_DIR" + obj[len(upload_dir):]
    if isinstance(obj, dict):
        return {k: _rel(v, upload_dir) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_rel(v, upload_dir) for v in obj]
    return obj


def _workbook_dump(book, sheets):
    from openpyxl.utils.cell import coordinate_to_tuple

    out = {}
    for name in sheets:
        ws = book.wb[name]
        vals = {c: repr(v) for (s, c), v in book.values.items() if s == name}
        out[name] = {
            "values": {c: vals[c] for c in sorted(vals, key=coordinate_to_tuple)},
            "row_heights": {str(r): ws.row_dimensions[r].height for r in sorted(ws.row_dimensions)
                            if ws.row_dimensions[r].height is not None},
            "print_area": ws.print_area,
        }
    return out


def _alarm(a):
    return {k: getattr(a, k) for k in ("order", "category", "item", "device_name", "description", "reason",
                                       "false_alarm", "note")}


def _checks_dump(chk):
    return {
        "issues": [[i.severity, i.area, i.message, i.ref, i.obj, i.a, i.b, i.link] for i in chk.issues],
        "counts": chk.counts(),
        "baseline": chk.baseline.doc_no if chk.baseline else None,
        "gap_days": chk.gap_days,
        "continued": chk.continued,
        "new_alarms": [_alarm(a) for a in chk.new_alarms],
        "cleared_alarms": [_alarm(a) for a in chk.cleared_alarms],
        "changed_alarms": [[_alarm(a), _alarm(b), diff] for a, b, diff in chk.changed_alarms],
        "status_changes": [[it.sheet, it.item_no, old, new, onote, nnote]
                           for it, old, new, onote, nnote in chk.status_changes],
        "summary_diff": [list(x) for x in chk.summary_diff],
        "history": [[h.alarm.order, h.since, h.days, h.truncated, h.last_seen, h.last_doc_no] for h in chk.history],
    }


def _parse_dump(path):
    from app import xlsx_import
    from app.models import ChecklistItem

    with open(path, "rb") as fh:
        data = fh.read()
    p = xlsx_import.parse(os.path.basename(path), data)
    items = {i.id: i for i in ChecklistItem.query}
    return {
        "report_date": p.report_date, "inspection_time": p.inspection_time, "revision": p.revision,
        "author": p.author, "doc_no": p.doc_no, "contractor_doc_no": p.contractor_doc_no, "sha256": p.sha256,
        "alarms": p.alarms,
        "results": {f"{items[k].sheet}|{items[k].item_no}|{items[k].id}": list(v) for k, v in p.results.items()},
        "counts": p.counts, "warnings": p.warnings, "errors": p.errors,
    }


def do_render(work, out):
    normalize = load("normalize")
    from app import db
    from app.models import Report
    from app.pdf import fonts
    from app.pdf import report_pdf as rp
    from app.pdf.cover import CoverDoc
    from app.pdf.screenshot import ScreenshotDoc
    from app.pdf.xlsx_print import render_sheets

    require_carlito()
    info = json.load(open(os.path.join(work, "scenario.json"), encoding="utf-8"))
    scenario = load("scenario")
    app = _migrated_app()
    upload_dir = app.config["UPLOAD_DIR"]
    manifest = {}
    beh = os.path.join(out, "behaviour")
    pdf_dir = os.path.join(out, "pdf")
    os.makedirs(pdf_dir, exist_ok=True)

    def save(name, data):
        norm = normalize.normalize_pdf(data)
        with open(os.path.join(pdf_dir, name + ".pdf"), "wb") as fh:
            fh.write(norm)
        manifest[name] = normalize.manifest_entry(norm)
        return data

    def part(draw):
        import io

        fonts.configure(app.config.get("FONT_DIR"))
        buf = io.BytesIO()
        cv = rp._Canvas(buf, pagesize=rp.PAGE)
        draw(cv)
        cv.save()
        return buf.getvalue()

    with app.app_context():
        from app import check_report
        from app.checks import run_checks

        rp.imported_mark_lines = functools.partial(rp.imported_mark_lines, today=IMPORT_TODAY)
        pin_assets(rp, work)
        sheets = list(rp.print_sheets()) if hasattr(rp, "print_sheets") else list(rp.SHEETS)
        logo = os.path.join(rp.ASSETS, "logo_word.png")
        for case in sorted(info["cases"]):
            r = db.session.get(Report, info["cases"][case])
            d = {"pdf_filename": rp.pdf_filename(r), "content_fingerprint": rp.content_fingerprint(r)}
            if case != "draft":
                stamp = None if r.imported else rp.official_stamp(r, now=official_now())
                data = save(f"official_{case}", rp.render_pdf(r, stamp=stamp))
                d["title"] = normalize.info_string(data, "Title")
                d["subject"] = normalize.info_string(data, "Subject")
            data = save(f"preview_{case}", rp.render_pdf(r, preview=True))
            d.setdefault("title", normalize.info_string(data, "Title"))
            save(f"cover_{case}", part(lambda cv: CoverDoc(rp.cover_data(r), logo).render(cv)))
            if not r.imported:
                save(f"checklist_{case}", part(lambda cv: render_sheets(rp.fill_workbook(r), sheets, cv, rp.PAGE,
                                                                        outline="CheckList")))
                d["fill_workbook"] = _workbook_dump(rp.fill_workbook(r), sheets)
            if not (r.imported and not r.images):
                save(f"screenshot_{case}", part(lambda cv: ScreenshotDoc(rp.screenshot_sections(r), logo).render(cv)))
            d["cover_data"] = _rel(rp.cover_data(r), upload_dir)
            d["screenshot_sections"] = [dict(s, title=repr(s["title"])) for s in _rel(rp.screenshot_sections(r),
                                                                                      upload_dir)]
            d["checks"] = _checks_dump(run_checks(r, history=True))
            write(os.path.join(beh, f"case_{case}.json"), dumps(d))
            write(os.path.join(beh, f"check_report_{case}.md"), check_report.render(r, now=CHECK_NOW))
            db.session.rollback()

        from app import docno

        write(os.path.join(beh, "docno.json"),
              dumps({d.isoformat(): [docno.doc_no(d), docno.contractor_doc_no(d)] for d in DOCNO_DATES}))
        write(os.path.join(beh, "import_parse.json"),
              dumps({name: _parse_dump(os.path.join(work, name)) for name in info["history"]}))
        write(os.path.join(beh, "settings.json"), dumps(_settings_dump()))
        from app import ai_providers

        write(os.path.join(beh, "ai_prompt.md"), ai_providers.get_setting("ai_system_prompt"))
        from app import admin_views, xlsx_import

        req = xlsx_import.required_sheets() if hasattr(xlsx_import, "required_sheets") else xlsx_import.REQUIRED_SHEETS
        write(os.path.join(beh, "required_sheets.json"), dumps({"admin": admin_views.required_sheets(),
                                                                "import": list(req)}))
        write(os.path.join(out, EXTRA_DIR, "samples.json"), dumps(_samples_dump(app)))
        db.session.remove()
        db.engine.dispose()
    write(os.path.join(out, "pdf_manifest.json"), dumps(manifest))
    write(os.path.join(out, "env.json"), dumps(env_fingerprint()))
    write(os.path.join(out, "scenario.json"), dumps({"cases": info["cases"], "template_sha256": info["template_sha256"],
                                                     "cases_dates": {k: v for k, v in scenario.CASES.items()}}))


def _settings_dump():
    from app import ai_providers, sysconf, teams

    out = {"sysconf": {k: sysconf.get(k) for k in sysconf.DEFAULTS},
           "ai": {k: ai_providers.get_setting(k) for k in ai_providers.DEFAULTS
                  if k not in ("check_md_dir", "ai_system_prompt")},  # 預設提示詞另存 ai_prompt.md（見 EXCLUDED_FILES）
           "teams": {k: sysconf.get(k) for k in teams.defaults()}}
    return out


def _samples_dump(app):
    from app import teams

    with app.test_request_context("/"):
        try:
            return {"teams": teams.sample()}
        except Exception as e:  # noqa: BLE001 - 只是參考
            return {"error": repr(e)}


# ---------------------------------------------------------------- 比對（測試與記錄共用）


# 行為傾印中不列入新舊版比對的檔案（相對 behaviour/）。
# ai_prompt.md：v5.10.0 預設提示詞加入「系統自身狀態」（規則 1 與輸出格式的「## 系統狀態」），與 v5.0.1 的基準版本刻意不同；
# 儲存的基準（tests/golden/cfxd/behaviour/ai_prompt.md）已更新為 v5.10.0 的預設提示詞，由 test_stored_baseline 與
# test_profile_settings::test_default_prompt_follows_profile 保護；此後若再變更預設提示詞要一併更新那個檔案。
EXCLUDED_FILES = ("ai_prompt.md",)


def compare(a, b, normalize=None, keys=("pdf_manifest.json", "behaviour"), extra=False):
    """比對兩個輸出目錄，回傳差異說明清單（空 = 相同）。"""
    normalize = normalize or load("normalize")
    diffs = []
    ma = json.load(open(os.path.join(a, "pdf_manifest.json"), encoding="utf-8"))
    mb = json.load(open(os.path.join(b, "pdf_manifest.json"), encoding="utf-8"))
    for name in sorted(set(ma) | set(mb)):
        if name not in ma or name not in mb:
            diffs.append(f"PDF {name}：只有{'前者' if name in ma else '後者'}有")
            continue
        if ma[name]["sha256"] != mb[name]["sha256"]:
            pa, pb = ma[name].get("page_stream_sha256"), mb[name].get("page_stream_sha256")
            where = ""
            if pa and pb:
                first = next((i for i, (x, y) in enumerate(zip(pa, pb), 1) if x != y), None)
                where = f"，第 {first} 頁起" if first else f"，頁數 {len(pa)} / {len(pb)}"
            diffs.append(f"PDF {name} 不同{where}")
    dirs = ["behaviour"] + ([EXTRA_DIR] if extra else [])
    for sub in dirs:
        fa = _files(os.path.join(a, sub))
        fb = _files(os.path.join(b, sub))
        for name in sorted(set(fa) | set(fb)):
            if name in EXCLUDED_FILES:
                continue
            if name not in fa or name not in fb:
                diffs.append(f"{sub}/{name}：只有{'前者' if name in fa else '後者'}有")
                continue
            if fa[name] != fb[name]:
                import difflib

                d = list(difflib.unified_diff(fa[name].splitlines(), fb[name].splitlines(), lineterm="", n=1))[:12]
                diffs.append(f"{sub}/{name} 不同：\n    " + "\n    ".join(d[2:]))
    return diffs


def _files(d):
    out = {}
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            with open(os.path.join(d, name), encoding="utf-8") as fh:
                out[name] = fh.read()
    return out


def fail_report(dest, outputs, diffs):
    """失敗時保存雙方輸出與 diff_report，回傳目錄。"""
    normalize = load("normalize")
    os.makedirs(dest, exist_ok=True)
    for label, d in outputs.items():
        if os.path.isdir(d):
            shutil.copytree(d, os.path.join(dest, label), dirs_exist_ok=True)
    lines = list(diffs)
    labels = list(outputs)
    if len(labels) == 2:
        pa, pb = (os.path.join(outputs[k], "pdf") for k in labels)
        for name in sorted(os.listdir(pa)) if os.path.isdir(pa) else []:
            fa, fb = os.path.join(pa, name), os.path.join(pb, name)
            if os.path.exists(fb):
                a, b = open(fa, "rb").read(), open(fb, "rb").read()
                if a != b:
                    lines.append(f"\n== {name}\n" + normalize.diff_report(a, b))
    write(os.path.join(dest, "diff_report.txt"), "\n".join(lines) + "\n")
    return dest


# ---------------------------------------------------------------- 子程序與資料庫（測試、記錄用）


class MissingPrerequisite(RuntimeError):
    """缺少比對需要的環境（例如 Carlito 字型）：測試略過，不算失敗。"""


def run(args, check=True):
    """以 python -I 執行本檔（新的程序）。回傳 CompletedProcess。"""
    r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), *args], capture_output=True, text=True)
    if r.returncode == EXIT_NO_FONT:
        raise MissingPrerequisite(r.stderr.strip())
    if check and r.returncode != 0:
        raise RuntimeError(f"harness {' '.join(args[:6])} 失敗（代碼 {r.returncode}）：\n{r.stderr[-4000:]}")
    return r


def pg_url(name):
    return f"postgresql+psycopg:///{name}?host={PG_HOST}"


def create_db():
    import psycopg
    from psycopg import sql

    name = f"t_golden_{uuid.uuid4().hex[:16]}"
    with psycopg.connect(dbname="postgres", host=PG_HOST, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' "
                             "LC_CTYPE 'C.UTF-8'").format(sql.Identifier(name)))
    return name


def drop_db(name):
    import psycopg
    from psycopg import sql

    with psycopg.connect(dbname="postgres", host=PG_HOST, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def full_run(code, tmp, build_code=None, profile="cfxd", seed=True):
    """建立資料庫 → 以 build_code（預設 code）建立情境 → 以 code 產生輸出；seed：另外以 code 傾印空資料庫的主檔。
    回傳 (輸出目錄, 工作目錄)。"""
    return differential(build_code or code, [code], tmp, profile=profile, seed=seed)[0]


def differential(build_code, codes, tmp, profile="cfxd", seed=True):
    """以 build_code 建立一個資料庫，依序以 codes 中每個版本產生輸出（同一個資料庫、同一份工作目錄）。
    回傳 [(輸出目錄, 工作目錄), ...]。"""
    name = create_db()
    outs = []
    try:
        work = os.path.join(tmp, "work")
        os.makedirs(work, exist_ok=True)
        run(["--code", build_code, "--db", pg_url(name), "--work", work, "--build"])
        for k, code in enumerate(codes):
            out = os.path.join(tmp, f"out{k}" if len(codes) > 1 else "out")
            run(["--code", code, "--db", pg_url(name), "--work", work, "--out", out, "--profile", profile])
            outs.append((out, work))
    finally:
        drop_db(name)
    if seed:
        for k, (code, (out, _)) in enumerate(zip(codes, outs)):
            seed_run(code, os.path.join(out, "behaviour", "seed.json"), os.path.join(tmp, f"seed{k}"))
    return outs


def seed_run(code, path, tmp):
    name = create_db()
    try:
        os.makedirs(tmp, exist_ok=True)
        run(["--code", code, "--db", pg_url(name), "--work", tmp, "--seed-dump", path])
    finally:
        drop_db(name)


def do_record(code, dest, base_commit):
    code = os.path.abspath(code)
    commit = subprocess.run(["git", "-C", code, "rev-parse", base_commit], capture_output=True, text=True,
                            check=True).stdout.strip()
    r = subprocess.run(["git", "-C", code, "diff", "--quiet", commit, "--", "app", "migrations", "wsgi.py",
                        "requirements.txt"])
    if r.returncode != 0:
        sys.exit(f"程式碼與 {commit[:12]} 不同（app / migrations / wsgi.py / requirements.txt），不能記錄基準")
    tmp = tempfile.mkdtemp(prefix="golden-record-")
    try:
        out, _ = full_run(code, tmp)
        dest = os.path.abspath(dest)
        if os.path.isdir(os.path.join(dest, "behaviour")):
            shutil.rmtree(os.path.join(dest, "behaviour"))
        shutil.copytree(os.path.join(out, "behaviour"), os.path.join(dest, "behaviour"))
        for name in ("pdf_manifest.json", "env.json"):
            shutil.copyfile(os.path.join(out, name), os.path.join(dest, name))
        write(os.path.join(dest, "BASE"), commit + "\n")
        print(f"已記錄基準：{dest}（BASE {commit}）")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="golden 測試產生器")
    ap.add_argument("--code", required=True, help="程式碼目錄（含 app/、migrations/）")
    ap.add_argument("--db", help="DATABASE_URL")
    ap.add_argument("--work", help="工作目錄（instance、上傳、合成範本）")
    ap.add_argument("--out", help="產生 PDF 與傾印到這個目錄")
    ap.add_argument("--profile", default="cfxd")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--archive", action="store_true")
    ap.add_argument("--seed-dump")
    ap.add_argument("--record")
    ap.add_argument("--base-commit", default="HEAD")
    a = ap.parse_args(argv)
    if a.record:
        do_record(a.code, a.record, a.base_commit)
        return 0
    if not (a.db and a.work):
        ap.error("需要 --db 與 --work")
    os.makedirs(a.work, exist_ok=True)
    work = os.path.abspath(a.work)
    out = os.path.abspath(a.out) if a.out else None
    seed_path = os.path.abspath(a.seed_dump) if a.seed_dump else None
    setup(a.code, a.db, work, a.profile)
    if a.build:
        do_build(work)
    elif seed_path:
        do_seed_dump(seed_path)
    elif a.archive:
        do_archive(work)
    elif out:
        do_render(work, out)
    else:
        ap.error("需要 --build、--out、--seed-dump、--archive 或 --record 其中之一")
    return 0


if __name__ == "__main__":
    sys.exit(main())
