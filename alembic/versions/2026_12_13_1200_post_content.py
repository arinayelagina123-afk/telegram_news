"""add post content

Revision ID: post_content_001
Revises: 5d71935e8f10
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'post_content_001'
down_revision: Union[str, Sequence[str], None] = '5d71935e8f10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('posts', sa.Column('content', sa.Text(), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('posts', 'content')
