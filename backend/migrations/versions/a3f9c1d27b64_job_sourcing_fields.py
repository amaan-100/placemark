"""jobs: sourcing fields (description, posted date, level, salary, attribution)

Revision ID: a3f9c1d27b64
Revises: c4f8a2d61b73
Create Date: 2026-12-29 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3f9c1d27b64'
down_revision: Union[str, Sequence[str], None] = 'c4f8a2d61b73'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('search_location', sa.String(length=120), nullable=False, server_default=''))
    op.add_column('jobs', sa.Column('description', sa.Text(), nullable=False, server_default=''))
    op.add_column('jobs', sa.Column('posted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('jobs', sa.Column('seniority', sa.String(length=32), nullable=False, server_default=''))
    op.add_column('jobs', sa.Column('employment_type', sa.String(length=64), nullable=False, server_default=''))
    op.add_column('jobs', sa.Column('salary', sa.String(length=64), nullable=False, server_default=''))
    op.add_column('jobs', sa.Column('attribution', sa.String(length=64), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('jobs', 'search_location')
    op.drop_column('jobs', 'attribution')
    op.drop_column('jobs', 'salary')
    op.drop_column('jobs', 'employment_type')
    op.drop_column('jobs', 'seniority')
    op.drop_column('jobs', 'posted_at')
    op.drop_column('jobs', 'description')
