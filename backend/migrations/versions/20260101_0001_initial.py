"""Initial schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-01-01
"""

from alembic import op

from app.models.base import Base
import app.models.entities  # noqa: F401

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
