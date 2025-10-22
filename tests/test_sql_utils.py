"""Basic tests for SQL extraction and validation utilities.

These are lightweight and do not require a database connection.
Run (example):
  python -m pytest -q
"""
from app.services.sql_service import extract_sql
from app.services.db import validate_sql

def test_extract_plain_sql():
    resp = "SELECT * FROM users;"
    assert extract_sql(resp).lower().startswith("select * from users")

def test_extract_json_wrapped():
    resp = '{"sql": "SELECT id, name FROM accounts"}'
    assert extract_sql(resp).startswith("SELECT id, name FROM accounts")

def test_extract_fenced_block():
    resp = """```sql\nSELECT id FROM t\n```"""
    assert extract_sql(resp).startswith("SELECT id FROM t")

def test_validate_sql_rejects_update():
    assert validate_sql("UPDATE users SET name='x'") is False

def test_validate_sql_accepts_select():
    assert validate_sql("SELECT * FROM products") is True

