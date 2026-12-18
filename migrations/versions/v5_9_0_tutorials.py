"""教學影片：tutorial_video 資料表、user.tutorial_seen_at（專案與入口的資料庫都有，同一條 Alembic 版本鏈；入口不使用）。

新增資料表與一個可空白的欄位，不改既有資料；退回 v5.8.x 前先以本版程式對入口與每個專案執行
flask db downgrade v5_5_0_platform_admin（教學影片的資料列刪除；instance/tutorials/ 的檔案留著，不影響舊版）。

Revision ID: v5_9_0_tutorials
Revises: v5_5_0_platform_admin
Create Date: 2026-12-18 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "v5_9_0_tutorials"
down_revision = "v5_5_0_platform_admin"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "tutorial_video",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("description", sa.String(512)),
        sa.Column("audience", sa.String(128), nullable=False),
        sa.Column("video_file", sa.String(64), nullable=False),
        sa.Column("subs_file", sa.String(64)),
        sa.Column("chapters_file", sa.String(64)),
        sa.Column("original_name", sa.String(256)),
        sa.Column("size", sa.BigInteger()),
        sa.Column("sha256", sa.String(64)),
        sa.Column("duration", sa.Integer()),
        sa.Column("recorded_version", sa.String(16)),
        sa.Column("order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("user.id")),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.add_column("user", sa.Column("tutorial_seen_at", sa.DateTime()))


def downgrade():
    op.drop_column("user", "tutorial_seen_at")
    op.drop_table("tutorial_video")
