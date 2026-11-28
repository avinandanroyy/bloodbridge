
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


blood_group_enum = postgresql.ENUM(
    "A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-",
    name="blood_group_enum",
    create_type=False,
)
eligibility_status_enum = postgresql.ENUM(
    "READY", "COOLING_DOWN",
    name="eligibility_status_enum",
    create_type=False,
)
urgency_enum = postgresql.ENUM(
    "NORMAL", "URGENT", "CRITICAL",
    name="urgency_enum",
    create_type=False,
)
request_status_enum = postgresql.ENUM(
    "OPEN", "MATCHED", "FULFILLED", "CANCELLED",
    name="request_status_enum",
    create_type=False,
)
response_status_enum = postgresql.ENUM(
    "PENDING", "ACCEPTED", "DECLINED",
    name="response_status_enum",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    blood_group_enum.create(bind, checkfirst=True)
    eligibility_status_enum.create(bind, checkfirst=True)
    urgency_enum.create(bind, checkfirst=True)
    request_status_enum.create(bind, checkfirst=True)
    response_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("phone_whatsapp", sa.String(length=20), nullable=True),
        sa.Column("age", sa.SmallInteger(), nullable=True),
        sa.Column("blood_group", blood_group_enum, nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("last_donation_date", sa.Date(), nullable=True),
        sa.Column(
            "eligibility_status",
            eligibility_status_enum,
            nullable=False,
            server_default="READY",
        ),
        sa.Column("next_eligible_date", sa.Date(), nullable=True),
        sa.Column(
            "is_google_verified", sa.Boolean(), nullable=False, server_default="false"
        ),
        sa.Column(
            "is_aadhaar_verified", sa.Boolean(), nullable=False, server_default="false"
        ),
        sa.Column("ekyc_reference_id", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("phone_whatsapp", name="uq_users_phone_whatsapp"),
    )
    op.create_index("ix_users_blood_group", "users", ["blood_group"])
    op.create_index("ix_users_city", "users", ["city"])
    op.create_index("ix_users_eligibility_status", "users", ["eligibility_status"])
    op.create_index("ix_users_next_eligible_date", "users", ["next_eligible_date"])
    op.create_index(
        "ix_users_matching",
        "users",
        ["blood_group", "city", "eligibility_status"],
    )

    op.create_table(
        "blood_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requester_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("patient_name", sa.String(length=255), nullable=False),
        sa.Column("blood_group", blood_group_enum, nullable=False),
        sa.Column("hospital_name", sa.String(length=255), nullable=False),
        sa.Column("city", sa.String(length=120), nullable=False),
        sa.Column(
            "urgency", urgency_enum, nullable=False, server_default="NORMAL"
        ),
        sa.Column(
            "status", request_status_enum, nullable=False, server_default="OPEN"
        ),
        sa.Column("matched_donor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["requester_id"],
            ["users.id"],
            name="fk_blood_requests_requester_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["matched_donor_id"],
            ["users.id"],
            name="fk_blood_requests_matched_donor_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_blood_requests"),
    )
    op.create_index(
        "ix_blood_requests_requester_id", "blood_requests", ["requester_id"]
    )
    op.create_index("ix_blood_requests_status", "blood_requests", ["status"])
    op.create_index(
        "ix_blood_requests_status_created",
        "blood_requests",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_blood_requests_group_city",
        "blood_requests",
        ["blood_group", "city"],
    )

    op.create_table(
        "match_notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("donor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_message_id", sa.String(length=255), nullable=True),
        sa.Column(
            "response_status",
            response_status_enum,
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column(
            "notified_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["blood_requests.id"],
            name="fk_match_notifications_request_id_blood_requests",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["donor_id"],
            ["users.id"],
            name="fk_match_notifications_donor_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_match_notifications"),
    )
    op.create_index(
        "ix_match_notifications_request_id", "match_notifications", ["request_id"]
    )
    op.create_index(
        "ix_match_notifications_donor_id", "match_notifications", ["donor_id"]
    )
    op.create_index(
        "ix_match_notifications_donor_status",
        "match_notifications",
        ["donor_id", "response_status"],
    )


def downgrade() -> None:
    op.drop_table("match_notifications")
    op.drop_table("blood_requests")
    op.drop_table("users")

    bind = op.get_bind()
    response_status_enum.drop(bind, checkfirst=True)
    request_status_enum.drop(bind, checkfirst=True)
    urgency_enum.drop(bind, checkfirst=True)
    eligibility_status_enum.drop(bind, checkfirst=True)
    blood_group_enum.drop(bind, checkfirst=True)
