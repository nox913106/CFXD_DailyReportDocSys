"""403 / 404 / 405 的中文說明頁（入口與專案都是）：不出現 Werkzeug 的英文預設頁面，狀態碼不變；
背景請求（fetch / XHR、自動儲存、Accept: application/json）回簡短的 JSON {ok: false, error: 中文說明}。

- 入口（DR_KIND=portal）/admin 之下的 403：交給 portal.views.back_office_denied（前台登入的平台管理員轉到後台登入頁，
  其他人說明只限平台管理員）。
- 跨站送來的請求被來源檢查擋下（security.install_origin_check），或其他網站觸發、不是使用者開啟的請求
  （access_gate.is_cross_site_unattended：跨站的圖片、iframe、fetch）：純文字，不讀寫 session、不發 cookie
  （說明頁繼承 base.html，產生 CSRF token 會寫入 session）。
- 入口登入的專案：access_gate 在所有 before_request 之前，沒有登入的請求先轉到入口，不會看到這裡的頁面。
- 入口內部 API（app/portal/api.py）有自己的 JSON 錯誤處理：create_app 在那之前就回傳，不註冊這裡的處理。
"""

from flask import current_app, g, jsonify, make_response, render_template, request, session, url_for
from werkzeug.exceptions import Forbidden, MethodNotAllowed, NotFound

FORBIDDEN_TITLE = "沒有權限"
FORBIDDEN = "你沒有權限使用這個頁面或執行這個操作。"
FORBIDDEN_JSON = "你沒有權限執行這個操作。"
NOT_FOUND_TITLE = "找不到這個頁面"
NOT_FOUND = "找不到這個頁面：網址可能打錯，或資料已經刪除。"
NOT_FOUND_JSON = "找不到這個頁面或資料。"
NOT_ALLOWED_TITLE = "不能這樣開啟這個網址"
NOT_ALLOWED = "這個網址只接受頁面上的按鈕或表單送出，不能直接開啟。請回到頁面重新操作。"
NOT_ALLOWED_JSON = "這個網址不接受這種操作方式。"
LOGOUT_HINT = "登出請按頁面上的「登出」按鈕；按鈕沒有反應時，請確認瀏覽器已開啟 JavaScript。"


def wants_json():
    """背景請求（與 access_gate.is_background 相同的判斷）。"""
    return bool(request.headers.get("X-Requested-With") or request.headers.get("X-Autosave") == "1"
                or request.accept_mimetypes.best == "application/json")


def json_error(status, message, **extra):
    resp = jsonify(ok=False, error=message, **extra)
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _plain(status, text):
    return text, status, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}


def _stateless():
    """不能讀寫 session 的請求：來源檢查擋下的跨站請求，或其他網站觸發、不是使用者開啟的請求。"""
    if g.get("cross_origin_denied"):
        return True
    from . import access_gate

    return access_gate.is_cross_site_unattended()


def _described(e):
    """abort(…, description=…) 的說明；Werkzeug 預設的英文說明不用。"""
    d = getattr(e, "description", None)
    return d if isinstance(d, str) and d and d != type(e).description else None


def _home():
    from . import naming

    if naming.is_portal():
        return ("回我的專案", url_for("portal.cards"))
    return ("回首頁", url_for("views.warroom"))


def _page(status, title, message, details=(), buttons=()):
    try:
        return render_template("notice.html", title=title, message=message, details=list(details),
                               buttons=list(buttons)), status
    except Exception:  # noqa: BLE001  說明頁本身出錯（例如資料庫暫時無法使用）：仍是中文，不變成 500
        current_app.logger.exception("%s 說明頁無法產生（%s %s）", status, request.method, request.path)
        _rollback()
        return _plain(status, f"{title}：{message}")


def _rollback():
    try:
        from . import db

        db.session.rollback()
    except Exception:  # noqa: BLE001
        pass


def _effective_admin(user):
    from .models import FRONT_ONLY

    return bool(user.is_admin and not session.get(FRONT_ONLY))


def forbidden(e):
    from flask_login import current_user

    from . import naming

    if _stateless():  # 其他網站送來的請求：不讀寫 session（不會蓋掉使用者的登入 cookie）
        text = (_described(e) or ("跨站請求已拒絕" if g.get("cross_origin_denied") else FORBIDDEN.rstrip("。"))
                ) + "。請回到本站的頁面重新操作。"
        return json_error(403, text) if wants_json() else _plain(403, text)
    if (naming.is_portal() and request.path.startswith("/admin") and current_user.is_authenticated
            and not _effective_admin(current_user)):
        from .portal.views import back_office_denied

        try:
            return back_office_denied()
        except Exception:  # noqa: BLE001  讀資料庫中的身分失敗（例如資料庫暫時無法使用）：仍是中文 403，不變成 500
            current_app.logger.exception("入口後台 403 說明無法產生（%s %s）", request.method, request.path)
            _rollback()
            return json_error(403, FORBIDDEN_JSON) if wants_json() else _plain(403, f"{FORBIDDEN_TITLE}：{FORBIDDEN}")
    message = _described(e) or FORBIDDEN
    if wants_json():
        return json_error(403, _described(e) or FORBIDDEN_JSON)
    details, buttons = [], [_home()]
    if naming.is_portal():
        details.append("如需權限，請洽平台管理員。")
    elif g.get("front_real_role"):
        # 管理員以一般身分（前台）登入或進入：與 base.html 的提醒相同的去處（入口登入時回入口以後台身分重新進入，
        # 否則登出後由後台登入）
        details.append(f"你目前以一般身分登入（實際角色：{g.front_real_role}），後台功能需要以後台身分進入。")
        if naming.portal_auth():
            nxt = request.full_path.rstrip("?") if request.method == "GET" else ""
            buttons.insert(0, ("以後台身分重新進入", url_for("portal_entry.start", bo=1, next=nxt or None)))
        else:
            buttons.insert(0, ("登出並改由後台登入", url_for("auth.logout", to="admin"), True))
    else:
        details.append("如需權限，請洽本專案的系統管理員。")
    return _page(403, FORBIDDEN_TITLE, message, details, buttons)


def not_found(e):
    if wants_json():
        return json_error(404, NOT_FOUND_JSON)
    if request.endpoint == "static":
        return _plain(404, "找不到這個檔案。")
    if _stateless():
        return _plain(404, NOT_FOUND)
    return _page(404, NOT_FOUND_TITLE, _described(e) or NOT_FOUND, buttons=[_home()])


def method_not_allowed(e):
    """例如沒有 JavaScript 時按「登出」（只接受 POST）變成 GET /logout。狀態碼與 Allow 標頭不變。"""
    if wants_json():
        resp = json_error(405, NOT_ALLOWED_JSON)
    elif _stateless():
        resp = make_response(_plain(405, NOT_ALLOWED))
    else:
        details = [LOGOUT_HINT] if request.path.rstrip("/") == "/logout" else []
        resp = make_response(_page(405, NOT_ALLOWED_TITLE, NOT_ALLOWED, details, [_home()]))
    if getattr(e, "valid_methods", None):
        resp.headers["Allow"] = ", ".join(e.valid_methods)
    return resp


def install(app):
    app.register_error_handler(Forbidden, forbidden)
    app.register_error_handler(NotFound, not_found)
    app.register_error_handler(MethodNotAllowed, method_not_allowed)
