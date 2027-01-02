"""Tạo 4 bảng của HOT NEWS"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "articles",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=False, server_default=""),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("canonical_url", sa.Text, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("canonical_url", name="articles_canonical_url_key"),
    )
    op.create_index(
        "articles_published_at_idx", "articles", [sa.text("published_at DESC")]
    )
    op.create_table(
        "digests",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("run_date", sa.Date, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "topics",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "digest_id",
            sa.BigInteger,
            sa.ForeignKey("digests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_id", sa.Uuid, nullable=False),
        sa.Column("rank", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False),
        sa.Column("explanation", sa.Text),
        sa.UniqueConstraint("digest_id", "rank", name="topics_digest_id_rank_key"),
    )
    op.create_index("ix_topics_event_id", "topics", ["event_id"])
    op.create_table(
        "topic_articles",
        sa.Column(
            "topic_id",
            sa.BigInteger,
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "article_id", sa.BigInteger, sa.ForeignKey("articles.id"), primary_key=True
        ),
        sa.Column("position", sa.Integer, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("topic_articles")
    op.drop_table("topics")
    op.drop_table("digests")
    op.drop_table("articles")
