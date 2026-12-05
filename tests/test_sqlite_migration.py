from sqlalchemy import create_engine, inspect, text

from bioresearch_agent.database.models import ensure_sqlite_columns


def test_additive_sqlite_schema_migration_adds_new_search_parameters():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE literature_searches (id TEXT PRIMARY KEY, query TEXT NOT NULL)"))
    ensure_sqlite_columns(engine, {
        "literature_searches": {
            "max_results": "INTEGER NOT NULL DEFAULT 20",
            "sort_order": "VARCHAR(32) NOT NULL DEFAULT 'relevance'",
        }
    })
    columns = {column["name"] for column in inspect(engine).get_columns("literature_searches")}
    assert {"max_results", "sort_order"}.issubset(columns)
