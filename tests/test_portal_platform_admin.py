"""v5.5.0 個別指定的平台管理員（user.platform_admin）。

平台管理員有三種來源，效果相同：(a) 平台緊急帳號、(b) 平台管理員群組（sys_admin，每次 AD 登入重新判斷）、
(c) 個別指定（platform_admin，群組的判斷永遠不清除）。這裡測：權限判斷與來源標示、AD 登入與群組變更不清除 (c)、
取消 (c) 撤銷入口工作階段、帳號管理的設定 / 取消（身分確認、防自鎖、緊急帳號與停用帳號、預先建立的帳號）、
主機指令 platform-admin add / remove / list（專案拒絕）、健康檢查、「只限平台管理員」說明頁。
v5.6.0：帳號管理清單的「平台管理員」欄（與專案欄的系統管理員相同做法）、篩選、平台管理員與專案權限互不衝突。
v5.7.0：清單改成勾選（平台管理員、系統管理員）＋角色下拉選單，按「套用變更」一次送出（套用本身見 test_portal_accounts_apply.py）。
"""

import re

import pytest

from test_portal_app import G1, G2, P, _audits, _ctx, _enable, _fake_ad, _grant, _mk, _queued, _rev, _user

ADD_CMD = "sudo rallydrs portal platform-admin add &lt;帳號&gt;"


def _set_flag(app, username, on=True):
    from app import db
    from app.models import User

    with _ctx(app):
        u = User.query.filter_by(username=username).one()
        u.platform_admin = on
        db.session.commit()


def _sessions(app, username):
    from app.models import UserSession

    with _ctx(app):
        uid = _user(app, username).id
        return UserSession.query.filter_by(user_id=uid).count()


@pytest.fixture
def ind_admin(portal_app):
    """個別指定的平台管理員（不是群組成員），以後台身分登入。"""
    _mk(portal_app, "chen.yi", name="陳一")
    _set_flag(portal_app, "chen.yi")
    b = P(portal_app)
    r = b.login("chen.yi")
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/settings/"), r.headers.get("Location")
    return b


# ---------------------------------------------------------------- 權限判斷與來源


def test_sources_label_and_permission_checks(portal_app):
    from app import db
    from app.models import User
    from app.portal import grants

    _mk(portal_app, "platform-admin", local=True)
    _mk(portal_app, "grp.only", sa=True)
    _mk(portal_app, "ind.only")
    _mk(portal_app, "both", sa=True)
    _mk(portal_app, "nobody")
    _mk(portal_app, "ind.disabled", disabled=True)
    for name in ("ind.only", "both", "ind.disabled"):
        _set_flag(portal_app, name)
    want = {"platform-admin": "平台緊急帳號", "grp.only": "AD 群組", "ind.only": "個別指定",
            "both": "AD 群組、個別指定", "nobody": "", "ind.disabled": ""}
    with portal_app.test_request_context():
        for name, label in want.items():
            u = User.query.filter_by(username=name).one()
            assert grants.platform_admin_label(u) == label, name
            assert grants.is_platform_admin(u) == bool(label), name
            assert u.is_admin == bool(label), name
            assert grants.backoffice_ok(u) == bool(label), name
        pending = {u.username for u in grants.pending_query()}
        assert pending == {"nobody"}  # 個別指定的平台管理員不是「等待開通」（停用的帳號本來就不列）
        listed = {u.username: src for u, src in grants.platform_admins()}
        assert listed["ind.only"] == ["個別指定"] and listed["both"] == ["AD 群組", "個別指定"]
        assert listed["ind.disabled"] == [] and "nobody" not in listed
        # 平台管理員身分不影響專案的權限：沒有 portal_grant 就不能進專案（與群組來源相同）
        from app.portal import registry

        for name in ("ind.only", "grp.only"):
            u = User.query.filter_by(username=name).one()
            assert all(grants.entry_for(u, p) is None for p in registry.projects()), name
        db.session.rollback()


def test_individual_admin_uses_back_office_and_front_login_is_downgraded(portal_app, ind_admin):
    html = ind_admin.page("/admin/accounts")
    me = _user(portal_app, "chen.yi").id
    assert "陳一" in html and _pa(html, me) == {"checked": True, "disabled": True, "orig": None}  # 自己：不能取消
    # 以一般身分（前台）登入：與群組來源相同，轉到後台登入頁重新登入
    f = P(portal_app)
    f.login("chen.yi", front=True)
    r = f.c.get("/admin/accounts")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    # 入口的救援連結：個別指定的平台管理員可以
    r = portal_app.test_cli_runner().invoke(args=["rescue-link", "--user", "chen.yi", "--admin"])
    assert r.exit_code == 0 and "/portal/rescue/" in r.output


def test_welcome_page_lists_individual_admins(portal_app):
    _mk(portal_app, "chen.yi", name="陳一")
    _set_flag(portal_app, "chen.yi")
    _mk(portal_app, "new.person")
    b = P(portal_app)
    b.login("new.person", front=True)
    html = b.page("/")
    assert "等待平台管理員開通" in html and "陳一" in html


# ---------------------------------------------------------------- AD 登入與群組變更不清除個別指定


def test_ad_login_keeps_individual_flag_when_group_membership_lost(portal_app, monkeypatch):
    from app import db, sysconf, teams

    member = {"li.dahua": {G1.lower()}}
    _fake_ad(monkeypatch, portal_app, member)
    with _ctx(portal_app):
        sysconf.put("platform_admin_group", [G1])
        db.session.commit()
    _enable(portal_app, *teams.PORTAL_EVENTS)
    a = P(portal_app)
    assert a.login("li.dahua").headers["Location"].endswith("/admin/settings/")
    _set_flag(portal_app, "li.dahua")
    # 離開群組：仍是平台管理員（個別指定）；其他工作階段不撤銷，個別指定不清除
    member["li.dahua"] = set()
    b = P(portal_app)
    r = b.login("li.dahua")
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/settings/"), r.get_data(as_text=True)[:300]
    u = _user(portal_app, "li.dahua")
    assert u.sys_admin is False and u.platform_admin is True
    assert a.c.get("/admin/settings/").status_code == 200 and _sessions(portal_app, "li.dahua") == 2
    (_, v), = _queued(portal_app, "p_platform_admin")
    assert v["detail"] == "li.dahua 不再是平台管理員群組的成員（仍是個別指定的平台管理員）"
    # 回到群組：通知只談群組
    member["li.dahua"] = {G1.lower()}
    P(portal_app).login("li.dahua")
    assert _queued(portal_app, "p_platform_admin")[-1][1]["detail"] == \
        "li.dahua 成為平台管理員群組的成員（原本已是個別指定的平台管理員）"
    # 對照：不是個別指定的人離開群組 → 不再是平台管理員、其他工作階段撤銷（v5.2 起的行為不變）
    member["wang.xiaoming"] = {G1.lower()}
    w = P(portal_app)
    w.login("wang.xiaoming")
    member["wang.xiaoming"] = set()
    assert "你沒有後台權限。" in P(portal_app).login("wang.xiaoming").get_data(as_text=True)
    assert w.c.get("/admin/settings/").status_code == 303 and not _user(portal_app, "wang.xiaoming").sys_admin


def test_group_change_keeps_individual_admins(portal_app, monkeypatch):
    """變更平台管理員群組：群組來源一律重新判斷，個別指定的平台管理員不受影響（不撤銷工作階段）；
    操作者本人是個別指定時，不必是新群組的成員。"""
    from app import db, sysconf

    member = {"li.dahua": {G1.lower()}, "chen.yi": {G1.lower()}}
    _fake_ad(monkeypatch, portal_app, member)
    with _ctx(portal_app):
        sysconf.put("platform_admin_group", [G1])
        db.session.commit()
    li, chen = P(portal_app), P(portal_app)
    li.login("li.dahua")
    chen.login("chen.yi")
    _set_flag(portal_app, "chen.yi")
    chen.page("/admin/settings/ldap")
    form = {"ldap_url": "ldaps://dc.ad.test:636", "ad_domain": "ad.test", "ldap_base_dn": "DC=ad,DC=test",
            "ldap_required_group": "", "ldap_timeout": "5", "login_suffix": "", "platform_admin_group": G2}
    r = chen.post("/admin/settings/ldap", {**form, **chen.reauth("chen.yi")})
    assert r.status_code == 302, r.get_data(as_text=True)[:500]
    with _ctx(portal_app):
        assert sysconf.get("platform_admin_group") == [G2]
    li_u, chen_u = _user(portal_app, "li.dahua"), _user(portal_app, "chen.yi")
    assert not li_u.sys_admin and not chen_u.sys_admin and chen_u.platform_admin
    assert li.c.get("/admin/settings/").status_code == 303  # 只有群組來源：撤銷
    assert chen.c.get("/admin/settings/").status_code == 200  # 個別指定：照常使用
    assert any("1 位 AD 平台管理員需重新登入" in d for _, d in _audits(portal_app, "platform_group"))
    # 頁面說明與清除群組的稽核含個別指定（不再寫「只有平台緊急帳號是平台管理員」）
    html = chen.page("/admin/settings/ldap")
    assert "空白 = 只有平台緊急帳號與個別指定的 AD 帳號是平台管理員" in html
    assert "個別指定的平台管理員不受群組變更影響，不做這項檢查" in html
    r = chen.post("/admin/settings/ldap", {**form, "platform_admin_group": "", **chen.reauth("chen.yi")})
    assert r.status_code == 302
    assert _audits(portal_app, "platform_group")[-1][1] == "清除（只有平台緊急帳號與個別指定的 AD 帳號是平台管理員）"


# ---------------------------------------------------------------- 帳號管理：設定 / 取消


def test_set_and_remove_individual_admin_flow(portal_app, ind_admin):
    from app import teams

    _enable(portal_app, *teams.PORTAL_EVENTS)
    uid = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    w = P(portal_app)
    w.login("wang.xiaoming", front=True)
    html = ind_admin.page(f"/admin/accounts/{uid}")
    assert 'id="platform"' in html and "設為平台管理員" in html and "AD 群組" in html and "唯讀" in html
    url = f"/admin/accounts/{uid}/platform-admin"
    # 沒有身分確認 / 不是本人：不變更，失敗寫稽核（密碼錯誤見 test_reauth_wrong_password_refused）
    r = ind_admin.post(url, {"on": "1"}, follow_redirects=True)
    assert "請輸入您的帳號與密碼確認設為平台管理員" in r.get_data(as_text=True)
    r = ind_admin.post(url, {"on": "1", **ind_admin.reauth("wang.xiaoming")}, follow_redirects=True)
    assert "帳號必須是目前登入的您本人" in r.get_data(as_text=True)
    assert not _user(portal_app, "wang.xiaoming").platform_admin
    assert len(_audits(portal_app, "admin_auth_fail")) == 1
    # 設定
    r = ind_admin.post(url, {"on": "1", **ind_admin.reauth("chen.yi")})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/admin/accounts/{uid}#platform")
    assert _user(portal_app, "wang.xiaoming").platform_admin
    assert _audits(portal_app, "platform_admin")[-1] == ("wang.xiaoming", "個別指定為平台管理員")
    (_, v), = _queued(portal_app, "p_platform_admin")
    assert v == {**v, "username": "wang.xiaoming", "actor": "陳一", "detail": "wang.xiaoming：個別指定為平台管理員"}
    html = ind_admin.page("/admin/accounts")
    assert _pa(html, uid) == {"checked": True, "disabled": False, "orig": "1"} and "AD 群組" not in _cell(html, uid)
    w2 = P(portal_app)
    assert w2.login("wang.xiaoming").headers["Location"].endswith("/admin/settings/")
    assert w.c.get("/").status_code == 200  # 設定（權限變大）不撤銷工作階段
    # 稽核標籤
    html = ind_admin.page("/admin/audit")
    assert "平台管理員（個別指定）" in html
    # 取消：不再是平台管理員 → 入口的工作階段（後台與一般）立即撤銷
    html = ind_admin.page(f"/admin/accounts/{uid}")
    assert "取消平台管理員" in html and "入口的工作階段立即失效" in html
    ind_admin.post(url, {"on": "0", **ind_admin.reauth("chen.yi")})
    assert not _user(portal_app, "wang.xiaoming").platform_admin
    assert _sessions(portal_app, "wang.xiaoming") == 0
    assert w2.c.get("/admin/settings/").status_code == 303 and w.c.get("/").status_code == 302
    assert _audits(portal_app, "platform_admin")[-1] == (
        "wang.xiaoming", "取消個別指定的平台管理員（不再是平台管理員，入口的工作階段已撤銷）")
    # 沒有變更
    r = ind_admin.post(url, {"on": "0", **ind_admin.reauth("chen.yi")}, follow_redirects=True)
    assert "不是個別指定的平台管理員" in r.get_data(as_text=True)
    assert len(_audits(portal_app, "platform_admin")) == 2


def test_reauth_wrong_password_refused(portal_app):
    """平台緊急帳號操作：密碼錯誤 → 不變更、寫稽核；正確 → 設定。"""
    _mk(portal_app, "platform-admin", local=True)
    uid = _mk(portal_app, "wang.xiaoming")
    b = P(portal_app)
    b.login("platform-admin", local=True)
    b.page(f"/admin/accounts/{uid}")
    r = b.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **b.reauth("platform-admin", "wrong-password")},
               follow_redirects=True)
    assert "帳號或密碼錯誤" in r.get_data(as_text=True)
    assert not _user(portal_app, "wang.xiaoming").platform_admin and _audits(portal_app, "admin_auth_fail")
    assert not _audits(portal_app, "platform_admin")
    b.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **b.reauth("platform-admin")})
    assert _user(portal_app, "wang.xiaoming").platform_admin


def test_remove_individual_keeps_group_admin(portal_app, ind_admin):
    uid = _mk(portal_app, "li.dahua", sa=True, name="李大華")
    _set_flag(portal_app, "li.dahua")
    li = P(portal_app)
    li.login("li.dahua")
    html = ind_admin.page(f"/admin/accounts/{uid}")
    assert "AD 群組、個別指定" in html and "取消個別指定後，仍因 AD 群組是平台管理員" in html
    ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "0", **ind_admin.reauth("chen.yi")})
    u = _user(portal_app, "li.dahua")
    assert not u.platform_admin and u.sys_admin
    assert li.c.get("/admin/settings/").status_code == 200  # 仍是平台管理員：不撤銷
    assert _audits(portal_app, "platform_admin")[-1][1] == "取消個別指定的平台管理員（仍是平台管理員：AD 群組）"


def test_self_removal_refused_and_self_add_allowed(portal_app, ind_admin):
    me = _user(portal_app, "chen.yi").id
    html = ind_admin.page(f"/admin/accounts/{me}")
    assert "不能取消自己的個別指定" in html and 'action="/admin/accounts/%d/platform-admin"' % me not in html
    r = ind_admin.post(f"/admin/accounts/{me}/platform-admin", {"on": "0", **ind_admin.reauth("chen.yi")},
                       follow_redirects=True)
    assert "不能取消自己的個別指定（避免把自己鎖在入口後台外面）" in r.get_data(as_text=True)
    assert _user(portal_app, "chen.yi").platform_admin and not _audits(portal_app, "platform_admin")
    # 群組成員把自己個別指定（之後不受群組變更影響）：可以
    _mk(portal_app, "li.dahua", sa=True)
    li = P(portal_app)
    li.login("li.dahua")
    uid = _user(portal_app, "li.dahua").id
    li.page(f"/admin/accounts/{uid}")
    li.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **li.reauth("li.dahua")})
    assert _user(portal_app, "li.dahua").platform_admin


def test_emergency_disabled_and_reserved_accounts_refused(portal_app, ind_admin):
    em = _mk(portal_app, "platform-admin", local=True)
    dis = _mk(portal_app, "old.user", disabled=True)
    html = ind_admin.page(f"/admin/accounts/{em}")
    assert "本機帳號一律是平台管理員" in html and f"/admin/accounts/{em}/platform-admin" not in html
    r = ind_admin.post(f"/admin/accounts/{em}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")},
                       follow_redirects=True)
    assert "是平台緊急帳號（本機帳號），一律是平台管理員" in r.get_data(as_text=True)
    assert not _user(portal_app, "platform-admin").platform_admin
    html = ind_admin.page(f"/admin/accounts/{dis}")
    assert "請先啟用帳號再設為平台管理員" in html
    r = ind_admin.post(f"/admin/accounts/{dis}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")},
                       follow_redirects=True)
    assert "已停用，請先啟用帳號再設為平台管理員" in r.get_data(as_text=True)
    assert not _user(portal_app, "old.user").platform_admin
    assert not _audits(portal_app, "platform_admin") and not _audits(portal_app, "admin_auth_fail")
    rid = _mk(portal_app, "x#y")
    assert ind_admin.post(f"/admin/accounts/{rid}/platform-admin", {"on": "1"}).status_code == 404


def test_precreated_account_can_be_designated_and_log_in(portal_app, ind_admin):
    ind_admin.page("/admin/accounts")
    r = ind_admin.post("/admin/accounts/precreate", {"username": "CORP\\Wang.XiaoMing", "display_name": "王小明"})
    uid = _user(portal_app, "wang.xiaoming").id
    assert r.headers["Location"].endswith(f"/admin/accounts/{uid}")
    html = ind_admin.page(f"/admin/accounts/{uid}")
    assert "帳號還沒登入過" in html
    ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")})
    assert _user(portal_app, "wang.xiaoming").platform_admin
    assert P(portal_app).login("wang.xiaoming").headers["Location"].endswith("/admin/settings/")


def test_non_platform_admin_cannot_designate(portal_app):
    _mk(portal_app, "fm.sa", grants={"t1": ("file_manager", True)})
    uid = _mk(portal_app, "wang.xiaoming")
    b = P(portal_app)
    b.login("fm.sa")
    b.page("/")
    assert b.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **b.reauth("fm.sa")}).status_code == 403
    assert not _user(portal_app, "wang.xiaoming").platform_admin
    anon = portal_app.test_client()
    assert anon.post(f"/admin/accounts/{uid}/platform-admin", data={"on": "1"}).status_code in (303, 400)


def test_platform_only_notice_mentions_individual_designation(portal_app):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("file_manager", True)}, name="王小明")
    _mk(portal_app, "chen.yi", name="陳一")
    _set_flag(portal_app, "chen.yi")
    b = P(portal_app)
    b.login("wang.xiaoming")
    html = b.c.get("/admin/accounts").get_data(as_text=True)
    assert "個別指定" in html and "設為平台管理員" in html and ADD_CMD in html
    assert "chen.yi" not in html and "陳一" not in html and "CN=" not in html


# ---------------------------------------------------------------- 主機指令


def test_cli_add_remove_list(portal_app):
    from app import teams
    from app.models import AuditLog

    _enable(portal_app, *teams.PORTAL_EVENTS)
    runner = portal_app.test_cli_runner()
    _mk(portal_app, "platform-admin", local=True)
    r = runner.invoke(args=["platform-admin", "list"])
    assert r.exit_code == 0 and "platform-admin\t" in r.output and "平台緊急帳號" in r.output
    assert "沒有 AD 帳號的平台管理員" in r.output and "platform-admin add <帳號>" in r.output
    # add：清理帳號（網域\、@後綴、大小寫），不存在時預先建立 AD 帳號
    r = runner.invoke(args=["platform-admin", "add", "CORP\\Wang.XiaoMing"], env={"SUDO_USER": "itadmin"})
    assert r.exit_code == 0, r.output
    assert "wang.xiaoming：個別指定為平台管理員（已預先建立 AD 帳號" in r.output
    u = _user(portal_app, "wang.xiaoming")
    assert u.platform_admin and u.role == "member" and u.kind == "ad" and not u.password_hash
    with _ctx(portal_app):
        a = AuditLog.query.filter_by(action="platform_admin").one()
        assert a.actor_id is None and a.target == "wang.xiaoming" and "主機使用者 itadmin" in a.detail
        assert AuditLog.query.filter_by(action="user_create", target="wang.xiaoming").one().actor_id is None
    (_, v), = _queued(portal_app, "p_platform_admin")
    assert v["actor"] == "主機指令（itadmin）"
    r = runner.invoke(args=["platform-admin", "add", "wang.xiaoming@corp.example.internal"])
    assert r.exit_code == 0 and "已經是個別指定的平台管理員，沒有變更" in r.output
    assert len(_audits(portal_app, "platform_admin")) == 1
    assert P(portal_app).login("wang.xiaoming").headers["Location"].endswith("/admin/settings/")
    r = runner.invoke(args=["platform-admin", "list"])
    assert "wang.xiaoming\t" in r.output and "個別指定\t正常" in r.output and "沒有 AD 帳號" not in r.output
    # 拒絕：平台緊急帳號、停用的帳號、格式不正確
    r = runner.invoke(args=["platform-admin", "add", "platform-admin"])
    assert r.exit_code != 0 and "平台緊急帳號" in r.output
    _mk(portal_app, "old.user", disabled=True)
    r = runner.invoke(args=["platform-admin", "add", "old.user"])
    assert r.exit_code != 0 and "已停用" in r.output and not _user(portal_app, "old.user").platform_admin
    r = runner.invoke(args=["platform-admin", "add", "a"])
    assert r.exit_code != 0 and "帳號名稱" in r.output and _user(portal_app, "a") is None
    # remove：只取消個別指定；仍是群組成員時說明
    _mk(portal_app, "li.dahua", sa=True)
    _set_flag(portal_app, "li.dahua")
    r = runner.invoke(args=["platform-admin", "remove", "LI.DAHUA"])
    assert r.exit_code == 0 and "li.dahua 仍是平台管理員（AD 群組）" in r.output
    assert not _user(portal_app, "li.dahua").platform_admin and _user(portal_app, "li.dahua").sys_admin
    s = P(portal_app)
    s.login("wang.xiaoming")
    r = runner.invoke(args=["platform-admin", "remove", "wang.xiaoming"])
    assert r.exit_code == 0 and "不再是平台管理員" in r.output and "仍是平台管理員" not in r.output
    assert _sessions(portal_app, "wang.xiaoming") == 0 and s.c.get("/admin/settings/").status_code == 303
    r = runner.invoke(args=["platform-admin", "remove", "wang.xiaoming"])
    assert r.exit_code == 0 and "不是個別指定的平台管理員" in r.output
    r = runner.invoke(args=["platform-admin", "remove", "no.such"])
    assert r.exit_code != 0 and "找不到帳號" in r.output
    r = runner.invoke(args=["platform-admin", "remove", "platform-admin"])
    assert r.exit_code != 0 and "平台緊急帳號" in r.output


def test_cli_refused_on_project_instance(app):
    runner = app.test_cli_runner()
    for args in (["platform-admin", "add", "wang.xiaoming"], ["platform-admin", "remove", "wang.xiaoming"],
                 ["platform-admin", "list"]):
        r = runner.invoke(args=args)
        assert r.exit_code != 0 and "只能在平台入口執行" in r.output, (args, r.output)
    with app.app_context():
        from app.models import User

        assert User.query.filter_by(username="wang.xiaoming").first() is None


# ---------------------------------------------------------------- 健康檢查


def _doctor_item(app):
    from app import doctor

    with _ctx(app):
        items = doctor.run()
    names = {(i["group"], i["name"]): i for i in items}
    assert ("平台入口", "平台管理員群組") not in names  # 併入「平台管理員」
    return names[("平台入口", "平台管理員")]


def test_doctor_platform_admin_item(portal_app):
    assert _doctor_item(portal_app)["status"] == "fail"
    _mk(portal_app, "platform-admin", local=True)
    it = _doctor_item(portal_app)
    assert it["status"] == "warn" and "只有平台緊急帳號能管理入口" in it["detail"]
    assert "平台緊急帳號 1 個；AD 群組 0 位（未設定平台管理員群組）；個別指定 0 位" in it["detail"]
    assert "sudo rallydrs portal platform-admin add <帳號>" in it["fix"] and "設為平台管理員" in it["fix"]
    _mk(portal_app, "wang.xiaoming", disabled=True)
    _set_flag(portal_app, "wang.xiaoming")  # 停用的帳號不算
    assert _doctor_item(portal_app)["status"] == "warn"
    _mk(portal_app, "chen.yi")
    _set_flag(portal_app, "chen.yi")
    _mk(portal_app, "li.dahua", sa=True)
    _set_flag(portal_app, "li.dahua")
    it = _doctor_item(portal_app)
    assert it["status"] == "ok" and "AD 群組 1 位" in it["detail"] and "個別指定 2 位" in it["detail"]


# ---------------------------------------------------------------- 審查修正（v5.5.0）


def test_enable_designated_account_requires_reauth_and_is_recorded(portal_app, ind_admin):
    """停用時保留個別指定：啟用等於恢復平台管理員，要再次確認身分、寫稽核並送 Teams（不能無聲恢復）。"""
    from app import teams

    _enable(portal_app, *teams.PORTAL_EVENTS)
    uid = _mk(portal_app, "wang.xiaoming", name="王小明", disabled=True)
    _set_flag(portal_app, "wang.xiaoming")
    html = ind_admin.page(f"/admin/accounts/{uid}")
    assert "啟用後立即恢復平台管理員" in html and "啟用帳號並恢復平台管理員" in html
    assert "帳號已停用，暫時不是平台管理員；啟用時恢復" in html
    url = f"/admin/accounts/{uid}/disable"
    r = ind_admin.post(url, {"on": "0"}, follow_redirects=True)
    assert "請輸入您的帳號與密碼確認啟用帳號（恢復平台管理員（個別指定））" in r.get_data(as_text=True)
    r = ind_admin.post(url, {"on": "0", **ind_admin.reauth("wang.xiaoming")}, follow_redirects=True)
    assert "帳號必須是目前登入的您本人" in r.get_data(as_text=True)  # 開發模式的 AD 密碼一律通過：以不是本人測失敗
    assert _user(portal_app, "wang.xiaoming").disabled_at is not None
    assert not _audits(portal_app, "user_enable") and len(_audits(portal_app, "admin_auth_fail")) == 1
    assert not (P(portal_app).login("wang.xiaoming").headers.get("Location") or "").endswith("/admin/settings/")
    ind_admin.post(url, {"on": "0", **ind_admin.reauth("chen.yi")})
    assert _user(portal_app, "wang.xiaoming").disabled_at is None
    assert _audits(portal_app, "user_enable") == [("wang.xiaoming", "啟用帳號；恢復平台管理員（個別指定）")]
    (_, v), = _queued(portal_app, "p_platform_admin")
    assert v["detail"] == "wang.xiaoming：啟用帳號，恢復平台管理員（個別指定）" and v["actor"] == "陳一"
    assert P(portal_app).login("wang.xiaoming").headers["Location"].endswith("/admin/settings/")
    # 停用（不需要確認身分）：稽核註明保留、送 Teams
    ind_admin.page(f"/admin/accounts/{uid}")
    ind_admin.post(url, {"on": "1"})
    assert _user(portal_app, "wang.xiaoming").disabled_at is not None
    assert _audits(portal_app, "user_disable")[-1][1].endswith("；個別指定的平台管理員保留，啟用時恢復")
    assert len(_queued(portal_app, "p_platform_admin")) == 2
    # 不是個別指定的帳號：啟用不需要確認身分，也不送平台管理員變更
    oid = _mk(portal_app, "old.user", disabled=True)
    ind_admin.page(f"/admin/accounts/{oid}")
    ind_admin.post(f"/admin/accounts/{oid}/disable", {"on": "0"})
    assert _user(portal_app, "old.user").disabled_at is None
    assert _audits(portal_app, "user_enable")[-1] == ("old.user", "啟用帳號")
    assert len(_queued(portal_app, "p_platform_admin")) == 2


def test_stale_flag_on_local_rows_cleared_and_removable(portal_app):
    """create-admin 把預先建立、個別指定過的 AD 帳號改成平台緊急帳號時清除旗標；停用平台緊急帳號時清除；
    已有旗標的帳號（例如舊資料）一律可以取消，取消時不撤銷平台緊急帳號的工作階段；改名（#）的資料列不是平台管理員。"""
    from app import db
    from app.models import User

    runner = portal_app.test_cli_runner()
    assert runner.invoke(args=["platform-admin", "add", "zhang.san"]).exit_code == 0
    r = runner.invoke(args=["create-admin", "--username", "zhang.san"], env={"DR_ADMIN_PASSWORD": "x" * 16})
    assert r.exit_code == 0, r.output
    u = _user(portal_app, "zhang.san")
    assert u.password_hash and u.kind == "local" and not u.platform_admin
    assert "原本個別指定為平台管理員，已清除" in _audits(portal_app, "set_admin")[-1][1]
    # 舊資料：平台緊急帳號帶著旗標 → 可以取消，工作階段保留，說明仍是平台管理員
    _mk(portal_app, "platform-admin", local=True)
    _set_flag(portal_app, "platform-admin")
    em = P(portal_app)
    assert em.login("platform-admin", local=True).headers["Location"].endswith("/admin/settings/")
    r = runner.invoke(args=["platform-admin", "remove", "platform-admin"])
    assert r.exit_code == 0 and "仍是平台管理員：平台緊急帳號" in r.output, r.output
    assert not _user(portal_app, "platform-admin").platform_admin
    assert _sessions(portal_app, "platform-admin") == 1 and em.c.get("/admin/settings/").status_code == 200
    r = runner.invoke(args=["platform-admin", "add", "platform-admin"])
    assert r.exit_code != 0 and "是平台緊急帳號（本機帳號）" in r.output
    # 停用平台緊急帳號：清除旗標
    _set_flag(portal_app, "zhang.san")
    zid = _user(portal_app, "zhang.san").id
    em.page("/admin/accounts")
    em.post(f"/admin/settings/local/{zid}/disable", em.reauth("platform-admin"))
    with _ctx(portal_app):
        gone = User.query.filter(User.username.like("zhang.san#%")).one()
        assert not gone.password_hash and not gone.platform_admin and not gone.is_admin
        # 改名的資料列即使殘留旗標也不是平台管理員
        gone.platform_admin = True
        db.session.commit()
        assert not gone.is_admin
    # 沒有密碼的 admin 列（入口名單或救援帳號）：說明是保留的帳號，不是「平台緊急帳號一律是平台管理員」
    _mk(portal_app, "rowadmin", role="admin")
    r = runner.invoke(args=["platform-admin", "add", "rowadmin"])
    assert r.exit_code != 0 and "rowadmin 是保留的帳號，不能設定平台管理員" in r.output
    assert "一律是平台管理員" not in r.output


def test_disabled_local_account_page_and_list_wording(portal_app, ind_admin):
    lid = _mk(portal_app, "old-admin", local=True, disabled=True)
    html = ind_admin.page(f"/admin/accounts/{lid}")
    assert "是，但已停用（不是平台管理員）" in html and "本機帳號一律是平台管理員" not in html
    r = ind_admin.post(f"/admin/accounts/{lid}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")},
                       follow_redirects=True)
    assert "old-admin 是已停用的本機帳號，不能設定平台管理員" in r.get_data(as_text=True)
    _mk(portal_app, "wang.xiaoming", disabled=True)
    _set_flag(portal_app, "wang.xiaoming")
    out = portal_app.test_cli_runner().invoke(args=["platform-admin", "list"]).output
    assert "個別指定（已停用）\t已停用" in out and "停用中" not in out


def test_platform_admin_form_value_and_self_noop(portal_app, ind_admin):
    uid = _mk(portal_app, "wang.xiaoming")
    ind_admin.page(f"/admin/accounts/{uid}")
    for data in ({}, {"on": ""}, {"on": "yes"}):
        r = ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {**data, **ind_admin.reauth("chen.yi")})
        assert r.status_code == 400, data
    assert not _audits(portal_app, "platform_admin")
    # 只是群組成員、取消自己的個別指定：說明「不是個別指定」，不是防自鎖訊息
    _mk(portal_app, "li.dahua", sa=True)
    li = P(portal_app)
    li.login("li.dahua")
    me = _user(portal_app, "li.dahua").id
    li.page(f"/admin/accounts/{me}")
    html = li.post(f"/admin/accounts/{me}/platform-admin", {"on": "0"}, follow_redirects=True).get_data(as_text=True)
    assert "不是個別指定的平台管理員" in html and "不能取消自己的個別指定" not in html


def test_doctor_and_list_without_emergency_account(portal_app):
    """沒有平台緊急帳號、群組成員還沒登入過：不說「只有平台緊急帳號能管理入口」。"""
    from app import db, sysconf

    with _ctx(portal_app):
        sysconf.put("platform_admin_group", [G1])
        db.session.commit()
    it = _doctor_item(portal_app)
    assert it["status"] == "warn" and "目前沒有可用的平台管理員" in it["detail"]
    assert "只有平台緊急帳號" not in it["detail"] and "以平台緊急帳號登入" not in it["fix"]
    assert "sudo rallydrs portal platform-admin add <帳號>" in it["fix"]
    out = portal_app.test_cli_runner().invoke(args=["platform-admin", "list"]).output
    assert "目前沒有可用的平台管理員" in out and "只有平台緊急帳號" not in out
    assert "create-admin" in out


def test_host_script_sql_counts_individual_admins(portal_app, tmp_path):
    """rallydrs.sh 的 portal-enable 檢查與 portal install 摘要的 SQL，對入口資料庫實際執行。"""
    import subprocess
    from pathlib import Path

    from sqlalchemy import text

    from app import db

    script = Path(__file__).resolve().parent.parent / "scripts" / "rallydrs.sh"
    (tmp_path / "etc" / "rallydrs").mkdir(parents=True)

    def sqls(call):
        body = f'source "{script}"; portal_db_q() {{ printf "%s\\0" "$1" >&2; }}; {call}'
        p = subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=60,
                           env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(tmp_path)})
        return [q for q in p.stderr.split("\0") if q.startswith("SELECT")]

    enable_sql = sqls("portal_platform_admins")[0]
    note_sql = sqls("portal_no_group_note")[0]

    def count(sql):
        with _ctx(portal_app):
            return db.session.execute(text(sql)).scalar()

    assert count(enable_sql) == 0 and count(note_sql) == 0
    _mk(portal_app, "ind.only")
    _set_flag(portal_app, "ind.only")
    assert count(enable_sql) == 1 and count(note_sql) == 1
    # 不算：沒有密碼的 admin 列、停用、改名（#）
    _mk(portal_app, "rowadmin", role="admin")
    _mk(portal_app, "ind.disabled", disabled=True)
    _set_flag(portal_app, "ind.disabled")
    _mk(portal_app, "x#1")
    _set_flag(portal_app, "x#1")
    assert count(enable_sql) == 1 and count(note_sql) == 1
    _mk(portal_app, "platform-admin", local=True)
    _mk(portal_app, "grp.only", sa=True)
    assert count(enable_sql) == 3 and count(note_sql) == 1


def test_cli_add_precreate_race_is_a_clear_error(portal_app, monkeypatch):
    """另一個操作在查詢之後、建立之前建立了同名帳號：說明重跑，不印出 IntegrityError 的追蹤訊息。"""
    from app.models import User

    _mk(portal_app, "wang.xiaoming")

    class _Gone:
        def filter_by(self, **kw):
            return self

        def first(self):
            return None

    with _ctx(portal_app):
        monkeypatch.setattr(User, "query", _Gone())
        r = portal_app.test_cli_runner().invoke(args=["platform-admin", "add", "wang.xiaoming"])
        monkeypatch.undo()
    assert r.exit_code == 1 and "剛由另一個操作建立，沒有變更；請重跑同一個指令" in r.output, r.output
    assert "Traceback" not in r.output and not _user(portal_app, "wang.xiaoming").platform_admin
    r = portal_app.test_cli_runner().invoke(args=["platform-admin", "add", "wang.xiaoming"])
    assert r.exit_code == 0 and _user(portal_app, "wang.xiaoming").platform_admin


# ---------------------------------------------------------------- v5.6.0 帳號管理清單的「平台管理員」欄、身分互不衝突


def _cell(html, uid, col="platform"):
    m = re.search(r'id="c-%d-%s"[^>]*>(.*?)</td>' % (uid, col), html, re.S)
    assert m, (uid, col)
    return m.group(1)


def _box(cell, name):
    """清單中一個勾選框的狀態：{checked, disabled, orig（隱藏的原始值；沒有 = 不送出、不能變更）}；沒有勾選框時 None。"""
    m = re.search(r'<input type="checkbox" name="%s"([^>]*)>' % re.escape(name), cell, re.S)
    if not m:
        return None
    o = re.search(r'name="orig_%s" value="([01])"' % re.escape(name), cell)
    return {"checked": " checked" in m.group(1), "disabled": " disabled" in m.group(1), "orig": o.group(1) if o else None}


def _pa(html, uid):
    return _box(_cell(html, uid), f"pa-{uid}")


def _sa(html, uid, code):
    return _box(_cell(html, uid, code), f"sa-{uid}-{code}")


def test_list_platform_column_per_account_type(portal_app, ind_admin):
    em = _mk(portal_app, "platform-admin", local=True)
    grp = _mk(portal_app, "grp.only", sa=True)
    both = _mk(portal_app, "both", sa=True)
    _set_flag(portal_app, "both")
    me = _user(portal_app, "chen.yi").id
    member = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    nobody = _mk(portal_app, "nobody")
    dis = _mk(portal_app, "ind.disabled", disabled=True)
    _set_flag(portal_app, "ind.disabled")
    dis2 = _mk(portal_app, "old.user", disabled=True, grants={"t1": ("viewer", False)})
    reserved = _mk(portal_app, "rowadmin", role="admin")
    ind_admin.page("/admin/accounts")
    ind_admin.post("/admin/accounts/precreate", {"username": "li.dahua", "display_name": "李大華"})
    pre = _user(portal_app, "li.dahua").id
    html = ind_admin.page("/admin/accounts")
    # 平台緊急帳號：純文字，沒有勾選框
    c = _cell(html, em)
    assert "平台緊急帳號" in c and "href" not in c and "<input" not in c
    # 停用的帳號、保留的 admin 列：唯讀，沒有連結、沒有勾選框
    c = _cell(html, dis)
    assert "個別指定（已停用）" in c and "href" not in c and "<input" not in c
    for uid in (dis2, reserved):
        c = _cell(html, uid)
        assert "—" in c and "href" not in c and "<input" not in c, uid
    # AD 帳號：「平台管理員」勾選框是個別指定；AD 群組的成員另外標示「AD 群組」（群組在 AD 驗證設定，這裡不能變更）
    assert _pa(html, grp) == {"checked": False, "disabled": False, "orig": "0"} and "AD 群組" in _cell(html, grp)
    assert _pa(html, both) == {"checked": True, "disabled": False, "orig": "1"} and "AD 群組" in _cell(html, both)
    assert _pa(html, me) == {"checked": True, "disabled": True, "orig": None}  # 自己：不能取消（不送出）
    # 不能取消的原因直接顯示（停用的勾選框鍵盤與觸控都點不到，title 看不到），用詞與帳號頁相同（個別指定）
    assert "不能取消自己的個別指定" in _cell(html, me) and f'aria-describedby="self-{me}"' in _cell(html, me)
    assert f'<span class="self-note" id="self-{me}"' in _cell(html, me) and "自己，不能取消" in _cell(html, me)
    # 勾選框只代表個別指定：標示「個別指定」；AD 群組的成員另外標示，確認視窗據此說明取消後仍是平台管理員
    assert "> 個別指定</label>" in _cell(html, grp) and 'data-group="1"' in _cell(html, grp)
    assert 'data-group="1"' not in _cell(html, member)
    # 其他 AD 帳號（有專案權限、沒有任何專案權限 = 等待開通、預先建立還沒登入過）：可以勾選
    for uid in (member, nobody, pre):
        c = _cell(html, uid)
        assert _pa(html, uid) == {"checked": False, "disabled": False, "orig": "0"} and "AD 群組" not in c, uid
    # 清單不再連到帳號頁的設定（v5.6.0 的「指派…」連結改成勾選）
    lst = html.split('id="accounts-list"')[1].split("</form>")[0]
    assert "指派平台管理員" not in lst and "指派系統管理員" not in lst and "open=" not in lst
    assert "data-autosubmit" not in lst and "/admin/accounts/grant" not in html
    # 一線使用者不能擔任系統管理員：勾選框停用
    assert _sa(html, member, "t1") == {"checked": False, "disabled": True, "orig": "0"}
    # 說明文字
    assert "帳號的權限統一由平台管理員在這裡管理" in html and "互相獨立、不會衝突" in html
    assert "身分互不衝突" in html and "之後新增的專案" in html and "<summary>權限規則</summary>" in html


def test_list_checkbox_and_account_page_open_section(portal_app, ind_admin):
    """清單用勾選；帳號頁的 ?open=platform / ?open=p-<專案>（伺服器端展開設定表單）仍可使用。"""
    uid = _mk(portal_app, "wang.xiaoming", name="王小明")  # 沒有任何專案權限
    html = ind_admin.page("/admin/accounts")
    assert _pa(html, uid)["orig"] == "0"
    html = ind_admin.page(f"/admin/accounts/{uid}?open=platform")
    m = re.search(r'<details([^>]*)><summary>設為平台管理員</summary>\s*<form method="post" action="([^"]+)"', html)
    assert m and m.group(1).strip() == "open" and m.group(2) == f"/admin/accounts/{uid}/platform-admin"
    assert "沒有專案權限的帳號也可以指派" in html
    # 一般開啟帳號頁、不認得的值：維持收合
    for url in (f"/admin/accounts/{uid}", f"/admin/accounts/{uid}?open=bogus"):
        m = re.search(r'<details([^>]*)><summary>設為平台管理員</summary>', ind_admin.page(url))
        assert m and m.group(1).strip() == "", url
    ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")})
    assert _user(portal_app, "wang.xiaoming").platform_admin
    html = ind_admin.page("/admin/accounts")
    assert _pa(html, uid) == {"checked": True, "disabled": False, "orig": "1"}
    html = ind_admin.page(f"/admin/accounts/{uid}?open=platform")
    assert re.search(r'<details open><summary>取消平台管理員（個別指定）</summary>', html)
    # 專案的系統管理員：清單的勾選與帳號頁的表單
    sid = _mk(portal_app, "li.dahua", grants={"t1": ("file_manager", True), "t2": ("second_line", False)})
    html = ind_admin.page("/admin/accounts")
    assert _sa(html, sid, "t1") == {"checked": True, "disabled": False, "orig": "1"}
    assert _sa(html, sid, "t2") == {"checked": False, "disabled": False, "orig": "0"}
    html = ind_admin.page(f"/admin/accounts/{sid}?open=p-t2")
    assert re.search(r'<details open><summary>指派系統管理員</summary>', html)
    assert re.search(r'<details ><summary>✔ 系統管理員（移除）</summary>', html)


def test_list_platform_filter(portal_app, ind_admin):
    em = _mk(portal_app, "platform-admin", local=True)
    grp = _mk(portal_app, "grp.only", sa=True, grants={"t1": ("viewer", False)})
    me = _user(portal_app, "chen.yi").id
    member = _mk(portal_app, "wang.xiaoming", grants={"t1": ("viewer", False)})
    nobody = _mk(portal_app, "nobody")
    dis = _mk(portal_app, "ind.disabled", disabled=True)
    _set_flag(portal_app, "ind.disabled")
    html = ind_admin.page("/admin/accounts?platform=1")
    assert 'name="platform" value="1" checked' in html
    shown = {int(x) for x in re.findall(r'id="c-(\d+)-platform"', html)}
    assert shown == {em, grp, me}
    assert member not in shown and nobody not in shown and dis not in shown
    # 與其他篩選同時使用
    html = ind_admin.page("/admin/accounts?platform=1&project=t1&role=viewer")
    assert {int(x) for x in re.findall(r'id="c-(\d+)-platform"', html)} == {grp}
    html = ind_admin.page("/admin/accounts?platform=1&role=admin")
    assert {int(x) for x in re.findall(r'id="c-(\d+)-platform"', html)} == {em}
    html = ind_admin.page("/admin/accounts")
    assert 'name="platform" value="1" >' in html
    assert {em, grp, me, member, nobody} <= {int(x) for x in re.findall(r'id="c-(\d+)-platform"', html)}


def test_platform_admin_and_project_roles_coexist(portal_app, ind_admin):
    """同一個帳號同時是平台管理員、t1 的系統管理員、t2 的其他角色：清單與帳號頁同時顯示，互不影響。"""
    uid = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("file_manager", True), "t2": ("viewer", False)})
    _set_flag(portal_app, "wang.xiaoming")
    html = ind_admin.page("/admin/accounts")
    assert _pa(html, uid) == {"checked": True, "disabled": False, "orig": "1"}
    t1 = _cell(html, uid, "t1")
    assert re.search(r'<option value="file_manager" selected>', t1) and _sa(html, uid, "t1")["checked"]
    t2 = _cell(html, uid, "t2")
    assert re.search(r'<option value="viewer" selected>', t2)
    assert _sa(html, uid, "t2") == {"checked": False, "disabled": True, "orig": "0"}
    row = html.split(f'id="c-{uid}-platform"')[1].split("</tr>")[0]
    assert "正常" in row and "等待開通" not in row
    html = ind_admin.page(f"/admin/accounts/{uid}")
    assert "<tr><th>目前</th><td>個別指定</td></tr>" in html
    assert "✔ 系統管理員（移除）" in html and 'value="viewer" selected' in html
    gid = _mk(portal_app, "grp.both", sa=True, grants={"t2": ("second_line", True)})  # AD 群組 + t2 系統管理員
    html = ind_admin.page("/admin/accounts")
    assert ">AD 群組<" in _cell(html, gid) and _sa(html, gid, "t2")["checked"]
    assert re.search(r'<option value="" selected>無權限</option>', _cell(html, gid, "t1"))


def test_platform_admin_without_project_role_is_not_pending_but_has_no_project_access(portal_app, ind_admin):
    from app.portal import grants, registry

    uid = _mk(portal_app, "wang.xiaoming")
    nobody = _mk(portal_app, "nobody")
    _set_flag(portal_app, "wang.xiaoming")
    html = ind_admin.page("/admin/accounts")
    pend = html.split('id="pending"')[1].split("</div>")[0]
    assert "nobody" in pend and "wang.xiaoming" not in pend  # 等待開通：只列還沒有任何身分的帳號
    for code in ("t1", "t2"):
        assert re.search(r'<option value="" selected>無權限</option>', _cell(html, uid, code)), code
        assert _sa(html, uid, code) == {"checked": False, "disabled": True, "orig": "0"}, code
    row = html.split(f'id="c-{uid}-platform"')[1].split("</tr>")[0]
    assert "等待開通" not in row and "正常" in row
    assert "等待開通" in html.split(f'id="c-{nobody}-platform"')[1].split("</tr>")[0]
    with _ctx(portal_app):
        from app import db
        from app.models import User

        u = db.session.get(User, uid)
        assert all(grants.entry_for(u, p) is None for p in registry.projects())  # 平台管理員不給專案權限


def test_platform_admin_and_grants_do_not_change_each_other(portal_app, ind_admin):
    """指派 / 取消平台管理員不改變 portal_grant（列、gver、名單版本）；設定專案的角色與系統管理員不需要也不改變平台管理員。"""
    uid = _mk(portal_app, "wang.xiaoming", grants={"t1": ("file_manager", True), "t2": ("viewer", False)})
    before = {c: _grant(portal_app, uid, c) for c in ("t1", "t2")}
    revs = {c: _rev(portal_app, c) for c in ("t1", "t2")}
    ind_admin.page(f"/admin/accounts/{uid}?open=platform")
    ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")})
    assert _user(portal_app, "wang.xiaoming").platform_admin
    assert {c: _grant(portal_app, uid, c) for c in ("t1", "t2")} == before
    assert {c: _rev(portal_app, c) for c in ("t1", "t2")} == revs
    assert not _audits(portal_app, "grant_set")
    # 專案權限：改角色、指派 / 移除系統管理員、移除權限 → 平台管理員不變
    ind_admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t2", "role": "second_line"})
    ind_admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t2", "role": "second_line", "sa": "1",
                                             **ind_admin.reauth("chen.yi")})
    assert _grant(portal_app, uid, "t2")[:2] == ("second_line", True)
    ind_admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "file_manager", "sa": "0",
                                             "confirm_no_sa": "1", **ind_admin.reauth("chen.yi")})
    ind_admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": ""})
    assert _grant(portal_app, uid, "t1") is None
    u = _user(portal_app, "wang.xiaoming")
    assert u.platform_admin and not u.sys_admin and u.role == "member"
    assert len(_audits(portal_app, "platform_admin")) == 1
    # 取消平台管理員：專案權限不變
    after = {c: _grant(portal_app, uid, c) for c in ("t1", "t2")}
    revs = {c: _rev(portal_app, c) for c in ("t1", "t2")}
    ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "0", **ind_admin.reauth("chen.yi")})
    assert not _user(portal_app, "wang.xiaoming").platform_admin
    assert {c: _grant(portal_app, uid, c) for c in ("t1", "t2")} == after
    assert {c: _rev(portal_app, c) for c in ("t1", "t2")} == revs
    # 不是平台管理員的帳號也可以是專案的系統管理員（不需要平台管理員）
    oid = _mk(portal_app, "li.dahua", grants={"t1": ("second_line", False)})
    ind_admin.post("/admin/accounts/grant", {"user_id": oid, "project": "t1", "role": "second_line", "sa": "1",
                                             **ind_admin.reauth("chen.yi")})
    assert _grant(portal_app, oid, "t1")[:2] == ("second_line", True)
    o = _user(portal_app, "li.dahua")
    assert not o.platform_admin and not o.sys_admin


def test_failed_change_keeps_form_open(portal_app, ind_admin):
    """從清單的連結開啟的設定表單：失敗（身分確認錯誤、防自鎖、規則不允許）回到帳號頁時表單保持展開；成功時收合。"""
    uid = _mk(portal_app, "wang.xiaoming", grants={"t1": ("file_manager", False), "t2": ("viewer", False)})
    me = _user(portal_app, "chen.yi").id
    plat = f"/admin/accounts/{uid}?open=platform#platform"
    ind_admin.page(f"/admin/accounts/{uid}?open=platform")
    # 平台管理員：身分確認失敗（dev 登入接受任何密碼，用「不是本人」）→ 展開；成功 → 收合
    r = ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **ind_admin.reauth("li.dahua")})
    assert r.status_code == 302 and r.headers["Location"].endswith(plat), r.headers["Location"]
    html = ind_admin.page(f"/admin/accounts/{uid}?open=platform")
    assert "帳號必須是目前登入的您本人" in html and re.search(r'<details open><summary>設為平台管理員</summary>', html)
    assert not _user(portal_app, "wang.xiaoming").platform_admin
    r = ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")})
    assert r.headers["Location"].endswith(f"/admin/accounts/{uid}#platform") and "open=" not in r.headers["Location"]
    assert _user(portal_app, "wang.xiaoming").platform_admin
    # 沒有變更：收合；取消自己的個別指定（防自鎖）：展開
    r = ind_admin.post(f"/admin/accounts/{uid}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")})
    assert "open=" not in r.headers["Location"]
    r = ind_admin.post(f"/admin/accounts/{me}/platform-admin", {"on": "0", **ind_admin.reauth("chen.yi")})
    assert r.headers["Location"].endswith(f"/admin/accounts/{me}?open=platform#platform")
    assert _user(portal_app, "chen.yi").platform_admin
    # 規則不允許（停用的帳號）：展開
    dis = _mk(portal_app, "old.user", disabled=True)
    r = ind_admin.post(f"/admin/accounts/{dis}/platform-admin", {"on": "1", **ind_admin.reauth("chen.yi")})
    assert r.headers["Location"].endswith(f"/admin/accounts/{dis}?open=platform#platform")
    assert not _user(portal_app, "old.user").platform_admin
    # 專案的系統管理員（帳號頁表單）：身分確認失敗、沒有身分確認、最後一位未勾選確認 → 展開那個專案；成功 → 收合
    p1 = f"/admin/accounts/{uid}?open=p-t1#p-t1"
    form = {"user_id": uid, "project": "t1", "role": "file_manager", "sa": "1",
            "back": f"/admin/accounts/{uid}"}
    r = ind_admin.post("/admin/accounts/grant", {**form, **ind_admin.reauth("li.dahua")})
    assert r.headers["Location"].endswith(p1), r.headers["Location"]
    assert re.search(r'<details open><summary>指派系統管理員</summary>', ind_admin.page(f"/admin/accounts/{uid}?open=p-t1"))
    r = ind_admin.post("/admin/accounts/grant", form)
    assert r.headers["Location"].endswith(p1)
    assert _grant(portal_app, uid, "t1")[:2] == ("file_manager", False)
    r = ind_admin.post("/admin/accounts/grant", {**form, **ind_admin.reauth("chen.yi")})
    assert r.headers["Location"].endswith(f"/admin/accounts/{uid}#p-t1") and "open=" not in r.headers["Location"]
    assert _grant(portal_app, uid, "t1")[:2] == ("file_manager", True)
    r = ind_admin.post("/admin/accounts/grant", {**form, "sa": "0", **ind_admin.reauth("chen.yi")})
    assert r.headers["Location"].endswith(p1)  # 最後一位系統管理員：要勾選確認
    assert _grant(portal_app, uid, "t1")[:2] == ("file_manager", True)
    # 規則不允許（專案沒有這個角色）：帳號頁展開；清單表格（沒有 sa）維持回到清單
    r = ind_admin.post("/admin/accounts/grant", {**form, "project": "t2", "role": "bogus",
                                                 **ind_admin.reauth("chen.yi")})
    assert r.headers["Location"].endswith(f"/admin/accounts/{uid}?open=p-t2#p-t2"), r.headers["Location"]
    assert _grant(portal_app, uid, "t2")[:2] == ("viewer", False)
    r = ind_admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t2", "role": "bogus"})
    assert "open=" not in r.headers["Location"] and r.headers["Location"].endswith("/admin/accounts#p-t2")


def test_platform_filter_matches_column_for_legacy_rows(portal_app, ind_admin):
    """舊版留下的保留 admin 列（沒有密碼）殘留 platform_admin：欄位唯讀「—」，篩選也不列入（與 platform-admin list 相同）。"""
    reserved = _mk(portal_app, "rowadmin", role="admin")
    _set_flag(portal_app, "rowadmin")
    me = _user(portal_app, "chen.yi").id
    html = ind_admin.page("/admin/accounts")
    c = _cell(html, reserved)
    assert "—" in c and "href" not in c and "<input" not in c
    shown = {int(x) for x in re.findall(r'id="c-(\d+)-platform"', ind_admin.page("/admin/accounts?platform=1"))}
    assert me in shown and reserved not in shown
    with _ctx(portal_app):
        from app.portal import grants

        assert "rowadmin" not in {u.username for u, _ in grants.platform_admins()}


def test_list_disabled_group_admin_note(portal_app, ind_admin):
    """停用的 AD 群組成員：唯讀「AD 群組（已停用）」；兩種來源都有時顯示個別指定（啟用時恢復的那個）。"""
    grp = _mk(portal_app, "grp.disabled", sa=True, disabled=True)
    both = _mk(portal_app, "both.disabled", sa=True, disabled=True)
    _set_flag(portal_app, "both.disabled")
    html = ind_admin.page("/admin/accounts")
    c = _cell(html, grp)
    assert "AD 群組（已停用）" in c and "href" not in c and "個別指定" not in c and "<input" not in c
    c = _cell(html, both)
    assert "個別指定（已停用）" in c and "href" not in c and "<input" not in c
    shown = {int(x) for x in re.findall(r'id="c-(\d+)-platform"', ind_admin.page("/admin/accounts?platform=1"))}
    assert grp not in shown and both not in shown
