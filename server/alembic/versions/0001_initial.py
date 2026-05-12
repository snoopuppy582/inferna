"""Initial schema — create all application tables.

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-12 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── nodes ─────────────────────────────────────────────────────────
    op.create_table(
        "nodes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hostname", sa.String(255), nullable=False),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("geolocation", sa.String(255), nullable=True),
        sa.Column("status", sa.String(20), server_default="online"),
        sa.Column("labels_json", sa.Text(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── gpus ──────────────────────────────────────────────────────────
    op.create_table(
        "gpus",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("node_id", sa.String(36), sa.ForeignKey("nodes.id"), nullable=False),
        sa.Column("model", sa.String(255), nullable=True),
        sa.Column("vram_total_gb", sa.Float(), nullable=True),
        sa.Column("vram_used_gb", sa.Float(), server_default="0"),
        sa.Column("util_percent", sa.Float(), server_default="0"),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("uuid", sa.String(255), unique=True, nullable=True),
        sa.Column("index", sa.Integer(), nullable=True),
    )

    # ── model_metadata ────────────────────────────────────────────────
    op.create_table(
        "model_metadata",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("hf_repo_id", sa.String(255), nullable=True),
        sa.Column("format", sa.String(50), nullable=True),
        sa.Column("param_count", sa.BigInteger(), nullable=True),
        sa.Column("required_vram_gb", sa.Float(), nullable=True),
        sa.Column("config_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── deployments ───────────────────────────────────────────────────
    op.create_table(
        "deployments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("model_id", sa.String(36), sa.ForeignKey("model_metadata.id"), nullable=False),
        sa.Column("node_id", sa.String(36), sa.ForeignKey("nodes.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("engine_config_json", sa.Text(), nullable=True),
        sa.Column("vllm_port", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── metric_snapshots ──────────────────────────────────────────────
    op.create_table(
        "metric_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("node_id", sa.String(36), sa.ForeignKey("nodes.id"), nullable=False),
        sa.Column("gpu_util_percent", sa.Float(), nullable=True),
        sa.Column("vram_used_gb", sa.Float(), nullable=True),
        sa.Column("vram_total_gb", sa.Float(), nullable=True),
        sa.Column("cpu_percent", sa.Float(), nullable=True),
        sa.Column("ram_used_gb", sa.Float(), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=True),
    )

    # ── users ─────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("username", sa.String(255), unique=True, nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), server_default="admin"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_users_username", "users", ["username"])


def downgrade() -> None:
    """Drop all tables in reverse dependency order."""
    op.drop_table("users")
    op.drop_table("metric_snapshots")
    op.drop_table("deployments")
    op.drop_table("gpus")
    op.drop_table("model_metadata")
    op.drop_table("nodes")
