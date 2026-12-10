"""PDF 產生的記憶體控制。

一份 80 多頁、含大量截圖的日報，產生 PDF 時程式會暫用約 0.7–1 GB 記憶體，而且 Python 用完不會還給系統。
網頁服務的 worker 若自己產生預覽，每個 worker 都會一直佔著那麼多記憶體；兩個 worker 加上 OCR、維護服務同時產生，
小記憶體主機就會記憶體不足（OOM），系統強制結束程序。因此：

1. 預覽 PDF（網頁服務）與正式 PDF（維護服務）都在獨立的子程序產生，產生完子程序結束，記憶體全部還給系統，
   常駐的服務本身維持小。（malloc_trim 實測幾乎還不回去：維護服務產生一次正式 PDF 後一直佔著約 1.1 GB。）
2. 全系統同一時間只產生一份 PDF（預覽與正式 PDF 共用一把檔案鎖），尖峰記憶體只有一份的量；其他人排隊等候。
"""

import contextlib
import ctypes
import json
import os
import subprocess
import sys

from flask import current_app

TEMPLATE_MISSING_EXIT = 3
PROFILE_CHANGED_EXIT = 4  # 子程序載入的文件格式設定檔與服務啟動時不同（設定檔在服務啟動後被修改）


@contextlib.contextmanager
def render_lock():
    """全系統一次只產生一份 PDF（網頁服務各 worker、維護服務共用）。"""
    import fcntl

    path = os.path.join(current_app.instance_path, "pdf_render.lock")
    with open(path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def trim():
    """把 Python 已釋放的記憶體還給系統（glibc）。"""
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def use_subprocess():
    return current_app.config.get("PDF_SUBPROCESS", not current_app.config.get("TESTING"))


def _run(report_id, out_path, kind, timeout):
    from .report_pdf import TemplateMissing

    label = "正式" if kind == "official" else "預覽"
    root = os.path.dirname(current_app.root_path)
    if os.path.exists(out_path):
        os.remove(out_path)
    # 子程序載入與服務相同的文件格式設定檔，並以 SHA-256 確認內容沒有在服務啟動後被修改
    from .. import profile

    P = profile.current()
    env = {**os.environ, "DR_PROFILE": P.id, "DR_PROFILE_DIR": P.source if P.external else "",
           "DR_PROFILE_EXPECT_SHA": P.sha256}
    r = subprocess.run([sys.executable, "-m", "app.pdf.render_proc", str(report_id), out_path, kind],
                       cwd=root, capture_output=True, text=True, timeout=timeout, env=env)
    if r.returncode == TEMPLATE_MISSING_EXIT:
        raise TemplateMissing(r.stderr.strip())
    if r.returncode == PROFILE_CHANGED_EXIT:
        raise RuntimeError(f"{label} PDF 產生失敗：{r.stderr.strip()}")
    if r.returncode != 0 or not os.path.isfile(out_path):
        tail = "\n".join((r.stderr or "").strip().splitlines()[-5:])
        raise RuntimeError(f"{label} PDF 產生失敗（代碼 {r.returncode}）：{tail}")
    return r.stdout


def preview_to_file(report_id, out_path, timeout=170):
    """在子程序產生預覽 PDF 寫到 out_path。"""
    _run(report_id, out_path, "preview", timeout)


def official_to_file(report_id, out_path, timeout=900):
    """在子程序產生正式 PDF 寫到 out_path，回傳浮水印內容 stamp（Excel 匯入的日報為 None）。
    維護服務沒有網頁請求的時間限制，給較長的時間。"""
    out = _run(report_id, out_path, "official", timeout)
    lines = [ln for ln in out.splitlines() if ln.startswith("STAMP ")]
    if not lines:
        raise RuntimeError("正式 PDF 產生失敗：子程序沒有回報浮水印內容")
    return json.loads(lines[-1][6:])


def _main(report_id, out_path, kind="preview"):
    from app import create_app, db
    from app.models import Report

    from .report_pdf import TemplateMissing, render_official, render_pdf

    app = create_app()
    expect = os.environ.get("DR_PROFILE_EXPECT_SHA") or ""
    got = app.config["DR_PROFILE_SHA"]
    if expect and expect != got:
        print(f"文件格式設定檔在服務啟動後被修改（{expect[:12]} ≠ {got[:12]}）：請重新啟動服務", file=sys.stderr)
        return PROFILE_CHANGED_EXIT
    stamp = None
    with app.app_context():
        report = db.session.get(Report, report_id)
        if report is None:
            print(f"找不到日報 {report_id}", file=sys.stderr)
            return 1
        try:
            if kind == "official":
                data, stamp = render_official(report)
            else:
                data = render_pdf(report, preview=True)
        except TemplateMissing as e:
            print(str(e), file=sys.stderr)
            return TEMPLATE_MISSING_EXIT
    tmp = out_path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, out_path)
    if kind == "official":
        print("STAMP " + json.dumps(stamp, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(_main(int(sys.argv[1]), sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "preview"))
