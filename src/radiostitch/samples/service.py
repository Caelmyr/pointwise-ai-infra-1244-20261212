"""Retain evidence revisions and stream one live record per logical cell."""
from ..database import DomainError
from ..layout.contracts import object_list
from .contracts import Cell, Sample
from .revisions import distinct_revisions, require_same


def install(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS correlations (
        scan TEXT NOT NULL REFERENCES scans (name), band TEXT NOT NULL,
        tick INTEGER NOT NULL, first TEXT NOT NULL, second TEXT NOT NULL,
        revision INTEGER NOT NULL, real INTEGER NOT NULL, imag INTEGER NOT NULL,
        weight INTEGER NOT NULL, valid INTEGER NOT NULL,
        PRIMARY KEY (scan, band, tick, first, second, revision)
    ) WITHOUT ROWID''')
    connection.execute('''CREATE TABLE IF NOT EXISTS correlation_heads (
        scan TEXT NOT NULL, band TEXT NOT NULL, tick INTEGER NOT NULL,
        first TEXT NOT NULL, second TEXT NOT NULL, revision INTEGER NOT NULL,
        PRIMARY KEY (scan, band, tick, first, second),
        FOREIGN KEY (scan, band, tick, first, second, revision)
            REFERENCES correlations (scan, band, tick, first, second, revision)
    ) WITHOUT ROWID''')


def _sample(row):
    return Sample(Cell(row['band'], row['tick'], row['first'], row['second']), row['revision'],
                  row['real'], row['imag'], row['weight'], bool(row['valid']))


def capture(connection, scan, payload, frozen_bands=()):
    submitted = [Sample.from_payload(scan, row)
                 for row in object_list(payload.get('samples'), 'samples')]
    inserted = 0
    for sample in distinct_revisions(submitted):
        key = scan.name, *sample.cell.coordinates(), sample.revision
        existing = connection.execute('''SELECT * FROM correlations
            WHERE (scan, band, tick, first, second, revision) = (?, ?, ?, ?, ?, ?)''', key).fetchone()
        if existing:
            require_same(_sample(existing), sample)
            continue
        if sample.cell.band in frozen_bands:
            raise DomainError(f'band {sample.cell.band} has already been released', 409)
        connection.execute('INSERT INTO correlations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                           (*key, sample.real, sample.imag, sample.weight, sample.valid))
        connection.execute('''INSERT INTO correlation_heads VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (scan, band, tick, first, second) DO UPDATE
            SET revision = excluded.revision WHERE excluded.revision > correlation_heads.revision''', key)
        inserted += 1
    return {'received': len(submitted), 'stored': inserted, 'replayed': len(submitted) - inserted}


def live(connection, scan_name, band, *, window=None, baseline=None):
    constraints = ['h.scan = ?', 'h.band = ?']
    parameters = [scan_name, band]
    if window is not None:
        constraints.extend(('h.tick >= ?', 'h.tick < ?'))
        parameters.extend((window.start, window.end))
    if baseline is not None:
        constraints.extend(('h.first = ?', 'h.second = ?'))
        parameters.extend(baseline)
    conditions = ' AND '.join(constraints)
    rows = connection.execute(f'''SELECT c.* FROM correlation_heads AS h JOIN correlations AS c
        USING (scan, band, tick, first, second, revision)
        WHERE {conditions} ORDER BY h.tick, h.first, h.second''', parameters)
    return map(_sample, rows)

def revisions(connection, scan_name, cell):
    rows = connection.execute('''SELECT * FROM correlations
        WHERE (scan, band, tick, first, second) = (?, ?, ?, ?, ?) ORDER BY revision''',
                              (scan_name, *cell.coordinates()))
    return [_sample(row) for row in rows]


def acquisition_report(connection, scan_name, band):
    """Compare worker revision traffic with the actual current correlator cells."""
    active = {}
    for sample in live(connection, scan_name, band):
        key = (sample.cell.first, sample.cell.second)
        stat = active.setdefault(key, {'cells': 0, 'effective': 0, 'active_weight': 0,
                                       'zero_weight': 0, 'invalid': 0})
        stat['cells'] += 1
        if not sample.valid:
            stat['invalid'] += 1
        elif sample.weight == 0:
            stat['zero_weight'] += 1
        else:
            stat['effective'] += 1
            stat['active_weight'] += sample.weight
    stored = connection.execute('SELECT count(*) FROM correlations WHERE scan = ? AND band = ?',
                                (scan_name, band)).fetchone()[0]
    return {'band': band, 'stored_revisions': stored,
            'superseded_revisions': stored - sum(stat['cells'] for stat in active.values()),
            'baselines': [{'first': first, 'second': second, **stat}
                          for (first, second), stat in sorted(active.items())]}


def inspect_cell(connection, scan_name, cell):
    records = revisions(connection, scan_name, cell)
    current = records[-1] if records else None
    return {'cell': cell.payload(), 'revisions': len(records),
            'latest': current.payload() if current else None,
            'eligible': current.effective if current else False,
            'valid_predecessors': [item.revision for item in records[:-1] if item.effective]}
