"""add redteam_requests table

Revision ID: d388695f9880
Revises: 6602cd38af35
Create Date: 2026-07-30 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd388695f9880'
down_revision: Union[str, Sequence[str], None] = '6602cd38af35'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('redteam_requests',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('client_request_id', sa.String(), nullable=True),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('target_key', sa.String(), nullable=False),
    sa.Column('framework', sa.String(), nullable=False),
    sa.Column('provider', sa.String(), nullable=False),
    sa.Column('model', sa.String(), nullable=False),
    sa.Column('requested_by', sa.String(), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('gate_decision', sa.String(), nullable=True),
    sa.Column('new_regression_cases', sa.Integer(), nullable=True),
    sa.Column('error', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_redteam_requests_client_request_id', 'redteam_requests', ['client_request_id'], unique=True)
    op.create_index(op.f('ix_redteam_requests_status'), 'redteam_requests', ['status'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_redteam_requests_status'), table_name='redteam_requests')
    op.drop_index('ix_redteam_requests_client_request_id', table_name='redteam_requests')
    op.drop_table('redteam_requests')
