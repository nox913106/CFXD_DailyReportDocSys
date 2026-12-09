"""v5.0.0 baseline：v4.52.0 的完整資料表結構（PostgreSQL）。

新安裝：flask db upgrade 建立全部資料表，再執行 flask seed 寫入主檔。
舊版（SQLite）主機：rallydrs migrate-legacy 先在空的資料庫升級到這一版，再由 flask migrate-from-sqlite 轉入資料。
必填欄位附資料庫端預設值（server_default），原生 SQL 與轉換程式寫入時不必每欄都給。

Revision ID: v5_0_0_baseline
Revises: 
Create Date: 2026-12-09 00:29:26.752422

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'v5_0_0_baseline'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ai_provider',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=128), nullable=False),
    sa.Column('preset', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('priority', sa.Integer(), server_default='100', nullable=False),
    sa.Column('base_url', sa.String(length=512), nullable=True),
    sa.Column('model', sa.String(length=256), nullable=True),
    sa.Column('deployment', sa.String(length=256), nullable=True),
    sa.Column('api_version', sa.String(length=32), nullable=True),
    sa.Column('region', sa.String(length=32), nullable=True),
    sa.Column('api_key_enc', sa.Text(), nullable=True),
    sa.Column('api_key_hint', sa.String(length=8), nullable=True),
    sa.Column('external', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('send_temperature', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('token_param', sa.String(length=32), nullable=True),
    sa.Column('extra_body', sa.Text(), nullable=True),
    sa.Column('billing', sa.String(length=16), server_default='token', nullable=False),
    sa.Column('currency', sa.String(length=8), nullable=True),
    sa.Column('price_in', sa.Float(), nullable=True),
    sa.Column('price_out', sa.Float(), nullable=True),
    sa.Column('monthly_budget', sa.Float(), nullable=True),
    sa.Column('monthly_fee', sa.Float(), nullable=True),
    sa.Column('monthly_token_quota', sa.Integer(), nullable=True),
    sa.Column('reset_day', sa.Integer(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('last_test_at', sa.DateTime(), nullable=True),
    sa.Column('last_test_ok', sa.Boolean(), nullable=True),
    sa.Column('last_test_msg', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_provider'))
    )
    op.create_table('checklist_item',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('sheet', sa.String(length=16), nullable=False),
    sa.Column('order', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=128), nullable=True),
    sa.Column('no', sa.String(length=16), nullable=True),
    sa.Column('device_type', sa.String(length=128), nullable=True),
    sa.Column('group_item', sa.String(length=16), nullable=True),
    sa.Column('device_name', sa.String(length=128), nullable=True),
    sa.Column('item_no', sa.String(length=16), nullable=False),
    sa.Column('location', sa.String(length=32), nullable=True),
    sa.Column('status_type', sa.String(length=128), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_checklist_item')),
    sa.UniqueConstraint('sheet', 'item_no', name=op.f('uq_checklist_item_sheet_item_no'))
    )
    op.create_index(op.f('ix_checklist_item_sheet'), 'checklist_item', ['sheet'], unique=False)
    op.create_table('login_failure',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('username', sa.String(length=64), nullable=True),
    sa.Column('at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_login_failure'))
    )
    op.create_index(op.f('ix_login_failure_at'), 'login_failure', ['at'], unique=False)
    op.create_index(op.f('ix_login_failure_ip'), 'login_failure', ['ip'], unique=False)
    op.create_index(op.f('ix_login_failure_username'), 'login_failure', ['username'], unique=False)
    op.create_table('screenshot_section',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=8), nullable=False),
    sa.Column('title', sa.String(length=128), nullable=False),
    sa.Column('order', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_screenshot_section')),
    sa.UniqueConstraint('code', name=op.f('uq_screenshot_section_code'))
    )
    op.create_table('teams_message',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('event', sa.String(length=24), nullable=False),
    sa.Column('values', sa.Text(), nullable=True),
    sa.Column('report_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('LOCALTIMESTAMP'), nullable=False),
    sa.Column('sent_at', sa.DateTime(), nullable=True),
    sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('result', sa.String(length=512), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_teams_message'))
    )
    op.create_index(op.f('ix_teams_message_sent_at'), 'teams_message', ['sent_at'], unique=False)
    op.create_table('user',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=128), nullable=False),
    sa.Column('display_name', sa.String(length=256), nullable=True),
    sa.Column('email', sa.String(length=256), nullable=True),
    sa.Column('is_approver', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=True),
    sa.Column('password_hash', sa.String(length=256), nullable=True),
    sa.Column('sys_admin', sa.Boolean(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('last_login', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user')),
    sa.UniqueConstraint('username', name=op.f('uq_user_username'))
    )
    op.create_table('app_setting',
    sa.Column('key', sa.String(length=64), nullable=False),
    sa.Column('value', sa.Text(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['updated_by_id'], ['user.id'], name=op.f('fk_app_setting_updated_by_id_user')),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_app_setting'))
    )
    op.create_table('approval_delegation',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('principal_id', sa.Integer(), nullable=False),
    sa.Column('delegate_id', sa.Integer(), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=True),
    sa.Column('note', sa.String(length=256), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('revoked_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['created_by_id'], ['user.id'], name=op.f('fk_approval_delegation_created_by_id_user')),
    sa.ForeignKeyConstraint(['delegate_id'], ['user.id'], name=op.f('fk_approval_delegation_delegate_id_user')),
    sa.ForeignKeyConstraint(['principal_id'], ['user.id'], name=op.f('fk_approval_delegation_principal_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_delegation'))
    )
    op.create_index(op.f('ix_approval_delegation_delegate_id'), 'approval_delegation', ['delegate_id'], unique=False)
    op.create_index(op.f('ix_approval_delegation_principal_id'), 'approval_delegation', ['principal_id'], unique=False)
    op.create_table('audit_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=24), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=True),
    sa.Column('target', sa.String(length=256), nullable=True),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['actor_id'], ['user.id'], name=op.f('fk_audit_log_actor_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    op.create_table('maint_job',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('trigger', sa.String(length=16), nullable=True),
    sa.Column('param', sa.String(length=256), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('requested_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('started_at', sa.DateTime(), nullable=True),
    sa.Column('finished_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['requested_by_id'], ['user.id'], name=op.f('fk_maint_job_requested_by_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_maint_job'))
    )
    op.create_table('report',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_date', sa.Date(), nullable=False),
    sa.Column('doc_no', sa.String(length=64), nullable=False),
    sa.Column('contractor_doc_no', sa.String(length=64), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='0', nullable=False),
    sa.Column('issue_purpose', sa.String(length=64), nullable=True),
    sa.Column('inspection_time', sa.String(length=16), nullable=True),
    sa.Column('author_id', sa.Integer(), nullable=False),
    sa.Column('approver_id', sa.Integer(), nullable=True),
    sa.Column('approver_name', sa.String(length=128), nullable=True),
    sa.Column('status', sa.String(length=16), server_default='draft', nullable=False),
    sa.Column('submitted_at', sa.DateTime(), nullable=True),
    sa.Column('submitted_by_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_by_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(), nullable=True),
    sa.Column('review_comment', sa.Text(), nullable=True),
    sa.Column('void_reason', sa.Text(), nullable=True),
    sa.Column('voided_at', sa.DateTime(), nullable=True),
    sa.Column('voided_by_id', sa.Integer(), nullable=True),
    sa.Column('void_request_reason', sa.Text(), nullable=True),
    sa.Column('void_requested_at', sa.DateTime(), nullable=True),
    sa.Column('void_requested_by_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_on_behalf_of_id', sa.Integer(), nullable=True),
    sa.Column('inspection_summary', sa.Text(), nullable=True),
    sa.Column('first_line_officer', sa.String(length=128), nullable=True),
    sa.Column('second_line_support', sa.String(length=256), nullable=True),
    sa.Column('onsite_summary', sa.Text(), nullable=True),
    sa.Column('alarm_new', sa.Integer(), nullable=True),
    sa.Column('alarm_known', sa.Integer(), nullable=True),
    sa.Column('alarm_false', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.Column('import_meta', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['approver_id'], ['user.id'], name=op.f('fk_report_approver_id_user')),
    sa.ForeignKeyConstraint(['author_id'], ['user.id'], name=op.f('fk_report_author_id_user')),
    sa.ForeignKeyConstraint(['reviewed_by_id'], ['user.id'], name=op.f('fk_report_reviewed_by_id_user')),
    sa.ForeignKeyConstraint(['reviewed_on_behalf_of_id'], ['user.id'], name=op.f('fk_report_reviewed_on_behalf_of_id_user')),
    sa.ForeignKeyConstraint(['submitted_by_id'], ['user.id'], name=op.f('fk_report_submitted_by_id_user')),
    sa.ForeignKeyConstraint(['updated_by_id'], ['user.id'], name=op.f('fk_report_updated_by_id_user')),
    sa.ForeignKeyConstraint(['void_requested_by_id'], ['user.id'], name=op.f('fk_report_void_requested_by_id_user')),
    sa.ForeignKeyConstraint(['voided_by_id'], ['user.id'], name=op.f('fk_report_voided_by_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_report')),
    sa.UniqueConstraint('report_date', name=op.f('uq_report_report_date'))
    )
    op.create_index(op.f('ix_report_status'), 'report', ['status'], unique=False)
    op.create_table('user_session',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('last_seen', sa.DateTime(), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=200), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_user_session_user_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_session'))
    )
    op.create_index(op.f('ix_user_session_user_id'), 'user_session', ['user_id'], unique=False)
    op.create_table('alarm_summary_row',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('order', sa.Integer(), nullable=True),
    sa.Column('category', sa.String(length=64), nullable=True),
    sa.Column('item', sa.String(length=32), nullable=True),
    sa.Column('device_name', sa.String(length=128), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('false_alarm', sa.String(length=1), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_alarm_summary_row_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alarm_summary_row'))
    )
    op.create_index(op.f('ix_alarm_summary_row_report_id'), 'alarm_summary_row', ['report_id'], unique=False)
    op.create_table('check_report',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('stage', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('LOCALTIMESTAMP'), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('markdown', sa.Text(), nullable=False),
    sa.Column('errors', sa.Integer(), nullable=True),
    sa.Column('warnings', sa.Integer(), nullable=True),
    sa.Column('infos', sa.Integer(), nullable=True),
    sa.Column('file_path', sa.String(length=512), nullable=True),
    sa.Column('ai_status', sa.String(length=12), nullable=True),
    sa.Column('ai_markdown', sa.Text(), nullable=True),
    sa.Column('ai_model', sa.String(length=128), nullable=True),
    sa.Column('ai_error', sa.Text(), nullable=True),
    sa.Column('ai_started_at', sa.DateTime(), nullable=True),
    sa.Column('ai_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['created_by_id'], ['user.id'], name=op.f('fk_check_report_created_by_id_user')),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_check_report_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_check_report'))
    )
    op.create_index(op.f('ix_check_report_ai_status'), 'check_report', ['ai_status'], unique=False)
    op.create_index(op.f('ix_check_report_report_id'), 'check_report', ['report_id'], unique=False)
    op.create_table('checklist_result',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('result', sa.String(length=1), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('not_launched', sa.Boolean(), nullable=True),
    sa.Column('reported', sa.Boolean(), nullable=True),
    sa.ForeignKeyConstraint(['item_id'], ['checklist_item.id'], name=op.f('fk_checklist_result_item_id_checklist_item')),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_checklist_result_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_checklist_result')),
    sa.UniqueConstraint('report_id', 'item_id', name=op.f('uq_checklist_result_report_id_item_id'))
    )
    op.create_index(op.f('ix_checklist_result_report_id'), 'checklist_result', ['report_id'], unique=False)
    op.create_table('delivery',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('state', sa.String(length=12), server_default='scheduled', nullable=False),
    sa.Column('closed_at', sa.DateTime(), server_default=sa.text('LOCALTIMESTAMP'), nullable=False),
    sa.Column('closed_by_id', sa.Integer(), nullable=True),
    sa.Column('run_after', sa.DateTime(), nullable=False),
    sa.Column('steps', sa.Text(), nullable=True),
    sa.Column('pdf_path', sa.String(length=512), nullable=True),
    sa.Column('pdf_name', sa.String(length=256), nullable=True),
    sa.Column('pdf_size', sa.Integer(), nullable=True),
    sa.Column('pdf_md5', sa.String(length=32), nullable=True),
    sa.Column('pdf_sha256', sa.String(length=64), nullable=True),
    sa.Column('sp_item_id', sa.String(length=128), nullable=True),
    sa.Column('sp_web_url', sa.Text(), nullable=True),
    sa.Column('share_url', sa.Text(), nullable=True),
    sa.Column('mail_to', sa.Text(), nullable=True),
    sa.Column('mail_sent_at', sa.DateTime(), nullable=True),
    sa.Column('finished_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['closed_by_id'], ['user.id'], name=op.f('fk_delivery_closed_by_id_user')),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_delivery_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_delivery')),
    sa.UniqueConstraint('report_id', name=op.f('uq_delivery_report_id'))
    )
    op.create_index(op.f('ix_delivery_state'), 'delivery', ['state'], unique=False)
    op.create_table('issue_record',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('received_by', sa.String(length=128), nullable=True),
    sa.Column('received_from', sa.String(length=128), nullable=True),
    sa.Column('received_time', sa.String(length=64), nullable=True),
    sa.Column('report_by', sa.String(length=128), nullable=True),
    sa.Column('reporter_phone', sa.String(length=64), nullable=True),
    sa.Column('issue_type', sa.String(length=128), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=128), nullable=True),
    sa.Column('further_action', sa.Text(), nullable=True),
    sa.Column('jira', sa.String(length=128), nullable=True),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_issue_record_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_issue_record'))
    )
    op.create_index(op.f('ix_issue_record_report_id'), 'issue_record', ['report_id'], unique=False)
    op.create_table('onsite_record',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('personnel', sa.String(length=256), nullable=True),
    sa.Column('recorded_by', sa.String(length=128), nullable=True),
    sa.Column('time', sa.String(length=64), nullable=True),
    sa.Column('title', sa.String(length=256), nullable=True),
    sa.Column('status', sa.String(length=128), nullable=True),
    sa.Column('further_action', sa.Text(), nullable=True),
    sa.Column('jira', sa.String(length=128), nullable=True),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_onsite_record_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_onsite_record'))
    )
    op.create_index(op.f('ix_onsite_record_report_id'), 'onsite_record', ['report_id'], unique=False)
    op.create_table('report_image',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('section_id', sa.Integer(), nullable=True),
    sa.Column('filename', sa.String(length=128), nullable=False),
    sa.Column('original_name', sa.String(length=256), nullable=True),
    sa.Column('order', sa.Integer(), nullable=True),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('ocr_status', sa.String(length=12), nullable=True),
    sa.Column('ocr_result', sa.Text(), nullable=True),
    sa.Column('ocr_error', sa.Text(), nullable=True),
    sa.Column('ocr_started_at', sa.DateTime(), nullable=True),
    sa.Column('ocr_at', sa.DateTime(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('dhash', sa.String(length=16), nullable=True),
    sa.Column('source_path', sa.String(length=512), nullable=True),
    sa.Column('place_source', sa.String(length=12), nullable=True),
    sa.Column('stage_note', sa.String(length=256), nullable=True),
    sa.Column('placed_by_id', sa.Integer(), nullable=True),
    sa.Column('placed_at', sa.DateTime(), nullable=True),
    sa.Column('misplaced', sa.Boolean(), nullable=True),
    sa.ForeignKeyConstraint(['placed_by_id'], ['user.id'], name=op.f('fk_report_image_placed_by_id_user')),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_report_image_report_id_report')),
    sa.ForeignKeyConstraint(['section_id'], ['screenshot_section.id'], name=op.f('fk_report_image_section_id_screenshot_section')),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['user.id'], name=op.f('fk_report_image_uploaded_by_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_report_image'))
    )
    op.create_index(op.f('ix_report_image_ocr_status'), 'report_image', ['ocr_status'], unique=False)
    op.create_index(op.f('ix_report_image_report_id'), 'report_image', ['report_id'], unique=False)
    op.create_index(op.f('ix_report_image_sha256'), 'report_image', ['sha256'], unique=False)
    op.create_table('review_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=24), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=False),
    sa.Column('on_behalf_of_id', sa.Integer(), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['actor_id'], ['user.id'], name=op.f('fk_review_log_actor_id_user')),
    sa.ForeignKeyConstraint(['on_behalf_of_id'], ['user.id'], name=op.f('fk_review_log_on_behalf_of_id_user')),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_review_log_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_review_log'))
    )
    op.create_index(op.f('ix_review_log_report_id'), 'review_log', ['report_id'], unique=False)
    op.create_table('system_update_record',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('system_name', sa.String(length=256), nullable=True),
    sa.Column('update_personnel', sa.String(length=256), nullable=True),
    sa.Column('backup_support', sa.String(length=256), nullable=True),
    sa.Column('time_period', sa.String(length=128), nullable=True),
    sa.Column('risk_info', sa.Text(), nullable=True),
    sa.Column('logbook_updated', sa.String(length=32), nullable=True),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_system_update_record_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_system_update_record'))
    )
    op.create_index(op.f('ix_system_update_record_report_id'), 'system_update_record', ['report_id'], unique=False)
    op.create_table('true_alarm_record',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('report_id', sa.Integer(), nullable=False),
    sa.Column('alarm_item', sa.String(length=256), nullable=True),
    sa.Column('start_time', sa.String(length=64), nullable=True),
    sa.Column('end_time', sa.String(length=64), nullable=True),
    sa.Column('checked_by', sa.String(length=128), nullable=True),
    sa.Column('recorded_by', sa.String(length=128), nullable=True),
    sa.Column('status', sa.String(length=128), nullable=True),
    sa.Column('follow_up', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['report_id'], ['report.id'], name=op.f('fk_true_alarm_record_report_id_report')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_true_alarm_record'))
    )
    op.create_index(op.f('ix_true_alarm_record_report_id'), 'true_alarm_record', ['report_id'], unique=False)
    op.create_table('ai_usage',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('provider_id', sa.Integer(), nullable=True),
    sa.Column('provider_name', sa.String(length=128), nullable=True),
    sa.Column('check_report_id', sa.Integer(), nullable=True),
    sa.Column('purpose', sa.String(length=16), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('LOCALTIMESTAMP'), nullable=False),
    sa.Column('ok', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('model', sa.String(length=256), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=True),
    sa.Column('output_tokens', sa.Integer(), nullable=True),
    sa.Column('cost', sa.Float(), nullable=True),
    sa.Column('currency', sa.String(length=8), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['check_report_id'], ['check_report.id'], name=op.f('fk_ai_usage_check_report_id_check_report'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['provider_id'], ['ai_provider.id'], name=op.f('fk_ai_usage_provider_id_ai_provider'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_usage'))
    )
    op.create_index(op.f('ix_ai_usage_created_at'), 'ai_usage', ['created_at'], unique=False)
    op.create_index(op.f('ix_ai_usage_provider_id'), 'ai_usage', ['provider_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_ai_usage_provider_id'), table_name='ai_usage')
    op.drop_index(op.f('ix_ai_usage_created_at'), table_name='ai_usage')
    op.drop_table('ai_usage')
    op.drop_index(op.f('ix_true_alarm_record_report_id'), table_name='true_alarm_record')
    op.drop_table('true_alarm_record')
    op.drop_index(op.f('ix_system_update_record_report_id'), table_name='system_update_record')
    op.drop_table('system_update_record')
    op.drop_index(op.f('ix_review_log_report_id'), table_name='review_log')
    op.drop_table('review_log')
    op.drop_index(op.f('ix_report_image_sha256'), table_name='report_image')
    op.drop_index(op.f('ix_report_image_report_id'), table_name='report_image')
    op.drop_index(op.f('ix_report_image_ocr_status'), table_name='report_image')
    op.drop_table('report_image')
    op.drop_index(op.f('ix_onsite_record_report_id'), table_name='onsite_record')
    op.drop_table('onsite_record')
    op.drop_index(op.f('ix_issue_record_report_id'), table_name='issue_record')
    op.drop_table('issue_record')
    op.drop_index(op.f('ix_delivery_state'), table_name='delivery')
    op.drop_table('delivery')
    op.drop_index(op.f('ix_checklist_result_report_id'), table_name='checklist_result')
    op.drop_table('checklist_result')
    op.drop_index(op.f('ix_check_report_report_id'), table_name='check_report')
    op.drop_index(op.f('ix_check_report_ai_status'), table_name='check_report')
    op.drop_table('check_report')
    op.drop_index(op.f('ix_alarm_summary_row_report_id'), table_name='alarm_summary_row')
    op.drop_table('alarm_summary_row')
    op.drop_index(op.f('ix_user_session_user_id'), table_name='user_session')
    op.drop_table('user_session')
    op.drop_index(op.f('ix_report_status'), table_name='report')
    op.drop_table('report')
    op.drop_table('maint_job')
    op.drop_table('audit_log')
    op.drop_index(op.f('ix_approval_delegation_principal_id'), table_name='approval_delegation')
    op.drop_index(op.f('ix_approval_delegation_delegate_id'), table_name='approval_delegation')
    op.drop_table('approval_delegation')
    op.drop_table('app_setting')
    op.drop_table('user')
    op.drop_index(op.f('ix_teams_message_sent_at'), table_name='teams_message')
    op.drop_table('teams_message')
    op.drop_table('screenshot_section')
    op.drop_index(op.f('ix_login_failure_username'), table_name='login_failure')
    op.drop_index(op.f('ix_login_failure_ip'), table_name='login_failure')
    op.drop_index(op.f('ix_login_failure_at'), table_name='login_failure')
    op.drop_table('login_failure')
    op.drop_index(op.f('ix_checklist_item_sheet'), table_name='checklist_item')
    op.drop_table('checklist_item')
    op.drop_table('ai_provider')
