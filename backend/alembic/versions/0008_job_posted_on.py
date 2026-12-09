"""job posted_on; rows from the pre-Alembic database marked "old"

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-09

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('posted_on', sa.Date(), nullable=True))
        batch_op.create_index(batch_op.f('ix_jobs_posted_on'), ['posted_on'], unique=False)
    # Jobs copied from the pre-Alembic database have no source and no posting date, so their age is
    # unknown: hide them (deadlines.open_jobs_filter) until a fetch lists them again with a date.
    op.execute("UPDATE jobs SET source = 'old' WHERE source = ''")


def downgrade() -> None:
    op.execute("UPDATE jobs SET source = '' WHERE source = 'old'")
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_jobs_posted_on'))
        batch_op.drop_column('posted_on')
