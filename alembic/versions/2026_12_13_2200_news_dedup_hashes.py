"""add normalized news hashes for duplicate prevention"""

import hashlib
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "news_dedup_hashes_001"
down_revision: str | Sequence[str] | None = "post_telegram_001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _hash(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).lower()
    words = "".join(char if char.isalnum() else " " for char in normalized).split()
    return hashlib.sha256(" ".join(words).encode("utf-8")).hexdigest()


def upgrade() -> None:
    op.add_column(
        "news_items", sa.Column("title_hash", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "news_items", sa.Column("content_hash", sa.String(length=64), nullable=True)
    )

    news_items = sa.table(
        "news_items",
        sa.column("id", sa.String()),
        sa.column("title", sa.String()),
        sa.column("summary", sa.Text()),
        sa.column("raw_text", sa.Text()),
        sa.column("title_hash", sa.String(64)),
        sa.column("content_hash", sa.String(64)),
    )
    connection = op.get_bind()
    rows = (
        connection.execute(
            sa.select(
                news_items.c.id,
                news_items.c.title,
                news_items.c.summary,
                news_items.c.raw_text,
            )
        )
        .mappings()
        .all()
    )

    seen_titles: set[str] = set()
    seen_content: set[str] = set()
    for row in rows:
        current_title_hash = _hash(row["title"])
        current_content_hash = _hash(row["raw_text"] or row["summary"])
        title_value = (
            current_title_hash if current_title_hash not in seen_titles else None
        )
        content_value = (
            current_content_hash if current_content_hash not in seen_content else None
        )
        seen_titles.add(current_title_hash)
        seen_content.add(current_content_hash)
        connection.execute(
            news_items.update()
            .where(news_items.c.id == row["id"])
            .values(title_hash=title_value, content_hash=content_value)
        )

    op.create_unique_constraint(
        "uq_news_items_title_hash", "news_items", ["title_hash"]
    )
    op.create_unique_constraint(
        "uq_news_items_content_hash", "news_items", ["content_hash"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_news_items_content_hash", "news_items", type_="unique")
    op.drop_constraint("uq_news_items_title_hash", "news_items", type_="unique")
    op.drop_column("news_items", "content_hash")
    op.drop_column("news_items", "title_hash")
