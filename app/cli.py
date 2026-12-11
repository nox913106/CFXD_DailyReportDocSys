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


PORTAL_MOVED = "已移到入口：sudo rallydrs portal flask {cmd} --project {p}"


def _refuse_in_portal_mode(cmd):
    from . import naming

    if naming.portal_auth():
        raise click.ClickException(PORTAL_MOVED.format(cmd=cmd, p=naming.project()))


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
            revs = maint.before_restore()
            pre = backup.restore(name, allow_other_install=other_install, notes=notes)
        except backup.BackupError as e:
            raise click.ClickException(str(e)) from None
        for n in notes:
            click.echo(f"注意：{n}", err=True)
        maint.end_stale_jobs()
        maint.after_restore(revs)
        maint._put_back(newer)
        db.session.add(AuditLog(action="restore", actor_id=None, target=name,
                                detail=f"主機指令還原；還原前備份 {pre}；還原後保留 {len(newer)} 筆比備份新的稽核紀錄"))
        db.session.commit()
        click.echo(f"已還原 {name}；還原前的資料已備份為 {pre}；登入中的工作階段已清除，所有人需重新登入")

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

        if not sysconf.known(key):
            raise click.ClickException(f"不認得的設定 {key}")
        default = sysconf.default(key)
        v = value
        if isinstance(default, bool):
            v = value.lower() in ("1", "true", "yes", "on")
        elif isinstance(default, int):
            v = int(value)
        elif isinstance(default, list) and key in sysconf.EXTRA_DEFAULTS:  # 群組 DN 清單：一行一個或以 ; 分隔
            v = sysconf.group_list(value)
        lo, hi = sysconf.EXTRA_RANGES.get(key, (None, None))
        if lo is not None and not lo <= v <= hi:
            raise click.ClickException(f"{key} 必須在 {lo}～{hi} 之間")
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
    @click.option("--project", default="", help="平台入口：指派這個專案的系統管理員（帳號在該專案必須是檔案管理員或二線管理員）")
    def grant_admin(username, project):
        """指派系統管理員（初次設定用；平常請在「帳號管理」頁操作）。一線使用者不能指派。"""
        _refuse_in_portal_mode("grant-admin")
        from . import db, naming
        from .models import ADMIN_ELIGIBLE_ROLES, AuditLog, User

        if naming.is_portal():
            _portal_grant_admin(username, project)
            return
        if project:
            raise click.ClickException("--project 只用於平台入口（sudo rallydrs portal flask grant-admin）。")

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
        from . import naming

        if naming.portal_auth() and if_missing:  # 安裝腳本：入口登入的專案沒有本機緊急帳號
            click.echo(PORTAL_MOVED.format(cmd="create-admin", p=naming.project()))
            return
        _refuse_in_portal_mode("create-admin")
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
        detail = "create-admin 指令"
        if naming.is_portal():  # 平台入口：平台緊急帳號
            user.kind = "local"
            user.disabled_at = None
            if user.platform_admin:  # 預先建立、個別指定過的 AD 帳號改成本機帳號：旗標不再適用，不留在資料列上
                user.platform_admin = False
                detail += "（原本個別指定為平台管理員，已清除；平台緊急帳號一律是平台管理員）"
        db.session.add(AuditLog(action="set_admin", target=username, detail=detail))
        db.session.commit()
        click.echo(f"{'平台緊急帳號' if naming.is_portal() else '系統管理員'} {username} 已設定。請妥善保管密碼，平時不要使用此帳號。")


# ---------------------------------------------------------------- 平台入口（v5.5.0）：個別指定的平台管理員


def _host_user():
    import os

    return os.environ.get("SUDO_USER") or "root"


def _need_portal(sub):
    from . import naming

    if not naming.is_portal():
        raise click.ClickException(f"這個指令只能在平台入口執行：sudo rallydrs portal platform-admin {sub}"
                                   "（專案的系統管理員在入口的帳號管理設定）。")


def register_platform_admin_cli(app):
    @app.cli.group("platform-admin")
    def platform_admin_group():
        """平台入口：個別指定的平台管理員（sudo rallydrs portal platform-admin add|remove|list）。"""

    @platform_admin_group.command("add")
    @click.argument("username")
    def platform_admin_add(username):
        """把 AD 帳號個別指定為平台管理員（帳號不存在時預先建立；AD 群組的判斷不會清除）。"""
        _need_portal("add <帳號>")
        from . import db
        from .admin_views import USERNAME_RE
        from .auth import clean_username
        from .models import AuditLog, User
        from .portal import grants

        name = clean_username(username)
        if not USERNAME_RE.match(name or ""):
            raise click.ClickException("帳號名稱需 3～64 個字元，只能用英數字與 . _ -（AD 帳號，不含網域）。")
        from sqlalchemy.exc import IntegrityError

        user = User.query.filter_by(username=name).first()
        created = user is None
        try:
            if created:  # 與「帳號管理 → 預先建立 AD 帳號」相同：首次登入時名稱與 Email 以 AD 為準
                user = User(username=name, kind="ad")
                user.set_role("member")
                db.session.add(user)
                db.session.flush()
                db.session.add(AuditLog(action="user_create", actor_id=None, target=name,
                                        detail=f"預先建立 AD 帳號（主機指令 platform-admin add；主機使用者 {_host_user()}）"))
            text = grants.set_platform_admin(user, True, None, host_user=_host_user())
            db.session.commit()
        except grants.GrantError as e:
            db.session.rollback()
            raise click.ClickException(str(e)) from None
        except IntegrityError:  # 同時有另一個操作建立了同名帳號（AD 首次登入、另一個 add）
            db.session.rollback()
            raise click.ClickException(f"{name} 剛由另一個操作建立，沒有變更；請重跑同一個指令。") from None
        if text is None:
            click.echo(f"{name} 已經是個別指定的平台管理員，沒有變更。")
            return
        click.echo(f"{name}：{text}" + ("（已預先建立 AD 帳號，首次登入時名稱與 Email 以 AD 為準）" if created else "") + "。")
        click.echo("以 AD 帳號從入口的後台登入頁（/admin）登入即可使用入口後台。")

    @platform_admin_group.command("remove")
    @click.argument("username")
    def platform_admin_remove(username):
        """取消個別指定（不變更 AD 群組與平台緊急帳號）。"""
        _need_portal("remove <帳號>")
        from . import db
        from .auth import clean_username
        from .models import User
        from .portal import grants

        name = clean_username(username)
        user = User.query.filter_by(username=name).first() if name else None
        if user is None:
            raise click.ClickException(f"找不到帳號 {name or username}。")
        try:
            text = grants.set_platform_admin(user, False, None, host_user=_host_user())
        except grants.GrantError as e:
            db.session.rollback()
            raise click.ClickException(str(e)) from None
        db.session.commit()
        still = grants.platform_admin_label(user)
        if text is None:
            click.echo(f"{name} 不是個別指定的平台管理員，沒有變更。"
                       + (f"目前仍是平台管理員（{still}）。" if still else ""))
            return
        click.echo(f"{name}：{text}。")
        if still:
            click.echo(f"{name} 仍是平台管理員（{still}）；要完全移除，請把他移出平台管理員群組（AD）。")

    @platform_admin_group.command("list")
    def platform_admin_list():
        """列出平台管理員與來源（平台緊急帳號、AD 群組、個別指定）。"""
        _need_portal("list")
        from .portal import grants

        rows = grants.platform_admins()
        click.echo("帳號\t名稱\t來源\t狀態")
        active = []
        for u, src in rows:
            state = "已停用" if u.disabled_at is not None else ("正常" if src else "不是平台管理員")
            if src:
                active.append(src)
            via = "、".join(src) or ("個別指定（已停用）" if u.platform_admin else "AD 群組（已停用）" if u.sys_admin else "")
            click.echo(f"{u.username}\t{u.display_name or ''}\t{via}\t{state}")
        ad = sum(1 for src in active if grants.SOURCE_EMERGENCY not in src)
        em = len(active) - ad
        click.echo(f"平台管理員 {len(active)} 位：平台緊急帳號 {em}、AD 帳號 {ad}"
                   f"（AD 群組 {sum(1 for s in active if grants.SOURCE_GROUP in s)}、"
                   f"個別指定 {sum(1 for s in active if grants.SOURCE_INDIVIDUAL in s)}）")
        if not ad and em:
            click.echo("注意：沒有 AD 帳號的平台管理員，只有平台緊急帳號能管理入口。"
                       "指定：sudo rallydrs portal platform-admin add <帳號>，"
                       "或以平台緊急帳號登入 → 帳號管理 → 帳號頁面 →「設為平台管理員」。")
        elif not ad:
            click.echo("注意：目前沒有可用的平台管理員，沒有人能管理入口。"
                       "指定：sudo rallydrs portal platform-admin add <帳號>，"
                       "或建立平台緊急帳號：sudo rallydrs portal flask create-admin --username platform-admin。")


# ---------------------------------------------------------------- 平台入口（v5.2.0）：專案端指令（主機以 root 經 flask_p 執行）

HOST_AUDIT_ACTIONS = {"key_enroll": "專案金鑰", "key_rotate": "更換專案金鑰", "portal_enable": "改用入口登入",
                      "portal_disable": "退回本機登入", "tls_apply": "套用憑證", "import_accounts": "匯入帳號",
                      "ip_access": "IP 備援入口設定"}


def _portal_grant_admin(username, project):
    """平台入口：指派一個帳號在一個專案的系統管理員（主機指令，ACC-11）。"""
    from . import db
    from .portal import grants, registry

    if not project:
        raise click.ClickException("平台入口請用 --project 指定專案（平台管理員：sudo rallydrs portal platform-admin add <帳號>）。")
    proj = registry.get(project)
    if proj is None:
        raise click.ClickException(f"專案 {project} 沒有登記。")
    from .models import User

    user = User.query.filter_by(username=username.strip().lower()).first()
    if user is None:
        raise click.ClickException("找不到這個帳號（AD 帳號要先登入一次，或在帳號管理預先建立）。")
    try:
        old, new = grants.check_change(user, proj, None, True)
    except grants.GrantError as e:
        raise click.ClickException(str(e)) from None
    if old is None or not proj.effective_sa(old[0], True):
        raise click.ClickException(f"{user.username} 在 {proj.name} 必須先是檔案管理員或二線管理員。")
    text = grants.apply(user, proj, (old[0], True), None)
    db.session.commit()
    click.echo(f"{user.username}：{text or proj.name + ' 已是系統管理員'}。")


def register_portal_cli(app):
    @app.cli.command("portal-info")
    def portal_info():
        """入口登記用的專案資料（JSON）：代號、名稱、install_id、版本、接受的進入票版本、登入方式、角色與權限表。"""
        from . import approval, backup, models, naming
        from .portal.client import FEATURES, PROTOCOLS

        click.echo(json_dumps({
            "code": naming.project(), "name": naming.project_name(), "install_id": backup.install_id(),
            "version": backup.semver(), "commit": (backup.version() or "")[:12], "protocols": list(PROTOCOLS),
            "features": list(FEATURES), "auth_mode": app.config["AUTH_MODE"],
            "ROLE_LABELS": {k: v for k, v in models.ROLE_LABELS.items() if k != "member"},
            "ASSIGNABLE_ROLES": list(models.ASSIGNABLE_ROLES), "REVIEWER_ROLES": list(models.REVIEWER_ROLES),
            "ADMIN_ELIGIBLE_ROLES": list(models.ADMIN_ELIGIBLE_ROLES),
            # 給入口顯示：入口管理的是改用入口登入的專案，用入口版的權限說明
            "PERMISSION_MATRIX": approval.PORTAL_PERMISSION_MATRIX, "MATRIX_ROLES": approval.MATRIX_ROLES,
            "MATRIX_NOTES": list(approval.PORTAL_MATRIX_NOTES)}))

    @app.cli.command("export-login-config")
    def export_login_config():
        """目前生效的 AD 與登入安全設定（資料庫，沒有時沿用 .env），給入口匯入（JSON）。"""
        from . import security, sysconf

        out = {k: sysconf.get(k) for k in sysconf.LDAP_KEYS}
        out.update({k: security.setting(k) for k in security.SETTINGS})
        click.echo(json_dumps(out))

    @app.cli.command("export-accounts")
    def export_accounts():
        """帳號清單，給入口匯入（JSON）。本機帳號（有密碼）附密碼雜湊；停用的本機帳號（帳號含 #）不附。"""
        from .models import User

        rows = []
        for u in User.query.order_by(User.id):
            local = bool(u.password_hash)
            rows.append({"username": u.username, "display_name": u.display_name or "", "email": u.email or "",
                         "role": u.role, "sys_admin": bool(u.sys_admin), "kind": "local" if local else "ad",
                         "password_hash": u.password_hash if local and "#" not in u.username else None,
                         "last_login": u.last_login.isoformat(timespec="seconds") if u.last_login else None})
        click.echo(json_dumps({"accounts": rows}))

    @app.cli.command("portal-cutover")
    @click.option("--enable/--disable", "enable", required=True, help="改用入口登入 / 退回本機登入")
    def portal_cutover(enable):
        """切換登入方式前後（主機改 AUTH_MODE 時呼叫）：清除所有登入中的工作階段、重設成員同步狀態、記稽核。"""
        from . import db, members, sysconf
        from .models import AuditLog, UserSession

        from .models import User

        n = UserSession.query.delete(synchronize_session=False)
        for k in ("portal_rev_seen", "portal_last_sync", "portal_last_sync_result", "portal_sync_request"):
            sysconf.put(k, sysconf.default(k))
        demoted = []
        if enable:
            members.request_sync()
        else:
            # 入口名單或主機救援建立的 admin 列（平台緊急帳號、rescue#host）沒有本機密碼：本機登入時不能是系統管理員
            # （AD 登入也會拒絕這些列）。改為訪客；再改用入口登入時由名單恢復。
            for u in User.query.filter(User.role == "admin", User.password_hash.is_(None)).order_by(User.id):
                u.set_role("guest")
                u.sys_admin = False
                demoted.append(u.username)
                db.session.add(AuditLog(action="portal_sync", actor_id=None, target=u.username[:128],
                                        detail="平台緊急帳號 → 訪客（退回本機登入：沒有本機密碼的緊急帳號列不保留系統管理員）"))
        db.session.add(AuditLog(action="auth_mode", actor_id=None, target="portal" if enable else "ldap",
                                detail=("改用平台入口登入" if enable else "退回本機登入（AD／本機緊急帳號）")
                                + f"；清除登入中的工作階段 {n} 筆（主機指令）"))
        db.session.commit()
        click.echo(f"已清除登入中的工作階段 {n} 筆；" + ("成員名單會在維護服務下一輪同步。" if enable else "已退回本機登入。")
                   + (f"沒有本機密碼的緊急帳號列改為訪客：{'、'.join(demoted)}" if demoted else ""))

    @app.cli.command("portal-sync")
    @click.option("--force", is_flag=True, help="即使會一次移除多數成員的權限也套用（確認入口名單正確後）")
    @click.option("--queue", is_flag=True, help="只排入，由維護服務執行")
    def portal_sync(force, queue):
        """立即同步入口成員名單。"""
        from . import db, members

        if queue:
            members.request_sync()
            db.session.commit()
            click.echo("已排入成員同步，維護服務會在約 10 秒內執行。")
            return
        r = members.sync(force=force)
        if not r.get("ok"):
            raise click.ClickException(r.get("error") or "同步失敗")
        click.echo(f"已同步：成員 {r['members']} 位，新增 {r['created']}、變更 {r['changed']}、改為訪客 {r['demoted']}"
                   + (f"；帳號連結衝突 {len(r['conflicts'])} 筆：" + "；".join(r["conflicts"]) if r["conflicts"] else ""))

    @app.cli.command("rescue-link")
    @click.option("--user", "username", default="", help="以這個帳號登入（本專案現有、不是訪客）；不指定時用主機救援帳號")
    @click.option("--admin", is_flag=True, help="以後台身分登入（角色必須可以使用後台）")
    @click.option("--minutes", default=10, show_default=True, type=int, help="有效時間（分鐘，最多 60）")
    def rescue_link(username, admin, minutes):
        """產生一次性的主機救援登入連結（入口無法使用時）。連結只顯示這一次。"""
        import os

        from .auth import clean_username
        from .portal_entry import create_rescue_link

        try:
            url, row, user = create_rescue_link(clean_username(username) if username else None, admin, minutes,
                                                issued_by=os.environ.get("SUDO_USER") or "root")
        except ValueError as e:
            raise click.ClickException(str(e)) from None
        click.echo(f"救援連結（{user.name}，{'後台' if row.backoffice else '一般'}，{row.expires_at:%H:%M} 前有效，只能使用一次）：")
        click.echo(url)

    @app.cli.command("portal-entries")
    @click.option("--since", required=True, help="開始時間（ISO 8601，例如 2026-12-01T00:00:00）")
    def portal_entries(since):
        """接受過的進入票（jti 的 SHA-256 前 32 字元，取自稽核 portal_enter），供主機比對入口的發出紀錄。"""
        import re
        from datetime import datetime

        from .models import AuditLog

        try:
            t = datetime.fromisoformat(since)
        except ValueError:
            raise click.ClickException("--since 格式不正確") from None
        for a in AuditLog.query.filter(AuditLog.action == "portal_enter", AuditLog.created_at >= t).order_by(AuditLog.id):
            m = re.search(r"jti ([0-9a-f]{32})", a.detail or "")
            if m:
                click.echo(f"{a.created_at.isoformat(timespec='seconds')}\t{m.group(1)}\t{a.target}")

    @app.cli.command("audit-host")
    @click.option("--action", required=True, type=click.Choice(sorted(HOST_AUDIT_ACTIONS)))
    @click.option("--detail", required=True)
    def audit_host(action, detail):
        """主機事件寫入本專案的稽核紀錄（金鑰登記與更換、切換登入方式）。"""
        import os

        from . import db
        from .models import AuditLog

        who = os.environ.get("SUDO_USER") or "root"
        db.session.add(AuditLog(action=action, actor_id=None, target=who[:128], detail=f"{detail}（主機指令）"[:500]))
        db.session.commit()
        click.echo("已記錄。")


# ---------------------------------------------------------------- 平台入口（DR_KIND=portal）：入口端指令


def register_portal_kind_cli(app):
    @app.cli.command("import-accounts")
    @click.option("--project", required=True, help="來源專案代號（帳號清單從 stdin 讀取：flask export-accounts 的輸出）")
    @click.option("--dry-run", is_flag=True, help="只列出會做什麼，不寫入")
    @click.option("--overwrite", is_flag=True, help="入口已有的權限改成專案目前的角色")
    @click.option("--emergency-accounts", "emergency", is_flag=True,
                  help="專案的本機緊急帳號也匯入為平台緊急帳號（平台管理員；只在第一次轉換時使用）")
    def import_accounts_cmd(project, dry_run, overwrite, emergency):
        """從專案匯入帳號：AD 帳號 → 平台帳號 + 專案權限；本機緊急帳號 → 平台緊急帳號。"""
        import sys

        from .naming import is_portal
        from .portal import importer

        if not is_portal():
            raise click.ClickException("這個指令只能在平台入口執行（sudo rallydrs portal import --project <專案>）。")
        try:
            data = json.loads(sys.stdin.read(8 * 1024 * 1024) or "null")
            r = importer.import_accounts(project, data, dry_run=dry_run, overwrite=overwrite, emergency=emergency)
        except (ValueError, importer.ImportError_) as e:
            raise click.ClickException(str(e)) from None
        click.echo("帳號\t類型\t角色\t系統管理員\t動作")
        for row in r["rows"]:
            click.echo("\t".join(row))
        c = r["counts"]
        click.echo(f"{'（試算，未寫入）' if dry_run else ''}新增 {c['新增']}、合併 {c['合併']}、略過 {c['略過']}")
        if r["not_platform"]:
            click.echo("以下專案系統管理員不是平台管理員（入口的帳號管理需由平台管理員操作，必要時加入平台管理員群組，"
                       "或 sudo rallydrs portal platform-admin add <帳號>）："
                       + "、".join(r["not_platform"]))

    @app.cli.command("import-login-config")
    @click.option("--from", "source", required=True, help="來源專案代號（設定從 stdin 讀取：flask export-login-config 的輸出）")
    def import_login_config_cmd(source):
        """匯入專案目前生效的 AD 驗證與登入安全設定。"""
        import sys

        from .naming import is_portal
        from .portal import importer

        if not is_portal():
            raise click.ClickException("這個指令只能在平台入口執行。")
        try:
            data = json.loads(sys.stdin.read(1024 * 1024) or "null")
            changed = importer.import_login_config(source, data)
        except (ValueError, importer.ImportError_) as e:
            raise click.ClickException(str(e)) from None
        click.echo("已匯入：" + ("、".join(changed) if changed else "沒有變更"))

    @app.cli.command("ticket-log")
    @click.option("--project", required=True)
    @click.option("--since", required=True, help="開始時間（ISO 8601）")
    def ticket_log(project, since):
        """發出的進入票（jti 的 SHA-256 前 32 字元），與專案的 flask portal-entries 比對（rallydrs audit-reconcile）。
        第一行「#complete<tab>時間」：發出紀錄從這個時間起才完整（保留 TICKET_LOG_DAYS 天、入口還原會失去還原前之後發出的紀錄），
        專案在這之前接受的進入票無法比對。"""
        import hashlib
        from datetime import datetime, timedelta

        from . import db, sysconf
        from .maint import TICKET_LOG_DAYS
        from .models import TicketIssue, User

        try:
            t = datetime.fromisoformat(since)
        except ValueError:
            raise click.ClickException("--since 格式不正確") from None
        complete = datetime.now() - timedelta(days=TICKET_LOG_DAYS) + timedelta(minutes=5)
        try:
            restored = datetime.fromisoformat(sysconf.get("ticket_log_since") or "")
            complete = max(complete, restored + timedelta(minutes=2))  # 還原前一刻發出、還原後才使用的進入票
        except ValueError:
            pass
        click.echo(f"#complete\t{complete.isoformat(timespec='seconds')}")
        q = (TicketIssue.query.filter(TicketIssue.project == project, TicketIssue.issued_at >= t)
             .order_by(TicketIssue.issued_at))
        for row in q:
            u = db.session.get(User, row.user_id) if row.user_id else None
            click.echo(f"{row.issued_at.isoformat(timespec='seconds')}\t"
                       f"{hashlib.sha256(row.jti.encode('utf-8')).hexdigest()[:32]}\t{u.username if u else ''}")
