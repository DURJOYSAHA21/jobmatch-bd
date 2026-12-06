"""jobs.source: where each job came from (see app/compliance.py)

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.add_column(sa.Column("source", sa.String(length=40), nullable=False, server_default=""))
        batch_op.create_index("ix_jobs_source", ["source"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.drop_index("ix_jobs_source")
        batch_op.drop_column("source")
