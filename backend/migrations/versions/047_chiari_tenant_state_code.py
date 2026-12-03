"""047 - Codice di stato del tenant separato dalla scelta manuale del perito.

`claim_workflows.manual_state_code` conteneva due cose diverse: il codice Chiari importato
per tutte le pratiche e l'ultima scelta fatta dal perito. Qui il codice del tenant passa in
`tenant_state_code`; `manual_state_code` e `manual_state_at` restano solo per le scelte del
perito (si azzerano dove `manual_state_at` è vuoto, cioè dove il valore veniva dall'import).
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "047_chiari_tenant_state_code"
down_revision = "046_perx_voice_pstn_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("claim_workflows", sa.Column("tenant_state_code", sa.String(), nullable=True))
    op.execute(
        "UPDATE claim_workflows SET tenant_state_code = manual_state_code "
        "WHERE tenant_state_code IS NULL AND manual_state_code IS NOT NULL"
    )
    op.execute("UPDATE claim_workflows SET manual_state_code = NULL WHERE manual_state_at IS NULL")
    op.create_index("ix_claim_workflows_tenant_state_code", "claim_workflows", ["tenant_state_code"])


def downgrade() -> None:
    # Ripristina il significato precedente: il codice del tenant torna dove si trovava.
    op.execute(
        "UPDATE claim_workflows SET manual_state_code = tenant_state_code "
        "WHERE manual_state_code IS NULL AND tenant_state_code IS NOT NULL"
    )
    op.drop_index("ix_claim_workflows_tenant_state_code", table_name="claim_workflows")
    op.drop_column("claim_workflows", "tenant_state_code")
