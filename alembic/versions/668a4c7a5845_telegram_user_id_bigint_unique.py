"""telegram_user_id bigint unique

Revision ID: 668a4c7a5845
Revises: 70c515e39b26
Create Date: 2026-11-30 12:26:55.631837

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '668a4c7a5845'
down_revision: Union[str, Sequence[str], None] = '70c515e39b26'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.alter_column(
        'drivers', 'telegram_user_id',
        existing_type=sa.INTEGER(),
        type_=sa.BigInteger(),
        existing_nullable=True,
    )
    op.create_unique_constraint('drivers_telegram_user_id_key', 'drivers', ['telegram_user_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('drivers_telegram_user_id_key', 'drivers', type_='unique')
    op.alter_column(
        'drivers', 'telegram_user_id',
        existing_type=sa.BigInteger(),
        type_=sa.INTEGER(),
        existing_nullable=True,
    )
