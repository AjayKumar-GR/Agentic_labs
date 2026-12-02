"""Creates the demo SQLite database with sample data."""
import sqlite3
from pathlib import Path

from core.config import DATA_DIR, SAMPLE_DB

SCHEMA = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT, country TEXT);
CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT, price REAL);
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id),
                     order_date TEXT, status TEXT);
CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
                          product_id INTEGER REFERENCES products(id), quantity INTEGER);
"""


def create_sample_db(path: Path = SAMPLE_DB, overwrite: bool = False) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not overwrite:
            return path
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO customers VALUES (?,?,?,?)", [
        (1, "Alice Johnson", "alice@example.com", "USA"), (2, "Bob Smith", "bob@example.com", "UK"),
        (3, "Chitra Rao", "chitra@example.com", "India"), (4, "Dmitri Ivanov", "dmitri@example.com", "Germany"),
        (5, "Elena Garcia", "elena@example.com", "Spain")])
    con.executemany("INSERT INTO products VALUES (?,?,?,?)", [
        (1, "Laptop", "Electronics", 999.99), (2, "Headphones", "Electronics", 59.50),
        (3, "Desk Chair", "Furniture", 149.00), (4, "Notebook", "Stationery", 3.25),
        (5, "Coffee Maker", "Kitchen", 79.90)])
    con.executemany("INSERT INTO orders VALUES (?,?,?,?)", [
        (1, 1, "2026-01-05", "shipped"), (2, 2, "2026-01-12", "shipped"), (3, 3, "2026-02-01", "pending"),
        (4, 1, "2026-02-14", "delivered"), (5, 5, "2026-03-03", "cancelled")])
    con.executemany("INSERT INTO order_items VALUES (?,?,?,?)", [
        (1, 1, 1, 1), (2, 1, 2, 2), (3, 2, 3, 1), (4, 3, 4, 10), (5, 4, 5, 1), (6, 5, 2, 1)])
    con.commit()
    con.close()
    return path


if __name__ == "__main__":
    print(create_sample_db())
