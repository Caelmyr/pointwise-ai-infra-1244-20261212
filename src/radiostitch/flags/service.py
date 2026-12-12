"""Maintain the antenna ledger that workers and archive operators can inspect."""
import json

from ..database import DomainError
from .contracts import AntennaFlag
from .matcher import Exclusions


def install(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS antenna_notices (
        scan TEXT NOT NULL REFERENCES scans (name),
        notice TEXT NOT NULL, record TEXT NOT NULL,
        PRIMARY KEY (scan, notice)
    ) WITHOUT ROWID''')
    connection.execute('''CREATE TABLE IF NOT EXISTS notice_bands (
        scan TEXT NOT NULL, band TEXT NOT NULL, notice TEXT NOT NULL,
        PRIMARY KEY (scan, band, notice),
        FOREIGN KEY (scan, notice) REFERENCES antenna_notices (scan, notice)
    ) WITHOUT ROWID''')


def record(connection, scan, payload):
    notice = AntennaFlag.from_payload(scan, payload)
    data = notice.payload()
    existing = connection.execute('''SELECT record FROM antenna_notices
        WHERE scan = ? AND notice = ?''', (scan.name, notice.notice)).fetchone()
    if existing:
        if json.loads(existing['record']) != data:
            raise DomainError(f'notice {notice.notice} already records different evidence', 409)
        return notice, False
    connection.execute('INSERT INTO antenna_notices VALUES (?, ?, ?)',
                       (scan.name, notice.notice, json.dumps(data)))
    connection.executemany('INSERT INTO notice_bands VALUES (?, ?, ?)',
                           ((scan.name, band, notice.notice) for band in notice.bands))
    return notice, True


def list_notices(connection, scan, band=None):
    if band is None:
        rows = connection.execute('''SELECT record FROM antenna_notices
            WHERE scan = ? ORDER BY notice''', (scan.name,))
    else:
        scan.band_name(band)
        rows = connection.execute('''SELECT n.record FROM notice_bands AS b JOIN antenna_notices AS n
            USING (scan, notice) WHERE b.scan = ? AND b.band = ? ORDER BY b.notice''',
                                  (scan.name, band))
    return [AntennaFlag.from_payload(scan, json.loads(row['record'])) for row in rows]


def exclusions(connection, scan, band):
    return Exclusions(list_notices(connection, scan, band), band)


def explain_band(connection, scan, band, interval):
    """Return the clipped scopes and source notices for an operator's clock view."""
    notices = list_notices(connection, scan, band)
    matching = [notice for notice in notices if notice.intersects(interval)]
    summary = {}
    for antenna, windows in Exclusions(matching, band).describe().items():
        clipped = [{'start': max(window['start'], interval.start),
                    'end': min(window['end'], interval.end)} for window in windows]
        identifiers = [notice.notice for notice in matching if notice.antenna == antenna]
        summary[antenna] = {'notices': identifiers, 'excluded_ticks': sum(
            window['end'] - window['start'] for window in clipped), 'windows': clipped}
    return {'band': band, **interval.payload(), 'antennas': summary}


def inspect_cell(connection, scan, cell):
    from .matcher import scopes_at

    notices = list_notices(connection, scan, cell.band)
    matches = scopes_at(notices, cell.tick, (cell.first, cell.second))
    return {'cell': cell.payload(), 'excluded': any(matches.values()), 'notices_by_antenna': matches}


def audit_notice(connection, scan, identifier):
    """Inspect a particular sign-off against archived worker records in its window."""
    from ..layout.contracts import label
    from ..samples.service import live

    identifier = label(identifier, 'notice')
    row = connection.execute('SELECT record FROM antenna_notices WHERE scan = ? AND notice = ?',
                             (scan.name, identifier)).fetchone()
    if row is None:
        raise DomainError(f'unknown antenna notice {identifier}', 404)
    notice = AntennaFlag.from_payload(scan, json.loads(row['record']))
    affected = {}
    for band in notice.bands:
        mask = Exclusions([notice], band)
        counts = {'matched_cells': 0, 'matched_effective': 0, 'matched_weight': 0}
        for sample in live(connection, scan.name, band, window=notice.window):
            if mask.matches(sample.cell):
                counts['matched_cells'] += 1
                if sample.effective:
                    counts['matched_effective'] += 1
                    counts['matched_weight'] += sample.weight
        affected[band] = counts
    return {'notice': notice.payload(), 'matches': affected}
