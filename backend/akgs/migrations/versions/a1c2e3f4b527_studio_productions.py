"""studio productions + publish preview/collaborators/user tags (2.0.27)

Revision ID: a1c2e3f4b527
Revises: 77fadc999cf0
Create Date: 2026-12-15 19:40:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'a1c2e3f4b527'
down_revision = '77fadc999cf0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('productions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('asset_id', sa.Integer(), nullable=False),
    sa.Column('stage', sa.String(length=30), nullable=False),
    sa.Column('steps', sa.JSON(), nullable=False),
    sa.Column('best_preview_id', sa.Integer(), nullable=True),
    sa.Column('options', sa.JSON(), nullable=False),
    sa.Column('captions', sa.JSON(), nullable=False),
    sa.Column('collaborators', sa.JSON(), nullable=False),
    sa.Column('user_tags', sa.JSON(), nullable=False),
    sa.Column('suggested_time', sa.DateTime(), nullable=True),
    sa.Column('time_note', sa.Text(), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('publish_item_id', sa.Integer(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['asset_id'], ['local_assets.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('productions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_productions_asset_id'), ['asset_id'], unique=False)
    with op.batch_alter_table('publish_queue', schema=None) as batch_op:
        batch_op.add_column(sa.Column('preview_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('collaborators', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('user_tags', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('publish_queue', schema=None) as batch_op:
        batch_op.drop_column('user_tags')
        batch_op.drop_column('collaborators')
        batch_op.drop_column('preview_id')
    with op.batch_alter_table('productions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_productions_asset_id'))
    op.drop_table('productions')
