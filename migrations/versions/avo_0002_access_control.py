"""Create the users, their sessions and the audit entries."""

from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _id() -> sa.Column[int]:
    return sa.Column("id", sa.Integer(), primary_key=True)


def _reference(name: str, table: str, nullable: bool = False) -> sa.Column[int]:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id"), nullable=nullable)


def _moment(name: str, nullable: bool = False) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _flag(name: str) -> sa.Column[bool]:
    return sa.Column(name, sa.Boolean(), nullable=False)


def upgrade() -> None:
    op.create_index(
        "uq_tbl_client_id_company_id",
        "tbl_client",
        ["id", "company_id"],
        unique=True,
    )
    op.create_table(
        "tbl_user",
        _id(),
        _reference("company_id", "tbl_company"),
        sa.Column("client_id", sa.Integer(), nullable=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        _flag("has_manager_access"),
        _flag("has_scheduling_access"),
        _flag("has_billing_access"),
        _flag("has_vendor_relations_access"),
        _flag("is_active"),
        sa.Column("failed_sign_ins", sa.Integer(), nullable=False),
        _moment("locked_until", nullable=True),
        _moment("created_at"),
        _moment("updated_at"),
        sa.UniqueConstraint("email", name="uq_tbl_user_email"),
        sa.ForeignKeyConstraint(
            ["client_id", "company_id"],
            ["tbl_client.id", "tbl_client.company_id"],
        ),
        sa.CheckConstraint(
            "(role = 'CSR' AND client_id IS NULL) OR (role = 'CLIENT' AND client_id IS NOT NULL)",
            name="ck_tbl_user_role_client",
        ),
        sa.CheckConstraint("role = 'CSR' OR NOT has_manager_access", name="ck_tbl_user_manager"),
    )
    op.create_table(
        "tbl_user_session",
        _id(),
        _reference("user_id", "tbl_user"),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _moment("created_at"),
        _moment("last_seen_at"),
        _moment("expires_at"),
        sa.UniqueConstraint("token_hash", name="uq_tbl_user_session_token_hash"),
    )
    op.create_index("ix_tbl_user_session_user_id", "tbl_user_session", ["user_id"])
    op.create_table(
        "tbl_audit_entry",
        _id(),
        _reference("company_id", "tbl_company"),
        _reference("actor_user_id", "tbl_user", nullable=True),
        sa.Column("actor_text", sa.String(64), nullable=True),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("record_type", sa.String(64), nullable=False),
        sa.Column("record_id", sa.String(64), nullable=False),
        _moment("occurred_at"),
        sa.CheckConstraint(
            "action IN ('create', 'change', 'cancel', 'approve')",
            name="ck_tbl_audit_entry_action",
        ),
        sa.CheckConstraint(
            "(actor_user_id IS NOT NULL AND actor_text IS NULL)"
            " OR (actor_user_id IS NULL AND actor_text IS NOT NULL)",
            name="ck_tbl_audit_entry_actor",
        ),
    )


def downgrade() -> None:
    for table in ("tbl_audit_entry", "tbl_user_session", "tbl_user"):
        op.drop_table(table)
    op.drop_index("uq_tbl_client_id_company_id", table_name="tbl_client")
