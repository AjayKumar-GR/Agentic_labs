"""Fill a PostgreSQL database with demo store data.

Run:  .venv\\Scripts\\python.exe seed.py --source my_store   (a connection saved by the app)
 or:  .venv\\Scripts\\python.exe seed.py   (DATABASE_URL, else asked for with hidden input)
This script never saves or prints the connection string. Existing tables are never changed or dropped.
This is separate from the app, which stays strictly read-only.
"""
from __future__ import annotations

import argparse
import os
import random
from datetime import date, timedelta
from getpass import getpass

from sqlalchemy import (Column, Date, ForeignKey, Integer, MetaData, Numeric, Table, Text,
                        create_engine, inspect)
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from core.secrets_store import load_env_file, secrets_path

metadata = MetaData()
customers = Table("customers", metadata,
                  Column("id", Integer, primary_key=True, autoincrement=False),
                  Column("name", Text, nullable=False), Column("email", Text), Column("country", Text))
products = Table("products", metadata,
                 Column("id", Integer, primary_key=True, autoincrement=False),
                 Column("name", Text, nullable=False), Column("category", Text),
                 Column("price", Numeric(10, 2)))
orders = Table("orders", metadata,
               Column("id", Integer, primary_key=True, autoincrement=False),
               Column("customer_id", Integer, ForeignKey("customers.id"), nullable=False),
               Column("order_date", Date), Column("status", Text))
order_items = Table("order_items", metadata,
                    Column("id", Integer, primary_key=True, autoincrement=False),
                    Column("order_id", Integer, ForeignKey("orders.id"), nullable=False),
                    Column("product_id", Integer, ForeignKey("products.id"), nullable=False),
                    Column("quantity", Integer, nullable=False))


def demo_rows() -> list[tuple[Table, list[dict]]]:
    """Made-up data; the fixed random seed gives the same rows every run."""
    rng = random.Random(5)
    people = [("Alice Johnson", "USA"), ("Bob Smith", "UK"), ("Chitra Rao", "India"),
              ("Dmitri Ivanov", "Germany"), ("Elena Garcia", "Spain"), ("Farid Khan", "UAE"),
              ("Grace Lee", "Singapore"), ("Hiro Tanaka", "Japan"), ("Ines Costa", "Brazil"),
              ("Jonas Berg", "Sweden")]
    cust = [{"id": i, "name": n, "email": f"{n.split()[0].lower()}@example.com", "country": c}
            for i, (n, c) in enumerate(people, 1)]
    items = [("Laptop", "Electronics", 999.99), ("Headphones", "Electronics", 59.50),
             ("Monitor", "Electronics", 189.00), ("Desk Chair", "Furniture", 149.00),
             ("Standing Desk", "Furniture", 329.00), ("Notebook", "Stationery", 3.25),
             ("Coffee Maker", "Kitchen", 79.90), ("Water Bottle", "Kitchen", 12.00)]
    prod = [{"id": i, "name": n, "category": c, "price": p} for i, (n, c, p) in enumerate(items, 1)]
    ords, lines = [], []
    for oid in range(1, 41):
        ords.append({"id": oid, "customer_id": rng.randint(1, len(cust)),
                     "order_date": date(2026, 1, 1) + timedelta(days=rng.randrange(300)),
                     "status": rng.choice(["pending", "shipped", "delivered", "cancelled"])})
        for pid in rng.sample(range(1, len(prod) + 1), rng.randint(1, 3)):
            lines.append({"id": len(lines) + 1, "order_id": oid, "product_id": pid,
                          "quantity": rng.randint(1, 5)})
    return [(customers, cust), (products, prod), (orders, ords), (order_items, lines)]


def seed(url: str) -> dict[str, int]:
    """Create and fill the tables in one transaction. Refuses if any of them already exist."""
    parsed = make_url(url.strip().strip("\"'"))
    if parsed.get_backend_name() not in ("postgresql", "postgres"):
        raise ValueError("Only PostgreSQL connection strings are supported.")
    engine = create_engine(parsed.set(drivername="postgresql+psycopg2"),
                           connect_args={"connect_timeout": 15})
    try:
        with engine.begin() as conn:
            existing = sorted(set(inspect(conn).get_table_names()) & set(metadata.tables))
            if existing:
                raise ValueError(f"Nothing changed: these tables already exist: {', '.join(existing)}")
            metadata.create_all(conn)
            counts = {}
            for table, rows in demo_rows():
                conn.execute(table.insert(), rows)
                counts[table.name] = len(rows)
        return counts
    finally:
        engine.dispose()


def saved_url(name: str) -> str:
    """Connection string for a data source already set up in the app (requires SSL if remote)."""
    path = secrets_path(name)
    if not path.is_file():
        raise ValueError(f"No saved data source named '{name}'.")
    env = load_env_file(path)
    if env.get("MCP_DB_DIALECT") != "postgresql":
        raise ValueError(f"'{name}' is not a PostgreSQL data source.")
    local = env["MCP_DB_HOST"] in ("localhost", "127.0.0.1")
    return URL.create("postgresql", username=env["MCP_DB_USER"], password=env["MCP_DB_PASSWORD"],
                      host=env["MCP_DB_HOST"], port=int(env["MCP_DB_PORT"]),
                      database=env["MCP_DB_NAME"], query={} if local else {"sslmode": "require"}
                      ).render_as_string(hide_password=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill a PostgreSQL database with demo data.")
    parser.add_argument("--source", help="name of a data source saved by the app, e.g. my_store")
    args = parser.parse_args()
    try:
        if args.source:
            url = saved_url(args.source)
        else:
            url = os.getenv("DATABASE_URL") or getpass(
                "Paste the PostgreSQL connection string (hidden): ")
        counts = seed(url)
    except ValueError as exc:
        raise SystemExit(str(exc))
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", exc)).strip().splitlines()[0]
        raise SystemExit(f"Seeding failed, nothing was saved: {reason}")
    for name, count in counts.items():
        print(f"{name}: {count} rows")
    print("Done.")


if __name__ == "__main__":
    main()
