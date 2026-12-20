"""add telegram message id and unique post news

Revision ID: post_telegram_001
Revises: c91e239d97ee
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "post_telegram_001"
down_revision: str | Sequence[str] | None = "c91e239d97ee"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "posts", sa.Column("telegram_message_id", sa.BigInteger(), nullable=True)
    )
    op.create_index(
        op.f("ix_posts_telegram_message_id"),
        "posts",
        ["telegram_message_id"],
        unique=False,
    )
    op.create_unique_constraint(op.f("uq_posts_news_id"), "posts", ["news_id"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_posts_news_id"), "posts", type_="unique")
    op.drop_index(op.f("ix_posts_telegram_message_id"), table_name="posts")
    op.drop_column("posts", "telegram_message_id")
