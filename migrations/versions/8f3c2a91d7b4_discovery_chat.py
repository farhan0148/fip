"""coverage conversation: discovery_chats

Additive only. One row per customer holding the chat transcript and its current question. The answers themselves
stay in questionnaire_answers.

Revision ID: 8f3c2a91d7b4
Revises: c4a1f09b7e22
Create Date: 2026-11-23 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = '8f3c2a91d7b4'
down_revision = 'c4a1f09b7e22'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'discovery_chats',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('turns', sa.JSON(), nullable=False),
        sa.Column('current', sa.JSON(), nullable=False),
        sa.Column('pending', sa.JSON(), nullable=True),
        sa.Column('finished', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id'),
    )


def downgrade():
    op.drop_table('discovery_chats')
