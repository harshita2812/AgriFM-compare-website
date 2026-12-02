"""Add structured dataset metadata, AOIs, and persisted spatial splits.

Revision ID: 0003_datasets_aois_splits
Revises: 0002_foreign_keys_and_indexes
"""
from alembic import op
from sqlalchemy import inspect, text

from apps.api.models import metadata


revision = "0003_datasets_aois_splits"
down_revision = "0002_foreign_keys_and_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("datasets")}
    if "metadata_json" not in columns:
        op.add_column("datasets", metadata.tables["datasets"].c.metadata_json.copy())
        bind.execute(text("UPDATE datasets SET metadata_json = '{}' WHERE metadata_json IS NULL"))
    metadata.create_all(bind=bind, tables=[metadata.tables["aois"], metadata.tables["spatial_splits"]], checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    metadata.drop_all(bind=bind, tables=[metadata.tables["spatial_splits"], metadata.tables["aois"]], checkfirst=True)
    columns = {column["name"] for column in inspect(bind).get_columns("datasets")}
    if "metadata_json" in columns:
        op.drop_column("datasets", "metadata_json")
