"""English text on the same case card.

Revision ID: 0003_card_translations
Revises: 0002_login_challenges
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_card_translations"
down_revision = "0002_login_challenges"
branch_labels = None
depends_on = None


def _missing(table: str, column: str) -> bool:
    names = {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}
    return column not in names


def upgrade() -> None:
    # A new database already receives these columns from the initial create_all.
    if _missing("categories", "title_en"):
        op.add_column("categories", sa.Column("title_en", sa.String(200), nullable=False, server_default=""))
    if _missing("categories", "description_en"):
        op.add_column("categories", sa.Column("description_en", sa.Text(), nullable=False, server_default=""))
    if _missing("materials", "title_en"):
        op.add_column("materials", sa.Column("title_en", sa.String(200), nullable=False, server_default=""))
    if _missing("materials", "summary_en"):
        op.add_column("materials", sa.Column("summary_en", sa.Text(), nullable=False, server_default=""))
    if _missing("materials", "content_outline_en"):
        op.add_column("materials", sa.Column("content_outline_en", sa.Text(), nullable=False, server_default=""))
    if _missing("materials", "body_html_en"):
        op.add_column("materials", sa.Column("body_html_en", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    if not _missing("materials", "body_html_en"):
        op.drop_column("materials", "body_html_en")
    if not _missing("materials", "content_outline_en"):
        op.drop_column("materials", "content_outline_en")
    if not _missing("materials", "summary_en"):
        op.drop_column("materials", "summary_en")
    if not _missing("materials", "title_en"):
        op.drop_column("materials", "title_en")
    if not _missing("categories", "description_en"):
        op.drop_column("categories", "description_en")
    if not _missing("categories", "title_en"):
        op.drop_column("categories", "title_en")
