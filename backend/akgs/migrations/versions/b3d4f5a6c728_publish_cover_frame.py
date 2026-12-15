"""publish cover frame (2.0.28)

Revision ID: b3d4f5a6c728
Revises: a1c2e3f4b527
Create Date: 2026-12-16 00:10:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'b3d4f5a6c728'
down_revision = 'a1c2e3f4b527'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('publish_queue', schema=None) as batch_op:
        batch_op.add_column(sa.Column('thumb_offset_ms', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('publish_queue', schema=None) as batch_op:
        batch_op.drop_column('thumb_offset_ms')
