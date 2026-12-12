"""Keep image receipts and the exact products offered to each worker."""
from ..database import DomainError


def install(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS image_tickets (
        scan TEXT NOT NULL REFERENCES scans (name), ticket TEXT NOT NULL,
        imager TEXT NOT NULL, state TEXT NOT NULL CHECK (state IN ('held', 'committed', 'cancelled')),
        artifact TEXT, sha256 TEXT, PRIMARY KEY (scan, ticket), UNIQUE (scan, artifact)
    ) WITHOUT ROWID''')
    connection.execute('''CREATE TABLE IF NOT EXISTS image_inputs (
        scan TEXT NOT NULL, ticket TEXT NOT NULL, band TEXT NOT NULL, generation INTEGER NOT NULL,
        PRIMARY KEY (scan, ticket, band),
        FOREIGN KEY (scan, ticket) REFERENCES image_tickets (scan, ticket),
        FOREIGN KEY (scan, band, generation) REFERENCES band_products (scan, band, generation)
    ) WITHOUT ROWID''')

    connection.execute('''CREATE INDEX IF NOT EXISTS image_tickets_by_imager
        ON image_tickets (scan, imager, ticket)''')


def get(connection, scan_name, ticket):
    row = connection.execute('''SELECT * FROM image_tickets WHERE scan = ? AND ticket = ?''',
                             (scan_name, ticket)).fetchone()
    if row is None:
        return None
    refs = connection.execute('''SELECT band, generation FROM image_inputs
        WHERE scan = ? AND ticket = ? ORDER BY band''', (scan_name, ticket))
    result = dict(row)
    result['inputs'] = [dict(ref) for ref in refs]
    return result


def hold(connection, scan_name, claim, products):
    connection.execute('''INSERT INTO image_tickets (scan, ticket, imager, state)
        VALUES (?, ?, ?, 'held')''', (scan_name, claim.ticket, claim.imager))
    connection.executemany('INSERT INTO image_inputs VALUES (?, ?, ?, ?)',
                           ((scan_name, claim.ticket, item.key.band, item.key.generation) for item in products))


def artifact_owner(connection, scan_name, artifact):
    row = connection.execute('SELECT ticket FROM image_tickets WHERE scan = ? AND artifact = ?',
                             (scan_name, artifact)).fetchone()
    return row['ticket'] if row else None


def committed_inputs(connection, scan_name):
    """Map each committed ticket to the exact band generations it adopted."""
    rows = connection.execute('''SELECT i.ticket, i.band, i.generation FROM image_inputs AS i
        JOIN image_tickets AS t USING (scan, ticket)
        WHERE i.scan = ? AND t.state = 'committed' ORDER BY i.ticket, i.band''', (scan_name,))
    tickets = {}
    for row in rows:
        tickets.setdefault(row['ticket'], {})[row['band']] = row['generation']
    return tickets


def require_ticket(connection, scan_name, ticket):
    receipt = get(connection, scan_name, ticket)
    if receipt is None:
        raise DomainError(f'unknown image ticket {ticket}', 404)
    return receipt


def assigned(connection, scan_name, imager, state, after, limit):
    predicates = ['scan = ?', 'imager = ?', 'ticket > ?']
    parameters = [scan_name, imager, after]
    if state is not None:
        predicates.append('state = ?')
        parameters.append(state)
    condition = ' AND '.join(predicates)
    rows = connection.execute(f'''SELECT ticket FROM image_tickets
        WHERE {condition} ORDER BY ticket LIMIT ?''', (*parameters, limit + 1))
    tickets = [row['ticket'] for row in rows]
    more = len(tickets) > limit
    return [require_ticket(connection, scan_name, ticket) for ticket in tickets[:limit]], more
