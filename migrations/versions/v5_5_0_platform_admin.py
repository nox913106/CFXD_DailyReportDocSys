"""個別指定的平台管理員：user.platform_admin（專案與入口的資料庫都有，同一條 Alembic 版本鏈）。

入口（DR_KIND=portal）：平台管理員除了平台緊急帳號與平台管理員群組（user.sys_admin，每次 AD 登入重新判斷）之外，
也可以由平台管理員在「入口後台 → 帳號管理」或主機指令 sudo rallydrs portal platform-admin add <帳號> 個別指定；
群組的重新判斷不會清除這個旗標。專案不使用這個欄位（一律 false）。
新增一個有預設值的欄位，不改既有資料；退回上一版前先以本版程式執行 flask db downgrade v5_3_0_access_gate
（刪除這個欄位，個別指定的平台管理員隨之取消）。

Revision ID: v5_5_0_platform_admin
Revises: v5_3_0_access_gate
Create Date: 2026-12-11 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'v5_5_0_platform_admin'
down_revision = 'v5_3_0_access_gate'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('user', sa.Column('platform_admin', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade():
    op.drop_column('user', 'platform_admin')
