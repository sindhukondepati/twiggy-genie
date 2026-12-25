"""Tests for database connectivity and schema creation."""

from sqlalchemy import Engine, inspect

from app.core.database import check_database_connection

EXPECTED_TABLES = {
    "users",
    "user_profiles",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "orders",
    "order_items",
    "order_confirmations",
}


def test_database_connectivity(test_engine: Engine) -> None:
    check_database_connection(test_engine)


def test_expected_tables_created(test_engine: Engine) -> None:
    inspector = inspect(test_engine)
    assert EXPECTED_TABLES.issubset(set(inspector.get_table_names()))


def test_alembic_migration_0005_order_confirmation_snapshot_round_trip(tmp_path) -> None:
    """Verify migration 0005 revision chain and upgrade/downgrade round-trip without mutating loggers."""
    import importlib.util
    from pathlib import Path

    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from sqlalchemy import Column, MetaData, String, Table, create_engine

    backend_dir = Path(__file__).resolve().parents[1]
    mig_path = backend_dir / "alembic" / "versions" / "0005_order_confirmation_snapshot.py"

    # 1. Verify single linear head ending at 0005 -> 0004.
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == ["0005_order_confirmation_snapshot"]
    rev = script.get_revision("0005_order_confirmation_snapshot")
    assert rev is not None and rev.down_revision == "0004_unique_active_cart"

    # 2. Load 0005 module and verify upgrade -> downgrade -> upgrade on an isolated temp SQLite DB.
    #    (Existing migration 0002 uses PostgreSQL-only ALTER COLUMN DROP NOT NULL, so we start from
    #    the pre-0005 order_confirmations shape here without invoking env.py fileConfig.)
    spec = importlib.util.spec_from_file_location("mig_0005", mig_path)
    assert spec is not None and spec.loader is not None
    mig_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig_mod)

    db_url = f"sqlite:///{(tmp_path / 'mig_0005.sqlite3').as_posix()}"
    eng = create_engine(db_url)
    try:
        meta = MetaData()
        Table("order_confirmations", meta, Column("id", String(36), primary_key=True))
        meta.create_all(eng)

        def _run_op(fn) -> None:
            with eng.begin() as conn:
                ctx = MigrationContext.configure(conn)
                with Operations.context(ctx):
                    fn()

        _run_op(mig_mod.upgrade)
        cols = {c["name"]: c for c in inspect(eng).get_columns("order_confirmations")}
        assert "cart_snapshot_hash" in cols
        assert cols["cart_snapshot_hash"]["nullable"] is True

        _run_op(mig_mod.downgrade)
        assert "cart_snapshot_hash" not in {c["name"] for c in inspect(eng).get_columns("order_confirmations")}

        _run_op(mig_mod.upgrade)
        assert "cart_snapshot_hash" in {c["name"] for c in inspect(eng).get_columns("order_confirmations")}
    finally:
        eng.dispose()
