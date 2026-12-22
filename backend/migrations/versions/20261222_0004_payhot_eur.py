"""Allow euro orders for the foreign PayHot checkout.

Revision ID: 0004_payhot_eur
Revises: 0003_card_translations
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_payhot_eur"
down_revision = "0003_card_translations"
branch_labels = None
depends_on = None

NEW = "currency IN ('RUB', 'XTR', 'EUR')"
OLD = "currency IN ('RUB', 'XTR')"


def _currency_checks() -> list[dict]:
    return [
        item
        for item in sa.inspect(op.get_bind()).get_check_constraints("orders")
        if "currency" in (item.get("sqltext") or "")
    ]


def upgrade() -> None:
    checks = _currency_checks()
    if any("EUR" in (item.get("sqltext") or "") for item in checks):
        return
    for item in checks:
        op.drop_constraint(op.f(item["name"]), "orders", type_="check")
    op.create_check_constraint("currency", "orders", NEW)


def downgrade() -> None:
    checks = _currency_checks()
    for item in checks:
        op.drop_constraint(op.f(item["name"]), "orders", type_="check")
    op.create_check_constraint("currency", "orders", OLD)
