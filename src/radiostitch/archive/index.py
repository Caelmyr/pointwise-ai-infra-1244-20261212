"""Versioned products and the current pointer use distinct archive relations."""
import json

from ..database import DomainError
from .contracts import Product, ProductKey


def install(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS band_products (
        scan TEXT NOT NULL REFERENCES scans (name), band TEXT NOT NULL,
        generation INTEGER NOT NULL CHECK (generation > 0), content TEXT NOT NULL,
        PRIMARY KEY (scan, band, generation)
    ) WITHOUT ROWID''')
    connection.execute('''CREATE TABLE IF NOT EXISTS band_heads (
        scan TEXT NOT NULL, band TEXT NOT NULL, generation INTEGER NOT NULL,
        PRIMARY KEY (scan, band),
        FOREIGN KEY (scan, band, generation) REFERENCES band_products (scan, band, generation)
    ) WITHOUT ROWID''')


def decode(row):
    return Product(ProductKey(row['scan'], row['band'], row['generation']), json.loads(row['content']))


def set_current(connection, product):
    key = product.key
    existing = connection.execute('''SELECT p.* FROM band_heads AS h JOIN band_products AS p
        USING (scan, band, generation) WHERE h.scan = ? AND h.band = ?''',
                                  (key.scan, key.band)).fetchone()
    if existing:
        head = decode(existing)
        if head == product:
            return
        if head.key.generation >= key.generation:
            raise DomainError('new product generation must advance the archive', 409)
    connection.execute('INSERT INTO band_products VALUES (?, ?, ?, ?)',
                       (key.scan, key.band, key.generation, json.dumps(product.content)))
    connection.execute('''INSERT INTO band_heads VALUES (?, ?, ?)
        ON CONFLICT (scan, band) DO UPDATE SET generation = excluded.generation''',
                       (key.scan, key.band, key.generation))


def in_generation(connection, scan, generation):
    rows = connection.execute('''SELECT p.*, h.generation AS head
        FROM band_products AS p JOIN band_heads AS h USING (scan, band)
        WHERE p.scan = ? AND p.generation = ? ORDER BY p.band''', (scan, generation))
    return [(decode(row), row['head'] == generation) for row in rows]
