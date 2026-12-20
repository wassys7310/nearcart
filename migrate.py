"""Adds columns that exist in the models but not yet in your database.

db.create_all() creates missing tables but never changes existing ones, so a
database made by an older version would lack newer columns. The app runs this
at startup; run `python migrate.py` to do it by hand. It only ever adds
columns, so it is safe to repeat and never removes data.
"""
import logging

from sqlalchemy import inspect, text

log = logging.getLogger(__name__)


def add_missing_columns(db):
    engine = db.engine
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    quote = engine.dialect.identifier_preparer.quote
    added = []
    with engine.begin() as conn:
        for table in db.metadata.sorted_tables:
            if table.name not in tables:
                continue
            present = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present:
                    continue
                sql = (f"ALTER TABLE {quote(table.name)} ADD COLUMN {quote(column.name)} "
                       f"{column.type.compile(engine.dialect)}")
                default = column.default.arg if column.default is not None and column.default.is_scalar else None
                if isinstance(default, (bool, int, float)):
                    sql += f" DEFAULT {int(default) if isinstance(default, bool) else default}"
                elif isinstance(default, str):
                    escaped = default.replace("'", "''")
                    sql += f" DEFAULT '{escaped}'"
                conn.execute(text(sql))
                added.append(f"{table.name}.{column.name}")
    if added:
        log.info("Database updated, added: %s", ", ".join(added))
    return added


if __name__ == "__main__":
    from app import create_app  # creating the app applies the update
    create_app()
    print("Database is up to date.")
