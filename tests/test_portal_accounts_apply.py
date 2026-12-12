"""v5.7.0 帳號管理清單一次套用（POST /admin/accounts/apply）。

清單每一格帶原始值（orig_*）與新值：角色是下拉選單，各專案的系統管理員與個別指定的平台管理員是勾選。伺服器只處理有變的格子，
先確認資料庫仍是原始值（否則整批拒絕），再用與單筆相同的規則檢查；全部通過才套用（全有或全無）。
有平台管理員或系統管理員的變更時需要再次確認身分；移除入口登入專案的最後一位系統管理員要勾選確認。
這裡的表單由測試從畫面解析（等於沒有腳本的瀏覽器送出全部欄位），再改幾格送出。
"""

import re
from html.parser import HTMLParser

import pytest

from test_portal_app import P, _audits, _ctx, _enable, _grant, _mk, _queued, _rev, _user

APPLY = "/admin/accounts/apply"


class _FormParser(HTMLParser):
    """解析 <form id="accounts-list"> 送出的欄位（沒有腳本的瀏覽器：停用的欄位不送、未勾選的勾選框不送）。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inside = False
        self.fields = {}
        self.select = None
        self.options = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form" and a.get("id") == "accounts-list":
            self.inside = True
            return
        if not self.inside:
            return
        if tag == "input" and "name" in a and "disabled" not in a:
            if a.get("type") == "checkbox":
                if "checked" in a:
                    self.fields[a["name"]] = a.get("value", "on")
            else:
                self.fields[a["name"]] = a.get("value", "")
        elif tag == "select" and "disabled" not in a:
            self.select, self.options = a["name"], []
        elif tag == "option" and self.select:
            self.options.append((a.get("value", ""), "selected" in a))

    def handle_endtag(self, tag):
        if tag == "form" and self.inside:
            self.inside = False
        elif tag == "select" and self.select:
            chosen = [v for v, sel in self.options if sel] or [self.options[0][0]]
            self.fields[self.select] = chosen[0]
            self.select = None


def _form(b, url="/admin/accounts"):
    p = _FormParser()
    p.feed(b.page(url))
    assert "csrf_token" in p.fields and "back" in p.fields
    return p.fields


def _flashes(b, url="/admin/accounts"):
    return re.findall(r'<div class="flash (\w+)">(.*?)</div>', b.page(url), re.S)


@pytest.fixture
def em(portal_app):
    """平台緊急帳號（本機密碼，身分確認會檢查密碼），以後台身分登入。"""
    _mk(portal_app, "platform-admin", local=True)
    b = P(portal_app)
    b.login("platform-admin", local=True)
    return b


@pytest.fixture
def ind_admin(portal_app):
    from test_portal_platform_admin import _set_flag

    _mk(portal_app, "chen.yi", name="陳一")
    _set_flag(portal_app, "chen.yi")
    b = P(portal_app)
    assert b.login("chen.yi").headers["Location"].endswith("/admin/settings/")
    return b


# ---------------------------------------------------------------- 畫面


def test_list_renders_batch_form(portal_app, em):
    wang = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("second_line", True)})
    html = em.page("/admin/accounts")
    lst = html.split('id="accounts-list"')[1].split("</form>")[0]
    assert 'action="/admin/accounts/apply"' in html and "data-accounts-form" in html
    assert f'name="orig_role-{wang}-t1" value="second_line"' in lst and f'name="orig_sa-{wang}-t1" value="1"' in lst
    assert f'name="role-{wang}-t1" data-orig="second_line"' in lst and f'name="orig_pa-{wang}" value="0"' in lst
    assert 'data-eligible="file_manager second_line"' in lst and 'data-sa-total="1"' in lst
    assert "data-autosubmit" not in lst and "指派平台管理員" not in lst and "/admin/accounts/grant" not in html
    # 套用列：套用、還原、計數；確認視窗；沒有腳本時的身分確認欄位
    assert "套用變更</button>" in lst and "還原</button>" in lst and "data-apply-count" in lst
    assert "<dialog" in lst and "確認套用變更" in lst and "我了解 專案T1 將沒有系統管理員" in lst
    assert '<noscript><div class="apply-auth">' in lst and 'name="auth_password"' in lst.split("<noscript>")[1]
    # 腳本在外部檔案（CSP 不允許行內 script），網址帶版本參數
    assert 'src="/static/accounts.js?v=' in html and "<script>" not in html and "onclick" not in html
    assert 'class="portal wide-page"' in html
    # 名稱與 Email 同一欄、狀態是標籤
    assert "名稱 / Email" in html and '<span class="sev sev-ok">正常</span>' in lst


def test_no_changes_and_restore_flag(portal_app, em):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    data = _form(em)
    r = em.post(APPLY, data)
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/accounts")
    assert ("message", "沒有變更。") in _flashes(em)
    assert not _audits(portal_app, "grant_set")
    assert "data-restore" not in em.page("/admin/accounts")


# ---------------------------------------------------------------- 只改角色：不需要身分確認


def test_role_only_batch_needs_no_password(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    b = _mk(portal_app, "li.dahua", name="李大華")
    untouched = _mk(portal_app, "zhang.san", grants={"t1": ("viewer", False), "t2": ("viewer", False)})
    kept = _grant(portal_app, untouched, "t1"), _grant(portal_app, untouched, "t2")
    revs = _rev(portal_app, "t1"), _rev(portal_app, "t2")
    data = _form(em)
    data.update({f"role-{a}-t1": "second_line", f"role-{b}-t1": "first_line", f"role-{b}-t2": "viewer"})
    r = em.post(APPLY, data)
    assert r.headers["Location"].endswith("/admin/accounts")
    assert _grant(portal_app, a, "t1") == ("second_line", False, 2)
    assert _grant(portal_app, b, "t1") == ("first_line", False, 1) and _grant(portal_app, b, "t2")[0] == "viewer"
    assert (_grant(portal_app, untouched, "t1"), _grant(portal_app, untouched, "t2")) == kept  # 沒變的格子不重寫
    assert (_rev(portal_app, "t1"), _rev(portal_app, "t2")) == (revs[0] + 2, revs[1] + 1)
    texts = _audits(portal_app, "grant_set")
    assert sorted(texts) == sorted([("wang.xiaoming", "專案T1：一線使用者 → 二線管理員"),
                                    ("li.dahua", "專案T1：新增權限（一線使用者）"),
                                    ("li.dahua", "專案T2：新增權限（檢視者（只能下載已結案 PDF））")])
    assert ("success", "已套用 3 項變更。") in _flashes(em)
    assert not _audits(portal_app, "admin_auth_fail")
    # 移除權限（選「無權限」）
    data = _form(em)
    data[f"role-{b}-t2"] = ""
    em.post(APPLY, data)
    assert _grant(portal_app, b, "t2") is None and _audits(portal_app, "grant_set")[-1] == ("li.dahua", "專案T2：移除權限")


# ---------------------------------------------------------------- 管理員變更：身分確認、全有或全無


def test_admin_changes_need_reauth_and_apply_all(portal_app, em):
    from app import teams

    _enable(portal_app, *teams.PORTAL_EVENTS)
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    c = _mk(portal_app, "li.dahua", name="李大華", grants={"t1": ("second_line", False)})
    d = _mk(portal_app, "zhang.san", name="張三")
    data = _form(em)
    assert f"sa-{c}-t1" not in data and f"pa-{d}" not in data  # 未勾選
    data.update({f"role-{a}-t1": "second_line", f"sa-{c}-t1": "1", f"pa-{d}": "1"})

    def unchanged():
        assert _grant(portal_app, a, "t1")[0] == "first_line" and not _grant(portal_app, c, "t1")[1]
        assert not _user(portal_app, "zhang.san").platform_admin
        assert not _audits(portal_app, "grant_set") and not _audits(portal_app, "platform_admin")

    # 沒有身分確認：全部不套用（連只改角色的那一格也不套用）
    em.post(APPLY, data)
    unchanged()
    (cat, msg), = _flashes(em)
    assert cat == "error" and "沒有套用任何變更" in msg and "請輸入您的帳號與密碼確認套用管理員變更" in msg
    # 密碼錯誤、不是本人：全部不套用，失敗寫稽核
    em.post(APPLY, {**data, **em.reauth("platform-admin", "wrong-password")})
    unchanged()
    em.post(APPLY, {**data, **em.reauth("wang.xiaoming")})
    unchanged()
    assert len(_audits(portal_app, "admin_auth_fail")) == 2
    # 失敗後回到清單：頁面腳本放回剛才的選擇（只顯示一次）
    assert 'data-restore="1"' in em.page("/admin/accounts") and "data-restore" not in em.page("/admin/accounts")
    # 正確：全部套用，每項一筆稽核，Teams 通知與單筆相同
    r = em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert r.status_code == 302
    assert _grant(portal_app, a, "t1")[:2] == ("second_line", False)
    assert _grant(portal_app, c, "t1") == ("second_line", True, 2)
    assert _user(portal_app, "zhang.san").platform_admin
    assert sorted(_audits(portal_app, "grant_set")) == [("li.dahua", "專案T1：新增系統管理員"),
                                                         ("wang.xiaoming", "專案T1：一線使用者 → 二線管理員")]
    assert _audits(portal_app, "platform_admin") == [("zhang.san", "個別指定為平台管理員")]
    assert [v["username"] for _e, v in _queued(portal_app, "p_sys_admin")] == ["li.dahua"]
    assert [v["username"] for _e, v in _queued(portal_app, "p_platform_admin")] == ["zhang.san"]
    assert ("success", "已套用 3 項變更。") in _flashes(em)


def test_remove_platform_admin_revokes_sessions(portal_app, em):
    from app.models import UserSession

    uid = _mk(portal_app, "wang.xiaoming", name="王小明")
    from test_portal_platform_admin import _set_flag

    _set_flag(portal_app, "wang.xiaoming")
    w = P(portal_app)
    w.login("wang.xiaoming")
    data = _form(em)
    assert data[f"pa-{uid}"] == "1" and data[f"orig_pa-{uid}"] == "1"
    data.pop(f"pa-{uid}")
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert not _user(portal_app, "wang.xiaoming").platform_admin
    assert _audits(portal_app, "platform_admin")[-1] == ("wang.xiaoming",
                                                        "取消個別指定的平台管理員（不再是平台管理員，入口的工作階段已撤銷）")
    with _ctx(portal_app):
        assert UserSession.query.filter_by(user_id=uid).count() == 0


def test_role_to_non_eligible_drops_sys_admin_and_needs_reauth(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("second_line", True)})
    _mk(portal_app, "li.dahua", grants={"t1": ("file_manager", True)})  # 還有另一位系統管理員
    data = _form(em)
    assert data[f"sa-{a}-t1"] == "1"
    # 腳本把「系統管理員」取消並停用（不送出）；伺服器視為移除系統管理員 → 需要身分確認
    data[f"role-{a}-t1"] = "first_line"
    data.pop(f"sa-{a}-t1")
    em.post(APPLY, data)
    assert _grant(portal_app, a, "t1")[:2] == ("second_line", True)
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert _grant(portal_app, a, "t1")[:2] == ("first_line", False)
    assert _audits(portal_app, "grant_set") == [("wang.xiaoming", "專案T1：二線管理員 → 一線使用者；移除系統管理員")]


def test_sys_admin_on_non_eligible_role_rejected(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    b = _mk(portal_app, "li.dahua", name="李大華", grants={"t1": ("viewer", False)})
    data = _form(em)
    # 沒有腳本時：角色改成一線使用者但「系統管理員」仍勾選；或偽造勾選（一線使用者的勾選框是停用的）
    data.update({f"role-{b}-t1": "second_line", f"sa-{a}-t1": "1", **em.reauth("platform-admin")})
    em.post(APPLY, data)
    assert _grant(portal_app, a, "t1")[:2] == ("first_line", False)
    assert _grant(portal_app, b, "t1")[0] == "viewer"  # 全部不套用
    (cat, msg), = _flashes(em)
    assert cat == "error" and "王小明：專案T1 的「一線使用者」不能擔任系統管理員，請取消勾選" in msg
    data = _form(em)
    data.update({f"role-{b}-t2": "", f"sa-{b}-t2": "1", **em.reauth("platform-admin")})
    em.post(APPLY, data)
    assert "專案T2 的「無權限」不能擔任系統管理員" in _flashes(em)[0][1]
    assert _grant(portal_app, b, "t2") is None and not _audits(portal_app, "grant_set")


def test_invalid_change_rejects_whole_batch(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    b = _mk(portal_app, "li.dahua", name="李大華")
    data = _form(em)
    data.update({f"role-{a}-t1": "second_line", f"role-{b}-t1": "bogus", f"role-{b}-t2": "admin"})
    em.post(APPLY, data)
    assert _grant(portal_app, a, "t1")[0] == "first_line" and _grant(portal_app, b, "t1") is None
    (cat, msg), = _flashes(em)
    assert cat == "error" and msg.startswith("沒有套用任何變更：")
    assert "李大華：專案T1 沒有這個角色；" in msg and "李大華：專案T2 沒有這個角色" in msg
    assert "。；" not in msg and "。。" not in msg  # 每一項的句號去掉後再用「；」串接
    assert not _audits(portal_app, "grant_set")


def test_stale_original_rejects_whole_batch(portal_app, em):
    from app import db
    from app.models import PortalGrant

    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    b = _mk(portal_app, "li.dahua", name="李大華", grants={"t1": ("viewer", False)})
    data = _form(em)
    data.update({f"role-{a}-t1": "second_line", f"role-{b}-t1": "first_line"})
    with _ctx(portal_app):  # 別人在這之間改了李大華
        PortalGrant.query.filter_by(user_id=b, project="t1").one().role = "file_manager"
        db.session.commit()
    em.post(APPLY, data)
    assert _grant(portal_app, a, "t1")[0] == "first_line" and _grant(portal_app, b, "t1")[0] == "file_manager"
    (cat, msg), = _flashes(em)
    assert cat == "error" and "資料已被其他人變更，請重新整理後再套用" in msg and "李大華（專案T1）" in msg
    assert "王小明" not in msg and not _audits(portal_app, "grant_set")
    assert "data-restore" not in em.page("/admin/accounts")  # 資料已變：不放回剛才的選擇
    # 平台管理員也一樣
    from test_portal_platform_admin import _set_flag

    data = _form(em)
    data[f"pa-{a}"] = "1"
    _set_flag(portal_app, "wang.xiaoming")
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert "王小明（平台管理員）" in _flashes(em)[0][1]
    # 只檢查有變的格子：沒有變更的格子即使原始值已過期也不影響（也不會被重寫）
    data = _form(em)
    data[f"role-{b}-t1"] = "second_line"
    data.update({f"orig_role-{a}-t2": "viewer", f"role-{a}-t2": "viewer"})  # 資料庫是「無權限」，但這格沒有變更
    em.post(APPLY, data)
    assert _grant(portal_app, b, "t1")[0] == "second_line" and _grant(portal_app, a, "t2") is None


def test_self_removal_rejected(portal_app, ind_admin):
    me = _user(portal_app, "chen.yi").id
    other = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    data = _form(ind_admin)
    assert f"orig_pa-{me}" not in data and f"pa-{me}" not in data  # 自己的勾選停用、不送出
    # 偽造取消自己的個別指定：整批拒絕
    data.update({f"orig_pa-{me}": "1", f"role-{other}-t1": "second_line", **ind_admin.reauth("chen.yi")})
    ind_admin.post(APPLY, data)
    assert _user(portal_app, "chen.yi").platform_admin and _grant(portal_app, other, "t1")[0] == "first_line"
    msg = _flashes(ind_admin)[0][1]
    assert "陳一：不能取消自己的個別指定（避免把自己鎖在入口後台外面）" in msg
    assert not _audits(portal_app, "platform_admin")
    # 群組成員把自己個別指定：可以（與帳號頁相同）
    _mk(portal_app, "li.dahua", sa=True, name="李大華")
    li = P(portal_app)
    li.login("li.dahua")
    lid = _user(portal_app, "li.dahua").id
    data = _form(li)
    assert data[f"orig_pa-{lid}"] == "0"
    data[f"pa-{lid}"] = "1"
    li.post(APPLY, {**data, **li.reauth("li.dahua")})
    assert _user(portal_app, "li.dahua").platform_admin


def test_last_sys_admin_needs_confirm(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("second_line", True)})
    b = _mk(portal_app, "li.dahua", name="李大華", grants={"t1": ("file_manager", False)})
    data = _form(em)
    data.pop(f"sa-{a}-t1")
    data.update(em.reauth("platform-admin"))
    em.post(APPLY, data)
    assert _grant(portal_app, a, "t1")[1]
    assert "這次變更會移除 專案T1 最後一位系統管理員" in _flashes(em)[0][1]
    assert not _audits(portal_app, "admin_auth_fail")  # 規則先檢查，不要求輸入密碼
    # 同一批另一位成為系統管理員：不需要確認
    data2 = {**data, f"sa-{b}-t1": "1"}
    em.post(APPLY, data2)
    assert not _grant(portal_app, a, "t1")[1] and _grant(portal_app, b, "t1")[1]
    # 一次移除兩位（各自看資料庫都還有另一位）：以整批的結果判斷，要勾選確認
    data = _form(em)
    assert data[f"sa-{b}-t1"] == "1"
    data.pop(f"sa-{b}-t1")
    data[f"sa-{a}-t1"] = "1"
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert _grant(portal_app, a, "t1")[1] and not _grant(portal_app, b, "t1")[1]  # 換人：不需要確認
    data = _form(em)
    data.pop(f"sa-{a}-t1")
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert _grant(portal_app, a, "t1")[1]
    em.post(APPLY, {**data, **em.reauth("platform-admin"), "confirm_no_sa-t1": "1"})
    assert not _grant(portal_app, a, "t1")[1]


def test_last_sys_admin_counts_both_removed_in_one_batch(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", True)})
    b = _mk(portal_app, "li.dahua", grants={"t1": ("file_manager", True)})
    data = _form(em)
    data.pop(f"sa-{a}-t1")
    data.pop(f"sa-{b}-t1")
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert _grant(portal_app, a, "t1")[1] and _grant(portal_app, b, "t1")[1]
    assert "最後一位系統管理員" in _flashes(em)[0][1]
    em.post(APPLY, {**data, **em.reauth("platform-admin"), "confirm_no_sa-t1": "1"})
    assert not _grant(portal_app, a, "t1")[1] and not _grant(portal_app, b, "t1")[1]


def test_readonly_rows_cannot_be_changed_with_forged_fields(portal_app, ind_admin):
    em = _mk(portal_app, "platform-admin", local=True)
    dis = _mk(portal_app, "old.user", name="舊帳號", disabled=True, grants={"t1": ("viewer", False)})
    from test_portal_platform_admin import _set_flag

    _set_flag(portal_app, "old.user")
    reserved = _mk(portal_app, "rowadmin", name="保留", role="admin")
    ok = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    data = _form(ind_admin)
    for uid in (em, dis):
        assert not [k for k in data if re.search(rf"-{uid}(-|$)", k)], uid
    assert f"orig_pa-{reserved}" not in data
    base = {**data, f"role-{ok}-t1": "second_line", **ind_admin.reauth("chen.yi")}
    for forged in ({f"orig_role-{em}-t1": "", f"orig_sa-{em}-t1": "0", f"role-{em}-t1": "viewer"},
                   {f"orig_role-{dis}-t1": "viewer", f"orig_sa-{dis}-t1": "0", f"role-{dis}-t1": "second_line"},
                   {f"orig_pa-{dis}": "1"},
                   {f"orig_pa-{em}": "0", f"pa-{em}": "1"},
                   {f"orig_pa-{reserved}": "0", f"pa-{reserved}": "1"}):
        ind_admin.post(APPLY, {**base, **forged})
        (cat, msg), = _flashes(ind_admin)
        assert cat == "error" and "沒有套用任何變更" in msg, forged
        assert _grant(portal_app, ok, "t1")[0] == "first_line", forged
    assert _grant(portal_app, em, "t1") is None and _grant(portal_app, dis, "t1")[0] == "viewer"
    assert _user(portal_app, "old.user").platform_admin and not _user(portal_app, "rowadmin").platform_admin
    assert not _audits(portal_app, "grant_set") and not _audits(portal_app, "platform_admin")


def test_bad_fields_400_and_csrf(portal_app, em):
    a = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    hidden = _mk(portal_app, "x#y")
    data = _form(em)
    data[f"role-{a}-t1"] = "second_line"
    for bad in ({"orig_role-999999-t1": "", "orig_sa-999999-t1": "0", "role-999999-t1": "viewer"},  # 不認得的帳號
                {f"orig_role-{a}-zz": "", f"orig_sa-{a}-zz": "0", f"role-{a}-zz": "viewer"},  # 不認得的專案
                {f"orig_sa-{a}-t2": None},  # 少了 orig_sa（None = 不送）
                {f"orig_sa-{a}-t2": "2", f"orig_role-{a}-t2": ""},
                {"orig_pa-999999": "0", "pa-999999": "1"},
                {f"orig_pa-{a}": "yes"},
                {"orig_bogus": "1"},
                {f"orig_pa-{hidden}": "0", f"pa-{hidden}": "1"}):
        form = {k: v for k, v in {**data, **bad}.items() if v is not None}
        assert em.post(APPLY, form).status_code == 400, bad
    assert _grant(portal_app, a, "t1")[0] == "first_line"
    # CSRF
    form = {k: v for k, v in data.items() if k != "csrf_token"}
    assert em.c.post(APPLY, data=form).status_code == 400
    assert _grant(portal_app, a, "t1")[0] == "first_line" and not _audits(portal_app, "grant_set")


def test_batch_size_cap(portal_app, em, monkeypatch):
    from app.portal import views

    monkeypatch.setattr(views, "APPLY_MAX_CHANGES", 2)
    a = _mk(portal_app, "wang.xiaoming")
    data = _form(em)
    data.update({f"role-{a}-t1": "viewer", f"role-{a}-t2": "viewer"})
    em.post(APPLY, data)
    assert _grant(portal_app, a, "t1")[0] == "viewer"
    data = _form(em)
    data.update({f"role-{a}-t1": "first_line", f"role-{a}-t2": "first_line", f"pa-{a}": "1",
                 **em.reauth("platform-admin")})
    em.post(APPLY, data)
    assert "一次最多套用 2 項變更（這次 3 項）" in _flashes(em)[0][1]
    assert _grant(portal_app, a, "t1")[0] == "viewer" and not _user(portal_app, "wang.xiaoming").platform_admin


def test_filtered_out_users_untouched(portal_app, em):
    shown = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    hidden = _mk(portal_app, "li.dahua", grants={"t2": ("second_line", True)})
    before = _grant(portal_app, hidden, "t2"), _rev(portal_app, "t2")
    data = _form(em, "/admin/accounts?project=t1")
    assert data["back"] == "/admin/accounts?project=t1"
    assert not [k for k in data if re.search(rf"-{hidden}(-|$)", k)]  # 篩選掉的帳號沒有欄位
    data[f"role-{shown}-t1"] = "second_line"
    r = em.post(APPLY, data)
    assert r.headers["Location"].endswith("/admin/accounts?project=t1")
    assert _grant(portal_app, shown, "t1")[0] == "second_line"
    assert (_grant(portal_app, hidden, "t2"), _rev(portal_app, "t2")) == before
    # 開放式重新導向：back 只接受站內路徑
    data = _form(em)
    r = em.post(APPLY, {**data, "back": "https://evil.example/"})
    assert r.headers["Location"].endswith("/admin/accounts")


def test_only_platform_admin_can_apply(portal_app):
    a = _mk(portal_app, "wang.xiaoming", grants={"t1": ("file_manager", True)})
    other = _mk(portal_app, "li.dahua", grants={"t1": ("first_line", False)})
    b = P(portal_app)
    b.login("wang.xiaoming")
    b.page("/")
    form = {f"orig_role-{other}-t1": "first_line", f"orig_sa-{other}-t1": "0", f"role-{other}-t1": "second_line"}
    assert b.post(APPLY, form).status_code == 403
    assert _grant(portal_app, other, "t1")[0] == "first_line"
    anon = portal_app.test_client()
    assert anon.post(APPLY, data=form).status_code in (303, 400)
    assert _grant(portal_app, a, "t1")[:2] == ("file_manager", True)


# ---------------------------------------------------------------- 身分確認期間別人的變更（審查發現的競態）


def _commit_elsewhere(sql, **params):
    """另一個連線（另一位管理員的請求）在這段期間 commit 的變更。"""
    from sqlalchemy import create_engine, text

    from app import db

    eng = create_engine(db.engine.url)
    try:
        with eng.begin() as c:
            c.execute(text(sql), params)
    finally:
        eng.dispose()


def _during_reauth(monkeypatch, sql, **params):
    from app.portal import views

    real = views._reauth

    def slow(what):  # AD 確認密碼可能要幾秒：這段期間另一位管理員 commit 了變更
        _commit_elsewhere(sql, **params)
        return real(what)

    monkeypatch.setattr(views, "_reauth", slow)


def test_change_committed_during_reauth_rejects_batch(portal_app, em, monkeypatch):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    c = _mk(portal_app, "li.dahua", name="李大華", grants={"t1": ("second_line", False)})
    rev = _rev(portal_app, "t1")
    data = _form(em)
    data.update({f"role-{a}-t1": "viewer", f"sa-{c}-t1": "1"})  # 系統管理員的變更：要身分確認
    _during_reauth(monkeypatch, "update portal_grant set role='second_line' where user_id=:u and project='t1'", u=a)
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    # 別人的變更沒有被覆蓋，這一批全部不套用
    assert _grant(portal_app, a, "t1")[0] == "second_line" and not _grant(portal_app, c, "t1")[1]
    (cat, msg), = _flashes(em)
    assert cat == "error" and "資料已被其他人變更，請重新整理後再套用" in msg and "王小明（專案T1）" in msg
    assert not _audits(portal_app, "grant_set") and _rev(portal_app, "t1") == rev


def test_last_sys_admin_removed_during_reauth_needs_confirm(portal_app, em, monkeypatch):
    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("second_line", True)})
    b = _mk(portal_app, "li.dahua", name="李大華", grants={"t1": ("file_manager", True)})
    data = _form(em)
    data.pop(f"sa-{a}-t1")  # 檢查時李大華仍是系統管理員：不需要勾選確認
    _during_reauth(monkeypatch, "update portal_grant set sys_admin=false where user_id=:u and project='t1'", u=b)
    em.post(APPLY, {**data, **em.reauth("platform-admin")})
    assert _grant(portal_app, a, "t1")[1]  # 沒有套用：專案T1 不會在沒有確認的情況下變成沒有系統管理員
    (cat, msg), = _flashes(em)
    assert cat == "error" and "這次變更會移除 專案T1 最後一位系統管理員" in msg
    assert not _audits(portal_app, "grant_set")
    monkeypatch.undo()
    em.post(APPLY, {**data, **em.reauth("platform-admin"), "confirm_no_sa-t1": "1"})
    assert not _grant(portal_app, a, "t1")[1]


# ---------------------------------------------------------------- 大小限制、錯誤訊息


def test_size_limits_checked_before_database(portal_app, em, monkeypatch):
    """變更太多、格子太多：只看表單就拒絕（不查資料庫、不是空白的 400 頁），顯示原因。"""
    from app.portal import views

    a = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    data = _form(em)
    data.update({f"role-{a}-t1": "viewer", f"role-{a}-t2": "viewer", f"pa-{a}": "1"})
    called = []
    monkeypatch.setattr(views, "_apply_lookup", lambda *x: called.append(1) or (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(views, "APPLY_MAX_CHANGES", 2)
    r = em.post(APPLY, data)
    assert r.status_code == 302 and not called
    assert "一次最多套用 2 項變更（這次 3 項），請分批套用" in _flashes(em)[0][1]
    monkeypatch.setattr(views, "APPLY_MAX_CHANGES", 200)
    monkeypatch.setattr(views, "APPLY_MAX_CELLS", 2)
    r = em.post(APPLY, data)
    assert r.status_code == 302 and not called
    msg = _flashes(em)[0][1]
    assert "這一頁的格子太多" in msg and "請用上方的篩選縮小範圍後再套用" in msg
    assert _grant(portal_app, a, "t1")[0] == "first_line" and not _user(portal_app, "wang.xiaoming").platform_admin


def test_error_list_is_capped(portal_app, em, monkeypatch):
    from app.portal import views

    monkeypatch.setattr(views, "APPLY_MAX_ERRORS", 2)
    ids = [_mk(portal_app, f"user{i}.x", name=f"使用者{i}") for i in range(4)]
    data = _form(em)
    data.update({f"role-{uid}-t1": "bogus" for uid in ids})
    em.post(APPLY, data)
    (cat, msg), = _flashes(em)
    assert cat == "error" and msg.count("沒有這個角色") == 2 and msg.endswith("；另有 2 項。")
    assert "。；" not in msg and "。。" not in msg


# ---------------------------------------------------------------- 版面（審查發現：欄寬、焦點、沒有腳本、手機）


def test_list_layout_markup_and_css(portal_app, em):
    import os

    a = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("first_line", False)})
    with _ctx(portal_app):
        from app import db
        from app.models import User

        db.session.get(User, a).email = "wang.xiaoming@example.com"
        db.session.commit()
    html = em.page("/admin/accounts")
    # Email 在「@」前分段（整段「@網域」換到下一行，不在字中間斷開）
    assert '<span class="who-mail"><span>wang.xiaoming</span><span>@example.com</span></span>' in html
    css = open(os.path.join(portal_app.static_folder, "portal.css"), encoding="utf-8").read()
    desktop, mobile = css.split("(hover: none) and (pointer: coarse)")
    # 名稱 / Email 欄保留寬度；Email 不用 anywhere（否則 1366 以下被擠成一字一段）
    assert ".accounts-grid td.who { min-width: 13em; }" in desktop and "overflow-wrap: anywhere" not in css
    # 鍵盤焦點不停在固定的「套用變更」列後面（桌面與手機）
    assert "html:has(.apply-bar) { scroll-padding-bottom: 84px; }" in desktop
    assert "html:has(.apply-bar) { scroll-padding-bottom: 150px; }" in mobile
    # 沒有腳本時「我了解」勾選框不套用輸入框的寬度
    assert ".apply-auth input:not([type=checkbox]) { width: 14em; }" in desktop and "noscript { width: 100%; order: 3; }" in desktop
    # 手機：變更的格子左邊留白（比 mobile.css 的卡片規則更明確）、專案名稱在選單上方、沒有變更時套用列只有一行
    assert "table.list.cards.accounts-grid td.changed { border-radius: 6px; padding-left: 10px;" in mobile
    assert "table.list.cards.accounts-grid td.proj-cell { grid-template-columns: minmax(0, 1fr);" in mobile
    assert ".apply-bar.ready:not(.dirty) button { display: none; }" in mobile
    js = open(os.path.join(portal_app.static_folder, "accounts.js"), encoding="utf-8").read()
    assert 'bar.classList.add("ready")' in js and "trimUnchanged(list)" in js and "untrim()" in js
    assert "仍因 AD 群組是平台管理員" in js and "取消平台管理員（個別指定）" in js


def test_only_changed_cells_posted_like_the_script(portal_app, em):
    """頁面腳本只送出有變的格子（連同原始值）；沒送的格子不檢查、不寫入。"""
    a = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    b = _mk(portal_app, "li.dahua", grants={"t1": ("viewer", False)})
    data = _form(em)
    form = {"csrf_token": data["csrf_token"], "back": data["back"],
            f"orig_role-{a}-t1": "first_line", f"orig_sa-{a}-t1": "0", f"role-{a}-t1": "second_line"}
    em.post(APPLY, form)
    assert _grant(portal_app, a, "t1")[0] == "second_line" and _grant(portal_app, b, "t1")[0] == "viewer"
    assert ("success", "已套用 1 項變更。") in _flashes(em)
