"""截圖報告的 Summary 章節：report 資料表新增 screenshot_summary（JSON，可空白）。

只新增一個欄位，不改既有資料；退回 v5.11.x 前先以本版程式對入口與每個專案執行
flask db downgrade v5_11_0_host_analysis（已填寫的 Summary 刪除）。

Revision ID: v5_12_0_screenshot_summary
Revises: v5_11_0_host_analysis
Create Date: 2026-12-22 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "v5_12_0_screenshot_summary"
down_revision = "v5_11_0_host_analysis"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("report", sa.Column("screenshot_summary", sa.JSON()))


def downgrade():
    op.drop_column("report", "screenshot_summary")
