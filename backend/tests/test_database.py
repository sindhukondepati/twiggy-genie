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
