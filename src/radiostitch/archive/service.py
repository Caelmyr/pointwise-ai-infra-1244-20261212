"""Issue first products after worker coverage and expose archived revisions."""
from ..coverage.service import require_complete
from ..database import DomainError
from ..integrate.reduction import witness_set
from ..integrate.service import calculate, compare_evidence
from .contracts import Product, ProductKey
from .index import decode, install, set_current


def released_bands(connection, scan_name):
    return {row['band'] for row in connection.execute('SELECT band FROM band_heads WHERE scan = ?',
                                                      (scan_name,))}


def current(connection, scan_name, band):
    row = connection.execute('''SELECT p.* FROM band_heads AS h JOIN band_products AS p
        USING (scan, band, generation) WHERE h.scan = ? AND h.band = ?''',
                             (scan_name, band)).fetchone()
    return decode(row) if row else None


def read(connection, scan_name, band, generation=None):
    if generation is None:
        product = current(connection, scan_name, band)
    else:
        row = connection.execute('SELECT * FROM band_products WHERE (scan, band, generation) = (?, ?, ?)',
                                 (scan_name, band, generation)).fetchone()
        product = decode(row) if row else None
    if product is None:
        raise DomainError(f'no released product for band {band}', 404)
    return product


def history(connection, scan_name):
    rows = connection.execute('''SELECT p.scan, p.band, p.generation, h.generation AS head
        FROM band_products AS p JOIN band_heads AS h USING (scan, band)
        WHERE p.scan = ? ORDER BY p.band, p.generation''', (scan_name,))
    return [{'band': row['band'], 'generation': row['generation'],
             'current': row['head'] == row['generation']} for row in rows]


def publish_initial(connection, scan, bands):
    heads = {band: current(connection, scan.name, band) for band in bands}
    pending = [band for band, head in heads.items() if head is None]
    require_complete(connection, scan, pending)
    for band in pending:
        content = calculate(connection, scan, band).payload()
        heads[band] = Product(ProductKey(scan.name, band, 1), content)
        set_current(connection, heads[band])
    return {band: product.payload() for band, product in heads.items()}


def next_generation(connection, scan_name):
    """Correction generations are allocated once per scan, never per band."""
    row = connection.execute('SELECT MAX(generation) AS top FROM band_products WHERE scan = ?',
                             (scan_name,)).fetchone()
    return row['top'] + 1 if row['top'] is not None else 1


def _committed_joints(connection, scan_name):
    """Band sets of committed multi-band images that are still usable right now."""
    from ..imaging.ledger import committed_inputs

    joints = []
    for inputs in committed_inputs(connection, scan_name).values():
        if len(inputs) < 2:
            continue
        usable = True
        for band, generation in inputs.items():
            head = current(connection, scan_name, band)
            if head is None or head.key.generation != generation or not head.available:
                usable = False
                break
        if usable:
            joints.append(set(inputs))
    return joints


def republish(connection, scan, notice):
    """Re-reduce released bands hit by a late notice and advance one new generation.

    Only bands whose effective evidence actually changed force a correction. The
    fixed re-release strategy also advances bands joined to them by a committed,
    still usable joint image, so that group can be imaged again at one generation.
    """
    changed = {}
    for band in sorted(set(notice.bands) & released_bands(connection, scan.name)):
        head = current(connection, scan.name, band)
        fresh = calculate(connection, scan, band).payload()
        if witness_set(head.content) != witness_set(fresh):
            changed[band] = fresh
    if not changed:
        return None
    scope = set(changed)
    joints = _committed_joints(connection, scan.name)
    growing = True
    while growing:
        growing = False
        for bands in joints:
            if scope & bands and not bands <= scope:
                scope |= bands
                growing = True
    generation = next_generation(connection, scan.name)
    for band in sorted(scope):
        content = changed.get(band) or calculate(connection, scan, band).payload()
        set_current(connection, Product(ProductKey(scan.name, band, generation), content))
    return {'generation': generation, 'affected': sorted(changed), 'released': sorted(scope)}


def compare_current(connection, scan, band):
    """Show whether the archived integration and a fresh reading agree."""
    saved = read(connection, scan.name, band)
    fresh = calculate(connection, scan, band).payload()
    delta, evidence = compare_evidence(saved.content, fresh)
    return {'band': band, 'generation': saved.key.generation,
            'weight_delta': delta['weight'], 'real_delta': delta['real_sum'],
            'imag_delta': delta['imag_sum'], **evidence}


def release_summary(connection, scan):
    names = released_bands(connection, scan.name)
    coverage = {band.name: band.name in names for band in scan.bands}
    entries = {}
    for band in sorted(names):
        head = read(connection, scan.name, band)
        entries[band] = {'generation': head.key.generation, 'available': head.available,
                         'weight': head.content['weight'], 'count': head.content['count']}
    return {'released': coverage, 'current': entries}


def generation_inventory(connection, scan, generation):
    from .index import in_generation

    entries = in_generation(connection, scan.name, generation)
    if not entries:
        raise DomainError(f'generation {generation} has no archive products', 404)
    current = [product.key.band for product, active in entries if active]
    historical = [product.key.band for product, active in entries if not active]
    return {'scan': scan.name, 'generation': generation, 'current': current,
            'historical': historical, 'products': [product.synopsis() for product, _active in entries]}


def snapshot(connection, scan, bands):
    present = []
    missing = []
    for band in bands:
        product = current(connection, scan.name, band)
        if product is None:
            missing.append(band)
        else:
            present.append(product.synopsis())
    return {'scan': scan.name, 'products': present, 'pending': missing,
            'generations': sorted({item['generation'] for item in present}),
            'unusable': [item['band'] for item in present if not item['available']]}


def verify_product(connection, scan, band, generation):
    """Check an archived product against its immutable raw record revisions."""
    from ..samples.contracts import Cell
    from ..samples.service import revisions

    product = read(connection, scan.name, band, generation)
    sums = {'real_sum': 0, 'imag_sum': 0, 'weight': 0, 'count': 0}
    errors = []
    seen = set()
    for witness in product.content['evidence']:
        cell = Cell(band, witness['tick'], witness['first'], witness['second'])
        if cell in seen:
            errors.append({'cell': cell.payload(), 'reason': 'duplicate witness'})
            continue
        seen.add(cell)
        sample = next((entry for entry in revisions(connection, scan.name, cell)
                       if entry.revision == witness['revision']), None)
        if sample is None or not sample.effective:
            errors.append({'cell': cell.payload(), 'reason': 'missing or ineffective source revision'})
            continue
        sums['real_sum'] += sample.real * sample.weight
        sums['imag_sum'] += sample.imag * sample.weight
        sums['weight'] += sample.weight
        sums['count'] += 1
    mismatches = {field: {'computed': value, 'stored': product.content[field]}
                  for field, value in sums.items() if value != product.content[field]}
    return {**product.key.payload(), 'balanced': not errors and not mismatches,
            'witness_errors': errors, 'mismatches': mismatches, 'sha256': product.fingerprint()}
