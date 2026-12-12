"""Actual adoption occurs when an imager seals an artifact against a ticket."""
from ..archive.service import read
from ..database import DomainError
from ..layout.contracts import label
from .contracts import Claim, ImageSeal
from .ledger import artifact_owner, get, hold, install, require_ticket


def claim(connection, scan, payload):
    request = Claim.from_payload(scan, payload)
    existing = get(connection, scan.name, request.ticket)
    if existing:
        if (existing['imager'] != request.imager or
                tuple(item['band'] for item in existing['inputs']) != request.bands):
            raise DomainError('ticket identifier is already bound to another request', 409)
        return existing
    products = [read(connection, scan.name, band) for band in request.bands]
    if any(not product.available for product in products):
        raise DomainError('image needs usable data from every requested band', 409)
    if len({product.key.generation for product in products}) != 1:
        raise DomainError('an image can only use products of a single generation', 409)
    hold(connection, scan.name, request, products)
    return require_ticket(connection, scan.name, request.ticket)


def show(connection, scan_name, payload):
    ticket = label(payload.get('ticket'), 'ticket')
    return require_ticket(connection, scan_name, ticket)


def commit(connection, scan_name, payload):
    receipt = show(connection, scan_name, payload)
    seal = ImageSeal.from_payload(payload)
    if seal.imager != receipt['imager']:
        raise DomainError('ticket belongs to another imager', 409)
    if receipt['state'] == 'committed':
        if any(receipt[key] != value for key, value in seal.payload().items()):
            raise DomainError('committed receipt cannot change artifact or checksum', 409)
        return receipt
    if receipt['state'] != 'held':
        raise DomainError('only a held ticket can be committed', 409)
    if artifact_owner(connection, scan_name, seal.artifact):
        raise DomainError('artifact has already been committed', 409)
    connection.execute('''UPDATE image_tickets SET state = 'committed', artifact = ?, sha256 = ?
        WHERE scan = ? AND ticket = ?''', (seal.artifact, seal.sha256, scan_name, receipt['ticket']))
    return require_ticket(connection, scan_name, receipt['ticket'])


def cancel(connection, scan_name, payload):
    receipt = show(connection, scan_name, payload)
    if label(payload.get('imager'), 'imager') != receipt['imager']:
        raise DomainError('ticket belongs to another imager', 409)
    if receipt['state'] == 'committed':
        raise DomainError('a committed image receipt is immutable', 409)
    connection.execute("UPDATE image_tickets SET state = 'cancelled' WHERE scan = ? AND ticket = ?",
                       (scan_name, receipt['ticket']))
    return require_ticket(connection, scan_name, receipt['ticket'])


def inventory(connection, scan_name):
    rows = connection.execute('SELECT ticket FROM image_tickets WHERE scan = ? ORDER BY ticket', (scan_name,))
    return [require_ticket(connection, scan_name, row['ticket']) for row in rows]


def image_bundle(connection, scan_name, payload):
    """Fetch the actual immutable band products bound to a ticket."""
    receipt = show(connection, scan_name, payload)
    if label(payload.get('imager'), 'imager') != receipt['imager']:
        raise DomainError('ticket belongs to another imager', 409)
    if receipt['state'] == 'cancelled':
        raise DomainError('cancelled ticket cannot fetch an imaging bundle', 409)
    records = [read(connection, scan_name, item['band'], item['generation'])
               for item in receipt['inputs']]
    return {'ticket': receipt['ticket'], 'state': receipt['state'],
            'products': [record.payload() for record in records]}


def worklist(connection, scan_name, payload):
    from ..layout.contracts import integer
    from .ledger import assigned

    imager = label(payload.get('imager'), 'imager')
    state = payload.get('state')
    if state is not None and state not in ('held', 'committed', 'cancelled'):
        raise DomainError('unknown image ticket state')
    cursor = label(payload['after'], 'after') if 'after' in payload else ''
    limit = integer(payload.get('limit', 25), 'limit', minimum=1, maximum=100)
    receipts, more = assigned(connection, scan_name, imager, state, cursor, limit)
    return {'imager': imager, 'receipts': receipts, 'after': receipts[-1]['ticket'] if more else None}
