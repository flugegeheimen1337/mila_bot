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


def upgrade() -> None:
    op.add_column("categories", sa.Column("title_en", sa.String(200), nullable=False, server_default=""))
    op.add_column("categories", sa.Column("description_en", sa.Text(), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("title_en", sa.String(200), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("summary_en", sa.Text(), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("content_outline_en", sa.Text(), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("body_html_en", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("materials", "body_html_en")
    op.drop_column("materials", "content_outline_en")
    op.drop_column("materials", "summary_en")
    op.drop_column("materials", "title_en")
    op.drop_column("categories", "description_en")
    op.drop_column("categories", "title_en")
