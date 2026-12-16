"""cv_documents.review: a tailored CV's AI changes and the person's decisions

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('cv_documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('review', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('cv_documents', schema=None) as batch_op:
        batch_op.drop_column('review')
