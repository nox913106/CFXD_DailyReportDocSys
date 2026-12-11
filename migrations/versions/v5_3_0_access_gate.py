"""直接訪問一律轉到入口：記錄節流資料表 gate_hit（專案與入口的資料庫都有）。

同一來源（IPv4 位址；IPv6 的 /64）、同一種紀錄（疑似異常連線 / 工作階段過期）每 10 分鐘只寫一筆稽核，其餘次數累計在
suppressed、不同的路徑記在 sample；action=entry_ok 記「30 天內曾正常進入的來源」。
維護服務在視窗結束後補一筆「合併記錄」（app/access_gate.py）。新增資料表，不改既有資料；
退回上一版前先以本版程式執行 flask db downgrade v5_2_0_portal（刪除這個資料表）。

Revision ID: v5_3_0_access_gate
Revises: v5_2_0_portal
Create Date: 2026-12-11 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'v5_3_0_access_gate'
down_revision = 'v5_2_0_portal'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('gate_hit',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('ip', sa.String(length=64), nullable=False),
    sa.Column('action', sa.String(length=24), nullable=False),
    sa.Column('window_start', sa.DateTime(), nullable=False),
    sa.Column('last_at', sa.DateTime(), nullable=False),
    sa.Column('suppressed', sa.Integer(), server_default='0', nullable=False),
    sa.Column('flushed', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('sample', sa.String(length=500), server_default='', nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_gate_hit'))
    )
    op.create_index('ix_gate_hit_ip_action_window', 'gate_hit', ['ip', 'action', 'window_start'], unique=False)


def downgrade():
    op.drop_index('ix_gate_hit_ip_action_window', table_name='gate_hit')
    op.drop_table('gate_hit')
