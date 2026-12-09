"""Use existing schedule resources for Avito branches."""

import sqlalchemy as sa

from alembic import op

revision = "d24ae8a5125c"
down_revision = "bc9501a4e7f2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "avito_profiles",
        sa.Column("branch_mechanics", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.alter_column("avito_profiles", "branch_mechanics", server_default=None)


def downgrade():
    op.drop_column("avito_profiles", "branch_mechanics")
