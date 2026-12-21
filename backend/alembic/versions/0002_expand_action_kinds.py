"""Expand workspace action kinds.

Revision ID: 0002
Revises: 0001
"""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


OLD_CONSTRAINT = "kind IN ('GMAIL_DRAFT', 'CALENDAR_EVENT')"

NEW_CONSTRAINT = (
    "kind IN ("
    "'GMAIL_DRAFT', "
    "'CALENDAR_EVENT', "
    "'SHEET_ADD_TASK', "
    "'SHEET_UPDATE_STATUS', "
    "'CALENDAR_RESCHEDULE'"
    ")"
)


def upgrade() -> None:
    op.drop_constraint(
        "ck_actions_kind",
        "actions",
        type_="check",
    )

    op.create_check_constraint(
        "ck_actions_kind",
        "actions",
        NEW_CONSTRAINT,
    )


def downgrade() -> None:
    connection = op.get_bind()

    count = connection.execute(
        sa.text(
            "SELECT COUNT(*) FROM actions "
            "WHERE kind NOT IN "
            "('GMAIL_DRAFT', 'CALENDAR_EVENT')"
        )
    ).scalar_one()

    if count:
        raise RuntimeError("Cannot downgrade while advanced " "workspace actions exist")

    op.drop_constraint(
        "ck_actions_kind",
        "actions",
        type_="check",
    )

    op.create_check_constraint(
        "ck_actions_kind",
        "actions",
        OLD_CONSTRAINT,
    )
