"""045 - PerX Voice PSTN MVP state and LiveKit routing metadata.

Extends the pre-existing communications core; it does not create SIP trunks.
Those remain managed in DIDWW and LiveKit and their immutable IDs are stored
only after an explicit provisioning operation.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "045_perx_voice_pstn_mvp"
down_revision = "044_portal_uploads_bucket"
branch_labels = None
depends_on = None


def _json_type():
    return postgresql.JSONB(astext_type=sa.Text()) if op.get_bind().dialect.name == "postgresql" else sa.JSON()


def upgrade() -> None:
    op.add_column("communication_sessions", sa.Column("answered_by_user_id", sa.String(), nullable=True))
    op.add_column("communication_sessions", sa.Column("answer_claimed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_communication_sessions_answered_by_user",
        "communication_sessions",
        "users",
        ["answered_by_user_id"],
        ["id"],
    )
    op.create_index(
        "ix_communication_sessions_answered_by_user_id",
        "communication_sessions",
        ["answered_by_user_id"],
    )

    op.add_column("communication_calls", sa.Column("phone_number_id", sa.String(), nullable=True))
    op.add_column("communication_calls", sa.Column("livekit_sip_call_id", sa.String(), nullable=True))
    op.add_column("communication_calls", sa.Column("livekit_sip_call_id_full", sa.String(), nullable=True))
    op.add_column("communication_calls", sa.Column("livekit_participant_identity", sa.String(), nullable=True))
    op.add_column("communication_calls", sa.Column("ring_started_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_communication_calls_phone_number",
        "communication_calls",
        "communication_phone_numbers",
        ["phone_number_id"],
        ["id"],
    )
    op.create_index("ix_communication_calls_phone_number_id", "communication_calls", ["phone_number_id"])
    op.create_index("ix_communication_calls_livekit_sip_call_id", "communication_calls", ["livekit_sip_call_id"])
    op.create_index(
        "ix_communication_calls_livekit_sip_call_id_full",
        "communication_calls",
        ["livekit_sip_call_id_full"],
    )
    op.create_index(
        "ix_communication_calls_livekit_participant_identity",
        "communication_calls",
        ["livekit_participant_identity"],
    )

    op.add_column("communication_phone_numbers", sa.Column("assigned_user_id", sa.String(), nullable=True))
    op.add_column("communication_phone_numbers", sa.Column("outbound_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("communication_phone_numbers", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("communication_phone_numbers", sa.Column("inbound_livekit_trunk_id", sa.String(), nullable=True))
    op.add_column("communication_phone_numbers", sa.Column("outbound_livekit_trunk_id", sa.String(), nullable=True))
    op.add_column("communication_phone_numbers", sa.Column("routing_config_json", _json_type(), nullable=True))
    op.add_column(
        "communication_phone_numbers",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_foreign_key(
        "fk_communication_phone_numbers_assigned_user",
        "communication_phone_numbers",
        "users",
        ["assigned_user_id"],
        ["id"],
    )
    op.create_index(
        "ix_communication_phone_numbers_assigned_user_id",
        "communication_phone_numbers",
        ["assigned_user_id"],
    )
    op.create_index(
        "ix_communication_phone_numbers_inbound_livekit_trunk_id",
        "communication_phone_numbers",
        ["inbound_livekit_trunk_id"],
    )
    op.create_index(
        "ix_communication_phone_numbers_outbound_livekit_trunk_id",
        "communication_phone_numbers",
        ["outbound_livekit_trunk_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_communication_phone_numbers_outbound_livekit_trunk_id", table_name="communication_phone_numbers")
    op.drop_index("ix_communication_phone_numbers_inbound_livekit_trunk_id", table_name="communication_phone_numbers")
    op.drop_index("ix_communication_phone_numbers_assigned_user_id", table_name="communication_phone_numbers")
    op.drop_constraint("fk_communication_phone_numbers_assigned_user", "communication_phone_numbers", type_="foreignkey")
    op.drop_column("communication_phone_numbers", "updated_at")
    op.drop_column("communication_phone_numbers", "routing_config_json")
    op.drop_column("communication_phone_numbers", "outbound_livekit_trunk_id")
    op.drop_column("communication_phone_numbers", "inbound_livekit_trunk_id")
    op.drop_column("communication_phone_numbers", "is_active")
    op.drop_column("communication_phone_numbers", "outbound_enabled")
    op.drop_column("communication_phone_numbers", "assigned_user_id")

    op.drop_index("ix_communication_calls_livekit_participant_identity", table_name="communication_calls")
    op.drop_index("ix_communication_calls_livekit_sip_call_id_full", table_name="communication_calls")
    op.drop_index("ix_communication_calls_livekit_sip_call_id", table_name="communication_calls")
    op.drop_index("ix_communication_calls_phone_number_id", table_name="communication_calls")
    op.drop_constraint("fk_communication_calls_phone_number", "communication_calls", type_="foreignkey")
    op.drop_column("communication_calls", "ring_started_at")
    op.drop_column("communication_calls", "livekit_participant_identity")
    op.drop_column("communication_calls", "livekit_sip_call_id_full")
    op.drop_column("communication_calls", "livekit_sip_call_id")
    op.drop_column("communication_calls", "phone_number_id")

    op.drop_index("ix_communication_sessions_answered_by_user_id", table_name="communication_sessions")
    op.drop_constraint("fk_communication_sessions_answered_by_user", "communication_sessions", type_="foreignkey")
    op.drop_column("communication_sessions", "answer_claimed_at")
    op.drop_column("communication_sessions", "answered_by_user_id")
