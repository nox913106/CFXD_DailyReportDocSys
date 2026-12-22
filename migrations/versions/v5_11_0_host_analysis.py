"""主機分析：host_analysis 資料表（平台入口使用；專案的資料庫因共用版本鏈也會建立，不使用）。

只新增一張資料表，不改既有資料；退回 v5.10.x 前先以本版程式對入口與每個專案執行
flask db downgrade v5_10_0_storage_samples（主機分析的紀錄刪除）。

Revision ID: v5_11_0_host_analysis
Revises: v5_10_0_storage_samples
Create Date: 2026-12-22 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "v5_11_0_host_analysis"
down_revision = "v5_10_0_storage_samples"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "host_analysis",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("LOCALTIMESTAMP"), nullable=False),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("trigger", sa.String(16), server_default="manual", nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("data_md", sa.Text()),
        sa.Column("content", sa.Text()),
        sa.Column("model", sa.String(256)),
        sa.Column("note", sa.Text()),
        sa.Column("risk_count", sa.Integer()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_host_analysis_created_at", "host_analysis", ["created_at"])


def downgrade():
    op.drop_index("ix_host_analysis_created_at", table_name="host_analysis")
    op.drop_table("host_analysis")
