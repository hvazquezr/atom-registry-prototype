"""permanent atom keys

Every atom gets a permanent entity.property key. Existing atoms get atom.<name in lowercase with
underscores>, with a number on the end where two would clash.

Revision ID: b7c1d2e3f405
Revises: e02f88118341
Create Date: 2026-12-08 18:30:00

"""
import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7c1d2e3f405"
down_revision: Union[str, Sequence[str], None] = "e02f88118341"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _slug(name: str | None) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    if s and not s[0].isalpha():
        s = "a_" + s
    return s[:60] or "unnamed"


def upgrade() -> None:
    op.add_column("atom", sa.Column("key", sa.String(length=130), nullable=True))
    conn = op.get_bind()
    taken: set[str] = set()
    for atom_id, values in conn.execute(sa.text("SELECT id, values FROM atom ORDER BY created_at, id")).all():
        base = "atom." + _slug((values or {}).get("name"))
        key, n = base, 1
        while key in taken:
            n += 1
            key = f"{base}_{n}"
        taken.add(key)
        conn.execute(sa.text("UPDATE atom SET key = :k WHERE id = :i"), {"k": key, "i": atom_id})
    op.alter_column("atom", "key", nullable=False)
    op.create_unique_constraint("uq_atom_key", "atom", ["key"])


def downgrade() -> None:
    op.drop_constraint("uq_atom_key", "atom", type_="unique")
    op.drop_column("atom", "key")
