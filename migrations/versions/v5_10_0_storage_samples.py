"""儲存空間取樣：storage_sample 資料表（專案與入口的資料庫都有，同一條 Alembic 版本鏈；入口不使用）。

每個掛載點每天一列（day + mount 為主鍵），AI 分析的「系統狀態」用它預估儲存空間還能用多久（見 app/selfreport.py）。
只新增一張資料表，不改既有資料；退回 v5.9.x 前先以本版程式對入口與每個專案執行
flask db downgrade v5_9_0_tutorials（取樣紀錄刪除，之後升級會從頭累積，預估需再等 7 天）。

Revision ID: v5_10_0_storage_samples
Revises: v5_9_0_tutorials
Create Date: 2026-12-21 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "v5_10_0_storage_samples"
down_revision = "v5_9_0_tutorials"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "storage_sample",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("mount", sa.String(255), nullable=False),
        sa.Column("used", sa.BigInteger(), nullable=False),
        sa.Column("free", sa.BigInteger(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("db_bytes", sa.BigInteger()),
        sa.Column("upload_bytes", sa.BigInteger()),
        sa.Column("pdf_bytes", sa.BigInteger()),
        sa.Column("backup_bytes", sa.BigInteger()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("LOCALTIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("day", "mount"),
    )


def downgrade():
    op.drop_table("storage_sample")
