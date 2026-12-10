"""不啟動網頁程式、不需要資料庫與 app.env，直接檢查一個設定檔目錄：

    python -m app.profile check <目錄> [--id <代號>] [--perms]

--id：profile.toml 的 id 必須是這個代號；--perms：拒絕執行帳號可以寫入的目錄或檔案（主機以服務帳號檢查時使用）。
結果訊息印到 stderr；格式正確時 stdout 只印出設定檔代號，結束碼 0，有錯誤時結束碼 1。
"""

import argparse
import os
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m app.profile", description="檢查文件格式設定檔目錄")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="檢查設定檔目錄（profile.toml 與種子檔）")
    c.add_argument("directory")
    c.add_argument("--id", default="", help="profile.toml 的 id 必須是這個代號")
    c.add_argument("--perms", action="store_true", help="拒絕執行帳號可以寫入的目錄或檔案")
    a = ap.parse_args(argv)

    from . import ProfileError, _check_models, load_dir

    try:
        P = load_dir(os.path.abspath(a.directory), expect_id=a.id or None, check_perms=a.perms)
        _check_models(P)
    except ProfileError as e:
        print(e, file=sys.stderr)
        for k, m in e.errors[10:]:
            print(f"  {k}：{m}", file=sys.stderr)
        return 1
    print(f"    文件格式設定檔 {P.id} {P.version} 格式正確（sha256 {P.sha256[:12]}，檢查項目 {len(P.seed.checklist_rows)} 項、"
          f"截圖章節 {len(P.seed.sections)} 個）", file=sys.stderr)
    print(P.id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
