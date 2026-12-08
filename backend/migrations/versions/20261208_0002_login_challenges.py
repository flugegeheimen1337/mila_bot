"""Browser login codes confirmed by the bot.

Revision ID: 0002_login_challenges
Revises: 0001_initial
"""

from alembic import op

revision = "0002_login_challenges"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import LoginChallenge

    LoginChallenge.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("login_challenges")
