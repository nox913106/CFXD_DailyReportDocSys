"""v5.2.0 平台入口：共用登入、同一份帳號清單、各專案角色、進入票。

同一個版本在專案資料庫與入口資料庫都執行（同一條 Alembic 版本鏈）；各自只用自己的資料表：
- 專案：user.portal_uid / synced_at、user_session 的入口欄位、entry_ticket、rescue_token
- 入口：user.kind / disabled_at、portal_grant、portal_project、ticket_issue、rescue_token
全部是新增的資料表或可為空 / 有預設值的欄位，但 v5.1.0 的程式啟動時要求資料庫版本等於它自己的 head
（dbcheck.verify_head），在升級後的結構上拒絕啟動：退回 v5.1.0 前先以 v5.2.0 的程式執行
flask db downgrade v5_0_0_baseline，再換程式（docs/deploy.md「退回」）。downgrade 刪除這些資料表與欄位（入口資料隨之刪除）。

Revision ID: v5_2_0_portal
Revises: v5_0_0_baseline
Create Date: 2026-12-10 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'v5_2_0_portal'
down_revision = 'v5_0_0_baseline'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('entry_ticket',
    sa.Column('jti', sa.String(length=43), nullable=False),
    sa.Column('exp', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('jti', name=op.f('pk_entry_ticket'))
    )
    op.create_index(op.f('ix_entry_ticket_exp'), 'entry_ticket', ['exp'], unique=False)
    op.create_table('portal_project',
    sa.Column('code', sa.String(length=16), nullable=False),
    sa.Column('rev', sa.Integer(), server_default='1', nullable=False),
    sa.Column('last_check_at', sa.DateTime(), nullable=True),
    sa.Column('last_hello_at', sa.DateTime(), nullable=True),
    sa.Column('last_protocols', sa.String(length=32), nullable=True),
    sa.PrimaryKeyConstraint('code', name=op.f('pk_portal_project'))
    )
    op.create_table('portal_grant',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('project', sa.String(length=16), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=False),
    sa.Column('sys_admin', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('gver', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['updated_by_id'], ['user.id'], name=op.f('fk_portal_grant_updated_by_id_user')),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_portal_grant_user_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_portal_grant')),
    sa.UniqueConstraint('user_id', 'project', name=op.f('uq_portal_grant_user_id_project'))
    )
    op.create_table('rescue_token',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('backoffice', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('minutes', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('expires_at', sa.DateTime(), nullable=True),
    sa.Column('used_at', sa.DateTime(), nullable=True),
    sa.Column('issued_by', sa.String(length=64), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_rescue_token_user_id_user')),
    sa.PrimaryKeyConstraint('token_hash', name=op.f('pk_rescue_token'))
    )
    op.create_table('ticket_issue',
    sa.Column('jti', sa.String(length=43), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('project', sa.String(length=16), nullable=True),
    sa.Column('psid', sa.String(length=64), nullable=True),
    sa.Column('role', sa.String(length=16), nullable=True),
    sa.Column('sys_admin', sa.Boolean(), nullable=True),
    sa.Column('bo', sa.Boolean(), nullable=True),
    sa.Column('issued_at', sa.DateTime(), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_ticket_issue_user_id_user')),
    sa.PrimaryKeyConstraint('jti', name=op.f('pk_ticket_issue'))
    )
    op.create_index(op.f('ix_ticket_issue_issued_at'), 'ticket_issue', ['issued_at'], unique=False)
    op.create_index(op.f('ix_ticket_issue_project'), 'ticket_issue', ['project'], unique=False)
    op.create_index(op.f('ix_ticket_issue_psid'), 'ticket_issue', ['psid'], unique=False)
    op.add_column('user', sa.Column('portal_uid', sa.Integer(), nullable=True))
    op.add_column('user', sa.Column('kind', sa.String(length=8), nullable=True))
    op.add_column('user', sa.Column('disabled_at', sa.DateTime(), nullable=True))
    op.add_column('user', sa.Column('synced_at', sa.DateTime(), nullable=True))
    op.create_unique_constraint(op.f('uq_user_portal_uid'), 'user', ['portal_uid'])
    op.add_column('user_session', sa.Column('psid', sa.String(length=64), nullable=True))
    op.add_column('user_session', sa.Column('via', sa.String(length=8), server_default='local', nullable=False))
    op.add_column('user_session', sa.Column('backoffice', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('user_session', sa.Column('gver', sa.Integer(), nullable=True))
    op.add_column('user_session', sa.Column('idle_s', sa.Integer(), nullable=True))
    op.add_column('user_session', sa.Column('abs_until', sa.DateTime(), nullable=True))
    op.add_column('user_session', sa.Column('grace_s', sa.Integer(), nullable=True))
    op.add_column('user_session', sa.Column('portal_ok_at', sa.DateTime(), nullable=True))
    op.create_index(op.f('ix_user_session_psid'), 'user_session', ['psid'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_user_session_psid'), table_name='user_session')
    op.drop_column('user_session', 'portal_ok_at')
    op.drop_column('user_session', 'grace_s')
    op.drop_column('user_session', 'abs_until')
    op.drop_column('user_session', 'idle_s')
    op.drop_column('user_session', 'gver')
    op.drop_column('user_session', 'backoffice')
    op.drop_column('user_session', 'via')
    op.drop_column('user_session', 'psid')
    op.drop_constraint(op.f('uq_user_portal_uid'), 'user', type_='unique')
    op.drop_column('user', 'synced_at')
    op.drop_column('user', 'disabled_at')
    op.drop_column('user', 'kind')
    op.drop_column('user', 'portal_uid')
    op.drop_index(op.f('ix_ticket_issue_psid'), table_name='ticket_issue')
    op.drop_index(op.f('ix_ticket_issue_project'), table_name='ticket_issue')
    op.drop_index(op.f('ix_ticket_issue_issued_at'), table_name='ticket_issue')
    op.drop_table('ticket_issue')
    op.drop_table('rescue_token')
    op.drop_table('portal_grant')
    op.drop_table('portal_project')
    op.drop_index(op.f('ix_entry_ticket_exp'), table_name='entry_ticket')
    op.drop_table('entry_ticket')
