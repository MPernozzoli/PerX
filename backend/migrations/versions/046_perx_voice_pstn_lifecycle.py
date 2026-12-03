"""046 - Track the device that owns a unified call answer lease.

An inbound call can ring simultaneously on a user's Mac, iPhone, and iPad.
The device that wins ``answer`` is the only one allowed to terminate the media
after the answer has been claimed. This applies to every transport; the SIP
adapter additionally uses the lease to distinguish application acceptance from
SIP/media activation.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "046_perx_voice_pstn_lifecycle"
down_revision = "045_perx_voice_pstn_mvp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("communication_sessions", sa.Column("answered_by_device_id", sa.String(), nullable=True))
    op.create_index(
        "ix_communication_sessions_answered_by_device_id",
        "communication_sessions",
        ["answered_by_device_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_communication_sessions_answered_by_device_id", table_name="communication_sessions")
    op.drop_column("communication_sessions", "answered_by_device_id")
