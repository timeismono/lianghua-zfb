"""S09 sim account owner isolation.

Adds sim_accounts.owner_user_id (FK users.id RESTRICT, NOT NULL,
indexed). Existing-row policy: the sim ledger only ever ran in
isolated environments with the switch default off, so no
production rows exist; if rows are present the upgrade refuses
(fail closed) instead of fabricating an owner for them. Downgrade
refuses while sim_accounts has rows (owner binding must not be
silently dropped).

Revision ID: 0029_quant2_s09_sim_owner
Revises: 0028_quant2_s09_sim_ledger
"""
from alembic import op
import sqlalchemy as sa

revision = '0029_quant2_s09_sim_owner'
down_revision = '0028_quant2_s09_sim_ledger'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(
        sa.text('SELECT COUNT(*) FROM sim_accounts')).scalar()
    if count:
        raise RuntimeError(
            f'refusing upgrade: sim_accounts has {count} rows without '
            'an owner; assign owners explicitly before migrating '
            '(never fabricate ownership)')
    with op.batch_alter_table('sim_accounts') as batch:
        batch.add_column(sa.Column(
            'owner_user_id', sa.String(length=36),
            sa.ForeignKey('users.id', ondelete='RESTRICT',
                          name='fk_sim_accounts_owner_user'),
            nullable=False))
    op.create_index('ix_sim_accounts_owner', 'sim_accounts',
                    ['owner_user_id'])


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(
        sa.text('SELECT COUNT(*) FROM sim_accounts')).scalar()
    if count:
        raise RuntimeError(
            f'refusing downgrade: sim_accounts has {count} rows; '
            'dropping owner_user_id would break user isolation')
    op.drop_index('ix_sim_accounts_owner', table_name='sim_accounts')
    with op.batch_alter_table('sim_accounts') as batch:
        batch.drop_column('owner_user_id')
