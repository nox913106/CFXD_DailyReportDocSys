"""資料庫結構版本（Alembic）檢查。

v5 起資料表由 Alembic 管理：安裝與升級時執行 `flask db upgrade && flask seed`，
網頁與背景服務啟動時只確認資料庫已是最新版本（head），不做任何 DDL。
"""

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from . import MIGRATIONS_DIR, db


class SchemaNotCurrent(RuntimeError):
    pass


def script_directory():
    cfg = Config()
    cfg.set_main_option("script_location", MIGRATIONS_DIR)
    return ScriptDirectory.from_config(cfg)


def head_revision():
    return script_directory().get_current_head()


def current_revision(conn=None):
    """資料庫目前的 Alembic 版本；還沒有 alembic_version 資料表時為 None。"""
    if conn is not None:
        return MigrationContext.configure(conn).get_current_revision()
    with db.engine.connect() as c:
        return MigrationContext.configure(c).get_current_revision()


def status():
    """(目前版本, 最新版本)"""
    return current_revision(), head_revision()


def verify_head():
    """資料庫結構不是最新版本時拒絕啟動（訊息說明要執行的指令）。"""
    cur, head = status()
    if cur == head:
        return cur
    if cur is None:
        raise SchemaNotCurrent("資料庫尚未初始化（沒有 Alembic 版本）：請先執行 "
                               "flask --app wsgi db upgrade && flask --app wsgi seed（rallydrs 安裝 / 升級會自動執行）")
    raise SchemaNotCurrent(f"資料庫結構版本 {cur} 不是程式需要的 {head}：請執行 "
                           "flask --app wsgi db upgrade && flask --app wsgi seed（rallydrs upgrade 會自動執行）")
