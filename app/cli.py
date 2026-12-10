"""管理指令。

建立或重設系統管理員（本機帳號，不經 AD）：
    flask --app wsgi create-admin --username sysadmin
"""

import json

import click
from werkzeug.security import generate_password_hash


def json_dumps(v):
    return json.dumps(v, ensure_ascii=False)


def _jsonable(o):
    import dataclasses
    import datetime as dt
    import re
    from types import MappingProxyType

    if dataclasses.is_dataclass(o):
        return {f.name: getattr(o, f.name) for f in dataclasses.fields(o)}
    if isinstance(o, MappingProxyType):
        return dict(o)
    if isinstance(o, re.Pattern):
        return o.pattern
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    return str(o)


def _profile_field(info, prof, path):
    """flask profile show --field：先找 show 的 JSON，再找設定檔本身（a.b.0.c；數字是陣列索引）。"""
    for root in (info, prof):
        cur, ok = root, True
        for part in path.split("."):
            if isinstance(cur, dict) or hasattr(cur, "keys"):
                ok = part in cur
                cur = cur[part] if ok else None
            elif isinstance(cur, (list, tuple)):
                ok = part.isdigit() and int(part) < len(cur)
                cur = cur[int(part)] if ok else None
            else:
                ok = not part.startswith("_") and hasattr(cur, part) and not callable(getattr(cur, part))
                cur = getattr(cur, part) if ok else None
            if not ok:
                break
        if ok:
            return cur
    raise click.ClickException(f"設定檔沒有 {path}")


def register_cli(app):
    @app.cli.command("seed")
    def seed_cmd():
        """寫入主檔與一次性資料轉換（可重複執行）。安裝 / 升級時在 flask db upgrade 之後執行。"""
        from .dbcheck import SchemaNotCurrent, verify_head
        from .seed import run_seed

        try:
            verify_head()
        except SchemaNotCurrent as e:
            raise click.ClickException(str(e)) from None
        done = run_seed()
        click.echo("已完成：" + "、".join(done) if done else "資料已是最新，不需要變更。")

    @app.cli.group("profile")
    def profile_group():
        """文件格式設定檔：顯示目前的設定檔、檢查設定檔目錄、以設定檔的主檔重建（沒有日報時）。"""

    @profile_group.command("show")
    @click.option("--field", default="", help="只印出一個值，例如 identity.display_name 或 sheets.0.key")
    def profile_show(field):
        """以 JSON 印出目前載入的設定檔（id、版本、sha256、來源、資料庫綁定、工作表、文件編號）。"""
        import json

        from . import db, profile

        P = profile.current()
        try:
            bound = profile.db_profile_id()
        except Exception:  # noqa: BLE001  資料庫還沒建立或連不上：只顯示設定檔本身
            db.session.rollback()
            bound = None
        info = {
            "id": P.id, "version": P.version, "sha256": P.sha256, "source": P.source, "db_profile_id": bound,
            "sheets": [{"key": s.key, "title": s.title, "workbook_sheet": s.workbook_sheet} for s in P.sheets],
            "doc_numbers": [{"field": n.field, "label": n.label, "format": n.format} for n in P.doc_numbers],
        }
        if not field:
            click.echo(json.dumps(info, ensure_ascii=False, indent=1))
            return
        value = _profile_field(info, P, field)
        click.echo(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=_jsonable))

    @profile_group.command("check")
    @click.argument("directory", type=click.Path(file_okay=False))
    def profile_check(directory):
        """檢查一個設定檔目錄（profile.toml 與 seed/*.json）是否可以使用；不需要資料庫。"""
        import os

        from . import profile

        lenient = os.environ.get("FLASK_DEBUG") == "1" or app.debug or app.testing
        try:
            P = profile.load_dir(os.path.abspath(directory), check_perms=not lenient)
            profile._check_models(P)
        except profile.ProfileError as e:
            click.echo(str(e), err=True)
            for k, m in e.errors[10:]:
                click.echo(f"  {k}：{m}", err=True)
            raise SystemExit(1) from None
        click.echo(f"文件格式設定檔 {P.id} {P.version} 格式正確（sha256 {P.sha256[:12]}，"
                   f"檢查項目 {len(P.seed.checklist_rows)} 項、截圖章節 {len(P.seed.sections)} 個）")

    @profile_group.command("adopt")
    @click.option("--yes", is_flag=True, help="確認：刪除現有的檢查項目與截圖章節，改用目前設定檔的主檔")
    def profile_adopt(yes):
        """還沒有任何日報的資料庫：刪除檢查項目與截圖章節，綁定目前的設定檔並寫入它的主檔。"""
        from sqlalchemy import text

        from . import db, profile
        from .dbcheck import SchemaNotCurrent, verify_head
        from .models import AuditLog, ChecklistItem, Report, ScreenshotSection
        from .seed import SEED_LOCK_KEY, seed_master_data

        if not yes:
            raise click.ClickException("這會刪除現有的檢查項目與截圖章節：確認後請加上 --yes 再執行。")
        try:
            verify_head()
        except SchemaNotCurrent as e:
            raise click.ClickException(str(e)) from None
        P = profile.current()
        db.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SEED_LOCK_KEY})
        if Report.query.first() is not None:
            db.session.rollback()
            raise click.ClickException("已有日報，不能更換文件格式設定檔")
        before = profile.db_profile_id()
        n_items = ChecklistItem.query.delete(synchronize_session=False)
        n_sections = ScreenshotSection.query.delete(synchronize_session=False)
        db.session.execute(
            text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, :v, now()) "
                 "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at"),
            {"k": profile.BINDING_KEY, "v": json_dumps(P.id)})
        done = seed_master_data(commit=False)
        db.session.add(AuditLog(action="profile_adopt", target=P.id,
                                detail=(f"文件格式設定檔 {before or '（未記錄）'} → {P.id} {P.version}（{P.sha256[:12]}）；"
                                        f"刪除檢查項目 {n_items} 項、截圖章節 {n_sections} 個；"
                                        + "、".join(done))[:500]))
        db.session.commit()
        click.echo(f"已改用文件格式設定檔 {P.id}：" + ("、".join(done) if done else "沒有主檔"))

    @app.cli.command("migrate-from-sqlite")
    @click.option("--source", required=True, type=click.Path(dir_okay=False), help="舊版的 SQLite 資料庫（dailyreport.db）")
    @click.option("--dry-run", is_flag=True, help="只檢查並列出要清理的資料，不寫入（實際轉入一次後整個回復）")
    def migrate_from_sqlite(source, dry_run):
        """一次性：把舊版 SQLite 資料庫轉入 PostgreSQL（目標需已 flask db upgrade，而且還沒有任何日報）。"""
        from .sqlite_migrate import ConvertError, convert

        try:
            convert(source, dry_run=dry_run, echo=click.echo)
        except ConvertError as e:
            raise click.ClickException(str(e)) from None

    @app.cli.command("import-xlsx")
    @click.argument("folder", type=click.Path(exists=True))
    @click.option("--user", "username", required=True, help="匯入者帳號（記在審核歷程與稽核紀錄）")
    @click.option("--dry-run", is_flag=True, help="只檢查，不寫入資料庫")
    def import_xlsx(folder, username, dry_run):
        """匯入歷史日報：資料夾（含子資料夾）中所有過去已結案的 CheckList Excel，依檔名排序。"""
        from pathlib import Path

        from .models import User
        from .xlsx_import import import_one

        user = User.query.filter_by(username=username).first()
        if not user:
            raise click.ClickException(f"找不到帳號 {username}")
        root = Path(folder)
        files = sorted([root] if root.is_file() else
                       [f for f in root.rglob("*") if f.suffix.lower() in (".xlsx", ".xlsm") and not f.name.startswith("~$")])
        n = {}
        for f in files:
            r = import_one(f.name, f.read_bytes(), user, dry_run=dry_run)
            n[r["status"]] = n.get(r["status"], 0) + 1
            click.echo(f"[{r['status']}] {f} {r.get('date', '')} {r.get('doc_no', '')} {r.get('message', '')}")
            for w in r.get("warnings") or []:
                click.echo(f"    警告：{w}")
        click.echo("合計：" + "、".join(f"{k} {v}" for k, v in sorted(n.items())) + ("（只檢查，未寫入）" if dry_run else ""))

    @app.cli.command("ocr-worker")
    @click.option("--once", is_flag=True, help="處理完目前排隊的截圖就結束")
    def ocr_worker(once):
        """截圖系統時間 OCR 背景服務（由 systemd 以單一程序執行）。"""
        from . import db
        from .models import ReportImage
        from .ocr import run_worker

        # 尚未辨識過的舊截圖一併排入
        n = ReportImage.query.filter(ReportImage.kind == "screenshot", ReportImage.ocr_status.is_(None)) \
            .update({"ocr_status": "pending"}, synchronize_session=False)
        db.session.commit()
        if n:
            click.echo(f"排入 {n} 張尚未辨識的截圖。")
        run_worker(app, once=once)

    @app.cli.command("ocr-requeue")
    @click.option("--date", "day", help="只重新辨識這一天的日報（YYYY-MM-DD），預設全部")
    def ocr_requeue(day):
        """把截圖重新排入 OCR（例如更新辨識規則後）。"""
        import datetime as dt

        from . import db
        from .models import Report, ReportImage

        q = ReportImage.query.filter_by(kind="screenshot")
        if day:
            r = Report.query.filter_by(report_date=dt.date.fromisoformat(day)).first()
            if not r:
                raise click.ClickException(f"找不到 {day} 的日報")
            q = q.filter_by(report_id=r.id)
        n = q.update({"ocr_status": "pending", "ocr_result": None}, synchronize_session=False)
        db.session.commit()
        click.echo(f"已排入 {n} 張截圖。")

    @app.cli.command("ai-worker")
    @click.option("--once", is_flag=True, help="處理完目前排隊的工作就結束")
    def ai_worker(once):
        """AI 建議與提醒背景服務：依據檢查結果.md 呼叫地端 AI（由 systemd 以單一程序執行）。"""
        from .ai import run_worker

        run_worker(app, once=once)

    @app.cli.command("check-md-backfill")
    @click.option("--since", help="只處理這一天（YYYY-MM-DD）之後的日報")
    def check_md_backfill(since):
        """替還沒有檢查結果.md 的已核准日報補產生一份（建立 RAG 知識庫用，不產生 AI 建議）。"""
        import datetime as dt

        from . import db
        from .check_report import snapshot
        from .models import OFFICIAL_STATUSES, CheckReport, Report

        q = Report.query.filter(Report.status.in_(OFFICIAL_STATUSES), ~Report.check_reports.any())
        if since:
            q = q.filter(Report.report_date >= dt.date.fromisoformat(since))
        n = 0
        for r in q.order_by(Report.report_date):
            snapshot(r, "backfill")
            n += 1
            if n % 20 == 0:
                db.session.commit()
        db.session.commit()
        click.echo(f"已補產生 {n} 份檢查結果.md（共 {CheckReport.query.count()} 份）。")

    @app.cli.command("import-check-md")
    @click.argument("folder", type=click.Path(exists=True, file_okay=False))
    def import_check_md(folder):
        """把 DDoc_compare 產生的 <DocNo>_比對報告.md 複製到檢查結果.md 匯出位置的 ddoc_compare/ 下（保留子資料夾結構）。
        只複製本專案的檔案：檔名或開頭 front matter 的 doc_no 符合文件格式設定檔 check_report.import_docno_re。"""
        import os
        import shutil

        from .ai_providers import get_setting
        from .check_report import md_belongs_to_profile

        root = get_setting("check_md_dir")
        if not root:
            raise click.ClickException("「系統設定」沒有設定檢查結果.md 匯出位置。")
        dest_root = os.path.join(root, "ddoc_compare")
        n = skipped = 0
        foreign = []
        for base, _, files in os.walk(folder):
            for f in sorted(files):
                if not f.endswith(".md"):
                    continue
                src = os.path.join(base, f)
                rel = os.path.relpath(src, folder)
                if not md_belongs_to_profile(src):
                    foreign.append(rel)
                    continue
                dest = os.path.join(dest_root, rel)
                if os.path.exists(dest) and os.path.getsize(dest) == os.path.getsize(src):
                    skipped += 1
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src, dest)
                n += 1
        if foreign:
            shown = "、".join(foreign[:20]) + (f" 等 {len(foreign)} 份" if len(foreign) > 20 else "")
            click.echo(f"不是本專案的檢查結果，略過：{shown}")
        click.echo(f"已匯入 {n} 份，略過 {skipped} 份已存在的檔案 → {dest_root}")

    @app.cli.command("maint-worker")
    @click.option("--once", is_flag=True, help="做完目前的工作與到期的排程就結束")
    def maint_worker(once):
        """維護背景服務：備份、還原、自動健康檢查（由 systemd 以單一程序執行）。"""
        from .maint import run_worker

        run_worker(app, once=once)

    @app.cli.command("backup")
    @click.option("--no-prune", is_flag=True, help="不刪除超過保留份數的舊備份（還原前的保險備份用）")
    @click.option("--install-conf", type=click.File("rb"), default=None,
                  help="一併放進備份的主機設定 install.conf（- 表示從 stdin 讀取；rallydrs backup 使用）")
    def backup_cmd(no_prune, install_conf):
        """立即備份到「系統設定 → 備份還原」設定的位置（以服務帳號執行）。"""
        from .backup import BackupError, create

        extra = {}
        if install_conf is not None:
            data = install_conf.read(1 << 20)
            if data:
                extra["install.conf"] = data
        try:
            name, size = create("cli", prune=not no_prune, extra=extra)
        except BackupError as e:
            raise click.ClickException(str(e)) from None
        click.echo(f"{name}\t{size}")

    @app.cli.command("restore-backup")
    @click.argument("name")
    @click.option("--other-install", is_flag=True,
                  help="允許還原同專案代號、另一個系統實例的備份（主機重新安裝後的救援）；其他專案的備份一律拒絕")
    def restore_backup_cmd(name, other_install):
        """從備份位置中的一份備份還原（主機救援用；網頁可以開啟時請用「系統設定 → 備份還原」）。
        與網頁相同：先自動備份目前資料，比備份新的稽核紀錄會保留。"""
        from . import backup, db, maint
        from .models import AuditLog

        try:
            newer = maint.audit_after(backup.audit_max_id(backup.path_of(name, allow_other_install=other_install)))
            notes = []
            pre = backup.restore(name, allow_other_install=other_install, notes=notes)
        except backup.BackupError as e:
            raise click.ClickException(str(e)) from None
        for n in notes:
            click.echo(f"注意：{n}", err=True)
        maint.end_stale_jobs()
        maint._put_back(newer)
        db.session.add(AuditLog(action="restore", actor_id=None, target=name,
                                detail=f"主機指令還原；還原前備份 {pre}；還原後保留 {len(newer)} 筆比備份新的稽核紀錄"))
        db.session.commit()
        click.echo(f"已還原 {name}；還原前的資料已備份為 {pre}")

    @app.cli.command("config-get")
    @click.argument("key")
    def config_get(key):
        """讀取一項系統設定（安裝腳本用）。"""
        from . import sysconf

        v = sysconf.backup_dir() if key == "backup_dir" else sysconf.get(key)
        click.echo("" if v is None else v)

    @app.cli.command("config-set")
    @click.argument("key")
    @click.argument("value")
    def config_set(key, value):
        """寫入一項系統設定（安裝腳本帶入 --ldap-url 等選項時用；平常請在系統設定頁修改）。"""
        from . import db, sysconf
        from .models import AuditLog

        if key not in sysconf.DEFAULTS:
            raise click.ClickException(f"不認得的設定 {key}")
        default = sysconf.default(key)
        v = value
        if isinstance(default, bool):
            v = value.lower() in ("1", "true", "yes", "on")
        elif isinstance(default, int):
            v = int(value)
        sysconf.put(key, v)
        db.session.add(AuditLog(action="sys_settings", target=key, detail=f"{key}={v}（指令）"[:500]))
        db.session.commit()
        click.echo(f"{key} 已設定。")

    @app.cli.command("doctor-json")
    def doctor_json():
        """部署健檢（應用程式內部項目），輸出 JSON 給 rallydrs --project <專案> doctor（舊版 scripts/dailyreport.sh doctor）。"""
        import json

        from .dbcheck import status
        from .doctor import run

        try:
            cur, head = status()
        except Exception:  # noqa: BLE001  連不上資料庫：完整健檢會列為連線失敗
            cur = head = None
        if cur != head:
            # 結構不是最新版（例如升級失敗）：其他項目會查詢不存在的欄位，只列資料庫的項目（含「結構版本」與修正方式）
            from .doctor import _db_items

            out = []
            _db_items(out, "資料庫")
            click.echo(json.dumps(out, ensure_ascii=False))
            return
        click.echo(json.dumps(run(), ensure_ascii=False))

    @app.cli.command("grant-admin")
    @click.option("--username", required=True, help="要指派為系統管理員的帳號（檔案管理員或二線管理員）")
    def grant_admin(username):
        """指派系統管理員（初次設定用；平常請在「帳號管理」頁操作）。一線使用者不能指派。"""
        from . import db
        from .models import ADMIN_ELIGIBLE_ROLES, AuditLog, User

        user = User.query.filter_by(username=username.strip().lower()).first()
        if user is None:
            raise click.ClickException("找不到這個帳號（AD 帳號要先登入一次）。")
        if user.role not in ADMIN_ELIGIBLE_ROLES:
            raise click.ClickException("一線使用者不能成為系統管理員，請先改為檔案管理員或二線管理員。")
        user.sys_admin = True
        db.session.add(AuditLog(action="set_admin", target=user.username, detail="指派為系統管理員（指令）"))
        db.session.commit()
        click.echo(f"{user.username} 已指派為系統管理員。")

    @app.cli.command("create-admin")
    @click.option("--username", default="sysadmin", show_default=True, help="本機系統管理員帳號")
    @click.password_option(help="密碼（至少 12 個字元）；也可用環境變數 DR_ADMIN_PASSWORD 傳入", envvar="DR_ADMIN_PASSWORD")
    @click.option("--if-missing", is_flag=True, help="已經有本機緊急帳號時不做任何事（安裝腳本用）")
    @click.option("--rename-from", default="", help="把這個還沒登入過的本機帳號改名（安裝後引導用）")
    def create_admin(username, password, if_missing, rename_from):
        """建立或重設本機系統管理員帳號。"""
        from . import db
        from .admin_views import MIN_PASSWORD, USERNAME_RE
        from .models import AuditLog, User

        if if_missing and User.query.filter_by(role="admin").filter(User.password_hash.isnot(None)).first():
            click.echo("已有本機緊急帳號，略過。")
            return
        if len(password) < MIN_PASSWORD:
            raise click.ClickException(f"密碼至少需要 {MIN_PASSWORD} 個字元。")
        username = username.strip().lower()
        if not USERNAME_RE.match(username):
            raise click.ClickException("帳號名稱需 3～64 個字元，只能用小寫英數字與 . _ -（開頭必須是英數字）。")
        user = User.query.filter_by(username=username).first()
        if user and not user.password_hash and user.last_login:
            raise click.ClickException(f"{username} 已是 AD 帳號，請換一個系統管理員帳號名稱。")
        old = User.query.filter_by(username=rename_from.strip().lower()).first() if rename_from else None
        if old and old.username != username:
            if user:
                raise click.ClickException(f"{username} 已存在，請換一個名稱。")
            if not old.password_hash or old.last_login:
                raise click.ClickException(f"{old.username} 已經使用過，不能改名；請用新名稱另外建立。")
            old.username = username
            user = old
        if not user:
            user = User(username=username, display_name="System Administrator")
            db.session.add(user)
        user.set_role("admin")
        user.password_hash = generate_password_hash(password)
        db.session.add(AuditLog(action="set_admin", target=username, detail="create-admin 指令"))
        db.session.commit()
        click.echo(f"系統管理員 {username} 已設定。請妥善保管密碼，平時不要使用此帳號。")
