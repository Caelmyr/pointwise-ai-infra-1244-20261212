"""Persist a scan plan before accepting any data for its coordinate system."""
import json

from ..database import DomainError
from .contracts import Scan, label


def install(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS scans (
        name TEXT PRIMARY KEY, plan TEXT NOT NULL
    )''')


def register(connection, payload):
    scan = Scan.from_payload(payload)
    existing = connection.execute('SELECT plan FROM scans WHERE name = ?', (scan.name,)).fetchone()
    if existing:
        if json.loads(existing['plan']) != scan.payload():
            raise DomainError(f'scan {scan.name} already has a different plan', 409)
        return scan
    connection.execute('INSERT INTO scans VALUES (?, ?)', (scan.name, json.dumps(scan.payload())))
    return scan


def get(connection, name):
    name = label(name, 'scan')
    row = connection.execute('SELECT plan FROM scans WHERE name = ?', (name,)).fetchone()
    if not row:
        raise DomainError(f'unknown scan {name}', 404)
    return Scan.from_payload(json.loads(row['plan']))


def frequency_slice(scan, payload):
    """Locate observed frequency bins and receiver gaps in a requested span."""
    from .contracts import integer

    low = integer(payload.get('lower_hz'), 'lower_hz', minimum=1)
    high = integer(payload.get('upper_hz'), 'upper_hz', minimum=1)
    if low >= high:
        raise DomainError('frequency bounds must be increasing')
    selected = []
    gaps = []
    cursor = low
    for band in scan.bands:
        first, last = max(low, band.lower_hz), min(high, band.upper_hz)
        if first >= last:
            continue
        if cursor < first:
            gaps.append({'lower_hz': cursor, 'upper_hz': first})
        selected.append({'band': band.name, 'lower_hz': first, 'upper_hz': last,
                         'whole_band': first == band.lower_hz and last == band.upper_hz})
        cursor = last
    if cursor < high:
        gaps.append({'lower_hz': cursor, 'upper_hz': high})
    return {'scan': scan.name, 'bins': selected, 'gaps': gaps}
