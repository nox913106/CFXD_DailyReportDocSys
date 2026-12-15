"""端到端流程測試：dev 登入 → 建立日報 → 各分頁編輯 → 檢查表 → 截圖 → 送審 → 審核。

CSRF 保持開啟，從頁面抓 token，順便驗證每個表單都有帶 token。
執行：pytest -q
"""

import io
import os
import re
from datetime import date

import psycopg
import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


# app fixture（每個測試一個獨立的 PostgreSQL 資料庫）在 conftest.py


def token(html):
    m = re.search(r'name="csrf_token" value="([^"]+)"', html) or re.search(
        r'<meta name="csrf-token" content="([^"]+)"', html
    )
    assert m, "頁面找不到 CSRF token"
    return m.group(1)


class Browser:
    def __init__(self, app):
        self.c = app.test_client()
        self.tok = None

    def get(self, url, status=200):
        r = self.c.get(url, follow_redirects=True)
        assert r.status_code == status, (url, r.status_code)
        html = r.get_data(as_text=True)
        if status == 200 and "csrf" in html:
            self.tok = token(html)
        return html

    def logout(self, to=None):
        """登出只接受 POST（含 CSRF token）。回傳未跟隨的回應。"""
        if not self.tok:
            self.get("/")
        return self.c.post("/logout" + (f"?to={to}" if to else ""), data={"csrf_token": self.tok})

    def post(self, url, data=None, status=200, **kw):
        data = dict(data or {})
        data.setdefault("csrf_token", self.tok)
        r = self.c.post(url, data=data, follow_redirects=True, **kw)
        assert r.status_code == status, (url, r.status_code, r.get_data(as_text=True)[:500])
        html = r.get_data(as_text=True)
        if status == 200 and "csrf-token" in html:
            self.tok = token(html)
        return html

    def login(self, username, front=False):
        """dev 模式登入。測試裡角色常在登入後才設定，所以預設清掉「前台登入」旗標，
        等同從後台登入（完整權限）；front=True 保留旗標，測試前台登入的管理員降級。"""
        self.get("/login")
        html = self.post("/login", {"username": username, "password": "x"})
        if not front:
            with self.c.session_transaction() as sess:
                sess.pop("front_only", None)
        return html


def report_id_from(html):
    m = re.search(r"/reports/(\d+)/", html)
    assert m
    return int(m.group(1))


def fill_checklist(b, rid, result="N", leave_blank=0):
    from app import profile

    blanks = leave_blank
    for sheet in profile.load_builtin("cfxd").sheet_titles():
        html = b.get(f"/reports/{rid}/checklist/{sheet}")
        ids = sorted(set(re.findall(r'name="r_(\d+)"', html)), key=int)
        assert ids, sheet
        data = {}
        for i in ids:
            if blanks:
                blanks -= 1
                continue
            data[f"r_{i}"] = result
        b.post(f"/reports/{rid}/checklist/{sheet}", data)


def test_requires_login(app):
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_login_formats_and_open_redirect(app):
    b = Browser(app)
    b.get("/login")
    r = b.c.post(
        "/login?next=//evil.com", data={"username": "CORP\\Alice", "password": "x", "csrf_token": b.tok}
    )
    assert r.status_code == 302 and r.headers["Location"] == "/"
    from app.models import User

    with app.app_context():
        assert User.query.filter_by(username="alice").one()


def test_csrf_enforced(app):
    c = app.test_client()
    r = c.post("/login", data={"username": "a", "password": "x"})
    assert r.status_code == 400


def test_seed_counts(app):
    from app.models import ChecklistItem, ScreenshotSection

    with app.app_context():
        counts = {s: ChecklistItem.query.filter_by(sheet=s).count() for s in ("vm", "software", "physical", "pi")}
        assert counts == {"vm": 89, "software": 10, "physical": 581, "pi": 5}
        assert ScreenshotSection.query.count() > 0


def test_docno(app):
    from app import docno

    with app.app_context():
        assert docno.doc_no(date(2025, 6, 12)) == "CFXD-SCA-RLY-DPR-000387"
        assert docno.contractor_doc_no(date(2025, 6, 12)) == "RT230018-CFXD SLA-RP-000287"
        assert docno.report_seq(date(2025, 6, 12)) == 387
        assert docno.doc_values(date(2026, 11, 3)) == {"doc_no": "CFXD-SCA-RLY-DPR-000896",
                                                       "contractor_doc_no": "RT230018-CFXD SLA-RP-000796"}


def test_full_flow(app):
    alice = Browser(app)
    alice.login("alice")
    html = alice.post("/reports/new", {"report_date": "2026-11-02"})
    rid = report_id_from(html)
    assert "CFXD-SCA-RLY-DPR-" in html

    # 重複日期
    html = alice.post("/reports/new", {"report_date": "2026-11-02"})
    assert "已經存在" in html

    # 基本資料
    alice.post(
        f"/reports/{rid}/basic",
        {
            "revision": "1",
            "issue_purpose": "IFI - Issue for Information",
            "inspection_time": "10:00 AM",
            "approver_name": "Boss",
            "first_line_officer": "Alice",
            "second_line_support": "Bob",
        },
    )
    # 記錄頁
    html = alice.get(f"/reports/{rid}/records")
    html = alice.post(
        f"/reports/{rid}/records",
        {
            "inspection_summary": "One issue.",
            "onsite_summary": "None.",
            "issue-0-received_by": "Alice",
            "issue-0-description": "Disk full",
            "issue-1-received_by": "",  # 空白列應略過
            "onsite-0-personnel": "Carl",
            "sysupdate-0-system_name": "PI",
        },
    )
    assert "Disk full" in html
    # 告警頁
    alice.get(f"/reports/{rid}/alarms")
    html = alice.post(
        f"/reports/{rid}/alarms",
        {
            "alarm_new": "2",
            "alarm_known": "3",
            "alarm_false": "-1",
            "truealarm-0-alarm_item": "UPS",
            "alarmrow-0-category": "Software",
            "alarmrow-0-item": "1.1",
            "alarmrow-0-device_name": "Known-Dev",
            "alarmrow-0-false_alarm": "y",
        },
    )
    assert "Known-Dev" in html

    # 截圖上傳 / 拒收非圖片 / 排序 / 刪除
    from app.models import Report, ReportImage, ScreenshotSection

    with app.app_context():
        sec_id = ScreenshotSection.query.order_by(ScreenshotSection.order).first().id
    alice.get(f"/reports/{rid}/screenshots")
    hdr = {"X-CSRFToken": alice.tok}
    r = alice.c.post(
        f"/reports/{rid}/images",
        data={
            "kind": "screenshot",
            "section_id": str(sec_id),
            "files": [(io.BytesIO(PNG), "a.png"), (io.BytesIO(PNG), "b.png"), (io.BytesIO(b"hello"), "x.png")],
        },
        headers=hdr,
        content_type="multipart/form-data",
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    j = r.get_json()
    assert len(j["images"]) == 2 and len(j["errors"]) == 1
    first, second = j["images"]
    assert alice.c.get(first["url"]).status_code == 200
    assert alice.c.post(f"/reports/{rid}/images/{second['id']}/move", data={"direction": "up"}, headers=hdr).status_code == 200
    with app.app_context():
        order = [i.id for i in ReportImage.query.filter_by(report_id=rid).order_by(ReportImage.order)]
        assert order == [second["id"], first["id"]]
    assert alice.c.delete(f"/reports/{rid}/images/{first['id']}", headers=hdr).status_code == 200

    # 未勾完不能送審
    fill_checklist(alice, rid, leave_blank=3)
    alice.get(f"/reports/{rid}")
    html = alice.post(f"/reports/{rid}/submit")
    assert "3 個項目未勾選" in html

    # 勾一個 W，帶入告警
    fill_checklist(alice, rid)
    html = alice.get(f"/reports/{rid}/checklist/vm")
    first_r = re.search(r'name="r_(\d+)"', html).group(1)
    alice.post(f"/reports/{rid}/checklist/vm", {
        **{f"r_{i}": "N" for i in set(re.findall(r'name="r_(\d+)"', html))},
        f"r_{first_r}": "W",
        f"n_{first_r}": "slow",
    })
    alice.get(f"/reports/{rid}/alarms")
    html = alice.post(f"/reports/{rid}/alarms/import")
    assert "帶入 1 筆" in html
    html = alice.post(f"/reports/{rid}/alarms/import")
    assert "沒有新的異常" in html

    alice.get(f"/reports/{rid}/checklist")
    html = alice.get(f"/reports/{rid}")
    assert f"/reports/{rid}/pdf" in html
    # 截圖還在辨識：不能送審（審核者要看到辨識結果）
    html = alice.post(f"/reports/{rid}/submit")
    assert "正在辨識系統時間" in html and "已送出審核" not in html
    finish_ocr(app, rid)
    html = alice.post(f"/reports/{rid}/submit")
    assert "已送出審核" in html
    with app.app_context():
        assert db_status(rid) == "submitted"

    # 送審後鎖定
    html = alice.post(f"/reports/{rid}/basic", {"revision": "9"})
    assert "不能修改" in html
    r = alice.c.post(f"/reports/{rid}/images", data={"kind": "onsite"}, headers={"X-CSRFToken": alice.tok})
    assert r.status_code == 409

    # 非審核者不能審核
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/review", {"action": "approve"}, status=403)

    # 審核者退回（需理由）
    boss = Browser(app)
    html = boss.login("boss")
    set_role(app, "boss", "file_manager")
    assert "待審核" in html
    boss.get(f"/reports/{rid}")
    html = boss.post(f"/reports/{rid}/review", {"action": "reject", "comment": ""})
    assert "請填寫原因" in html
    html = boss.post(f"/reports/{rid}/review", {"action": "reject", "comment": "fix typo"})
    assert "已退回" in html

    # 撰寫人修改後重送，審核者核准
    alice.get(f"/reports/{rid}/basic")
    alice.post(
        f"/reports/{rid}/basic",
        {"revision": "2", "approver_name": "Boss", "inspection_time": "10:00 AM",
         "issue_purpose": "IFI - Issue for Information", "first_line_officer": "Alice", "second_line_support": "Bob"},
    )
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/submit")
    boss.get(f"/reports/{rid}")
    html = boss.post(f"/reports/{rid}/review", {"action": "approve"})
    assert "已核准" in html
    with app.app_context():
        assert db_status(rid) == "approved"

    # 隔天日報沿用前日資料
    html = alice.post("/reports/new", {"report_date": "2026-11-03"})
    rid2 = report_id_from(html)
    with app.app_context():
        from app import db

        r2 = db.session.get(Report, rid2)
        assert r2.second_line_support == "Bob"
        assert r2.alarm_known == 5
        assert len(r2.alarm_rows) == 2
        # 預設複製上一份已核准日報的內容（檢查表勾選、紀錄、照片），截圖除外
        r1 = db.session.get(Report, rid)
        assert {(x.item_id, x.result, x.note) for x in r2.results} == {(x.item_id, x.result, x.note) for x in r1.results}
        assert any(x.result for x in r2.results)
        assert r2.results.filter_by(note="slow").count() == 1
        assert [i.kind for i in r1.images if i.kind == "screenshot"] and not [i for i in r2.images if i.kind == "screenshot"]
        assert len(r2.issues) == len(r1.issues) and r2.inspection_summary == r1.inspection_summary
        assert (r2.alarm_new, r2.alarm_false) == (0, r1.alarm_false)
        assert r2.doc_no == "CFXD-SCA-RLY-DPR-000896" and r2.status == "draft" and r2.revision == 0

    # 首頁、月份切換、所有頁面都能開
    for url in ["/", "/reports?month=2026-11", "/reports", f"/reports/{rid2}", f"/reports/{rid2}/basic", f"/reports/{rid2}/records",
                f"/reports/{rid2}/alarms", f"/reports/{rid2}/checklist", f"/reports/{rid2}/screenshots"]:
        alice.get(url)
    alice.get("/reports?month=bad", status=400)
    alice.get("/reports/9999", status=404)
    alice.get(f"/reports/{rid2}/checklist/nope", status=404)


def test_self_review_blocked(app):
    boss = Browser(app)
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    rid = report_id_from(boss.post("/reports/new", {"report_date": "2026-11-01"}))  # 檔案管理員建立，撰寫人是自己
    alice = Browser(app)
    alice.login("alice")
    fill_checklist(alice, rid)
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/submit")  # 一線使用者送審
    boss.get(f"/reports/{rid}")
    html = boss.post(f"/reports/{rid}/review", {"action": "approve"})
    assert "不能審核自己" in html


def db_status(rid):
    from app import db
    from app.models import Report

    return db.session.get(Report, rid).status


def set_role(app, username, role):
    from app import db
    from app.models import User

    # 直接改資料庫（不經 ORM flush）：正式流程改角色會撤銷工作階段，測試裡登入後才設定角色，要保留登入狀態
    from sqlalchemy import update

    with app.app_context():
        u = User.query.filter_by(username=username).one()
        u.set_role(role)
        vals = {"role": u.role, "is_approver": u.is_approver, "sys_admin": u.sys_admin}
        db.session.rollback()
        db.session.execute(update(User).where(User.id == u.id).values(**vals))
        db.session.commit()
        return u.id


def finish_ocr(app, rid):
    """測試沒有 OCR 背景服務：把截圖標成已辨識。"""
    from app import db
    from app.models import ReportImage

    with app.app_context():
        for img in ReportImage.query.filter_by(report_id=rid, kind="screenshot"):
            img.ocr_status, img.ocr_result = "done", '{"status": "no_clock", "text": "", "ocr": {}}'
        db.session.commit()


def submitted_report(app, alice, day):
    rid = report_id_from(alice.post("/reports/new", {"report_date": day}))
    fill_checklist(alice, rid)
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/submit")
    return rid


def test_delegated_approval(app):
    from app.models import Report, ReviewLog, User

    boss = Browser(app)
    boss.login("boss")  # 唯一的檔案管理員 -> 新日報預設指定給 boss
    carol = Browser(app)
    carol.login("carol")
    boss2 = Browser(app)
    boss2.login("boss2")
    boss_id = set_role(app, "boss", "file_manager")
    carol_id = set_role(app, "carol", "second_line")
    set_role(app, "boss2", "first_line")

    alice = Browser(app)
    alice.login("alice")
    rid = submitted_report(app, alice, "2026-11-05")
    with app.app_context():
        from app import db

        r = db.session.get(Report, rid)
        assert r.approver_id == boss_id and r.approver_name == "boss"
    set_role(app, "boss2", "file_manager")

    # 未授權前：二線看不到、不能審；另一位檔案管理員也不能審指定給 boss 的日報
    assert "待我審核" not in carol.get("/reports")
    carol.get(f"/reports/{rid}")
    carol.post(f"/reports/{rid}/review", {"action": "approve"}, status=403)
    boss2.get(f"/reports/{rid}")
    boss2.post(f"/reports/{rid}/review", {"action": "approve"}, status=403)

    # 二線不能建立授權；只能授權給二線管理員；過期的授權無效
    carol.get("/delegations")
    carol.post("/delegations", {"delegate_id": str(boss_id), "start_date": "2026-01-01"}, status=403)
    boss.get("/delegations")
    assert "請選擇一位二線管理員" in boss.post("/delegations", {"delegate_id": str(boss_id), "start_date": "2026-01-01"})
    boss.post("/delegations", {"delegate_id": str(carol_id), "start_date": "2020-01-01", "end_date": "2020-01-31"})
    carol.get(f"/reports/{rid}")
    carol.post(f"/reports/{rid}/review", {"action": "approve"}, status=403)

    # 有效授權：carol 代簽核准，文件仍顯示 boss
    assert "已授權" in boss.post("/delegations", {"delegate_id": str(carol_id), "start_date": "2020-01-01", "note": "出差"})
    html = carol.get("/reports")
    assert "待我審核" in html and "代簽" in html
    assert "代 boss 簽核" in carol.get(f"/reports/{rid}")
    html = carol.post(f"/reports/{rid}/review", {"action": "approve"})
    assert "代 boss 簽核" in html and "處理紀錄" in html and "carol 代簽" in html
    with app.app_context():
        from app import db
        from app.pdf.report_pdf import cover_data

        r = db.session.get(Report, rid)
        assert r.status == "approved" and r.approver_name == "boss"
        assert r.reviewed_by.username == "carol" and r.reviewed_on_behalf_of.username == "boss"
        log = ReviewLog.query.filter_by(report_id=rid, action="approve").one()
        assert log.actor_id == carol_id and log.on_behalf_of_id == boss_id
        d = cover_data(r)
        assert d["approver"] == "boss" and d["revisions"][0]["approval"] == "boss"
        assert User.query.filter_by(username="carol").one().role == "second_line"

    # 撤銷後不能再代簽；檔案管理員本人仍可簽核
    rid2 = submitted_report(app, alice, "2026-11-06")
    did = re.findall(r"/delegations/(\d+)/revoke", boss.get("/delegations"))[0]
    assert "已撤銷" in boss.post(f"/delegations/{did}/revoke")
    carol.get(f"/reports/{rid2}")
    carol.post(f"/reports/{rid2}/review", {"action": "approve"}, status=403)
    boss.get(f"/reports/{rid2}")
    assert "已核准。" in boss.post(f"/reports/{rid2}/review", {"action": "approve"})


def test_role_permissions(app):
    from app import db
    from app.models import Report

    boss, sl, alice = Browser(app), Browser(app), Browser(app)
    boss.login("boss")
    sl.login("dave")
    alice.login("alice")
    boss_id = set_role(app, "boss", "file_manager")
    dave_id = set_role(app, "dave", "second_line")
    with app.app_context():
        from app.models import User

        alice_id = User.query.filter_by(username="alice").one().id

    # 一線：可新增 / 編輯 / 送審，不能指派、刪除、管理帳號或代理
    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-10"}))
    alice.get(f"/reports/{rid}/basic")
    alice.post(f"/reports/{rid}/basic", {"author_id": str(dave_id), "approver_id": "", "revision": "0"})
    with app.app_context():
        r = db.session.get(Report, rid)
        assert r.author_id == alice_id and r.approver_id == boss_id  # 指派被忽略
    alice.get(f"/reports/{rid}")
    assert "刪除日報" not in alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/delete", {"confirm_doc_no": "x"}, status=403)
    alice.get("/admin/users", status=403)
    alice.get("/delegations", status=403)

    # 二線：可編輯 / 刪除；未授權不能指派
    sl.get(f"/reports/{rid}/basic")
    sl.post(f"/reports/{rid}/basic", {"author_id": str(dave_id), "approver_id": str(boss_id), "revision": "0"})
    with app.app_context():
        assert db.session.get(Report, rid).author_id == alice_id

    # 檔案管理員：指派撰寫人
    boss.get(f"/reports/{rid}/basic")
    boss.post(f"/reports/{rid}/basic", {"author_id": str(dave_id), "approver_id": str(boss_id), "revision": "0",
                                        "issue_purpose": "IFI - Issue for Information", "inspection_time": "10:00 AM"})
    with app.app_context():
        r = db.session.get(Report, rid)
        assert r.author_id == dave_id
        assert any(log.action == "assign" for log in r.review_logs)

    # 作廢功能已取消
    for url in (f"/reports/{rid}/void", f"/reports/{rid}/void-request", f"/reports/{rid}/void-request/decide"):
        assert boss.c.post(url, data={"csrf_token": boss.tok, "reason": "x"}).status_code == 404
    assert "作廢" not in boss.get(f"/reports/{rid}").split("處理紀錄")[0]

    # 刪除：需輸入文件編號；刪除後文件編號釋放（同一天重新建立得到同一個編號，也可覆寫給別份），稽核紀錄保留
    rid2 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-11"}))
    # 二線刪除：需經檔案管理員授權代理
    html = sl.get(f"/reports/{rid2}")
    assert "刪除日報" not in html
    assert "需要檔案管理員授權代理" in sl.post(f"/reports/{rid2}/delete", {"confirm_doc_no": "x"})
    with app.app_context():
        from datetime import date

        from app.models import ApprovalDelegation

        db.session.add(ApprovalDelegation(principal_id=boss_id, delegate_id=dave_id, start_date=date.today()))
        db.session.commit()
    assert "刪除日報" in sl.get(f"/reports/{rid2}")
    assert "請輸入完整文件編號" in sl.post(f"/reports/{rid2}/delete", {"confirm_doc_no": "wrong"})
    with app.app_context():
        doc = db.session.get(Report, rid2).doc_no
    assert f"文件編號 {doc} 已釋放" in sl.post(f"/reports/{rid2}/delete", {"confirm_doc_no": doc})
    with app.app_context():
        from app.models import AuditLog

        assert db.session.get(Report, rid2) is None
        assert AuditLog.query.filter_by(action="delete_report", target=doc).one()
    sl.get(f"/reports/{rid}/basic")
    base = {"revision": "0", "issue_purpose": "IFI - Issue for Information", "inspection_time": "10:00 AM",
            "first_line_officer": "Alice", "second_line_support": ""}
    assert "已儲存" in sl.post(f"/reports/{rid}/basic", {**base, "doc_no": doc, "contractor_doc_no": ""})  # 釋放的編號可再用
    sl.post(f"/reports/{rid}/basic", {**base, "doc_no": "", "contractor_doc_no": ""})
    rid3 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-11"}))
    with app.app_context():
        assert db.session.get(Report, rid3).doc_no == doc


def test_local_admin(app):
    from app import db
    from app.models import Report, User

    runner = app.test_cli_runner()
    res = runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "short"])
    assert res.exit_code != 0
    res = runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"])
    assert res.exit_code == 0, res.output

    b = Browser(app)
    b.get("/login")
    # 前台不接受本機帳號（密碼正確也一樣），並記稽核
    assert "帳號或密碼錯誤" in b.post("/login", {"username": "sysadmin", "password": "a-very-long-pass"})
    assert "/admin/settings" not in b.c.get("/").headers.get("Location", "")
    # 後台：選錯方式（AD）不能用本機帳號；密碼錯誤也不行（dev 模式也要驗證本機密碼）
    assert "帳號或密碼錯誤" in b.post("/admin", {"method": "ad", "username": "sysadmin", "password": "a-very-long-pass"})
    assert "帳號或密碼錯誤" in b.post("/admin", {"method": "local", "username": "sysadmin", "password": "wrong"})
    with app.app_context():
        from app.models import AuditLog

        assert AuditLog.query.filter_by(action="login_fail").count() == 3
    html = b.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    assert "系統管理員" in html and "系統設定" in html

    other = Browser(app)
    other.login("erin")
    html = b.get("/admin/users")
    assert "erin" in html
    with app.app_context():
        erin = User.query.filter_by(username="erin").one()
        assert erin.role == "first_line"
        eid = erin.id
    b.post("/admin/users", {"user_id": str(eid), "role": "file_manager"})
    b.post("/admin/users", {"user_id": str(eid), "role": "admin"}, status=400)  # 系統管理員只能用指令建立
    with app.app_context():
        assert db.session.get(User, eid).role == "file_manager"
    # 角色變更後原本的工作階段失效，要重新登入
    assert other.c.get("/").status_code == 302
    other.login("erin")
    # 稽核紀錄：獨立頁面，以天為單位查詢，可依動作、操作者、對象、內容篩選，可匯出 CSV
    from datetime import date as _date, datetime as _dt, timedelta as _td

    with app.app_context():
        from app.models import AuditLog

        sid = User.query.filter_by(username="sysadmin").one().id
        db.session.add(AuditLog(action="delete_report", actor_id=sid, target="CFXD-SCA-RLY-DPR-000777",
                                detail="昨天的刪除 final_pdf/_deleted/x.pdf", created_at=_dt.now() - _td(days=1)))
        db.session.add(AuditLog(action="set_role", actor_id=None, target="zed", detail="指令建立",
                                created_at=_dt.now() - _td(days=40)))
        db.session.commit()
    assert "稽核紀錄（最近 50 筆）" not in b.get("/admin/users")
    other.get("/admin/audit", status=403)
    today, yday = _date.today(), _date.today() - _td(days=1)
    html = b.get("/admin/audit")  # 預設今天
    assert "erin" in html and "變更角色" in html and "000777" not in html
    html = b.get(f"/admin/audit?date_from={yday}&date_to={today}")
    assert "000777" in html and "erin" in html and "共 " in html
    html = b.get(f"/admin/audit?date_from={yday}&date_to={today}&action=delete_report")
    assert "000777" in html and "erin" not in html.split("共 ")[1]
    html = b.get(f"/admin/audit?date_from={yday}&date_to={today}&target=dpr-000777")
    assert "000777" in html
    html = b.get(f"/admin/audit?date_from={yday}&date_to={today}&q=final_pdf")
    assert "000777" in html and "erin" not in html.split("共 ")[1]
    html = b.get(f"/admin/audit?date_from={today - _td(days=60)}&date_to={today}&actor=__cmd__")
    assert "zed" in html and "000777" not in html
    assert "<td>系統</td><td>zed</td>" in html  # 沒有登入帳號的紀錄（主機指令、排程）
    with app.app_context():
        db.session.add(AuditLog(action="suspicious_access", actor_id=None, target="198.51.100.9",
                                detail="疑似異常連線：沒有 cookie；GET /；來源 198.51.100.9"))
        db.session.commit()
    assert "<td>（未登入）</td><td>198.51.100.9</td>" in b.get("/admin/audit?action=suspicious_access")
    # 動作欄可以換行，不會蓋到操作者欄（例如「平台管理員（個別指定）」）
    css = open(os.path.join(app.static_folder, "style.css"), encoding="utf-8").read()
    assert "table.audit td:nth-child(2) { white-space: nowrap" not in css
    assert "table.audit td:first-child, table.audit td:nth-child(2)" not in css
    html = b.get(f"/admin/audit?date_from={today - _td(days=60)}&date_to={today}&actor={sid}")
    assert "zed" not in html.split("共 ")[1] and "000777" in html
    assert "日期格式不正確" in b.get("/admin/audit?date_from=2026-13-01")
    r = b.c.get(f"/admin/audit.csv?date_from={yday}&date_to={today}&action=delete_report")
    text = r.get_data(as_text=True)
    assert r.status_code == 200 and text.startswith("\ufeff時間,動作") and "000777" in text and "erin" not in text
    assert "匯出稽核紀錄" in b.get("/admin/audit?action=audit_export")
    # 保存天數 180–366；維護服務每天清除超過的紀錄並記一筆
    assert "保存天數必須在 180–366" in b.post("/admin/audit/retention", {"days": "90"})
    assert "保存天數必須在 180–366" in b.post("/admin/audit/retention", {"days": "400"})
    with app.app_context():
        from app import maint

        db.session.add(AuditLog(action="set_role", actor_id=sid, target="ancient", detail="old",
                                created_at=_dt.now() - _td(days=200)))
        db.session.commit()
        assert maint.purge_audit() == 0  # 預設 366 天，200 天前的保留
    assert "保存天數已改為 180 天" in b.post("/admin/audit/retention", {"days": "180"})
    with app.app_context():
        assert maint.purge_audit() == 1 and maint.purge_audit() == 0  # 一天一次
        assert not AuditLog.query.filter_by(target="ancient").count()
        assert AuditLog.query.filter_by(action="audit_purge").count() == 1
        assert AuditLog.query.filter_by(action="audit_retention").count() == 1
    # 版本紀錄分頁：全部版號，標出目前版本
    html = b.get("/admin/settings/versions")
    ver = open("VERSION").read().strip()
    assert f"目前版本：v{ver}" in html and "v1.0.0" in html and "e027f84" in html and "核心架構" in html
    assert html.count("<tr") >= 58
    other.get("/admin/settings/versions", status=403)
    html = b.get("/admin/audit")
    assert 'value="180"' in html and "© 2026 RallyTech 版權所有" in html and f">v{open('VERSION').read().strip()}</span>" in html

    # 系統管理員可刪除任何未結案的日報
    rid = report_id_from(other.post("/reports/new", {"report_date": "2026-11-12"}))
    b.get(f"/reports/{rid}")
    with app.app_context():
        doc = db.session.get(Report, rid).doc_no
    assert "已釋放" in b.post(f"/reports/{rid}/delete", {"confirm_doc_no": doc})


def test_create_admin_rename_from(app):
    """安裝後引導：把剛建立、還沒登入過的 sysadmin 改成操作者自己的帳號與密碼。"""
    from werkzeug.security import check_password_hash

    from app.models import User

    runner = app.test_cli_runner()
    assert runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "random-initial-pw"]).exit_code == 0
    res = runner.invoke(args=["create-admin", "--username", "Ops.Admin", "--rename-from", "sysadmin",
                              "--password", "my-own-password"])
    assert res.exit_code == 0, res.output
    with app.app_context():
        assert User.query.filter_by(username="sysadmin").first() is None
        u = User.query.filter_by(username="ops.admin").one()
        assert u.role == "admin" and check_password_hash(u.password_hash, "my-own-password")
    assert runner.invoke(args=["create-admin", "--username", "bad name!", "--password", "my-own-password"]).exit_code != 0
    # 已登入過的帳號不能被改名
    b = Browser(app)
    b.get("/login")
    b.post("/admin", {"method": "local", "username": "ops.admin", "password": "my-own-password"})
    res = runner.invoke(args=["create-admin", "--username", "third", "--rename-from", "ops.admin", "--password", "my-own-password"])
    assert res.exit_code != 0 and "不能改名" in res.output


def test_alembic_head_and_upgrade_from_empty(empty_database, tmp_path, monkeypatch):
    """v5：資料表由 Alembic 建立。空的資料庫啟動會被拒絕；flask db upgrade + flask seed 之後才能啟動，
    而且結果與模型定義一致（沒有遺漏的遷移）。"""
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext

    from app import create_app, db
    from app.dbcheck import SchemaNotCurrent, head_revision

    name, url = empty_database
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(SchemaNotCurrent, match="flask --app wsgi db upgrade"):
        create_app()
    app = create_app({"DR_SKIP_DB_CHECK": True})
    runner = app.test_cli_runner()
    res = runner.invoke(args=["seed"])
    assert res.exit_code != 0 and "尚未初始化" in res.output
    res = runner.invoke(args=["db", "upgrade"])
    assert res.exit_code == 0, res.output
    res = runner.invoke(args=["seed"])
    assert res.exit_code == 0 and "檢查項目" in res.output, res.output
    res = runner.invoke(args=["seed"])  # 可重複執行
    assert res.exit_code == 0 and "不需要變更" in res.output, res.output
    app = create_app()  # 已是最新版本：可以啟動
    with app.app_context():
        from app import sysconf
        from app.models import ChecklistItem

        assert ChecklistItem.query.count() == 685 and len(sysconf.get("install_id")) == 32
        with db.engine.connect() as conn:
            mc = MigrationContext.configure(conn, opts={"compare_type": True})
            assert mc.get_current_revision() == head_revision()
            diff = [d for d in compare_metadata(mc, db.metadata) if d[0] != "remove_table" or d[1].name != "alembic_version"]
        assert diff == [], diff
        # 排序與正式環境相同（C collation）
        assert db.session.execute(db.text("SELECT datcollate FROM pg_database WHERE datname = current_database()")).scalar() == "C"


def test_refuses_sqlite_and_bad_project(tmp_path, monkeypatch, pg_database):
    from app import create_app

    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'old.db'}")
    with pytest.raises(RuntimeError, match="不再支援 SQLite"):
        create_app()
    monkeypatch.setenv("DATABASE_URL", pg_database)
    monkeypatch.setenv("DR_PROJECT", "CFXD")
    with pytest.raises(RuntimeError, match="DR_PROJECT"):
        create_app()
    # 開發模式沒有設定專案代號時用 dev；正式環境（非開發模式）一定要設定
    monkeypatch.delenv("DR_PROJECT")
    app = create_app()
    assert app.config["DR_PROJECT"] == "dev"
    assert app.config["SQLALCHEMY_ENGINE_OPTIONS"]["connect_args"]["application_name"].startswith("rallydrs-dev-")
    assert app.instance_path == str(tmp_path / "instance")
    monkeypatch.delenv("FLASK_DEBUG")
    monkeypatch.setenv("AUTH_MODE", "ldap")
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    with pytest.raises(RuntimeError, match="DR_PROJECT"):
        create_app()
    monkeypatch.setenv("DR_PROJECT", "cfxd")
    monkeypatch.delenv("DR_INSTANCE_DIR")
    with pytest.raises(RuntimeError, match="DR_INSTANCE_DIR"):
        create_app()


def test_before_flush_guard_truncates_and_strips_nul(app, caplog):
    """PostgreSQL 不接受超過 VARCHAR(n) 的字串與 NUL 字元：寫入前截斷 / 移除並記錄警告，不會 500。"""
    import logging

    from app import db
    from app.models import AIProvider, AuditLog, IssueRecord, Report, User

    with app.app_context(), caplog.at_level(logging.WARNING, logger="app.guards"):
        u = User(username="u" * 300, display_name="名\x00字")
        db.session.add(u)
        db.session.commit()
        assert len(u.username) == 128 and u.display_name == "名字"
        assert "user.username" in caplog.text
        a = AuditLog(action="x" * 40, target="t", detail="a\x00b" * 3)
        p = AIProvider(name="p", preset="ollama", kind="openai", monthly_token_quota=10 ** 12)
        db.session.add_all([a, p])
        db.session.commit()
        assert a.action == "x" * 24 and a.detail == "ababab" and p.monthly_token_quota == 2 ** 31 - 1
        # 修改既有資料也一樣
        u.email = "e" * 1000
        db.session.commit()
        db.session.expire_all()
        assert len(db.session.get(User, u.id).email) == 256
        r = Report(report_date=__import__("datetime").date(2026, 1, 1), doc_no="D", contractor_doc_no="C",
                   author_id=u.id)
        db.session.add(r)
        db.session.flush()
        db.session.add(IssueRecord(report_id=r.id, jira="J" * 500, description="長" * 10000))
        db.session.commit()
        rec = IssueRecord.query.one()
        assert len(rec.jira) == 128 and len(rec.description) == 10000  # Text 不限長度


def test_sysconf_put_is_upsert_under_concurrency(app):
    """sysconf.put 是 INSERT … ON CONFLICT DO UPDATE：多個程序同時第一次寫入同一個 key 也不會主鍵衝突。"""
    import threading

    from app import db, sysconf

    errors, barrier = [], threading.Barrier(8)

    def worker(i):
        try:
            with app.app_context():
                barrier.wait()
                sysconf.put("race_key", i)
                db.session.commit()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with app.app_context():
        assert sysconf.get("race_key") in range(8)
        # 同一個 session 已載入的設定，put 之後讀到新值
        sysconf.put("race_key", "a")
        assert sysconf.get("race_key") == "a"
        sysconf.put("race_key", "b")
        assert sysconf.get("race_key") == "b"
        db.session.rollback()
        assert sysconf.get("race_key") in range(8)


def test_queue_claims_and_maint_singleton(app, caplog):
    """PostgreSQL 佇列：OCR / AI 以 FOR UPDATE SKIP LOCKED 領取（別的程序鎖住的那一筆直接跳過）；
    同時排入維護工作只會有一個；同一個資料庫只能有一個維護背景服務。"""
    import datetime as dt
    import logging
    import threading

    from sqlalchemy import text

    from app import db, docno, maint, ocr
    from app.models import MaintJob, Report, ReportImage, User

    with app.app_context():
        u = User(username="q1", display_name="Q", role="first_line")
        db.session.add(u)
        db.session.flush()
        d = dt.date(2026, 7, 2)
        r = Report(report_date=d, doc_no=docno.doc_no(d), contractor_doc_no=docno.contractor_doc_no(d), author_id=u.id)
        db.session.add(r)
        db.session.flush()
        imgs = [ReportImage(report_id=r.id, kind="screenshot", filename=f"{i}.png", ocr_status="pending") for i in range(2)]
        db.session.add_all(imgs)
        db.session.commit()
        first, second = imgs[0].id, imgs[1].id
        # 另一個程序正在領取第一張（列鎖住）：這裡直接拿第二張，不會等待
        other = db.engine.connect()
        other.execute(text("SELECT id FROM report_image WHERE id = :i FOR UPDATE"), {"i": first})
        got = ocr.claim_next(db, ReportImage)
        assert got.id == second and got.ocr_status == "running"
        other.rollback()
        other.close()
        assert ocr.claim_next(db, ReportImage).id == first
        assert ocr.claim_next(db, ReportImage) is None

    # 同時按很多次「立即備份」：只會排入一個工作
    barrier, made = threading.Barrier(6), []

    def enqueue():
        with app.app_context():
            barrier.wait()
            made.append(maint.enqueue("backup"))

    threads = [threading.Thread(target=enqueue) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(1 for j in made if j is not None) == 1
    with app.app_context():
        assert MaintJob.query.count() == 1
        # 已有一個維護服務持有鎖：第二個啟動後立即結束，不處理任何工作
        holder = db.engine.connect()
        assert holder.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": maint.WORKER_LOCK_KEY}).scalar()
        with caplog.at_level(logging.ERROR, logger="dailyreport.maint"):
            maint.run_worker(app, once=True)
        assert "另一個維護背景服務已在執行" in caplog.text
        assert MaintJob.query.one().status == "pending"
        holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": maint.WORKER_LOCK_KEY})
        holder.commit()
        holder.close()
        MaintJob.query.delete()
        db.session.commit()
        # 服務結束時一定釋放執行鎖（連線回到連線池時 PostgreSQL 不會自動釋放 session 層級的 advisory lock）
        # 只看這個測試資料庫（同一台主機上執行中的專案維護服務在自己的資料庫持有同一個鎖）
        held = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted AND objid = :k"
                    " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())")
        for _ in range(2):
            caplog.clear()
            with caplog.at_level(logging.ERROR, logger="dailyreport.maint"):
                maint.run_worker(app, once=True)
            assert "另一個維護背景服務已在執行" not in caplog.text
            assert db.session.execute(held, {"k": maint.WORKER_LOCK_KEY}).scalar() == 0


def test_managers_can_submit_but_not_approve_own_submission(app):
    boss, dave, alice = Browser(app), Browser(app), Browser(app)
    boss.login("boss")
    dave.login("dave")
    alice.login("alice")
    set_role(app, "boss", "file_manager")
    dave_id = set_role(app, "dave", "second_line")

    # 二線管理員送審（日報由一線建立）；即使有代理授權，也不能核准自己送審的日報
    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-20"}))
    fill_checklist(dave, rid)
    dave.get(f"/reports/{rid}")
    assert "已送出審核" in dave.post(f"/reports/{rid}/submit")
    boss.get("/delegations")
    boss.post("/delegations", {"delegate_id": str(dave_id), "start_date": "2020-01-01"})
    dave.get(f"/reports/{rid}")
    assert "不能審核自己送審" in dave.post(f"/reports/{rid}/review", {"action": "approve"})
    boss.get(f"/reports/{rid}")
    assert "已核准" in boss.post(f"/reports/{rid}/review", {"action": "approve"})

    # 檔案管理員送審別人的日報後，也不能自己核准；交由代理人核准，文件仍顯示 boss
    rid2 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-21"}))
    fill_checklist(boss, rid2)
    boss.get(f"/reports/{rid2}")
    assert "已送出審核" in boss.post(f"/reports/{rid2}/submit")
    boss.get(f"/reports/{rid2}")
    assert "不能審核自己送審" in boss.post(f"/reports/{rid2}/review", {"action": "approve"})
    dave.get(f"/reports/{rid2}")
    assert "代 boss 簽核" in dave.post(f"/reports/{rid2}/review", {"action": "approve"})


def test_report_checks(app):
    """資料庫檢查與跨日比對：送審中的日報與最近一份已核准日報比對，結果顯示在日報頁與待審清單。"""
    from app import db
    from app.checks import run_checks
    from app.models import AlarmSummaryRow, ChecklistItem, ChecklistResult, Report, TrueAlarmRecord

    boss, alice = Browser(app), Browser(app)
    boss.login("boss")
    alice.login("alice")
    set_role(app, "boss", "file_manager")

    # 前一天：一筆告警（VM 第 1 項 Warning），已核准
    rid1 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-01"}))
    with app.app_context():
        r1 = db.session.get(Report, rid1)
        first = ChecklistItem.query.filter_by(sheet="vm").order_by(ChecklistItem.order).first()
        for res in r1.results:
            res.result = "W" if res.item_id == first.id else "N"
            res.note = "disk latency" if res.item_id == first.id else ""
        r1.alarm_rows.append(AlarmSummaryRow(order=1, category="Virtual Machines", item=first.item_no,
                                             device_name=first.device_name, description=first.status_type,
                                             reason="disk latency", false_alarm="N"))
        r1.alarm_known = 1
        r1.inspection_summary = "There was no issue record reported today."
        r1.second_line_support = "Bob"
        r1.status = "approved"
        db.session.commit()
        assert run_checks(r1).counts()["錯誤"] == 0

    # 直接複製前一天的已核准日報：計數滾動後與內容一致，不會有錯誤
    rid_copy = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-02"}))
    with app.app_context():
        rc = db.session.get(Report, rid_copy)
        assert run_checks(rc).counts()["錯誤"] == 0, [(i.severity, i.message) for i in run_checks(rc).issues]
        db.session.delete(rc)
        db.session.commit()

    # 今日：延續 + 新增一筆 Failed 但沒有寫 Note、沒有列入告警表，New/Known 填錯
    rid2 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-02"}))
    with app.app_context():
        r2 = db.session.get(Report, rid2)
        second = ChecklistItem.query.filter_by(sheet="vm").order_by(ChecklistItem.order).offset(1).first()
        for res in r2.results:
            res.result = {first.id: "W", second.id: "F"}.get(res.item_id, "N")
        r2.alarm_new, r2.alarm_known = 0, 1  # 沿用前一天的告警列，New 應為 1（若有列入）
        db.session.commit()
        chk = run_checks(r2)
        msgs = [(i.severity, i.message) for i in chk.issues]
        assert chk.baseline.id == rid1 and chk.continued == 1 and not chk.new_alarms
        assert ("警告", "勾選 Failed 但 Note 空白") in msgs
        assert ("錯誤", "檢查表勾選 Warning/Failed，但 Alarm Summary 沒有列出") in msgs
        assert any(i.ref == second.item_no for i in chk.issues)
        assert len(chk.status_changes) == 1 and chk.status_changes[0][2] == "F"

        # 修正：列入告警表、寫 Note，但 New Alarm 仍填 0、沒有 True Alarm Record
        res2 = ChecklistResult.query.filter_by(report_id=rid2, item_id=second.id).one()
        res2.note = "host down"
        r2.alarm_rows.append(AlarmSummaryRow(order=2, category="Virtual Machines", item=second.item_no,
                                             device_name=second.device_name, description=second.status_type,
                                             reason="host down", false_alarm="N"))
        db.session.commit()
        msgs = [i.message for i in run_checks(r2).issues if i.severity == "錯誤"]
        assert "告警計數與 Alarm Summary 項數不符" in msgs
        assert "New Alarm 數與實際新增的告警數不同" in msgs

        r2.alarm_new = 1
        r2.true_alarms.append(TrueAlarmRecord(alarm_item=second.device_name, status="Open"))
        db.session.commit()
        chk = run_checks(r2)
        assert chk.counts()["錯誤"] == 0, [i.message for i in chk.issues if i.severity == "錯誤"]
        assert len(chk.new_alarms) == 1

    # 畫面：送審後審核者在日報頁與待審清單看到檢查結果
    alice.get(f"/reports/{rid2}")
    alice.post(f"/reports/{rid2}/submit")
    html = boss.get("/reports")
    assert "檢查結果" in html and ("無誤" in html or "警告" in html)
    html = boss.get(f"/reports/{rid2}")
    assert "檢查結果" in html and "告警差異：新增 1" in html and "2026-11-01" in html


def test_alarm_history(app):
    """告警歷程：連續天數（沒有已核准日報的日子不中斷）、上次發生、超過 365 天截斷、提醒。"""
    import datetime as dt

    from app import db
    from app.checks import alarm_history, run_checks
    from app.models import AlarmSummaryRow, Report, User

    def alarm(dev, desc="Status Check", order=1):
        return AlarmSummaryRow(order=order, category="Physical Devices", item="1.1", device_name=dev,
                               description=desc, reason="r", false_alarm="N")

    with app.app_context():
        u = User(username="hist", display_name="Hist")
        u.set_role("first_line")
        db.session.add(u)
        db.session.flush()
        today = dt.date(2026, 11, 3)

        def report(day, status, devs):
            r = Report(report_date=day, doc_no=f"D{day:%Y%m%d}", contractor_doc_no="x", revision=0,
                       author_id=u.id, status=status)
            for n, d in enumerate(devs, 1):
                r.alarm_rows.append(alarm(d, order=n))
            db.session.add(r)
            return r

        # LONG：一年多每天都有 -> 截斷；RUN：10/20 起連續（10/25 沒有日報、10/28 退回不中斷）
        # BACK：10/01–10/05 出現、解除、今天再發生；OLD：只有 400 天前出現過 -> 超出回溯期間
        for n in range(1, 400):
            day = today - dt.timedelta(days=n)
            if day == dt.date(2026, 10, 25):
                continue
            devs = ["LONG"]
            if day >= dt.date(2026, 10, 20):
                devs.append("RUN")
            if dt.date(2026, 10, 1) <= day <= dt.date(2026, 10, 5):
                devs.append("BACK")
            if n == 399:
                devs.append("OLD")
            report(day, "rejected" if day == dt.date(2026, 10, 28) else "approved", devs)
        cur = report(today, "submitted", ["LONG", "RUN", "BACK", "OLD", "NEW"])
        db.session.commit()

        h = {x.alarm.device_name: x for x in alarm_history(cur, list(cur.alarm_rows))}
        assert h["LONG"].truncated and h["LONG"].last_seen is None
        assert not h["RUN"].truncated and h["RUN"].since == dt.date(2026, 10, 20) and h["RUN"].days == 15
        assert h["BACK"].is_new and h["BACK"].last_seen == dt.date(2026, 10, 5)
        assert h["BACK"].last_doc_no == "D20261005"
        assert h["OLD"].is_new and h["OLD"].last_seen is None  # 400 天前 -> 超出 365 天，不查
        assert h["NEW"].is_new and h["NEW"].last_seen is None
        assert [x.alarm.device_name for x in alarm_history(cur, list(cur.alarm_rows))][:2] == ["LONG", "RUN"]

        chk = run_checks(cur)
        notes = {i.message: i.obj for i in chk.issues if i.area == "告警歷程"}
        assert any("LONG" in o and "超過 365" in o and "RUN" not in o for o in notes.values())
        assert any("BACK" in o and "上次 2026-10-05" in o for o in notes.values())
        assert not run_checks(cur, history=False).history
        cur_id = cur.id

    page = Browser(app)
    page.login("hist")
    html = page.get(f"/reports/{cur_id}")
    assert "告警歷程" in html and "超過 365 天" in html and "第 15 天" in html


def test_check_report_and_ai(app, tmp_path):
    """檢查結果.md：送審 / 退回 / 核准各存一份並匯出；AI 依據檢查結果.md 產生建議（背景服務、輸出跳脫）。"""
    from app import ai, db
    from app import ai_providers as prov
    from app.models import AIProvider, AIUsage, CheckReport, ReportImage

    boss, alice = Browser(app), Browser(app)
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    alice.login("alice")

    # 未啟用 AI：區塊保留、顯示說明；送審仍會產生檢查結果.md，但不排 AI
    rid = submitted_report(app, alice, "2026-11-02")
    html = alice.get(f"/reports/{rid}")
    assert "AI 建議與提醒" in html and "尚未啟用" in html
    with app.app_context():
        s = CheckReport.query.filter_by(report_id=rid).one()
        assert s.stage == "submit" and s.ai_status is None
        text = (tmp_path / "check_reports" / s.file_path).read_text(encoding="utf-8")
        assert text.startswith("---\ntype: \"cfxd-daily-report-check\"") and "## 一、今日文件內部一致性" in text
        assert "### 二-1 跨日一致性" in text and 'stage: "submit"' in text

    # 退回：快照含審核結果與意見（RAG 用）
    boss.get(f"/reports/{rid}")
    boss.post(f"/reports/{rid}/review", {"action": "reject", "comment": "Alarm 計數錯誤"})
    with app.app_context():
        rej = CheckReport.query.filter_by(report_id=rid, stage="reject").one()
        assert "## 三、審核結果" in rej.markdown and "Alarm 計數錯誤" in rej.markdown

    # 啟用 AI：兩個服務，第一個失敗時改用第二個
    with app.app_context():
        prov.set_setting("ai_enabled", True)
        db.session.add_all([AIProvider(name="Local", preset="ollama", kind="openai", base_url="http://x/v1",
                                       model="qwen3", billing="self_hosted", external=False, priority=10),
                            AIProvider(name="Backup", preset="ollama", kind="openai", base_url="http://y/v1",
                                       model="llama", billing="self_hosted", external=False, priority=20)])
        db.session.commit()
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/submit")
    with app.app_context():
        snap = CheckReport.query.filter_by(report_id=rid).order_by(CheckReport.id.desc()).first()
        assert snap.stage == "submit" and snap.ai_status == "pending"
        img = ReportImage(report_id=rid, kind="screenshot", filename="x.png", ocr_status="pending")
        db.session.add(img)
        db.session.commit()
        assert ai.claim_next(db) is None  # 等截圖辨識
        img.ocr_status = "error"
        db.session.commit()
        snap_id = snap.id

        seen = {}

        url = db.engine.url.set(drivername="postgresql").render_as_string(hide_password=False)

        def fake(p, key, system, user, opts):
            # 呼叫 AI 服務的期間不持有交易：其他人可以立即更新同一筆檢查結果（不會等到 lock_timeout）
            assert not db.session().in_transaction()
            with psycopg.connect(url, autocommit=True) as other:
                other.execute("SET lock_timeout = '1s'")
                other.execute("UPDATE check_report SET ai_error = NULL WHERE id = %s", (snap_id,))
            if p.name == "Local":
                raise RuntimeError("connection refused")
            seen["user"] = user
            return prov.Reply("## 建議\n- **建議退回修正** <script>alert(1)</script>\n- [一-2] 告警計數不符",
                              "llama-3", 1200, 80)

        assert ai.process_one(db, caller=fake)
        snap = db.session.get(CheckReport, snap.id)
        assert snap.ai_status == "done" and snap.ai_model == "Backup / llama-3"
        assert "檢查結果.md" in seen["user"] and "## 總覽" in seen["user"] and "<details>" not in seen["user"]
        assert "先前被退回時的檢查結果" in seen["user"] and "Alarm 計數錯誤" in seen["user"]  # RAG
        assert "1 張截圖辨識失敗" in snap.markdown  # AI 產生前依最新 OCR 狀態更新 .md
        uses = AIUsage.query.order_by(AIUsage.id).all()
        assert [(u.provider_name, u.ok) for u in uses] == [("Local", False), ("Backup", True)]
        assert uses[1].input_tokens == 1200 and uses[1].check_report_id == snap.id
        assert not ai.process_one(db, caller=fake)

    html = boss.get(f"/reports/{rid}")
    assert "<strong>建議退回修正</strong>" in html and "&lt;script&gt;" in html and "<script>alert" not in html
    assert "Backup / llama-3" in html and "歷次檢查結果.md（3 份）" in html

    # 手動重新產生、下載 .md
    boss.post(f"/reports/{rid}/ai")
    with app.app_context():
        assert CheckReport.query.filter_by(report_id=rid, stage="manual", ai_status="pending").count() == 1
    r = boss.c.get(f"/reports/{rid}/checks.md")
    assert r.status_code == 200 and r.mimetype == "text/markdown" and "日報檢查結果" in r.get_data(as_text=True)
    alice.post(f"/reports/{rid}/ai", status=403)  # 撰寫人：送審中不能編輯也不能審核

    # 結案（或作廢）後：唯讀顯示當時的 AI 建議，不能再產生
    with app.app_context():
        from app.models import Report

        db.session.get(Report, rid).status = "closed"
        db.session.commit()
    html = boss.get(f"/reports/{rid}")
    assert "當時的紀錄，唯讀" in html and "<strong>建議退回修正</strong>" in html and "Backup / llama-3" in html
    assert f'action="/reports/{rid}/ai"' not in html and "下載當時的檢查結果.md" in html
    boss.post(f"/reports/{rid}/ai", status=403)


def test_ai_billing_and_external(app):
    """按量預算、包月額度用完就跳過；外部服務需明確允許；金鑰加密保存。"""
    from app import db
    from app import ai_providers as prov
    from app.models import AIProvider, AIUsage

    with app.app_context():
        tok = AIProvider(name="Cloud", preset="openai", kind="openai", base_url="https://api.example/v1", model="m",
                         billing="token", price_in=2.0, price_out=10.0, monthly_budget=0.05, external=True, priority=1)
        mon = AIProvider(name="PTU", preset="azure_ptu", kind="azure_openai", base_url="https://r.openai.azure.com",
                         deployment="d", billing="monthly", monthly_fee=1000, monthly_token_quota=5000,
                         external=True, priority=2)
        db.session.add_all([tok, mon])
        tok.api_key_enc, tok.api_key_hint = prov.encrypt_key("sk-secret-1234"), "1234"
        db.session.commit()
        assert "sk-secret" not in tok.api_key_enc and prov.decrypt_key(tok) == "sk-secret-1234"

        assert all("外部服務" in prov.blocked_reason(p, False) for p in (tok, mon))
        prov.set_setting("ai_allow_external", True)
        db.session.commit()
        assert [p.name for p in prov.available_providers()] == ["Cloud", "PTU"]

        def fake(p, key, system, user, opts):
            assert key == ("sk-secret-1234" if p.name == "Cloud" else "")
            return prov.Reply("OK", "m", 10_000, 3_000)

        prov.call(tok, "s", "u", caller=fake)  # 10k*2 + 3k*10 = 0.05 USD
        assert AIUsage.query.one().cost == 0.05
        assert "預算上限" in prov.blocked_reason(tok, True)
        prov.call(mon, "s", "u", caller=fake)
        assert "額度" in prov.blocked_reason(mon, True)
        assert prov.available_providers() == []


def test_ai_adapters(app):
    """五種呼叫協定的實際 HTTP 請求格式與 token 計算（本機假伺服器）。"""
    import http.server
    import json
    import threading

    from app import db
    from app import ai_providers as prov
    from app.models import AIProvider

    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
            if "/v1/messages" in self.path:
                out = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                       "content": [{"type": "text", "text": "claude ok"}], "stop_reason": "end_turn",
                       "stop_sequence": None, "usage": {"input_tokens": 11, "output_tokens": 3}}
            elif "generateContent" in self.path:
                out = {"candidates": [{"content": {"parts": [{"text": "gemini ok"}]}}],
                       "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4}}
            elif "/converse" in self.path:
                out = {"output": {"message": {"content": [{"text": "bedrock ok"}]}},
                       "usage": {"inputTokens": 13, "outputTokens": 5}}
            else:
                out = {"model": body.get("model", "dep"), "usage": {"prompt_tokens": 14, "completion_tokens": 6},
                       "choices": [{"message": {"content": "<think>x</think>openai ok"}}]}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    cases = [
        (dict(kind="openai", base_url=base + "/v1", model="qwen3", token_param="max_completion_tokens"), "openai ok", 14),
        (dict(kind="azure_openai", base_url=base, deployment="gpt-dep", api_version="2024-10-21"), "openai ok", 14),
        (dict(kind="anthropic", base_url=base, model="claude-opus-5-5", send_temperature=False), "claude ok", 11),
        (dict(kind="gemini", base_url=base, model="gemini-x"), "gemini ok", 12),
        (dict(kind="bedrock", base_url=base, region="ap-northeast-1", model="anthropic.claude-opus-5-5"), "bedrock ok", 13),
    ]
    try:
        with app.app_context():
            for fields, want, tin in cases:
                p = AIProvider(name=fields["kind"], preset="custom_local", billing="self_hosted", external=False,
                               **fields)
                p.api_key_enc = prov.encrypt_key("key-" + fields["kind"])
                db.session.add(p)
                db.session.commit()
                r = prov.call(p, "SYS", "USER", purpose="test")
                assert (r.text, r.input_tokens) == (want, tin), fields["kind"]
    finally:
        srv.shutdown()
    by = {path.split("?")[0]: (h, b) for path, h, b in seen}
    h, b = by["/v1/chat/completions"]
    assert h["authorization"] == "Bearer key-openai" and b["max_completion_tokens"] == 16000
    assert b["messages"][0] == {"role": "system", "content": "SYS"}
    h, b = by["/openai/deployments/gpt-dep/chat/completions"]
    assert h["api-key"] == "key-azure_openai" and "model" not in b
    h, b = by["/v1/messages"]
    assert h["authorization"] == "Bearer key-anthropic" and b["system"] == "SYS" and "temperature" not in b
    h, b = by["/v1beta/models/gemini-x:generateContent"]
    assert h["x-goog-api-key"] == "key-gemini" and b["systemInstruction"]["parts"][0]["text"] == "SYS"
    h, b = by["/model/anthropic.claude-opus-5-5/converse"]
    assert h["authorization"] == "Bearer key-bedrock" and b["system"] == [{"text": "SYS"}]


def test_settings_page_and_admin_assignment(app):
    """系統設定只有系統管理員看得到；系統管理員可指派（AD 帳號可、一線使用者強制排除）；本機緊急帳號保留。"""
    from app import db
    from app.models import AIProvider, AuditLog, User

    runner = app.test_cli_runner()
    assert runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"]).exit_code == 0
    root, bob, carl = Browser(app), Browser(app), Browser(app)
    root.get("/login")
    root.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    bob.login("bob")
    carl.login("carl")
    bob.get("/admin/settings/", status=403)
    with app.app_context():
        bid = User.query.filter_by(username="bob").one().id
        cid = User.query.filter_by(username="carl").one().id

    # 一線使用者不能被指派
    html = root.post("/admin/users", {"user_id": str(bid), "sys_admin": "1"})
    assert "一線使用者不能成為系統管理員" in html
    with app.app_context():
        assert not db.session.get(User, bid).is_admin
        u = db.session.get(User, bid)
        u.sys_admin = True  # 旗標殘留也無效
        db.session.commit()
        assert not db.session.get(User, bid).is_admin
    root.post("/admin/users", {"user_id": str(bid), "role": "second_line"})
    with app.app_context():
        assert db.session.get(User, bid).is_admin  # 二線 + 旗標 -> 系統管理員
        db.session.get(User, bid).sys_admin = False
        db.session.commit()
    root.post("/admin/users", {"user_id": str(bid), "sys_admin": "1"})
    bob.login("bob")  # 角色改過（一線 → 二線），原本的工作階段已失效
    html = bob.get("/admin/settings/ai")
    assert "系統設定" in html and "AI 服務" in html and "系統管理員" in bob.get("/")

    # 指派的系統管理員可以再指派別人、不能移除自己；改成一線使用者時自動移除
    root.post("/admin/users", {"user_id": str(cid), "role": "file_manager"})
    bob.get("/admin/users")
    bob.post("/admin/users", {"user_id": str(cid), "sys_admin": "1"})
    assert "不能移除自己" in bob.post("/admin/users", {"user_id": str(bid), "sys_admin": "0"})
    assert "不能把自己改成一線使用者" in bob.post("/admin/users", {"user_id": str(bid), "role": "first_line"})
    bob.post("/admin/users", {"user_id": str(cid), "role": "first_line"})
    with app.app_context():
        assert not db.session.get(User, cid).is_admin and not db.session.get(User, cid).sys_admin
        assert AuditLog.query.filter_by(action="set_admin").count() >= 3

    # 指令指派（初次設定）
    assert runner.invoke(args=["grant-admin", "--username", "carl"]).exit_code != 0  # 一線使用者

    # 新增服務：從範本帶入、金鑰加密、畫面不顯示金鑰
    bob.get("/admin/settings/providers/new?preset=anthropic")
    html = bob.post("/admin/settings/providers/new", {
        "preset": "anthropic", "name": "Claude", "kind": "anthropic", "model": "claude-opus-5-5", "base_url": "",
        "api_key": "sk-ant-secret-9876", "billing": "token", "currency": "usd", "price_in": "4", "price_out": "20",
        "monthly_budget": "50", "reset_day": "1", "enabled": "1", "external": "1", "token_param": "max_tokens"})
    assert "已儲存 Claude" in html and "sk-ant-secret" not in html
    with app.app_context():
        p = AIProvider.query.filter_by(name="Claude").one()
        assert p.api_key_hint == "9876" and p.currency == "USD" and "sk-ant" not in p.api_key_enc
        pid = p.id
    assert "末 4 碼 9876" in bob.get(f"/admin/settings/providers/{pid}")
    assert "外部服務，尚未允許" in bob.get("/admin/settings/ai")
    assert "請先在一般設定允許" in bob.post(f"/admin/settings/providers/{pid}/test")

    # 允許外部服務必須勾選確認
    form = {"ai_enabled": "1", "ai_auto_on_submit": "1", "ai_allow_external": "1", "ai_context_reports": "3",
            "ai_max_chars": "24000", "ai_timeout": "180", "ai_max_output_tokens": "16000", "ai_temperature": "0.2",
            "check_md_dir": ""}
    assert "請勾選確認" in bob.post("/admin/settings/general", form)
    assert "已儲存設定" in bob.post("/admin/settings/general", {**form, "external_ack": "1"})
    assert "運作中：1 個服務可用" in bob.get("/admin/settings/ai")
    assert "已儲存提示詞" in bob.post("/admin/settings/prompt", {"ai_system_prompt": "自訂規則"})
    assert "自訂規則" in bob.get("/admin/settings/ai")


def test_healthz_and_doctor(app):
    """部署健檢：/healthz 不需登入且不含資料；doctor-json 輸出可解析、會指出預設 SECRET_KEY 與缺少的範本。"""
    import json

    r = app.test_client().get("/healthz")
    # v5：回報專案代號，主機指令用來確認連到的是這個專案（不是別的專案的連接埠）
    assert r.status_code == 200 and r.get_json() == {"status": "ok", "project": "test"}
    app.config["PDF_TEMPLATE_XLSX"] = "/nonexistent/checklist.xlsx"
    res = app.test_cli_runner().invoke(args=["doctor-json"])
    assert res.exit_code == 0, res.output
    items = {(x["group"], x["name"]): x for x in json.loads(res.output.strip().splitlines()[-1])}
    assert items[("設定", "SECRET_KEY")]["status"] == "fail"  # 測試用 SECRET_KEY 太短
    assert items[("PDF 輸出", "CheckList 範本")]["status"] == "fail" and "PDF 與上傳" in items[("PDF 輸出", "CheckList 範本")]["fix"]
    # v5：SQLite 的完整性 / WAL 檢查改為 PostgreSQL 的連線與 Alembic 結構版本
    assert items[("資料庫", "連線")]["status"] == "ok" and "PostgreSQL" in items[("資料庫", "連線")]["detail"]
    assert items[("資料庫", "結構版本")]["status"] == "ok"
    assert all(x["status"] in ("ok", "warn", "fail") for x in items.values())


def _admin_login(app):
    """本機緊急帳號 sysadmin 重新登入（帳號已存在；v5.2.0 起還原備份後要重新登入）。"""
    b = Browser(app)
    b.get("/login")
    b.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    return b


def _admin_browser(app):
    runner = app.test_cli_runner()
    assert runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"]).exit_code == 0
    b = Browser(app)
    b.get("/login")
    b.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    return b


def test_ldap_multiple_groups(app, monkeypatch):
    """允許登入群組與檔案管理員群組都可以設定多個（屬於任一個即可）。"""
    import re

    from app import auth, sysconf

    assert sysconf.group_list("CN=A,DC=x\r\n\n CN=B,DC=x ;CN=a,DC=x;CN=C\\;D,DC=x") == ["CN=A,DC=x", "CN=B,DC=x", "CN=C\\;D,DC=x"]
    f = auth._in_group_filter("bob", ["CN=A,DC=x", "CN=B (x),DC=x"])
    assert f == ("(&(sAMAccountName=bob)(|(memberOf:1.2.840.113556.1.4.1941:=CN=A,DC=x)"
                 "(memberOf:1.2.840.113556.1.4.1941:=CN=B \\28x\\29,DC=x)))")
    assert auth._in_group_filter("bob", "CN=A,DC=x") == "(&(sAMAccountName=bob)(memberOf:1.2.840.113556.1.4.1941:=CN=A,DC=x))"

    # 假的 AD：bob 屬於 ITI，carl 屬於 hsadmin，dave 都不屬於
    member = {"bob": {"cn=iti,dc=ad,dc=tw", "cn=staff,dc=ad,dc=tw"}, "carl": {"cn=hsadmin,dc=ad,dc=tw", "cn=staff,dc=ad,dc=tw"},
              "dave": {"cn=staff,dc=ad,dc=tw"}}

    class Entry:
        displayName = mail = None

    class FakeConn:
        def __init__(self, server, user=None, password=None, auto_bind=False):
            self.user, self.entries = (user or "").split("@")[0], []

        def search(self, base, flt, scope, attributes=None):
            groups = {g.lower() for g in re.findall(r"1941:=([^)]*)\)", flt)}
            ok = not groups or groups & member.get(self.user, set())
            self.entries = [Entry()] if ok else []

        def unbind(self):
            pass

    monkeypatch.setattr(auth, "Connection", FakeConn)
    import socket

    class FakeSock:
        def close(self):
            pass

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: FakeSock())
    with app.app_context():
        for k, v in {"ldap_url": "ldaps://dc.ad.tw:636", "ad_domain": "ad.tw", "ldap_base_dn": "DC=ad,DC=tw",
                     "ldap_required_group": ""}.items():
            sysconf.put(k, v)
        assert auth.ad_authenticate("dave", "pw") == ("dave", None)  # 沒有限制群組：都可以登入
        sysconf.put("ldap_required_group", "CN=ITI,DC=ad,DC=tw\nCN=hsadmin,DC=ad,DC=tw")
        assert auth.ad_authenticate("bob", "pw") and auth.ad_authenticate("carl", "pw")
        assert auth.ad_authenticate("dave", "pw") is None  # 兩個允許群組都不屬於
        c = {**sysconf.ldap_config()}
        steps = auth.ldap_test(c, "carl", "pw")
        assert any("hsadmin" in d for _, s, d in steps if s == "搜尋帳號"), steps
        assert not any("檔案管理員" in s for _, s, d in steps)


def test_ldap_failover(app, monkeypatch):
    """多台網域控制站：連不上（含 TLS 錯誤）換下一台；帳號密碼錯誤不換台。"""
    from ldap3.core.exceptions import LDAPBindError, LDAPSocketOpenError

    from app import auth, sysconf

    assert sysconf.url_list(" ldaps://a:636\r\nldaps://b:636 ; ldaps://A:636,ldap://c") == ["ldaps://a:636", "ldaps://b:636", "ldap://c"]
    tried = []

    class Entry:
        displayName = mail = None

    class FakeConn:
        def __init__(self, server, user=None, password=None, auto_bind=False):
            tried.append(server.host)
            if server.host in ("dc01", "dc02"):
                raise LDAPSocketOpenError("socket ssl wrapping error: certificate verify failed")
            if password == "wrong":
                raise LDAPBindError("invalidCredentials 52e")
            self.entries = []

        def search(self, *a, **k):
            self.entries = [Entry()]

        def unbind(self):
            pass

    monkeypatch.setattr(auth, "Connection", FakeConn)
    with app.app_context():
        for k, v in {"ldap_url": "ldaps://dc01:636\nldaps://dc02:636\nldaps://dc03:636", "ad_domain": "ad.tw",
                     "ldap_base_dn": "DC=ad,DC=tw", "ldap_required_group": ""}.items():
            sysconf.put(k, v)
        assert auth.ad_authenticate("bob", "pw") == ("bob", None)
        assert tried == ["dc01", "dc02", "dc03"]
        tried.clear()
        assert auth.ad_authenticate("bob", "wrong") is None
        assert tried == ["dc01", "dc02", "dc03"]  # 前兩台連不上才換；第三台回答密碼錯誤就停
        sysconf.put("ldap_url", "ldaps://dc03:636\nldaps://dc01:636")
        tried.clear()
        assert auth.ad_authenticate("bob", "wrong") is None and tried == ["dc03"]  # 密碼錯誤不會再試其他台
        sysconf.put("ldap_url", "ldaps://dc01:636\nldaps://dc02:636")
        assert auth.ad_authenticate("bob", "pw") is None  # 全部連不上


def test_admin_ldap_and_local_accounts(app):
    """AD 設定在設定頁（.env 只是舊版沿用的預設值）、測試不會儲存；本機緊急帳號在帳號管理頁新增 / 重設 / 停用。"""
    from app import db, sysconf
    from app.auth import ad_authenticate
    from app.models import AuditLog, User

    app.config["LDAP_URL"] = "ldaps://old.example.test:636"
    b = _admin_browser(app)
    for tab in ("/admin/settings/", "/admin/settings/ldap", "/admin/users", "/admin/settings/backup",
                "/admin/settings/pdf", "/admin/settings/tls", "/admin/settings/ai"):
        html = b.get(tab)
        assert "admin-tabs" in html, tab
    assert "沿用安裝設定檔" in b.get("/admin/settings/ldap")

    form = {"ldap_url": "ldaps://127.0.0.1:1", "ad_domain": "Corp.Local", "ldap_base_dn": "DC=corp,DC=local",
            "ldap_required_group": "",
            "ldap_timeout": "2", "ldap_ca_pem": ""}
    html = b.post("/admin/settings/ldap/test", form)
    assert "無法連線" in html and "還沒有儲存" in html
    with app.app_context():
        assert sysconf.get("ldap_url") == "ldaps://old.example.test:636"  # 測試不儲存
    assert "格式" in b.post("/admin/settings/ldap", {**form, "ldap_url": "http://x"})
    assert "「http://y」格式" in b.post("/admin/settings/ldap", {**form, "ldap_url": "ldaps://a:636\nhttp://y"})
    assert "CA 憑證不是 PEM" in b.post("/admin/settings/ldap", {**form, "ldap_ca_pem": "garbage"})
    assert "不是群組 DN" in b.post("/admin/settings/ldap", {**form, "ldap_required_group": "CN=MIS,DC=corp,DC=local\nMIS"})
    assert "首次登入設為檔案管理員" not in b.get("/admin/settings/ldap")
    groups = "CN=MIS,OU=MIS,DC=corp,DC=local\r\n\r\nCN=ITI,OU=ITI,DC=corp,DC=local\r\nCN=MIS,OU=MIS,DC=corp,DC=local"
    assert "已儲存 AD 設定" in b.post("/admin/settings/ldap", {**form, "ldap_required_group": groups})
    with app.app_context():
        assert sysconf.ldap_config()["required_groups"] == ["CN=MIS,OU=MIS,DC=corp,DC=local", "CN=ITI,OU=ITI,DC=corp,DC=local"]
    assert "CN=ITI,OU=ITI,DC=corp,DC=local</textarea>" in b.get("/admin/settings/ldap")
    assert "已儲存 AD 設定" in b.post("/admin/settings/ldap", form)
    with app.app_context():
        c = sysconf.ldap_config()
        assert c["ldap_url"] == "ldaps://127.0.0.1:1" and c["ad_domain"] == "corp.local"
        assert sysconf.source("ldap_url") == "db" and "approver_users" not in c
        with app.test_request_context():
            assert ad_authenticate("alice", "") is None and ad_authenticate("alice", "x") is None  # 連不上 -> 失敗，不例外

    # 本機緊急帳號
    assert "至少需要 12" in b.post("/admin/settings/local/create", {"username": "breakglass", "password": "short", "password2": "short"})
    assert "不一致" in b.post("/admin/settings/local/create", {"username": "breakglass", "password": "x" * 12, "password2": "y" * 12})
    assert "已新增本機緊急帳號 breakglass" in b.post("/admin/settings/local/create",
                                                 {"username": "breakglass", "password": "p" * 14, "password2": "p" * 14})
    erin = Browser(app)
    erin.login("erin")
    assert "已存在" in b.post("/admin/settings/local/create", {"username": "erin", "password": "p" * 14, "password2": "p" * 14})
    with app.app_context():
        me = User.query.filter_by(username="sysadmin").one().id
        bg = User.query.filter_by(username="breakglass").one().id
        assert db.session.get(User, bg).is_admin
    assert "目前的密碼不正確" in b.post(f"/admin/settings/local/{me}/password",
                                         {"current_password": "nope", "password": "n" * 13, "password2": "n" * 13})
    assert "已更新 sysadmin" in b.post(f"/admin/settings/local/{me}/password",
                                       {"current_password": "a-very-long-pass", "password": "n" * 13, "password2": "n" * 13})
    assert "已更新 breakglass" in b.post(f"/admin/settings/local/{bg}/password", {"password": "q" * 13, "password2": "q" * 13})
    nb = Browser(app)
    nb.get("/login")
    assert "系統設定" in nb.post("/admin", {"method": "local", "username": "breakglass", "password": "q" * 13})
    assert "不能停用自己" in b.post(f"/admin/settings/local/{me}/disable")
    assert "已停用 breakglass" in b.post(f"/admin/settings/local/{bg}/disable")
    with app.app_context():
        u = db.session.get(User, bg)
        assert not u.is_admin and u.password_hash is None and u.username.startswith("breakglass#")
        assert AuditLog.query.filter_by(action="local_account").count() == 4
    assert "<td>breakglass" not in b.get("/admin/users").split("稽核紀錄")[0]
    assert nb.c.get("/admin/settings/").status_code == 302  # 停用後原本的登入階段立即失效（要重新登入）
    erin.get("/admin/settings/ldap", status=403)
    erin.post("/admin/settings/local/create", {"username": "evil", "password": "p" * 14, "password2": "p" * 14}, status=403)


def test_admin_backup_restore_and_health(app, tmp_path):
    """備份 / 還原由維護背景服務執行（v5：資料庫為 pg_dump -Fc 的 database.dump）；健康檢查結果顯示在設定頁、失敗時頁首提醒。"""
    import json
    import os
    import subprocess

    from app import backup, db, maint, sysconf
    from app.models import MaintJob, Report

    app.instance_path = str(tmp_path / "instance")
    os.makedirs(os.path.join(app.instance_path, "pdf_cache"))
    os.makedirs(os.path.join(app.instance_path, "fonts"))
    with open(os.path.join(app.instance_path, "fonts", "a.ttf"), "wb") as fh:
        fh.write(b"\x00\x01\x00\x00font")
    b = _admin_browser(app)
    rid = report_id_from(b.post("/reports/new", {"report_date": "2026-10-01"}))

    assert "必須是絕對路徑" in b.post("/admin/settings/backup/config", {"backup_dir": "rel", "backup_time": "02:30", "backup_keep": "3"})
    assert "HH:MM" in b.post("/admin/settings/backup/config", {"backup_time": "25:00", "backup_keep": "3"})
    assert "不能放在資料夾 instance" in b.post("/admin/settings/backup/config", {
        "backup_dir": os.path.join(app.instance_path, "bk"), "backup_time": "02:30", "backup_keep": "3"})
    assert "已儲存備份設定" in b.post("/admin/settings/backup/config", {
        "backup_enabled": "1", "backup_time": "02:30", "backup_keep": "2", "backup_dir": "", "backup_include_env": "1"})
    assert "已排入完整備份" in b.post("/admin/settings/backup/now")
    assert "已有備份或還原工作" in b.post("/admin/settings/backup/now")
    with app.app_context():
        maint.tick()
        job = MaintJob.query.order_by(MaintJob.id.desc()).first()
        assert job.status == "done", job.message
        items = backup.list_backups()
        assert len(items) == 1 and items[0]["meta"]["trigger"] == "manual" and items[0]["meta"]["reports"] == 1
        name = items[0]["name"]
        path = backup.path_of(name)
        # 主機的 rallydrs restore 用 sha256sum -c 驗證：格式必須相容
        assert subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS"], cwd=path).returncode == 0
        assert {"database.dump", "files", "VERSION", "meta.json", "SHA256SUMS"} <= set(os.listdir(path))
        assert "dailyreport.db" not in os.listdir(path)
        m = items[0]["meta"]
        from app.dbcheck import head_revision

        assert m["project"] == "test" and m["install_id"] == sysconf.get("install_id") and len(m["install_id"]) == 32
        assert m["db_format"] == "pg_dump" and m["alembic_rev"] == head_revision() and m["pg_version"].split(".")[0] == str(__import__("conftest").PG_MAJOR)
        assert items[0]["db_name"] == "database.dump" and not items[0]["legacy"]
        with open(os.path.join(path, "database.dump"), "rb") as fh:
            assert fh.read(5) == b"PGDMP"
        # 備份位置記錄為本專案的
        assert json.load(open(os.path.join(sysconf.backup_dir(), ".rallydrs-project")))["project"] == "test"
        assert os.path.isfile(os.path.join(path, "files", "fonts", "a.ttf"))
        assert not os.path.exists(os.path.join(path, "files", "pdf_cache"))
        assert "./files/fonts/a.ttf" in open(os.path.join(path, "SHA256SUMS")).read()

    html = b.get("/admin/settings/backup")
    assert name in html and "資料庫" in html
    # 下載備份要本人帳密（GET 不能下載）
    ok = {"auth_username": "sysadmin", "auth_password": "a-very-long-pass"}
    assert f"/admin/settings/backup/{name}/database.dump" in html and f"{name}/dailyreport.db" not in html
    assert b.c.get(f"/admin/settings/backup/{name}/database.dump").status_code == 405
    assert "帳號或密碼錯誤，未下載備份" in b.post(f"/admin/settings/backup/{name}/database.dump",
                                         {"auth_username": "sysadmin", "auth_password": "wrong"})
    r = b.c.post(f"/admin/settings/backup/{name}/database.dump", data=dict(ok, csrf_token=b.tok))
    assert r.status_code == 200 and r.data[:5] == b"PGDMP"
    assert f"rallydrs-test-{name}-database.dump" in r.headers["Content-Disposition"]
    # v5 備份沒有 dailyreport.db
    assert b.c.post(f"/admin/settings/backup/{name}/dailyreport.db", data=dict(ok, csrf_token=b.tok)).status_code == 404
    import io
    import tarfile

    r = b.c.post(f"/admin/settings/backup/{name}/instance.tar.gz", data=dict(ok, csrf_token=b.tok))  # 新格式下載時才打包
    with tarfile.open(fileobj=io.BytesIO(r.data)) as t:
        names = t.getnames()
    assert "instance/fonts/a.ttf" in names and not any("pdf_cache" in n for n in names)
    assert b.c.post(f"/admin/settings/backup/{name}/env", data=dict(ok, csrf_token=b.tok)).status_code == 404
    assert b.c.post("/admin/settings/backup/../../etc/dailyreport.db", data=dict(ok, csrf_token=b.tok)).status_code == 404
    with app.app_context():
        from app.models import AuditLog

        assert AuditLog.query.filter_by(action="backup_dl_auth_fail").count() == 1
        assert AuditLog.query.filter(AuditLog.detail.like("下載 database.dump（AD 身分確認通過%")).count() == 1

    # 備份之後的變更，還原後消失；還原前會自動備份
    b.post(f"/reports/{rid}/delete", {"reason": "x"})
    rid2 = report_id_from(b.post("/reports/new", {"report_date": "2026-10-02"}))
    os.remove(os.path.join(app.instance_path, "fonts", "a.ttf"))
    # 還原要再輸入本人帳密：沒填、別人的帳號、錯的密碼都不會排入，失敗記在稽核紀錄
    assert "請輸入您的帳號與密碼確認還原" in b.post(f"/admin/settings/backup/{name}/restore", {})
    assert "必須是目前登入的您本人" in b.post(f"/admin/settings/backup/{name}/restore",
                                         {"auth_username": "boss", "auth_password": "x"})
    assert "帳號或密碼錯誤，未還原" in b.post(f"/admin/settings/backup/{name}/restore",
                                        {"auth_username": "sysadmin", "auth_password": "wrong"})
    with app.app_context():
        assert MaintJob.query.filter_by(kind="restore").count() == 0
    assert "已排入還原" in b.post(f"/admin/settings/backup/{name}/restore", dict(ok, auth_username="DOMAIN\\SysAdmin"))
    with app.app_context():
        maint.tick()
        job = MaintJob.query.order_by(MaintJob.id.desc()).first()
        assert job.kind == "restore" and job.status == "done", job.message
        assert MaintJob.query.filter(MaintJob.status.in_(("pending", "running"))).count() == 0  # 不會卡住
        assert db.session.get(Report, rid) is not None and db.session.get(Report, rid2) is None
        assert os.path.exists(os.path.join(app.instance_path, "fonts", "a.ttf"))
        triggers = sorted(i["meta"]["trigger"] for i in backup.list_backups())
        assert triggers == ["manual", "pre_restore"]
    # v5.2.0：還原後清除所有登入中的工作階段（備份裡的工作階段不會復活），要重新登入
    assert b.c.get("/admin/settings/backup").status_code == 302
    b = _admin_login(app)
    assert "已還原" in b.get("/admin/settings/backup")
    with app.app_context():
        from app.models import AuditLog

        # 還原把資料庫換回備份當時，但比備份新的稽核紀錄（身分確認失敗、要求還原）會搬回來
        acts = [a.action for a in AuditLog.query.order_by(AuditLog.id)]
        assert acts.count("restore_auth_fail") == 2 and "restore_request" in acts and acts[-1] == "restore", acts
        req = AuditLog.query.filter_by(action="restore_request").one()
        assert req.actor.username == "sysadmin" and req.target == name
        assert "保留" in AuditLog.query.filter_by(action="restore").one().detail

    # 刪除備份也要本人帳密
    with app.app_context():
        pre_name = next(i["name"] for i in backup.list_backups() if i["meta"]["trigger"] == "pre_restore")

    # 複選下載：一個 ZIP、每份一個資料夾；要本人帳密；有一個名稱不對整批拒絕
    import zipfile

    two = {"names": [name, pre_name]}
    assert "請先勾選備份" in b.post("/admin/settings/backup-bulk/download", {})
    assert "找不到備份" in b.post("/admin/settings/backup-bulk/delete", dict(ok, names=[pre_name, "20990101-000000-xxxx"]))
    with app.app_context():
        assert os.path.isdir(backup.path_of(pre_name))
    assert "帳號或密碼錯誤，未下載備份" in b.post("/admin/settings/backup-bulk/download",
                                         dict(two, auth_username="sysadmin", auth_password="wrong"))
    r = b.c.post("/admin/settings/backup-bulk/download", data=dict(ok, csrf_token=b.tok, what="all", **two))
    assert r.status_code == 200 and r.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.data)) as z:
        zn = set(z.namelist())
        assert {f"{name}/database.dump", f"{name}/instance.tar.gz", f"{pre_name}/database.dump",
                f"{pre_name}/instance.tar.gz"} <= zn
        assert z.read(f"{name}/database.dump")[:5] == b"PGDMP"
        with tarfile.open(fileobj=io.BytesIO(z.read(f"{name}/instance.tar.gz"))) as t:
            assert "instance/fonts/a.ttf" in t.getnames()
    r = b.c.post("/admin/settings/backup-bulk/download", data=dict(ok, csrf_token=b.tok, what="db", **two))
    with zipfile.ZipFile(io.BytesIO(r.data)) as z:
        assert sorted(z.namelist()) == sorted([f"{name}/database.dump", f"{pre_name}/database.dump"])
    with app.app_context():
        assert AuditLog.query.filter(AuditLog.detail.like("批次下載%")).count() == 4
    html = b.get("/admin/settings/backup")
    assert "data-sel-all" in html and "下載資料庫與檔案" in html
    assert "請輸入您的帳號與密碼確認刪除備份" in b.post(f"/admin/settings/backup/{pre_name}/delete", {})
    assert "帳號或密碼錯誤，未刪除備份" in b.post(f"/admin/settings/backup/{pre_name}/delete",
                                         {"auth_username": "sysadmin", "auth_password": "wrong"})
    with app.app_context():
        assert os.path.isdir(backup.path_of(pre_name))
        assert AuditLog.query.filter_by(action="backup_del_auth_fail").count() == 1
    assert "已刪除備份" in b.post(f"/admin/settings/backup/{pre_name}/delete", ok)
    with app.app_context():
        assert pre_name not in [i["name"] for i in backup.list_backups()]

    # 損壞的備份不能還原
    with app.app_context():
        with open(os.path.join(backup.path_of(name), "database.dump"), "ab") as fh:
            fh.write(b"x")
    assert "檢查碼不符" in b.post(f"/admin/settings/backup/{name}/restore", ok)

    # 排程：到時間才做、同一天只做一次、保留份數
    from datetime import datetime

    with app.app_context():
        sysconf.put("backup_last_scheduled", "")
        db.session.commit()
        assert maint.backup_due(datetime(2026, 11, 3, 3, 0))
        sysconf.put("backup_last_scheduled", "2026-11-03T02:31:00")
        db.session.commit()
        assert not maint.backup_due(datetime(2026, 11, 3, 23, 0))
        assert maint.backup_due(datetime(2026, 11, 4, 2, 31))
        assert not maint.backup_due(datetime(2026, 11, 4, 2, 29))

    # 健康檢查
    html = b.post("/admin/settings/health/run")
    assert "健康檢查完成" in html and "備份位置" in html and "服務" in html
    with app.app_context():
        last = sysconf.get("health_last")
        assert last["fail"] >= 1  # 測試環境：SECRET_KEY 太短、沒有範本
    assert "健康檢查有" in b.get("/")
    assert "已儲存健康檢查設定" in b.post("/admin/settings/health/config", {"health_enabled": "1", "health_interval_hours": "12"})


def test_admin_pdf_upload(app, tmp_path):
    """範本與字型從設定頁上傳（會檢查內容）；上傳上限可調。"""
    import io
    import os

    import openpyxl

    app.instance_path = str(tmp_path / "instance")
    app.config["PDF_TEMPLATE_XLSX"] = str(tmp_path / "instance" / "templates" / "checklist.xlsx")
    app.config["FONT_DIR"] = str(tmp_path / "instance" / "fonts")
    b = _admin_browser(app)
    assert "尚未上傳範本" in b.get("/admin/settings/pdf")

    def xlsx(sheets):
        wb = openpyxl.Workbook()
        wb.active.title = sheets[0]
        for s in sheets[1:]:
            wb.create_sheet(s)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf

    html = b.post("/admin/settings/pdf/template", {"template": (xlsx(["Sheet"]), "x.xlsx")}, content_type="multipart/form-data")
    assert "缺少工作表" in html
    html = b.post("/admin/settings/pdf/template", {"template": (io.BytesIO(b"nope"), "x.xlsx")}, content_type="multipart/form-data")
    assert "無法讀取" in html
    html = b.post("/admin/settings/pdf/template", {"template": (xlsx(["Alarm Summary", "Summary", "Virtual Machines", "Software", "Physical devices", "PI"]), "CheckList.xlsx")},
                  content_type="multipart/form-data")
    assert "已更新 CheckList 範本" in html and "下載目前的範本" in html
    # 上傳後系統狀態頁不再顯示變更前的檢查結果：維護服務下一輪重新檢查
    from app import maint, sysconf

    with app.app_context():
        assert sysconf.get("health_refresh") and maint.health_due()
        maint.tick()
        last = sysconf.get("health_last")
        assert not sysconf.get("health_refresh")
        assert any(i["name"] == "CheckList 範本" and i["status"] == "ok" for i in last["items"])
    assert b.c.get("/admin/settings/pdf/template").status_code == 200

    html = b.post("/admin/settings/pdf/font", {"fonts": [(io.BytesIO(b"\x00\x01\x00\x00abc"), "calibri.ttf"),
                                                          (io.BytesIO(b"MZ"), "evil.ttf"), (io.BytesIO(b"x"), "a.exe")]},
                  content_type="multipart/form-data")
    assert "已上傳 1 個字型" in html and "evil.ttf 不是有效" in html
    assert os.listdir(app.config["FONT_DIR"]) == ["calibri.ttf"]
    assert "已刪除 calibri.ttf" in b.post("/admin/settings/pdf/font/delete", {"name": "calibri.ttf"})

    # 上傳上限：1 MB 時 2 MB 的上傳被拒絕
    assert "1 MB" in b.post("/admin/settings/pdf/upload", {"max_upload_mb": "1"})
    r = b.c.post("/admin/settings/pdf/font", data={"csrf_token": b.tok, "fonts": (io.BytesIO(b"\0" * (2 << 20)), "big.ttf")},
                 content_type="multipart/form-data")
    assert r.status_code == 413
    b.post("/admin/settings/pdf/upload", {"max_upload_mb": "20"})

    # HTTPS 憑證：v5 起是主機層設定（rallydrs host-tls），專案的設定頁只能檢視，見 test_tls_tab_is_read_only


def test_doc_no_override(app):
    """二線管理員以上可以覆寫 Document No. / Contractor Doc No.；一線使用者不行；不能與其他日報重複。"""
    from app import db
    from app.models import Report, ReviewLog

    alice = Browser(app)
    alice.login("alice")
    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-04"}))
    rid2 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-05"}))
    base = {"revision": "0", "issue_purpose": "IFI - Issue for Information", "inspection_time": "10:00 AM",
            "first_line_officer": "Alice", "second_line_support": ""}
    with app.app_context():
        assert db.session.get(Report, rid).doc_no == "CFXD-SCA-RLY-DPR-000897"

    # 一線使用者：欄位唯讀，送出也不會改
    html = alice.get(f"/reports/{rid}/basic")
    assert 'name="doc_no"' not in html and "二線管理員需經授權代理" in html
    alice.post(f"/reports/{rid}/basic", {**base, "doc_no": "HACK-1", "contractor_doc_no": "HACK-2"})
    with app.app_context():
        assert db.session.get(Report, rid).doc_no == "CFXD-SCA-RLY-DPR-000897"

    carol, boss = Browser(app), Browser(app)
    carol.login("carol")
    boss.login("boss")
    carol_id = set_role(app, "carol", "second_line")
    boss_id = set_role(app, "boss", "file_manager")
    # 二線未經授權：欄位唯讀，送出也不會改
    assert 'name="doc_no"' not in carol.get(f"/reports/{rid}/basic")
    carol.post(f"/reports/{rid}/basic", {**base, "doc_no": "NO-DELEGATION", "contractor_doc_no": "X"})
    with app.app_context():
        assert db.session.get(Report, rid).doc_no == "CFXD-SCA-RLY-DPR-000897"
        from datetime import date

        from app.models import ApprovalDelegation

        db.session.add(ApprovalDelegation(principal_id=boss_id, delegate_id=carol_id, start_date=date.today()))
        db.session.commit()
    assert 'name="doc_no"' in carol.get(f"/reports/{rid}/basic")
    html = carol.post(f"/reports/{rid}/basic", {**base, "doc_no": " CFXD-SCA-RLY-DPR-000900 ",
                                                "contractor_doc_no": "RT230018-CFXD SLA-RP-000800"})
    assert "已儲存" in html and "已覆寫，自動編號 CFXD-SCA-RLY-DPR-000897" in html
    with app.app_context():
        r = db.session.get(Report, rid)
        assert (r.doc_no, r.contractor_doc_no) == ("CFXD-SCA-RLY-DPR-000900", "RT230018-CFXD SLA-RP-000800")
        log = ReviewLog.query.filter_by(report_id=rid, action="doc_no").one()
        assert "000897 → CFXD-SCA-RLY-DPR-000900" in log.comment
    # 與另一份日報重複：拒絕，整筆不儲存
    html = carol.post(f"/reports/{rid2}/basic", {**base, "revision": "3", "doc_no": "cfxd-sca-rly-dpr-000900",
                                                 "contractor_doc_no": ""})
    assert "已用在 2026-11-04 的日報" in html
    with app.app_context():
        assert db.session.get(Report, rid2).revision == 0
    # 清空 = 恢復自動編號
    carol.post(f"/reports/{rid}/basic", {**base, "doc_no": "", "contractor_doc_no": ""})
    with app.app_context():
        r = db.session.get(Report, rid)
        assert (r.doc_no, r.contractor_doc_no) == ("CFXD-SCA-RLY-DPR-000897", "RT230018-CFXD SLA-RP-000797")


def test_new_report_copy_option(app):
    """新增日報：預設複製上一份已核准日報（截圖除外）；可取消；沒有已核准日報時只沿用固定資料。"""
    import os

    from app import db
    from app.models import ChecklistResult, Report, ReportImage, ReviewLog

    alice = Browser(app)
    alice.login("alice")
    assert 'name="copy_prev" value="1" checked' in alice.get("/reports")
    r1 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-01"}))
    alice.post(f"/reports/{r1}/basic", {"revision": "2", "issue_purpose": "IFI - Issue for Information", "inspection_time": "09:30 AM",
                                         "first_line_officer": "Alice", "second_line_support": "Bob"})
    up = app.config["UPLOAD_DIR"]
    with app.app_context():
        rep = db.session.get(Report, r1)
        rep.inspection_summary = "Router reboot"
        first = rep.results.first()
        first.result, first.note = "W", "fan noise"
        os.makedirs(os.path.join(up, str(r1)), exist_ok=True)
        for kind, name in (("screenshot", "s.png"), ("onsite", "o.png"), ("alarm", "a.png")):
            with open(os.path.join(up, str(r1), name), "wb") as fh:
                fh.write(kind.encode())
            db.session.add(ReportImage(report_id=r1, kind=kind, filename=name, original_name=name))
        db.session.commit()
        item_id = first.item_id

    # 上一份還不是正式（已核准）日報：只沿用固定資料，不複製檢查表與照片
    r2 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-02"}))
    with app.app_context():
        rep = db.session.get(Report, r2)
        assert rep.second_line_support == "Bob" and rep.inspection_summary != "Router reboot" and not rep.images
        assert rep.results.filter_by(item_id=item_id).one().result is None
        db.session.delete(rep)
        db.session.get(Report, r1).status = "approved"
        db.session.commit()

    html = alice.post("/reports/new", {"report_date": "2026-11-02", "copy_shown": "1", "copy_prev": "1"})
    assert "已複製 2026-11-01 已核准日報的內容（截圖除外）" in html
    r2 = report_id_from(html)
    with app.app_context():
        rep = db.session.get(Report, r2)
        assert rep.inspection_summary == "Router reboot" and rep.inspection_time == "09:30 AM"
        assert rep.revision == 0 and rep.status == "draft" and rep.doc_no.endswith("000895")
        res = rep.results.filter_by(item_id=item_id).one()
        assert (res.result, res.note) == ("W", "fan noise")
        kinds = sorted(i.kind for i in rep.images)
        assert kinds == ["alarm", "onsite"]  # 截圖不複製
        for i in rep.images:  # 照片檔案是複本：刪除舊日報的檔案不影響新日報
            assert os.path.isfile(os.path.join(up, str(r2), i.filename))
        assert not ReviewLog.query.filter_by(report_id=r2).count()

    # 取消勾選：只沿用固定資料
    r3 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-03", "copy_shown": "1"}))
    with app.app_context():
        rep = db.session.get(Report, r3)
        assert rep.inspection_summary != "Router reboot" and not rep.images
        assert db.session.query(ChecklistResult).filter_by(report_id=r3, result="W").count() == 0


class FakeGraph:
    """本機假的 Microsoft Graph：權杖、網站、文件庫、分段上傳、分享連結、寄信；可指定某個步驟失敗一次。"""

    def __init__(self):
        import http.server
        import json
        import threading

        g = self
        self.uploads, self.mails, self.links, self.fail = {}, [], [], set()
        self.tracking = {"CFXD SLA Project Daily Issue Log and Status Tracking_20261101-1130.xlsx"}  # SharePoint 上已有的追蹤檔

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body=None):
                raw = json.dumps(body).encode() if body is not None else b""
                self.send_response(code)
                if body is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def do_POST(self):
                body = self._body()
                p = self.path
                if p.endswith("/oauth2/v2.0/token"):
                    assert b"client_secret=s3cret" in body
                    return self._send(200, {"access_token": "tok", "expires_in": 3600})
                assert self.headers["Authorization"] == "Bearer tok"
                if p.endswith(":/createUploadSession"):
                    g.last_path = p
                    return self._send(200, {"uploadUrl": f"http://127.0.0.1:{g.port}/upload/1"})
                if p.endswith("/createLink"):
                    if "link" in g.fail:
                        g.fail.discard("link")
                        return self._send(403, {"error": {"message": "Sharing is disabled for this site"}})
                    g.links.append(json.loads(body))
                    if "/items/track-" in p:
                        return self._send(200, {"link": {"webUrl": "https://contoso.sharepoint.com/:x:/s/CFXD/" + p.split("/items/")[1].split("/")[0]}})
                    return self._send(200, {"link": {"webUrl": "https://contoso.sharepoint.com/:b:/s/CFXD/share123"}})
                if p.endswith("/sendMail"):
                    if "mail" in g.fail:
                        g.fail.discard("mail")
                        return self._send(500, {"error": {"message": "mailbox unavailable"}})
                    g.mails.append((p, json.loads(body)))
                    return self._send(202)
                self._send(404, {"error": {"message": "no route " + p}})

            def do_GET(self):
                p = self.path
                if p.startswith("/v1.0/sites/contoso.sharepoint.com:/sites/CFXD"):
                    return self._send(200, {"id": "site1"})
                if p == "/v1.0/sites/site1/drive":
                    return self._send(200, {"id": "drive1", "name": "Documents"})
                if p.startswith("/v1.0/drives/drive1/root/search(q="):
                    import urllib.parse
                    q = urllib.parse.unquote(p.split("q='", 1)[1].rsplit("')", 1)[0])
                    hits = [{"id": "track-" + n[-14:-5], "name": n, "webUrl": "https://x/" + n, "file": {}}
                            for n in g.tracking if q.lower() in n.lower()]
                    return self._send(200, {"value": hits + [{"id": "f", "name": q, "folder": {}}]})
                self._send(404, {"error": {"message": "no route " + p}})

            def do_PUT(self):
                assert "Authorization" not in self.headers  # uploadUrl 已含授權
                data = self._body()
                start, rest = self.headers["Content-Range"].split(" ")[1].split("-")
                end, total = rest.split("/")
                buf = g.uploads.setdefault(g.last_path, bytearray())
                assert int(start) == len(buf)
                buf.extend(data)
                if int(end) + 1 < int(total):
                    return self._send(202, {"nextExpectedRanges": [f"{int(end) + 1}-"]})
                self._send(201, {"id": "item1", "size": len(buf), "webUrl": "https://contoso.sharepoint.com/x.pdf"})

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


def _approved_report(app, alice, boss, day):
    rid = submitted_report(app, alice, day)
    boss.get(f"/reports/{rid}")
    assert "已核准" in boss.post(f"/reports/{rid}/review", {"action": "approve"})
    return rid


def test_close_and_delivery(app, monkeypatch):
    """結案 → 鎖檔 1 分鐘 → 正式 PDF（MD5）→ 上傳 SharePoint → 連結 → 寄信；失敗中止、重試從失敗步驟繼續。"""
    import hashlib
    from datetime import datetime, timedelta

    from app import db, delivery, graph, maint, sysconf
    from app.models import Delivery, Report

    fake = FakeGraph()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    app.config["GRAPH_BASE"] = f"http://127.0.0.1:{fake.port}/v1.0"
    app.config["GRAPH_LOGIN_BASE"] = f"http://127.0.0.1:{fake.port}"
    graph._tokens.clear()
    pdf_bytes = b"%PDF-1.7 final " + b"x" * (graph.CHUNK + 1234)  # 超過一個分段
    calls = []

    def fake_render(report, preview=False, stamp=None):
        calls.append(preview)
        return pdf_bytes

    monkeypatch.setattr("app.pdf.report_pdf.render_pdf", fake_render)

    alice, boss, carol, vic = Browser(app), Browser(app), Browser(app), Browser(app)
    alice.login("alice")
    boss.login("boss")
    carol.login("carol")
    vic.login("vic")
    set_role(app, "boss", "file_manager")
    set_role(app, "carol", "second_line")
    set_role(app, "vic", "viewer")
    rid = _approved_report(app, alice, boss, "2026-11-04")

    # 一線不能結案；二線可以；只能結案一次
    html = alice.get(f"/reports/{rid}")
    assert "結案</button>" not in html and "流程" in html and "審核通過" in html
    assert "只有二線管理員以上可以結案" in alice.post(f"/reports/{rid}/close")
    html = carol.post(f"/reports/{rid}/close")
    assert "已結案並鎖檔" in html and "鎖檔中" in html
    assert "只有已核准的日報可以結案" in boss.post(f"/reports/{rid}/close")
    # 結案後不能再改、不能刪除；二線不能取消結案，檔案管理員可以（發送開始前）
    assert "取消結案" not in carol.get(f"/reports/{rid}")
    assert "結案鎖檔中或發送排隊中" in boss.post(f"/reports/{rid}/delete", {"auth_username": "boss", "auth_password": "x"})
    assert carol.c.post(f"/reports/{rid}/delete", data={"csrf_token": carol.tok}).status_code == 403  # 二線不能刪正式文件
    html = boss.post(f"/reports/{rid}/close/cancel", {"reason": "排版要再確認"})
    assert "已取消結案" in html
    with app.app_context():
        assert db.session.get(Report, rid).status == "approved" and not Delivery.query.count()
    carol.post(f"/reports/{rid}/close")

    with app.app_context():
        for k, v in {"delivery_enabled": True, "graph_tenant_id": "tenant", "graph_client_id": "client",
                     "sp_site_url": "https://contoso.sharepoint.com/sites/CFXD", "sp_folder": "Daily/{yyyy}/{mm}",
                     "mail_sender": "dr@contoso.com", "mail_to": "customer@client.com, pm@client.com",
                     "mail_cc": "boss@contoso.com"}.items():
            sysconf.put(k, v)
        graph.set_secret("s3cret")
        db.session.commit()
        fake.fail = {"mail"}
        # 鎖檔 1 分鐘內不執行
        assert not delivery.tick(datetime.now() + timedelta(seconds=30))
        maint.tick(datetime.now() + timedelta(seconds=61))
        d = Delivery.query.one()
        st = d.step_map()
        assert d.state == "error" and [st[k]["status"] for k in ("pdf", "upload", "link", "mail")] == ["done"] * 3 + ["error"]
        assert "mailbox unavailable" in st["mail"]["message"]
        P = app.extensions["profile"]  # 正式 PDF 步驟記錄產生時的文件格式設定檔
        assert st["pdf"]["message"].endswith(f"；設定檔 cfxd {P.version}（{P.sha256[:12]}）")
        assert d.pdf_md5 == hashlib.md5(pdf_bytes).hexdigest() and calls == [False]
        assert bytes(fake.uploads[fake.last_path]) == pdf_bytes
        assert "/root:/Daily/2026/11/CFXD-SCA-RLY-DPR-000897_0_IFI_2026-11-04_CFXD_SLA_Daily_Work_Report.pdf:" in fake.last_path
        # 日報 PDF 的連結，加上寄信前找到的當月追蹤檔連結（寄信失敗，已查找一次）
        assert fake.links == [{"type": "view", "scope": "organization"}] * 2

    # 中止時首頁與日報頁都看得到；一線不能重試，二線可以，從寄信那一步繼續
    assert "發送中止" in carol.get("/reports") and "mailbox unavailable" in carol.get(f"/reports/{rid}")
    assert "只有二線管理員以上可以重試" in alice.post(f"/reports/{rid}/delivery/retry")
    assert "已排入重試" in carol.post(f"/reports/{rid}/delivery/retry")
    with app.app_context():
        from app.models import TeamsMessage

        import json

        last = TeamsMessage.query.filter_by(event="status_change").order_by(TeamsMessage.id.desc()).first()
        v = json.loads(last.values)
        assert (v["old_status"], v["status"], v["action"]) == ("已結案（發送中止）", "已結案（重新發送）", "重試發送")
        maint.tick()
        d = Delivery.query.one()
        assert d.state == "done" and calls == [False]  # 正式 PDF 沒有重新產生
        assert len(fake.uploads) == 1 and len(fake.mails) == 1
        path, mail = fake.mails[0]
        msg = mail["message"]
        assert path.endswith("/users/dr%40contoso.com/sendMail")
        assert [r["emailAddress"]["address"] for r in msg["toRecipients"]] == ["customer@client.com", "pm@client.com"]
        assert msg["subject"] == "CFXD SLA Project - Daily Report_2026-11-04"
        assert "今日報告檔案：" in msg["body"]["content"] and "font-family:Calibri" in msg["body"]["content"]
        assert ('今日紀錄及狀態追蹤：<a href="https://contoso.sharepoint.com/:x:/s/CFXD/track-1101-1130">'
                "CFXD SLA Project Daily Issue Log and Status Tracking_20261101-1130.xlsx</a>") in msg["body"]["content"]
        assert "share123" in msg["body"]["content"] and d.pdf_md5 not in msg["body"]["content"]

    html = carol.get(f"/reports/{rid}")
    assert html.count("☑") == 8 and "尚未上傳截圖" in html and "share123" in html and d.pdf_md5 in html
    # 正式 PDF 下載與預覽是同一份檔案
    r = carol.c.get(f"/reports/{rid}/final.pdf?download=1")
    assert r.data == pdf_bytes and "attachment" in r.headers["Content-Disposition"]
    assert carol.c.get(f"/reports/{rid}/pdf").data == pdf_bytes

    # 檢視者：只能看正式文件頁、下載已結案 PDF
    assert "戰情室" in vic.get("/")  # 檢視者首頁是戰情室（只看正式日報）
    html = vic.get("/archive")
    assert "正式文件" in html and d.pdf_md5 in html
    assert vic.c.get(f"/reports/{rid}/final.pdf").data == pdf_bytes
    for url in (f"/reports/{rid}", f"/reports/{rid}/pdf", f"/reports/{rid}/basic", "/delegations", "/admin/users"):
        assert vic.c.get(url).status_code == 403, url
    vic.post("/reports/new", {"report_date": "2026-11-09"}, status=403)

    # 新月份的追蹤檔還沒建立：寄信那一步中止，說明找不到哪個檔案
    with app.app_context():
        from datetime import date

        import pytest

        from app import graph

        with pytest.raises(graph.GraphError, match="找不到本月追蹤檔「CFXD SLA Project Daily Issue Log and Status Tracking_20261201-1231.xlsx」"):
            graph.tracking_file(graph.config(), date(2026, 12, 3))
        sysconf.put("tracking_folder", "Track/{yyyy}")
        db.session.commit()
        with pytest.raises(graph.GraphError, match="在「Documents/Track/2026」找不到本月追蹤檔"):
            graph.tracking_file(graph.config(), date(2026, 12, 3))
    fake.close()


def test_preview_watermark_and_reminder(app, monkeypatch):
    """預覽版每頁有浮水印、正式版沒有；每日提醒在期限前寄給二線人員，一天一次。"""
    from datetime import datetime

    from app import db, delivery, sysconf
    from app.models import User
    from app.pdf import report_pdf

    pages = []

    class Probe(report_pdf._Canvas):
        def drawCentredString(self, x, y, text, *a, **k):
            pages.append(text)
            return super().drawCentredString(x, y, text, *a, **k)

    import io

    for wm in (report_pdf.PREVIEW_MARK, None):
        pages.clear()
        cv = Probe(io.BytesIO(), pagesize=report_pdf.PAGE)
        cv.watermark = wm
        cv.showPage()
        cv.showPage()
        assert pages == ([wm, wm] if wm else [])

    posted = []
    monkeypatch.setattr("app.teams.post", lambda url, payload: posted.append((url, payload)))
    carol = Browser(app)
    carol.login("carol")
    set_role(app, "carol", "second_line")
    with app.app_context():
        from app import teams

        User.query.filter_by(username="carol").one().email = "carol@contoso.com"
        db.session.commit()
        # 沒有設定 Teams 網址：提醒失敗並說明原因（不會改寄 email）
        assert "尚未設定 Teams Workflow 網址" in delivery.send_reminder(datetime(2026, 11, 6, 12, 30)) and not posted
        teams.set_webhook("https://prod-01.westus.logic.azure.com/workflows/abc/triggers/manual/paths/invoke?sig=x")
        db.session.commit()
        assert not delivery.reminder_due(datetime(2026, 11, 7, 12, 29))
        assert delivery.reminder_due(datetime(2026, 11, 7, 12, 30))  # 週六也提醒
        res = delivery.send_reminder(datetime(2026, 11, 7, 12, 30))
        assert "已在 Teams 提醒（尚未建立）" in res
        url, payload = posted[0]
        card = payload["attachments"][0]["content"]
        assert url.startswith("https://prod-01") and payload["type"] == "message"
        assert card["body"][0]["text"] == "【提醒】2026-11-07 日報尚未結案（期限 13:00）"
        assert "**尚未建立**" in card["body"][1]["text"]
        assert card["msteams"]["entities"][0]["mentioned"] == {"id": "carol@contoso.com", "name": "carol"}  # @ 二線
        assert not delivery.reminder_due(datetime(2026, 11, 7, 12, 45))  # 一天一次


def _png(seed, size=(320, 200), tweak=0):
    """測試用截圖：不同 seed 的畫面差很多；tweak 只改一小塊（同一個系統畫面，不同天）。"""
    import io
    import random

    from PIL import Image, ImageDraw

    rnd = random.Random(seed)
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for _ in range(12):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        d.rectangle([x, y, x + rnd.randrange(30, 140), y + rnd.randrange(20, 90)], fill=tuple(rnd.randrange(256) for _ in range(3)))
    if tweak:
        d.text((5, size[1] - 12), f"2026/11/0{tweak} 10:0{tweak}", fill="black")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def test_screenshot_filename_rules():
    from app.shot_batch import code_of, parse_path

    codes = {"1", "4", "4.1", "4.3", "14.1", "5"}
    assert [code_of(n) for n in ("4.3_DI.png", "4.3-2.png", "04.03 DI.png", "4.3.png", "14.1(2).jpg", "DI.png", "43_x.png")] == \
        ["4.3", "4.3", "4.3", "4.3", "14.1", None, "43"]
    assert parse_path("4.3_DI.png", codes) == ("4.3", "filename", "")
    assert parse_path("today/4.3 DI/IMG_001.png", codes) == ("4.3", "folder", "")
    assert parse_path("4.3 DI/4.3_2.png", codes) == ("4.3", "filename", "")
    assert parse_path("5 Veeam/4.3_x.png", codes)[0] is None  # 檔名與資料夾不一致：待分類
    assert parse_path("4.9_x.png", codes) == (None, None, "章節編號 4.9 不存在")
    assert parse_path("Screenshot 2026-11-04 100512.png", codes)[0] is None
    assert parse_path("4.10_x.png", codes)[0] is None  # 4.10 ≠ 4.1


def test_screenshot_batch_upload(app):
    import io
    import json
    import zipfile

    from app import db
    from app.models import Report, ReportImage, ReviewLog, ScreenshotSection

    alice, boss = Browser(app), Browser(app)
    alice.login("alice")
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    with app.app_context():
        sec = {s.code: s.id for s in ScreenshotSection.query.all()}

    # 前一份正式日報：4.1、4.3 各一張
    prev = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-03"}))
    hdr = {"X-CSRFToken": alice.tok}
    for code, seed in (("4.1", 41), ("4.3", 43)):
        r = alice.c.post(f"/reports/{prev}/images", headers=hdr, content_type="multipart/form-data",
                         data={"kind": "screenshot", "section_id": str(sec[code]), "files": (io.BytesIO(_png(seed, tweak=3)), "x.png")})
        assert r.status_code == 200
    with app.app_context():
        db.session.get(Report, prev).status = "approved"
        db.session.commit()

    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-04"}))
    html = alice.get(f"/reports/{rid}/screenshots/batch")
    assert "4.3_DI.png" in html and "19.5_System Log.png" in html and "17.1_HA Status-Syslog.png" in html
    csv = alice.c.get(f"/reports/{rid}/screenshots/batch/names.csv").get_data(as_text=True)
    assert csv.count("\r\n") == 47 and "4.3,\"DI\",4.3_DI.png,4.3_DI_2.png" in csv

    def up(path, data):
        r = alice.c.post(f"/reports/{rid}/screenshots/batch/upload", headers=hdr, content_type="multipart/form-data",
                         data={"files": (io.BytesIO(data), path)})
        assert r.status_code == 200
        return r.get_json()["results"]

    assert up("4.1_ACC.png", _png(41, tweak=4))[0]["section"] == "4.1"  # 檔名
    assert up("tdy/4.3 DI/IMG_1.png", _png(43, tweak=4))[0]["section"] == "4.3"  # 資料夾
    assert up("dup/4.1_again.png", _png(41, tweak=4))[0]["status"] == "skipped"  # 同一張傳兩次
    old = up("4.3_old.png", _png(43, tweak=3))  # 昨天那一張原封不動
    assert old[0]["status"] == "staged"
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("day/5 Veeam/4.3_wrong.png", _png(5))  # 檔名與資料夾不一致
        zf.writestr("day/4.9_nope.png", _png(49))  # 章節不存在
        zf.writestr("day/Screenshot 1.png", _png(41, tweak=5))  # 沒有編號，但畫面像 4.1
        zf.writestr("day/readme.txt", b"hello")
    res = {r["path"]: r for r in up("batch.zip", z.getvalue())}
    assert res["batch.zip/day/readme.txt"]["status"] == "skipped"
    assert "不一致" in res["batch.zip/day/5 Veeam/4.3_wrong.png"]["note"]
    with app.app_context():
        assert db.session.get(Report, rid).images and not [i for i in db.session.get(Report, rid).images if i.kind == "screenshot"]

    html = alice.get(f"/reports/{rid}/screenshots/batch")
    assert "待分類（3）" in html and "與 2026-11-03 日報" in html and "截圖時間辨識中" in html
    assert "建議：4.1 ACC" in html and 'disabled' in html.split("放入報告（")[0][-200:]
    # 不能送審：暫存區還有截圖
    fill_checklist(alice, rid)
    assert "暫存區還有" in alice.post(f"/reports/{rid}/submit")

    with app.app_context():
        imgs = {i.source_path: i for i in ReportImage.query.filter_by(report_id=rid, kind="staged")}
        for i in imgs.values():  # 模擬 OCR 完成：日期正確，只有 IMG_1 是別天
            dates = ["2026-11-02"] if i.source_path.endswith("IMG_1.png") else ["2026-11-04"]
            i.ocr_status, i.ocr_result = "done", json.dumps({"status": "ok", "dates": dates, "time": "10:00", "text": "", "ocr": {}})
        db.session.commit()
        ids = {p.split("/")[-1]: i.id for p, i in imgs.items()}

    html = alice.get(f"/reports/{rid}/screenshots/batch")
    assert "截圖日期是 2026-11-02，不是 2026-11-04" in html
    # 移除舊圖與日期錯的；採用建議；把其餘待分類指定章節；全部放入前不能有問題
    alice.post(f"/reports/{rid}/screenshots/batch/assign", {"remove": str(ids["4.3_old.png"])})
    alice.post(f"/reports/{rid}/screenshots/batch/assign", {"remove": str(ids["IMG_1.png"])})
    html = alice.post(f"/reports/{rid}/screenshots/batch/commit", {
        f"sec_{ids['Screenshot 1.png']}": str(sec["4.1"]), f"sug_{ids['Screenshot 1.png']}": str(sec["4.1"]),
        f"sec_{ids['4.3_wrong.png']}": str(sec["4.3"])})
    assert "待處理" in html or "還有 1 個問題" in html  # 4.9_nope 還沒指定
    html = alice.post(f"/reports/{rid}/screenshots/batch/commit", {f"sec_{ids['4.9_nope.png']}": str(sec["5"])})
    assert "張數與前一份正式日報不同" in html  # 4.1 變 2 張、4.3 變 1 張（同）、5 新增
    html = alice.post(f"/reports/{rid}/screenshots/batch/commit", {"confirm_counts": "1"})
    assert "已放入 4 張截圖" in html
    with app.app_context():
        shots = ReportImage.query.filter_by(report_id=rid, kind="screenshot").order_by(ReportImage.section_id, ReportImage.order).all()
        got = sorted((db.session.get(ScreenshotSection, i.section_id).code, i.place_source) for i in shots)
        assert got == [("4.1", "filename"), ("4.1", "suggest"), ("4.3", "manual"), ("5", "manual")]
        assert all(i.placed_by_id and i.placed_at for i in shots)
        assert not ReportImage.query.filter_by(report_id=rid, kind="staged").count()
        log = ReviewLog.query.filter_by(report_id=rid, action="screenshots").one()
        assert "放入 4 張" in log.comment and "已確認張數差異" in log.comment


def test_review_marks_misplaced_screenshot(app):
    """審核者在截圖旁勾選「放錯章節」退回；撰寫人看到標記，移到正確章節後標記清除並留紀錄。"""
    import io

    from app import db
    from app.models import Report, ReportImage, ReviewLog, ScreenshotSection

    alice, boss = Browser(app), Browser(app)
    alice.login("alice")
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    with app.app_context():
        sec = {s.code: s.id for s in ScreenshotSection.query.all()}
    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-04"}))
    fill_checklist(alice, rid)
    r = alice.c.post(f"/reports/{rid}/images", headers={"X-CSRFToken": alice.tok}, content_type="multipart/form-data",
                     data={"kind": "screenshot", "section_id": str(sec["4.1"]), "files": (io.BytesIO(_png(7)), "veeam.png")})
    img_id = r.get_json()["images"][0]["id"]
    finish_ocr(app, rid)
    alice.get(f"/reports/{rid}")
    assert "已送出審核" in alice.post(f"/reports/{rid}/submit")

    html = boss.get(f"/reports/{rid}")
    assert 'name="misplaced"' in html and 'form="review-form"' in html and "4.1 ACC" in html
    boss.post(f"/reports/{rid}/review", {"action": "reject", "comment": "截圖位置錯", "misplaced": str(img_id)})
    with app.app_context():
        assert db.session.get(ReportImage, img_id).misplaced
        assert "標記放錯章節：4.1 veeam.png" in db.session.get(Report, rid).review_comment

    html = alice.get(f"/reports/{rid}/screenshots")
    assert "審核者標記：放錯章節" in html and "移到這個章節" in html
    html = alice.post(f"/reports/{rid}/images/{img_id}/section", {"section_id": str(sec["5.1"])})
    assert "已把 veeam.png 移到 5.1 Veeam Backup" in html and "審核者標記：放錯章節" not in html
    with app.app_context():
        img = db.session.get(ReportImage, img_id)
        assert img.section_id == sec["5.1"] and not img.misplaced and img.place_source == "manual"
        assert "4.1 → 5.1" in ReviewLog.query.filter_by(report_id=rid, action="move_image").one().comment


def test_permission_matrix_matches_code(app):
    """帳號管理頁的權限表逐格與實際的權限判斷一致（系統管理員：本機帳號與被指派的檔案管理員都檢查）。"""
    from datetime import date, datetime, timedelta

    from app import approval as perm
    from app import db
    from app.models import ApprovalDelegation, Delivery, Report, User

    with app.app_context():
        def mk(name, role, sys_admin=False):
            u = User(username=name, display_name=name)
            u.set_role(role)
            u.sys_admin = sys_admin
            db.session.add(u)
            return u

        other = mk("writer", "first_line")
        fm = mk("fmx", "file_manager")
        users = {"sysadmin": [mk("root", "admin"), mk("fmadmin", "file_manager", True)],
                 "file_manager": [mk("fm", "file_manager")], "second_line": [mk("sl", "second_line")],
                 "first_line": [mk("fl", "first_line")], "viewer": [mk("vw", "viewer")], "guest": [mk("gst", "guest")]}
        db.session.flush()

        def rep(status, author=None, delivery_state=None, day=[0]):
            day[0] += 1
            r = Report(report_date=date(2030, 1, 1) + timedelta(days=day[0]), doc_no=f"D{day[0]}", contractor_doc_no=f"C{day[0]}",
                       author_id=(author or other).id, status=status, submitted_by_id=(author or other).id)
            db.session.add(r)
            db.session.flush()
            if delivery_state:
                db.session.add(Delivery(report_id=r.id, state=delivery_state, run_after=datetime.now()))
                db.session.flush()
            return r

        draft, submitted, approved = rep("draft"), rep("submitted"), rep("approved")
        assigned = rep("submitted")
        assigned.approver_id = fm.id
        locked, failed = rep("closed", delivery_state="scheduled"), rep("closed", delivery_state="error")
        imported = rep("closed")
        imported.import_meta = "{\"author\": \"x\"}"

        def check(label, u):
            own = rep("submitted", author=u) if label in ("審核自己撰寫或送審的日報", "收回自己撰寫或送審的日報（核准前，回到草稿修改後再送審）") else None
            if own is not None:
                own.approver_id = fm.id if u.is_admin and u.role != "file_manager" else None
            return {
                "新增、編輯（草稿 / 退回）、送審": lambda: bool(perm.can_create(u) and perm.can_edit(u, draft) and perm.can_submit(u, draft)),
                "收回自己撰寫或送審的日報（核准前，回到草稿修改後再送審）": lambda: bool(perm.can_withdraw(u, own)) and not perm.can_withdraw(u, approved),
                "截圖上傳（含批次上傳）": lambda: bool(perm.can_edit(u, draft)),
                "線上預覽 PDF": lambda: u.role not in ("viewer", "guest"),
                "指派撰寫人、核准人": lambda: bool(perm.can_assign(u, draft)),
                "覆寫文件編號": lambda: bool(perm.can_override_doc_no(u, draft)),
                # 非檔案管理員的系統管理員：文件上的核准人要能確定是哪位檔案管理員（這裡有多位，所以指定）
                "審核：核准 / 退回": lambda: bool(perm.can_review(
                    u, assigned if u.is_admin and u.role != "file_manager" else submitted)),
                "審核自己撰寫或送審的日報": lambda: bool(perm.can_review(u, own)),
                "結案、結案前退回修正": lambda: bool(perm.can_close(u, approved) and perm.can_return(u, approved)),
                "取消結案（發送開始前，或發送中止且尚未上傳、寄出）": lambda: bool(perm.can_cancel_close(u, locked)),
                "發送中止時重試": lambda: bool(perm.can_retry_delivery(u, failed)),
                "刪除日報（未結案；刪除後文件編號可再使用）": lambda: bool(perm.can_delete(u, draft)),
                "刪除已結案的正式文件（可複選；需再輸入本人帳號密碼）": lambda: bool(perm.can_delete(u, failed)),
                "授權二線管理員代理": lambda: bool(perm.can_manage_delegations(u)),
                "下載已結案的正式 PDF": lambda: u.role != "guest",
                "調閱已結案日報的原始圖檔（截圖、照片原檔，可整份打包下載）": lambda: u.role != "guest",
                "補產生 Excel 匯入日報的 AI 分析": lambda: bool(perm.can_backfill_ai(u, imported)),
                "調整角色、指派系統管理員": lambda: perm.can_manage_users(u),
                "本機緊急帳號（新增、改密碼、停用）": lambda: perm.can_manage_users(u),
                "系統設定（AD、備份還原、健康檢查、PDF 範本、HTTPS、發送與通知、AI）": lambda: perm.can_manage_settings(u),
                "稽核紀錄": lambda: perm.can_manage_users(u),
            }[label]()

        cols = [k for k, _ in perm.MATRIX_ROLES]
        for _, rows in perm.PERMISSION_MATRIX:
            for label, marks in rows:
                for col, mark in zip(cols, marks):
                    for u in users[col]:
                        got = check(label, u)
                        assert got == (mark == "y"), (label, col, u.username, got)
                        if mark == "d":  # 經授權代理時可以
                            dl = ApprovalDelegation(principal_id=fm.id, delegate_id=u.id, start_date=date.today())
                            db.session.add(dl)
                            db.session.flush()
                            assert check(label, u), (label, col, "with delegation")
                            db.session.delete(dl)
                            db.session.flush()
        db.session.rollback()

    root = Browser(app)
    runner = app.test_cli_runner()
    runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"])
    root.get("/login")
    root.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    html = root.get("/admin/users")
    assert "perm-matrix" in html and html.count("✔") > 20 and "✔*" in html and "不受職責分離限制" in html


def test_ad_first_login_is_guest(app, monkeypatch):
    """AD 首次登入一律是訪客：只能看歡迎頁（列出系統管理員），其他內容與操作都禁止；開通後才能使用。"""
    from app import auth, db
    from app.models import User

    app.config["AUTH_MODE"] = "ldap"
    monkeypatch.setattr(auth, "ad_authenticate", lambda u, p, c=None: (u.title(), f"{u}@corp.local"))
    # 系統管理員（被指派的檔案管理員，有 email）
    adm = Browser(app)
    adm.get("/login")
    adm.post("/login", {"username": "anna", "password": "pw"})
    with app.app_context():
        a = User.query.filter_by(username="anna").one()
        assert a.role == "guest"
        a.set_role("file_manager")
        a.sys_admin = True
        db.session.commit()
    adm.logout()  # 管理員要從後台登入才有完整權限
    adm.get("/admin")
    adm.post("/admin", {"method": "ad", "username": "anna", "password": "pw"})

    g = Browser(app)
    g.get("/login")
    html = g.post("/login", {"username": "gary", "password": "pw"})
    assert "帳號尚未開通權限" in html and "anna@corp.local" in html and "請聯絡系統管理員" in html
    assert "正式文件" not in html and "日報清單" not in html
    for url in ("/", "/archive", "/reports/1", "/delegations", "/admin/users", "/admin/settings/"):
        r = g.c.get(url)
        assert r.status_code == 302 and r.headers["Location"].endswith("/welcome"), url
    assert g.c.post("/reports/new", data={"csrf_token": g.tok, "report_date": "2026-11-20"}).status_code == 403

    # 系統管理員看到等待開通，設定角色後訪客即可使用
    assert "等待開通" in adm.get("/") and "gary" in adm.get("/admin/users")
    with app.app_context():
        gid = User.query.filter_by(username="gary").one().id
    adm.post("/admin/users", {"user_id": str(gid), "role": "first_line"})
    assert "日報清單" in g.get("/") and g.c.get("/welcome").status_code == 302



def test_admin_manages_delegations(app):
    """系統管理員在「系統設定 → 代理權限」替檔案管理員設定 / 撤銷代理；二線不能設定；都寫入稽核紀錄。"""
    from app import db
    from app.models import ApprovalDelegation, AuditLog, User

    runner = app.test_cli_runner()
    runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"])
    root, boss, sl = Browser(app), Browser(app), Browser(app)
    root.get("/login")
    root.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    boss.login("boss")
    sl.login("sam")
    boss_id = set_role(app, "boss", "file_manager")
    sam_id = set_role(app, "sam", "second_line")

    html = root.get("/admin/settings/")
    assert "代理權限" in html
    html = root.get("/delegations")
    assert 'name="principal_id"' in html and "系統管理員可以替任何檔案管理員設定" in html and "admin-tabs" in html
    assert "請選擇要被代理的檔案管理員" in root.post("/delegations", {"delegate_id": str(sam_id), "start_date": "2026-11-01"})
    html = root.post("/delegations", {"principal_id": str(boss_id), "delegate_id": str(sam_id),
                                      "start_date": "2026-11-01", "note": "出差"})
    assert "已授權" in html and "代理" in html
    with app.app_context():
        d = ApprovalDelegation.query.one()
        assert (d.principal_id, d.delegate_id) == (boss_id, sam_id)
        did = d.id
    assert "我可代理的檔案管理員" in sl.get("/delegations")
    sl.post("/delegations", {"principal_id": str(boss_id), "delegate_id": str(sam_id), "start_date": "2026-11-01"},
            status=403)
    # 檔案管理員仍可自行授權（代理人只能是二線）
    assert 'name="principal_id"' not in boss.get("/delegations")
    root.post(f"/delegations/{did}/revoke")
    with app.app_context():
        assert ApprovalDelegation.query.one().revoked_at
        assert AuditLog.query.filter_by(action="delegation").count() == 2


def test_internal_teams_and_customer_mail_templates(app, monkeypatch):
    """內部狀態走 Teams（只有未結案才提醒、發送中止立即通知）；日報 Mail與 Teams 模版都可在設定頁修改、預覽、測試。"""
    from datetime import date, datetime

    from app import db, delivery, graph, sysconf, teams
    from app.models import Delivery, Report, User

    posted, sent = [], []
    monkeypatch.setattr("app.teams.post", lambda url, payload: posted.append(payload["attachments"][0]["content"]))
    monkeypatch.setattr("app.graph.send_mail", lambda c, to, subject, html, cc=(): sent.append((to, subject, html)))
    with app.app_context():
        u = User(username="sl1", display_name="SL", email="sl1@contoso.com")
        u.set_role("second_line")
        db.session.add(u)
        teams.set_webhook("https://prod-01.westus.logic.azure.com/workflows/abc")
        r = Report(report_date=date(2026, 11, 9), doc_no="X1", contractor_doc_no="Y1", author_id=u.id, status="approved")
        db.session.add(r)
        db.session.commit()
        assert "已在 Teams 提醒（已核准（待結案））" in delivery.send_reminder(datetime(2026, 11, 9, 12, 30))
        r.status = "closed"
        sysconf.put("reminder_last", "")
        db.session.commit()
        assert "已結案，不需要提醒" in delivery.send_reminder(datetime(2026, 11, 9, 12, 31))
        assert len(posted) == 1

        # 發送中止：立即通知（自訂模版），不寄 email
        sysconf.put(teams.key("delivery_failed", "text"), "壞在 {step}：{error}")
        d = Delivery(report_id=r.id, state="queued", run_after=datetime.now(), closed_by_id=u.id)
        db.session.add(d)
        db.session.commit()
        monkeypatch.setitem(delivery.STEP_FUNCS, "pdf", lambda d: (_ for _ in ()).throw(RuntimeError("disk full")))
        assert delivery.run(d) is False
        assert posted[-1]["body"][0]["text"] == "【發送中止】X1（2026-11-09）"
        assert posted[-1]["body"][1]["text"] == "壞在 產生正式 PDF：disk full"
        assert "msteams" not in posted[-1] or "entities" not in posted[-1]["msteams"]  # 只有每日提醒會 @
        assert not sent

    runner = app.test_cli_runner()
    runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"])
    root = Browser(app)
    root.get("/login")
    root.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    html = root.get("/admin/settings/delivery")
    assert "內部通知（Microsoft Teams）" in html and "日報 Mail（正式寄送）" in html
    assert "reminder_sender" not in html and "logic.azure.com/…（已設定）" in html
    form = {"sp_link_scope": "organization", "reminder_time": "12:30", "deadline_time": "13:00", "sp_folder": "x",
            "graph_tenant_id": "t", "graph_client_id": "c", "graph_client_secret": "s", "mail_sender": "dr@contoso.com",
            "mail_subject": "日報 {doc_no}", "mail_body": "<p>請見 <a href='{link}'>{filename}</a> MD5 {md5}</p>",
            "reminder_enabled": "1", "teams_mention": "1", "teams_delivery_failed_on": "1", "teams_reminder_on": "1",
            "teams_reminder_title": "提醒 {date}", "teams_reminder_text": "狀態 {status}",
            "teams_delivery_failed_title": "中止 {doc_no}", "teams_delivery_failed_text": "{error}",
            "teams_delivery_done_title": "完成 {doc_no}", "teams_delivery_done_text": "給 {mail_to} 副本 {mail_cc}",
            "mail_to": "jamie@contoso.com\nak@contoso.com", "mail_cc": "iti@contoso.com",
            "teams_status_change_title": "{old_status}→{status}", "teams_status_change_text": "{actor}",
            "teams_health_title": "健檢 {summary}", "teams_health_text": "{abnormal}", "teams_health_times": "08:30, 17:30"}
    assert "請填寫追蹤檔檔名" in root.post(
        "/admin/settings/delivery", {**form, "mail_body": "{tracking_link}"}, status=400)
    assert "追蹤檔所在網站網址格式" in root.post(
        "/admin/settings/delivery", {**form, "tracking_site_url": "x"}, status=400)
    html = root.post("/admin/settings/delivery/preview", {**form, "mail_body": "<a href='{tracking_link}'>{tracking_name}</a>",
                                                          "tracking_name": "Track_{month_range}.xlsx"})
    assert "Track_20261101-1130.xlsx" in html and "自動查找當月檔案" in html
    assert "Teams Workflow 網址應以 https://" in root.post("/admin/settings/delivery", {**form, "teams_webhook": "nope"}, status=400)
    html = root.post("/admin/settings/delivery/preview", form)
    assert "日報 CFXD-SCA-RLY-DPR-000903" in html and "提醒 2026-11-10" in html and "srcdoc=" in html
    assert "給 jamie@contoso.com、ak@contoso.com 副本 iti@contoso.com" in html  # 預覽用表單上實際的收件人
    html = root.post("/admin/settings/delivery/test-mail", {**form, "test_to": "me@contoso.com"})
    assert "用日報 Mail 模版（範例資料）寄給 me@contoso.com" in html
    assert sent[-1][1] == "[測試] 日報 CFXD-SCA-RLY-DPR-000903" and "0123456789abcdef" in sent[-1][2]
    html = root.post("/admin/settings/delivery/test-teams", {**form, "test_event": "reminder"})
    assert "已傳送「提醒 2026-11-10」" in html and posted[-1]["body"][0]["text"] == "[測試] 提醒 2026-11-10"
    assert "已儲存發送與通知設定" in root.post("/admin/settings/delivery", form)
    with app.app_context():
        assert sysconf.get("teams_reminder_title") == "提醒 {date}" and sysconf.get("mail_subject") == "日報 {doc_no}"
        assert not sysconf.get("teams_delivery_done_on") and teams.webhook().startswith("https://prod-01")


def test_status_change_and_health_push_to_teams(app, monkeypatch):
    """任何日報（不限日期）每次狀態變更都排入 Teams；排程推送健康檢查，不是正常的項目逐條列出；儲存空間分級。"""
    from collections import namedtuple
    from datetime import date, datetime, timedelta

    from app import db, doctor, sysconf, teams
    from app.models import TeamsMessage

    posted = []
    monkeypatch.setattr("app.teams.post", lambda url, payload: posted.append(payload["attachments"][0]["content"]))
    with app.app_context():
        teams.set_webhook("https://prod-01.westus.logic.azure.com/workflows/abc")
        db.session.commit()

    alice, boss, carol = Browser(app), Browser(app), Browser(app)
    alice.login("alice")
    boss.login("boss")
    carol.login("carol")
    set_role(app, "boss", "file_manager")
    set_role(app, "carol", "second_line")
    today = date.today().isoformat()
    rid = report_id_from(alice.post("/reports/new", {"report_date": today}))
    old = report_id_from(alice.post("/reports/new", {"report_date": (date.today() - timedelta(days=3)).isoformat()}))
    fill_checklist(alice, rid)
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/submit")
    boss.get(f"/reports/{rid}")
    boss.post(f"/reports/{rid}/review", {"action": "reject", "comment": "截圖不對"})
    alice.get(f"/reports/{rid}")
    alice.post(f"/reports/{rid}/submit")
    boss.get(f"/reports/{rid}")
    boss.post(f"/reports/{rid}/review", {"action": "approve"})
    carol.get(f"/reports/{rid}")
    carol.post(f"/reports/{rid}/close")
    assert "結案鎖檔中或發送排隊中" in boss.post(f"/reports/{rid}/delete", {"auth_username": "boss", "auth_password": "x"})
    with app.app_context():
        assert TeamsMessage.query.filter(TeamsMessage.sent_at.is_(None)).count() == 7  # 舊日期的日報也通知
        assert teams.flush() == 7 and teams.flush() == 0
    titles = [p["body"][0]["text"] for p in posted]
    past = (date.today() - timedelta(days=3)).isoformat()
    assert titles == [f"【{today} 日報】（新建） → 草稿", f"【{past} 日報】（新建） → 草稿", f"【{today} 日報】草稿 → 待審核",
                      f"【{today} 日報】待審核 → 退回", f"【{today} 日報】退回 → 待審核",
                      f"【{today} 日報】待審核 → 已核准（待結案）", f"【{today} 日報】已核准（待結案） → 已結案"]
    assert "意見：截圖不對" in posted[3]["body"][1]["text"] and "boss" in posted[3]["body"][1]["text"]
    assert old

    # 儲存空間：80% 事件、85% 注意、90% 告警、95% 危險（與 df 的 Use% 相同算法）
    DU = namedtuple("DU", "total used free")
    gb = 1024 ** 3
    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda p: DU(200 * gb, 182 * gb, 18 * gb))  # 91%
    with app.app_context():
        items = doctor.run()
        st = [i for i in items if i["group"] == "儲存空間" and i["name"].startswith("磁碟")]
        assert st and st[0]["status"] == "alert" and "已用 182.0 GB / 共 200.0 GB（91.0%），剩餘 18.0 GB" in st[0]["detail"]
        assert [doctor.storage_level(p) for p in (79, 80, 85, 90, 95)] == ["ok", "event", "warn", "alert", "danger"]

        # 排程推送：08:30 到了才推，同一時段只推一次；不是正常的項目逐條列出
        sysconf.put("teams_health_times", "08:30,17:30")
        db.session.commit()
        assert teams.health_due(datetime(2026, 11, 10, 8, 29)) is None
        assert teams.health_due(datetime(2026, 11, 10, 8, 31)) == datetime(2026, 11, 10, 8, 30)
        posted.clear()
        ok, _ = teams.push_health(datetime(2026, 11, 10, 8, 31))
        assert ok and teams.health_due(datetime(2026, 11, 10, 9, 0)) is None
        assert teams.health_due(datetime(2026, 11, 10, 17, 31)) == datetime(2026, 11, 10, 17, 30)
        text = posted[0]["body"][1]["text"]
        assert posted[0]["body"][0]["text"].startswith("【系統健康檢查】正常 ") and "告警 " in posted[0]["body"][0]["text"]
        assert "• [告警] 儲存空間 / 磁碟 " in text and "（告警）" in text
        last = sysconf.get("health_last")
        assert last["alert"] >= 1

    # 系統狀態頁：不是正常的項目另外列出；系統管理員每一頁看到告警
    runner = app.test_cli_runner()
    runner.invoke(args=["create-admin", "--username", "sysadmin", "--password", "a-very-long-pass"])
    root = Browser(app)
    root.get("/login")
    root.post("/admin", {"method": "local", "username": "sysadmin", "password": "a-very-long-pass"})
    html = root.get("/admin/settings/")
    assert "需要處理的項目" in html and "sev-alert" in html and "91.0%" in html
    assert "需要處理的項目（" in root.get("/") or "告警 磁碟" in root.get("/")



def test_sysadmin_second_line_approval_shows_file_manager(app):
    """二線管理員被指派系統管理員權限、日報沒指定核准人時核准：文件 Approval 仍是檔案管理員；
    檔案管理員不只一位又沒指定時要先指定。發送中止且尚未上傳、寄出時，檔案管理員可取消結案。"""
    from app import db
    from datetime import datetime

    from app.models import Delivery, Report, User

    alice = Browser(app)
    alice.login("alice")
    rid = submitted_report(app, alice, "2026-11-07")
    max_ = Browser(app)
    max_.login("maxf")
    boss = Browser(app)
    boss.login("boss")
    set_role(app, "maxf", "second_line")
    boss_id = set_role(app, "boss", "file_manager")
    with app.app_context():
        u = User.query.filter_by(username="maxf").one()
        u.sys_admin = True
        r = db.session.get(Report, rid)
        r.approver_id, r.approver_name = None, ""
        db.session.commit()
    finish_ocr(app, rid)
    max_.get(f"/reports/{rid}")
    html = max_.post(f"/reports/{rid}/review", {"action": "approve"})
    assert "代 boss 簽核" in html
    with app.app_context():
        r = db.session.get(Report, rid)
        assert r.approver_id == boss_id and r.approver_name == "boss"

    # 兩位檔案管理員、沒指定核准人 -> 先指定
    rid2 = submitted_report(app, alice, "2026-11-08")
    finish_ocr(app, rid2)
    b2 = Browser(app)
    b2.login("boss2")
    set_role(app, "boss2", "file_manager")
    with app.app_context():
        r = db.session.get(Report, rid2)
        r.approver_id, r.approver_name = None, ""
        db.session.commit()
    max_.get(f"/reports/{rid2}")
    max_.post(f"/reports/{rid2}/review", {"action": "approve"}, status=403)

    # 結案後發送中止（產生 PDF 失敗）：檔案管理員可取消結案；已上傳就不行
    with app.app_context():
        r = db.session.get(Report, rid)
        r.status = "closed"
        d = Delivery(report_id=rid, state="error", run_after=datetime.now())
        db.session.add(d)
        db.session.flush()
        d.set_step("pdf", "error", "TTC file: postscript outlines are not supported")
        db.session.commit()
    html = boss.get(f"/reports/{rid}")
    assert "取消結案" in html
    assert "已取消結案" in boss.post(f"/reports/{rid}/close/cancel", {"reason": "核准人顯示錯誤"})
    with app.app_context():
        r = db.session.get(Report, rid)
        assert r.status == "approved" and r.delivery is None
        r.status = "closed"
        d = Delivery(report_id=rid, state="error", run_after=datetime.now())
        db.session.add(d)
        db.session.flush()
        d.set_step("pdf", "done", "")
        d.set_step("upload", "done", "")
        d.set_step("mail", "error", "x")
        db.session.commit()
    assert "close/cancel" not in boss.get(f"/reports/{rid}")
    boss.post(f"/reports/{rid}/close/cancel", {"reason": "x"})
    with app.app_context():
        assert db.session.get(Report, rid).status == "closed"


def test_sysinfo_page(app):
    """系統資訊頁：只有系統管理員、即時讀取硬體 / 系統 / 套件版本，可下載 JSON（記稽核）。"""
    import importlib.metadata as md
    import json
    import platform

    from app.models import AuditLog

    alice = Browser(app)
    alice.login("alice")
    alice.get("/admin/settings/sysinfo", status=403)
    root = _admin_browser(app)
    html = root.get("/admin/settings/sysinfo")
    for s in ("硬體", "作業系統", "Python 套件", "系統套件", "PDF 字型", platform.python_version(),
              md.version("Flask"), md.version("reportlab"), "直接相依"):
        assert s in html, s
    assert "版本都與 requirements.txt 一致" in html or "requirements.txt 不同" in html
    r = root.c.get("/admin/settings/sysinfo.json")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    data = json.loads(r.data)
    assert any(p["name"].lower() == "flask" and p["direct"] for p in data["python_packages"])
    assert data["hardware"] and data["os"] and "all_system_packages" in data
    with app.app_context():
        assert AuditLog.query.filter_by(action="sysinfo_export").count() == 1


def test_login_suffix_and_admin_login(app):
    """前台帳號欄顯示 @後綴、輸入完整帳號自動去掉；/admin 後台登入可選 AD 或本機，只限系統管理員；
    未登入開 /admin/... 會到後台登入頁。"""
    from app import db, sysconf
    from app.models import User

    with app.app_context():
        sysconf.put("ad_domain", "corp.example.tw")
        db.session.commit()
    b = Browser(app)
    html = b.get("/login")
    assert "@corp.example.tw" in html and "data-strip-domain" in html
    with app.app_context():
        sysconf.put("login_suffix", "@RallyTech.com.tw")
        db.session.commit()
        assert sysconf.login_suffix() == "rallytech.com.tw"
    assert "@rallytech.com.tw" in b.get("/login")
    b.post("/login", {"username": "  Mike.Lin@rallytech.com.tw ", "password": "x"})
    with app.app_context():
        assert User.query.filter_by(username="mike.lin").one()
    b.logout()
    b.get("/login")
    b.post("/login", {"username": "RALLY\\mike.lin", "password": "x"})
    with app.app_context():
        assert User.query.filter(User.username.like("%mike%")).count() == 1

    # 未登入開後台頁面 -> 後台登入頁（帶 next）
    anon = Browser(app)
    r = anon.c.get("/admin/settings/sysinfo")
    assert r.status_code == 302 and "/admin?next=" in r.headers["Location"]
    assert "/login" in anon.c.get("/reports/1").headers["Location"]
    html = anon.get("/admin")
    assert "後台登入" in html and 'value="local"' in html and 'value="ad"' in html

    # 一線使用者（dev 模式新帳號）不能進後台，也不會被登入
    nb = Browser(app)
    nb.get("/admin")
    assert "後台只限管理員" in nb.post("/admin", {"method": "ad", "username": "nina", "password": "x"})
    assert nb.c.get("/").status_code == 302
    assert "如果你不是管理員，請離開此頁" in nb.get("/admin")
    # 二線管理員可以登入後台，進日報清單
    with app.app_context():
        u = User(username="sl2", display_name="SL")
        u.set_role("second_line")
        db.session.add(u)
        db.session.commit()
    sl = Browser(app)
    sl.get("/admin")
    r = sl.c.post("/admin", data={"csrf_token": sl.tok, "method": "ad", "username": "sl2", "password": "x"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/")
    # 被指派系統管理員的 AD 帳號可以用 AD 方式登入後台，回到 next
    with app.app_context():
        u = User(username="opsad", display_name="Ops")
        u.set_role("second_line")
        u.sys_admin = True
        db.session.add(u)
        db.session.commit()
    ad = Browser(app)
    ad.get("/admin")
    r = ad.c.post("/admin?next=/admin/settings/sysinfo", data={"csrf_token": ad.tok, "method": "ad",
                                                               "username": "opsad@rallytech.com.tw", "password": "x"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/settings/sysinfo")
    assert ad.c.get("/admin").headers["Location"].endswith("/")


def test_mobile_backoffice_markup_and_pdf_viewer(app):
    """手機 / 平板：清單有手機專用列表、撰寫入口標成只在電腦顯示、日報頁有 PDF 檢視器按鈕與底部審核列；
    站內 PDF 檢視器頁面與 pdf.js 檔案存在。"""
    import os

    alice = Browser(app)
    alice.login("alice")
    rid = submitted_report(app, alice, "2026-11-09")
    boss = Browser(app)
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    finish_ocr(app, rid)
    html = boss.get("/reports")
    assert 'class="m-only m-tiles"' in html and 'class="m-list m-only"' in html
    assert "new-report desk-only" in alice.get("/reports")
    html = boss.get(f"/reports/{rid}")
    assert "m-summary" in html and f"/reports/{rid}/view" in html and "m-dock" in html
    assert 'data-need-comment' in html and 'data-confirm' in html
    html = boss.get(f"/reports/{rid}/view")
    assert 'id="pdfv"' in html and f'data-src="/reports/{rid}/pdf"' in html and "pdfview.js" in html
    assert "pdfv-bar" not in boss.get(f"/reports/{rid}/view?embed=1")
    boss.get(f"/reports/{rid}/view?kind=final", status=404)  # 還沒有正式 PDF
    static = os.path.join(app.root_path, "static")
    for f in ("pdfview.js", "mobile.css", "logo.png", "vendor/pdfjs/pdf.min.js", "vendor/pdfjs/pdf.worker.min.js"):
        assert os.path.isfile(os.path.join(static, f)), f
    assert "手機、平板版不提供撰寫" in alice.get(f"/reports/{rid}/basic")


def test_front_login_limits_managers_to_first_line(app):
    """管理員帳號從前台登入：這次登入只有一線使用者權限（不能審核、看不到管理選單、不能進系統設定），
    每頁上方提醒；資料庫裡的角色不變；改由後台登入即恢復。"""
    from app import db
    from app.models import User

    alice = Browser(app)
    alice.login("alice")
    rid = submitted_report(app, alice, "2026-11-04")
    finish_ocr(app, rid)
    set_role(app, "alice", "first_line")
    b = Browser(app)
    b.login("boss", front=True)
    set_role(app, "boss", "file_manager")
    with app.app_context():
        u = User.query.filter_by(username="boss").one()
        u.sys_admin = True
        db.session.commit()
    html = b.get("/")
    assert "權限限制為<b>一線使用者</b>" in html and "檔案管理員" in html and "登出並改由後台登入" in html
    assert "系統設定" not in html.split("</header>")[0] and "待我審核" not in html
    b.get("/admin/settings/", status=403)
    b.get(f"/reports/{rid}")
    b.post(f"/reports/{rid}/review", {"action": "approve"}, status=403)
    # 前台登入期間有寫入（commit）也不會把降級存進資料庫
    b.get("/")
    with app.app_context():
        u = User.query.filter_by(username="boss").one()
        assert u.role == "file_manager" and u.sys_admin
    # 登出並改由後台登入：恢復完整權限
    r = b.logout("admin")
    assert r.headers["Location"].endswith("/admin")
    b.get("/admin")
    r = b.c.post("/admin", data={"csrf_token": b.tok, "method": "ad", "username": "boss", "password": "x"})
    assert r.status_code == 302
    html = b.get("/")
    assert "一線使用者</b>" not in html and "待我審核" in html
    b.get("/admin/settings/")


def test_warroom(app):
    """戰情室：依日報內容算持續天數、今日新增 / 解除；最新一份待審核標「審核中」，草稿不算；
    檢視者只看正式日報；後台可關閉事件類型與調整門檻；日報清單移到 /reports。"""
    from datetime import timedelta

    from app import db, docno, warroom
    from app.models import AlarmSummaryRow, IssueRecord, Report, User

    alice = Browser(app)
    alice.login("alice")
    with app.app_context():
        w = User.query.filter_by(username="alice").one()
        d0 = date(2026, 10, 1)

        def rep(i, status):
            d = d0 + timedelta(days=i)
            r = Report(report_date=d, doc_no=docno.doc_no(d), contractor_doc_no=docno.contractor_doc_no(d),
                       author_id=w.id, updated_by_id=w.id, status=status)
            db.session.add(r)
            db.session.flush()
            return r

        for i in range(6):  # 10/01–10/06 正式
            r = rep(i, "closed")
            db.session.add(AlarmSummaryRow(report_id=r.id, category="PI", item="8.3", device_name="PI-01", description="queue high"))
            if i >= 3:
                db.session.add(IssueRecord(report_id=r.id, issue_type="Net", description="RTU comms", jira="J-1"))
            if i == 5:
                db.session.add(AlarmSummaryRow(report_id=r.id, category="PI", item="9.9", device_name="OLD-01", description="gone"))
        r = rep(6, "submitted")  # 10/07 待審核：PI-01 延續、OLD-01 解除、新增 UTM
        for dev in ("PI-01", "UTM-01"):
            db.session.add(AlarmSummaryRow(report_id=r.id, category="PI", item="8.3" if dev == "PI-01" else "6.1",
                                           device_name=dev, description="queue high" if dev == "PI-01" else "tunnel"))
        db.session.add(IssueRecord(report_id=r.id, issue_type="Net", description="RTU comms", jira="J-1"))
        r = rep(7, "draft")  # 草稿不算
        db.session.add(AlarmSummaryRow(report_id=r.id, category="PI", item="1.1", device_name="DRAFT-ONLY", description="x"))
        db.session.commit()
        data = warroom.build()
        ev = {e.title: e for e in data["events"]}
        assert data["latest"].status == "submitted" and "DRAFT-ONLY" not in ev
        assert ev["PI-01"].days == 7 and ev["PI-01"].first == d0 and not ev["PI-01"].new
        assert ev["UTM-01"].new and ev["UTM-01"].provisional
        assert ev["Net"].days == 4 and ev["Net"].jira == "J-1"
        assert [e.title for e in data["resolved"]] == ["OLD-01"]
        assert data["counts"]["long"] == 0 and ev["PI-01"].level == 1  # 7 天：標橘（超過 7 天才紅）
        off = warroom.build(official_only=True)
        assert off["latest"].report_date == date(2026, 10, 6) and "UTM-01" not in {e.title for e in off["events"]}

    html = alice.get("/")
    assert "戰情室" in html and "PI-01" in html and "審核中，尚未核准" in html and "今日解除（1）" in html
    assert "日報清單" in alice.get("/reports")
    # 後台關掉「問題紀錄」、門檻改 2 / 5
    root = _admin_browser(app)
    root.get("/admin/settings/warroom")
    form = {f"type_{t}": "1" for t in ("alarm", "check", "true_alarm", "onsite")}
    form.update(warn_days="2", alert_days="5")
    assert "已儲存戰情室設定" in root.post("/admin/settings/warroom", form)
    with app.app_context():
        data = warroom.build()
        assert "issue" not in data["types"] and all(e.type != "issue" for e in data["events"])
        assert data["counts"]["long"] == 1  # PI-01 7 天 > 5
    assert "至少要保留一種" in root.post("/admin/settings/warroom", {"warn_days": "2", "alert_days": "5"})


def test_checklist_flags_and_warroom_states(app):
    """檢查表「未上線 / 已通報」：只在填寫頁、新日報沿用、不影響 PDF 內容雜湊；
    戰情室：告警與檢查表同一項合併、未上線與關鍵字列為已知狀態、已通報標示、Down date 起算、延續到最早標 ≥。"""
    from app import db, warroom
    from app.models import AlarmSummaryRow, ChecklistItem, ChecklistResult, Report
    from app.pdf.report_pdf import content_fingerprint
    from app.profile import load_builtin

    ALARM_CATEGORY = load_builtin("cfxd").alarm_categories()

    alice = Browser(app)
    alice.login("alice")
    boss = Browser(app)
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-01"}))
    with app.app_context():
        items = ChecklistItem.query.filter_by(sheet="physical", active=True).order_by(ChecklistItem.order).all()[:5]
        res = {r.item_id: r for r in ChecklistResult.query.filter_by(report_id=rid)}
        ids = [res[i.id].id for i in items]
    form = {f"r_{x}": "N" for x in ids}
    form.update({f"r_{ids[0]}": "F", f"n_{ids[0]}": "Down date: 2026/04/16 Down", f"nl_{ids[0]}": "1",
                 f"r_{ids[1]}": "F", f"n_{ids[1]}": "vendor repair", f"rp_{ids[1]}": "1",
                 f"r_{ids[2]}": "W", f"n_{ids[2]}": "Certificate Error: no paid cert",
                 f"r_{ids[3]}": "F", f"n_{ids[3]}": "Down date: 2026/08/16 Device Down",
                 f"n_{ids[4]}": "Not officially launched", f"nl_{ids[4]}": "1"})  # 勾 Normal 但勾了未上線
    html = alice.get(f"/reports/{rid}/checklist/physical")
    assert 'name="nl_' in html and 'name="rp_' in html and "不會出現在 PDF" in html
    alice.post(f"/reports/{rid}/checklist/physical", form)
    with app.app_context():
        r = db.session.get(Report, rid)
        fp = content_fingerprint(r)
        x = db.session.get(ChecklistResult, ids[2])
        x.reported = True
        db.session.commit()
        assert content_fingerprint(r) == fp  # 旗標不影響 PDF 內容雜湊
        x.reported = None
        for n, it in enumerate(items):
            rr = res[it.id]
            db.session.add(AlarmSummaryRow(report_id=rid, order=n, category=ALARM_CATEGORY[it.sheet], item=it.item_no,
                                           device_name=it.device_name, description=it.status_type,
                                           reason=db.session.get(ChecklistResult, rr.id).note))
        r.status = "closed"
        db.session.commit()
    # 新日報沿用旗標
    rid2 = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-02"}))
    with app.app_context():
        r2 = {c.item_id: c for c in ChecklistResult.query.filter_by(report_id=rid2)}
        assert r2[items[0].id].not_launched and r2[items[1].id].reported and not r2[items[2].id].not_launched
        for it in items:
            db.session.add(AlarmSummaryRow(report_id=rid2, category=ALARM_CATEGORY[it.sheet], item=it.item_no,
                                           device_name=it.device_name, description=it.status_type,
                                           reason=r2[it.id].note))
        db.session.get(Report, rid2).status = "closed"
        db.session.commit()
        data = warroom.build()
        ev = {e.key: e for e in data["events"] + data["known"]}
        e0, e1, e2, e3, e4 = (ev[("check", i.id)] for i in items)
        assert len(data["events"]) + len(data["known"]) == 5  # 告警與檢查表合併，不重複
        # 勾了未上線的項目不論 Normal / Warning / Failed 都列入已知狀態（告警也併入，不算異常）
        assert e4.state == "not_launched" and e4 in data["known"] and e4.severity == "" and "alarm" in e4.sources
        assert e0.sources == ["alarm", "check"] and e0.state == "not_launched" and e0 in data["known"]
        assert e2.state == "known" and e2.known_by.lower() == "certificate error"
        assert e1.state == "reported" and e1 in data["events"] and e1.at_least and e1.days == 2
        assert e3.state == "" and e3.first == date(2026, 8, 16) and not e3.at_least
        assert data["counts"]["unreported"] == 1 and data["counts"]["reported"] == 1 and data["counts"]["known"] == 3
        assert data["known_counts"] == {"not_launched": 2, "known": 1}
    html = boss.get("/")
    assert "已知狀態，不列入異常（3）" in html and "未上線 2 · 關鍵字 1" in html and "已通報" in html and "≥2" in html


def test_not_launched_from_excel_note(app):
    """Excel 沒有「未上線」勾選欄：備註寫 Not officially launched 就是未上線（匯入時設定）；
    舊版匯入的資料啟動時補一次，只補從來沒設定過的，有人存過的勾選不動。"""
    from app import db, sysconf
    from app.seed import backfill_not_launched as _backfill_not_launched
    from app.models import ChecklistItem, ChecklistResult, Report, note_says_not_launched

    with app.app_context():  # 規則來自文件格式設定檔（checks.not_launched_re）
        for t in ("Not officially launched", "Down, Not officially launched", "not  official launched",
                  "NOT OFFICIALLY LAUNCH"):
            assert note_says_not_launched(t), t
        for t in ("", None, "launched", "officially launched", "Certificate Error"):
            assert not note_says_not_launched(t), t
    a = Browser(app)
    a.login("alice")
    rid = report_id_from(a.post("/reports/new", {"report_date": "2026-11-01"}))
    with app.app_context():
        rows = ChecklistResult.query.filter_by(report_id=rid).order_by(ChecklistResult.id).all()[:3]
        for r, (note, nl) in zip(rows, (("Down, Not officially launched", None), ("Not officially launched", False),
                                        ("OK", None))):
            r.result, r.note, r.not_launched = "N", note, nl
        sysconf.put("migr_not_launched_v1", None)
        db.session.commit()
        _backfill_not_launched()
        got = [db.session.get(ChecklistResult, r.id).not_launched for r in rows]
        assert got == [True, False, None]  # 沒設定過 → 補上；有人存過 False → 不動
        assert sysconf.get("migr_not_launched_v1") == 1
        rows[0].not_launched = None
        db.session.commit()
        _backfill_not_launched()  # 只做一次
        assert db.session.get(ChecklistResult, rows[0].id).not_launched is None
        # 送審檢查：備註寫未上線卻沒勾 → 警告（勾了的不提醒）
        from app.checks import run_checks

        rows[0].not_launched = True
        db.session.commit()
        hits = [i for i in run_checks(db.session.get(Report, rid), history=False).issues if i.area == "未上線未勾"]
        assert [i.ref for i in hits] == [rows[1].item.item_no] and hits[0].severity == "警告"


def test_original_images_after_close(app):
    """結案後可調閱 PDF 裡的原始圖檔：依 PDF 順序列出、原檔逐位元相同、以原始檔名下載、整份打包 ZIP（附清單、記稽核）；
    檢視者只能看已結案的日報。"""
    import hashlib
    import io
    import zipfile

    from app import db
    from app.models import AuditLog, Report, ScreenshotSection

    alice, vic = Browser(app), Browser(app)
    alice.login("alice")
    vic.login("vic")
    set_role(app, "vic", "viewer")
    with app.app_context():
        sec = {s.code: s.id for s in ScreenshotSection.query.all()}
    rid = report_id_from(alice.post("/reports/new", {"report_date": "2026-11-04"}))
    shot, photo = _png(3), _png(4)
    hdr = {"X-CSRFToken": alice.tok}
    alice.c.post(f"/reports/{rid}/images", headers=hdr, content_type="multipart/form-data",
                 data={"kind": "screenshot", "section_id": str(sec["4.1"]), "files": (io.BytesIO(shot), "veeam job.png")})
    alice.c.post(f"/reports/{rid}/images", headers=hdr, content_type="multipart/form-data",
                 data={"kind": "onsite", "files": (io.BytesIO(photo), "機房.png")})

    # 撰寫中：日報頁有入口；檢視者看不到未結案的圖檔
    html = alice.get(f"/reports/{rid}")
    assert "原始圖檔（2）" in html and "/static/style.css?v=" in html  # 靜態檔帶版本，升級後不會用到快取的舊 CSS
    assert vic.c.get(f"/reports/{rid}/images").status_code == 403
    html = alice.get(f"/reports/{rid}/images")
    assert html.index("現場照片") < html.index("4.1 ACC") and "veeam job.png" in html and "機房.png" in html
    img_id = int(html.split(f"/reports/{rid}/images/")[1].split('"')[0].split("?")[0])
    assert vic.c.get(f"/reports/{rid}/images/{img_id}").status_code == 403

    with app.app_context():
        db.session.get(Report, rid).status = "closed"
        db.session.commit()
    # 結案後：原檔逐位元相同、SHA-256 顯示、原始檔名下載
    html = vic.get(f"/reports/{rid}/images")
    assert hashlib.sha256(photo).hexdigest()[:16] in html and hashlib.sha256(shot).hexdigest()[:16] in html
    r = vic.c.get(f"/reports/{rid}/images/{img_id}?download=1")
    assert r.status_code == 200 and r.data in (shot, photo) and "attachment" in r.headers["Content-Disposition"]
    # ZIP：依 PDF 順序分資料夾、原始檔名、附清單；記錄在稽核
    r = vic.c.get(f"/reports/{rid}/images.zip")
    assert r.status_code == 200 and r.mimetype == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.data))
    names = z.namelist()
    assert "01 現場照片/01_機房.png" in names
    assert any(n.startswith("02 4.1") and n.endswith("/01_veeam job.png") for n in names), names
    assert z.read("01 現場照片/01_機房.png") == photo
    manifest = z.read("清單.csv").decode("utf-8-sig")
    assert "veeam job.png" in manifest and hashlib.sha256(shot).hexdigest() in manifest
    with app.app_context():
        assert AuditLog.query.filter_by(action="images_export").count() == 1
    # 檢視者：正式文件頁可用，其他頁面仍禁止
    assert vic.c.get(f"/reports/{rid}").status_code == 403
    assert vic.c.post(f"/reports/{rid}/images", headers={"X-CSRFToken": vic.tok}).status_code == 403


def test_alarm_pairing_keeps_rewritten_descriptions_as_continued():
    """跨日比對：同一內容多筆時逐筆配對；同一設備說明只有打字差異算延續；
    同一設備、同項次但不同子項目（2026-11-17 實例：UTM 新增 IPSec Tunnel 告警）必須算新增，不能和別的告警抵銷。"""
    from types import SimpleNamespace as A

    from app.checks import _pair_alarms

    def row(item, dev, desc, cat="Physical Devices"):
        return A(category=cat, item=item, device_name=dev, description=desc)

    y = [row("1.1", "ONS-STORE-01", "Remote Copy"), row("8.1", "ONS-WAN-UTM-01", "Syslog"),
         row("15.1", "ONS-ZN-RADIOLINK-02", "Status Check"), row("15.1", "ONS-ZN-RADIOLINK-02", "Status Check")]
    t = [row("1.1", "ONS-STORE-01", "Remote-Copy."), row("8.1", "ONS-WAN-UTM-01", "IPSec Tunnel"),
         row("8.1", "ONS-WAN-UTM-01", "Syslog"), row("15.1", "ONS-ZN-RADIOLINK-02", "Status Check"),
         row("15.1", "ONS-ZN-RADIOLINK-02", "Status Check"), row("10.1", "OM-WAN-UTM-01", "IPSec Tunnel")]
    pairs, new, cleared = _pair_alarms(t, y)
    assert len(pairs) == 4 and cleared == []
    assert [(a.device_name, a.description) for a in new] == [("ONS-WAN-UTM-01", "IPSec Tunnel"), ("OM-WAN-UTM-01", "IPSec Tunnel")]
    # 同一設備同項次，前一份的 Syslog 解除、今天出現 IPSec Tunnel：一筆解除、一筆新增，不互相抵銷
    pairs, new, cleared = _pair_alarms([row("8.1", "ONS-WAN-UTM-01", "IPSec Tunnel")], [row("8.1", "ONS-WAN-UTM-01", "Syslog")])
    assert not pairs and len(new) == 1 and len(cleared) == 1


def test_withdraw_submission(app):
    """送審後、核准前，撰寫人可以自己收回成草稿修改再送審；別的一線不行；已核准不能收回；留紀錄並通知。"""
    from app import db
    from app.models import Report, ReviewLog

    alice, bob, boss = Browser(app), Browser(app), Browser(app)
    alice.login("alice")
    bob.login("bob")
    boss.login("boss")
    set_role(app, "boss", "file_manager")
    rid = submitted_report(app, alice, "2026-11-04")

    html = alice.get(f"/reports/{rid}")
    assert "收回送審</button>" in html
    assert "收回送審</button>" not in bob.get(f"/reports/{rid}")
    assert "只有撰寫人或送審人可以收回送審" in bob.post(f"/reports/{rid}/withdraw")
    html = alice.post(f"/reports/{rid}/withdraw", {"reason": "截圖放錯章節"})
    assert "已收回送審" in html
    with app.app_context():
        assert db.session.get(Report, rid).status == "draft"
        log = ReviewLog.query.filter_by(report_id=rid, action="withdraw").one()
        assert log.comment == "截圖放錯章節"
    # 回到草稿可以修改、再送審；核准後不能收回
    assert "已送出審核" in alice.post(f"/reports/{rid}/submit")
    boss.get(f"/reports/{rid}")
    assert "已核准" in boss.post(f"/reports/{rid}/review", {"action": "approve"})
    assert "只有待審核的日報可以收回" in alice.post(f"/reports/{rid}/withdraw")


def test_full_and_incremental_backups(app, tmp_path):
    """後台設定完整 / 增量備份的方式與排程。增量備份只複製新增或變更的檔案，其餘與前一份共用（硬連結）；
    每一份都能單獨還原，刪掉被沿用的那份也不影響；兩種各自保留份數。"""
    import os
    import time
    from datetime import datetime, timedelta

    from app import backup, db, maint, sysconf
    from app.models import MaintJob, Report

    app.instance_path = str(tmp_path / "instance")
    up = os.path.join(app.instance_path, "uploads", "1")
    os.makedirs(up)
    os.makedirs(os.path.join(app.instance_path, "pdf_cache"))
    with open(os.path.join(up, "a.png"), "wb") as fh:
        fh.write(b"A" * 5000)
    b = _admin_browser(app)
    assert "從選單選擇" in b.post("/admin/settings/backup/config", {
        "backup_enabled": "1", "backup_time": "02:30", "backup_keep": "2", "backup_full_freq": "yearly"})
    assert "已儲存備份設定" in b.post("/admin/settings/backup/config", {
        "backup_enabled": "1", "backup_full_freq": "weekly", "backup_full_weekday": "6", "backup_time": "02:30",
        "backup_keep": "2", "backup_incr_mode": "hours", "backup_incr_hours": "6", "backup_incr_time": "12:30",
        "backup_incr_keep": "2"})
    html = b.get("/admin/settings/backup")
    assert "完整備份 每週日 02:30，保留 2 份；增量備份每 6 小時，保留 2 份" in html and "立即增量備份" in html

    with app.app_context():
        # 排程：完整備份每週日；增量每 6 小時
        sun, mon = datetime(2026, 11, 15, 2, 31), datetime(2026, 11, 16, 2, 31)
        sysconf.put("backup_last_scheduled", "2026-11-08T02:31:00")
        sysconf.put("backup_incr_last", "")
        db.session.commit()
        assert maint.backup_due(sun) and not maint.backup_due(datetime(2026, 11, 14, 23, 0))
        sysconf.put("backup_last_scheduled", sun.isoformat())
        db.session.commit()
        assert not maint.backup_due(mon) and maint.next_backup(mon) == datetime(2026, 11, 22, 2, 30)
        assert maint.incr_due(mon)
        sysconf.put("backup_incr_last", mon.isoformat())
        db.session.commit()
        assert not maint.incr_due(mon + timedelta(hours=5)) and maint.incr_due(mon + timedelta(hours=6))

        full, _ = backup.create("manual")
        with open(os.path.join(up, "b.png"), "wb") as fh:
            fh.write(b"B" * 7000)
        time.sleep(1.1)
        incr, _ = backup.create("scheduled", mode="incr")
        items = {i["name"]: i for i in backup.list_backups()}
        assert items[full]["kind"] == "full" and items[incr]["kind"] == "incr"
        m = items[incr]["meta"]
        assert m["base"] == full and m["files_copied"] == 1 and m["files_linked"] == 1 and m["new_bytes"] == 7000
        fa, ia = (os.path.join(backup.path_of(n), "files", "uploads", "1", "a.png") for n in (full, incr))
        assert os.stat(fa).st_ino == os.stat(ia).st_ino  # 共用同一份
        # 刪掉被沿用的完整備份，增量備份仍完整、可驗證
        backup.delete(full)
        backup.verify(backup.path_of(incr))
        assert open(ia, "rb").read() == b"A" * 5000
        # 還原增量備份：檔案回到當時（複製回來，不是硬連結）
        os.remove(os.path.join(up, "a.png"))
        before = Report.query.count()
    b.post("/reports/new", {"report_date": "2026-10-02"})
    with app.app_context():
        backup.restore(incr)
        assert Report.query.count() == before
        restored = os.path.join(up, "a.png")
        assert open(restored, "rb").read() == b"A" * 5000 and os.stat(restored).st_ino != os.stat(ia).st_ino
        # 增量各自保留份數（還原前的保險備份也算增量）
        for _ in range(3):
            time.sleep(1.1)
            backup.create("scheduled", mode="incr")
        kinds = [i["kind"] for i in backup.list_backups()]
        assert kinds.count("incr") == 2
        # 排程工作：增量備份排入並執行
        sysconf.put("backup_last_scheduled", datetime.now().isoformat())
        sysconf.put("backup_incr_last", "")
        db.session.commit()
        maint.tick()
        job = MaintJob.query.order_by(MaintJob.id.desc()).first()
        assert job.status == "done" and job.param == "incr", job.message
        names = [i["name"] for i in backup.list_backups()]
    # 複選刪除：要本人帳密，通過後一次刪掉勾選的，沒勾的保留
    ok = {"auth_username": "sysadmin", "auth_password": "a-very-long-pass"}
    b = _admin_login(app)  # v5.2.0：還原後清除所有登入中的工作階段，要重新登入
    b.get("/admin/settings/backup")
    assert "帳號或密碼錯誤，未刪除備份" in b.post("/admin/settings/backup-bulk/delete",
                                         {"names": names[:2], "auth_username": "sysadmin", "auth_password": "x"})
    assert "已刪除 2 份備份" in b.post("/admin/settings/backup-bulk/delete", dict(ok, names=names[:2]))
    with app.app_context():
        assert [i["name"] for i in backup.list_backups()] == names[2:]


def test_upgrade_button(app, tmp_path, monkeypatch):
    """版本紀錄頁的「升級到最新版」：只寫要求檔（由主機 root 的 rallydrs-upgrade@<專案> 執行），顯示新版內容與進度；
    主機還沒有升級服務時改顯示主機指令；升級中不能重複按；記錄在稽核。"""
    import json
    import os

    from app import upgrade
    from app.models import AuditLog

    app.config["UPGRADE_STATE_DIR"] = str(tmp_path / "state")
    upgrade._cache.clear()
    monkeypatch.setattr(upgrade, "remote_head", lambda: "f" * 40)
    monkeypatch.setattr(upgrade, "new_versions", lambda cur: [{"version": "v99.0.0", "date": "2099-01-01", "type": "X", "text": "新架構"}])
    b = _admin_browser(app)

    monkeypatch.setattr(upgrade, "available", lambda: False)
    html = b.get("/admin/settings/versions")
    # v5：主機指令是 rallydrs --project <專案> upgrade（只升級這個專案）
    assert "v99.0.0" in html and "新架構" in html and "升級到最新版</button>" not in html
    assert "sudo rallydrs --project test upgrade" in html and "bootstrap.sh" not in html
    assert "尚未安裝升級服務" in b.post("/admin/settings/upgrade")

    monkeypatch.setattr(upgrade, "available", lambda: True)
    assert "升級到最新版</button>" in b.get("/admin/settings/versions")
    assert "已開始升級" in b.post("/admin/settings/upgrade")
    req = os.path.join(app.instance_path, "upgrade_request", "request.json")
    assert json.load(open(req))["by"]
    assert "已經在升級中" in b.post("/admin/settings/upgrade")
    with app.app_context():
        assert AuditLog.query.filter_by(action="upgrade").count() == 1

    # 主機開始執行（移除要求檔、寫入進度）→ 狀態 API 看得到進度與記錄
    os.remove(req)
    os.makedirs(tmp_path / "state")
    (tmp_path / "state" / "status.json").write_text(json.dumps({"state": "running", "msg": "升級中", "from": "4.42.0", "to": "4.42.0", "at": "2026-11-17 10:00:00"}))
    (tmp_path / "state" / "upgrade.log").write_text("\x1b[32m✓\x1b[0m 升級前備份\n")
    s = b.c.get("/admin/settings/upgrade/status.json").get_json()
    assert s["state"] == "running" and not s["pending"] and s["log"] == "✓ 升級前備份"
    assert "已經在升級中" in b.post("/admin/settings/upgrade")
    # 一般使用者不能升級
    alice = Browser(app)
    alice.login("alice")
    assert alice.c.post("/admin/settings/upgrade", data={"csrf_token": alice.tok}).status_code == 403


def test_backup_list_pagination(app, monkeypatch):
    """備份清單分頁：每頁 10 / 25 / 50 / 100 份或全部，預設 25；選過的每頁份數沿用；頁碼超出範圍時到最後一頁。"""
    from datetime import datetime, timedelta

    from app import admin_views

    base = datetime(2026, 12, 14, 0, 30)
    fake = [{"name": f"20261214-{i:06d}-T", "time": base - timedelta(hours=i), "kind": "incr", "legacy": False,
             "readable": True, "db_name": "database.dump", "size": 1024, "meta": {"trigger": "schedule", "reports": 1}}
            for i in range(43)]
    monkeypatch.setattr(admin_views.bk, "list_backups", lambda: fake)
    b = _admin_browser(app)

    def names(html):
        return re.findall(r'data-sel value="(20261214-\d{6}-T)"', html)

    h = b.get("/admin/settings/backup")
    assert "備份（43 份）" in h and len(names(h)) == 25 and names(h)[0] == fake[0]["name"]
    assert "第 1 / 2 頁，顯示第 1–25 份" in h and 'option value="25" selected' in h
    h = b.get("/admin/settings/backup?per=10&page=5")
    assert names(h) == [f["name"] for f in fake[40:43]] and "第 5 / 5 頁，顯示第 41–43 份" in h
    assert "較舊 →" not in h and "← 較新" in h
    h = b.get("/admin/settings/backup")  # 沿用上次選的每頁 10 份
    assert len(names(h)) == 10 and 'option value="10" selected' in h
    h = b.get("/admin/settings/backup?per=10&page=99")
    assert "第 5 / 5 頁" in h
    h = b.get("/admin/settings/backup?per=all")
    assert len(names(h)) == 43 and "backup-pages" not in h and "第 1 / 1 頁，顯示第 1–43 份" in h
    h = b.get("/admin/settings/backup?per=7")  # 不在選項內：沿用上次的「全部」
    assert len(names(h)) == 43
    for per, n in (("50", 43), ("100", 43)):
        assert len(names(b.get(f"/admin/settings/backup?per={per}"))) == n


def test_warroom_cache_ignores_drafts(app, monkeypatch):
    """戰情室快取只看會採用的日報：編輯草稿（自動儲存）不重算；草稿送審、正式日報變更時重算。
    告警與檢查項目的比對結果與逐項比對相同（依分類分組、重複的比對記下來）。"""
    from datetime import timedelta

    from app import db, docno, warroom
    from app.models import AlarmSummaryRow, ChecklistItem, ChecklistResult, Report, User

    calls = []
    real = warroom._build
    monkeypatch.setattr(warroom, "_build", lambda *a: calls.append(a) or real(*a))
    Browser(app).login("alice")
    with app.test_request_context():
        w = User.query.filter_by(username="alice").one()
        d0 = date(2026, 10, 1)
        items = ChecklistItem.query.order_by(ChecklistItem.id).limit(40).all()
        from app.profile import current

        cats = current().alarm_categories()
        reports = []
        for i in range(4):
            d = d0 + timedelta(days=i)
            r = Report(report_date=d, doc_no=docno.doc_no(d), contractor_doc_no=docno.contractor_doc_no(d),
                       author_id=w.id, updated_by_id=w.id, status="closed" if i < 3 else "draft")
            db.session.add(r)
            db.session.flush()
            reports.append(r)
            for k, it in enumerate(items):
                db.session.add(ChecklistResult(report_id=r.id, item_id=it.id, result="W" if k % 4 == 0 else "N"))
                if k % 4 == 0:  # 一半對得到項目（同分類、同設備、同項次），一半是獨立告警
                    db.session.add(AlarmSummaryRow(report_id=r.id, category=cats.get(it.sheet, "") if k % 8 == 0 else "OTHER",
                                                   item=it.item_no, device_name=it.device_name or it.device_type or "",
                                                   description=it.status_type or it.description or ""))
        db.session.commit()
        calls.clear()  # 登入後開的戰情室（還沒有日報）不算
        data = warroom.build()
        assert len(calls) == 1
        merged = [e for e in data["events"] if e.type == "check" and "alarm" in e.sources]
        alone = [e for e in data["events"] if e.type == "alarm"]
        assert merged and alone
        # 與逐項比對（沒有分組、沒有記憶）的結果相同
        ab = [(res, it) for res, it in db.session.query(ChecklistResult, ChecklistItem).join(ChecklistItem)
              .filter(ChecklistResult.report_id == reports[0].id, ChecklistResult.result == "W")]
        for a in AlarmSummaryRow.query.filter_by(report_id=reports[0].id):
            slow = warroom._best_match(a, ab)
            groups = {}
            from app.checks import _key

            for res, it in ab:
                groups.setdefault(_key(cats.get(it.sheet, "")), []).append((res, it))
            fast = warroom._best_match(a, groups, cats, {})
            assert (slow and slow[1].id) == (fast and fast[1].id)

        draft = reports[3]
        draft.review_comment = "編輯中"  # 草稿自動儲存會更新 updated_at
        db.session.commit()
        warroom.build()
        assert len(calls) == 1  # 沒有重算
        draft.status = "submitted"
        db.session.commit()
        warroom.build()
        assert len(calls) == 2
        reports[0].review_comment = "結案後修正"
        db.session.commit()
        warroom.build()
        assert len(calls) == 3
