"""Shared business operations for the CLI and HTTP server."""
from .archive import service as archive
from .coverage import service as coverage
from .database import DomainError, transaction
from .flags import service as flags
from .imaging import service as imaging
from .integrate import service as integrate
from .layout import service as layout
from .layout.contracts import integer, unique_labels
from .samples import service as samples
from .samples.contracts import Cell


def initialize(connection):
    connection.execute('PRAGMA journal_mode = WAL')
    with transaction(connection):
        for component in (layout, coverage, samples, flags, archive, imaging):
            component.install(connection)


def _bands(scan, payload, *, default_all=False):
    if 'bands' not in payload and default_all:
        return tuple(band.name for band in scan.bands)
    return tuple(scan.band_name(band) for band in unique_labels(payload.get('bands'), 'bands'))


def register(connection, payload):
    return layout.register(connection, payload).payload()


def ingest(connection, scan, payload):
    return samples.capture(connection, scan, payload, archive.released_bands(connection, scan.name))


def evidence(connection, scan, payload):
    cell, _ = Cell.orient(scan, payload)
    return [sample.payload() for sample in samples.revisions(connection, scan.name, cell)]


def inspect_coverage(connection, scan, payload):
    reports = coverage.inspect(connection, scan, _bands(scan, payload, default_all=True))
    return {band: report.payload() for band, report in reports.items()}


def flag(connection, scan, payload):
    notice, recorded = flags.record(connection, scan, payload)
    advisory = set(notice.bands) & archive.released_bands(connection, scan.name)
    correction = archive.republish(connection, scan, notice) if recorded else None
    return {'notice': notice.payload(), 'stored': recorded, 'advisory_bands': sorted(advisory),
            'correction': correction}


def list_flags(connection, scan, payload):
    band = scan.band_name(payload['band']) if 'band' in payload else None
    return [notice.payload() for notice in flags.list_notices(connection, scan, band)]


def preview(connection, scan, payload):
    return integrate.preview(connection, scan, _bands(scan, payload, default_all=True))


def checkpoints(connection, scan, payload):
    size = integer(payload.get('block_size', 32), 'block_size', minimum=1, maximum=100_000)
    return integrate.checkpoints(connection, scan, payload.get('band'), size)


def release(connection, scan, payload):
    return archive.publish_initial(connection, scan, _bands(scan, payload))


def product(connection, scan, payload):
    band = scan.band_name(payload.get('band'))
    selected = integer(payload['generation'], 'generation', minimum=1) if 'generation' in payload else None
    return archive.read(connection, scan.name, band, selected).payload()


def history(connection, scan, _payload):
    return archive.history(connection, scan.name)


def read_image(connection, scan, payload):
    return imaging.show(connection, scan.name, payload)


def commit_image(connection, scan, payload):
    return imaging.commit(connection, scan.name, payload)


def cancel_image(connection, scan, payload):
    return imaging.cancel(connection, scan.name, payload)


def inventory(connection, scan, _payload):
    return imaging.inventory(connection, scan.name)


def dispatch(connection, operation, payload):
    if operation not in OPERATIONS:
        raise DomainError('unknown operation', 404)
    if not isinstance(payload, dict):
        raise DomainError('operation payload must be an object')
    handler, write = OPERATIONS[operation]
    with transaction(connection, write=write):
        if operation == 'register':
            return handler(connection, payload)
        scan = layout.get(connection, payload.get('scan'))
        return handler(connection, scan, payload)


def worker_clock(connection, scan, payload):
    window = scan.window(payload) if 'start' in payload or 'end' in payload else scan.clock
    return coverage.worker_clock(connection, scan, payload.get('band'), window)


def acquisition(connection, scan, payload):
    return samples.acquisition_report(connection, scan.name, scan.band_name(payload.get('band')))


def flag_scope(connection, scan, payload):
    return flags.explain_band(connection, scan, payload.get('band'), scan.window(payload))


def slice_band(connection, scan, payload):
    cell = _baseline(scan, payload) if 'first' in payload or 'second' in payload else None
    return integrate.slice_band(connection, scan, payload.get('band'), scan.window(payload), cell)


def compare(connection, scan, payload):
    return archive.compare_current(connection, scan, scan.band_name(payload.get('band')))


def summary(connection, scan, _payload):
    return archive.release_summary(connection, scan)


def bundle(connection, scan, payload):
    return imaging.image_bundle(connection, scan.name, payload)


def _baseline(scan, payload):
    cell, _ = Cell.orient(scan, {**payload, 'tick': scan.clock.start})
    return cell.first, cell.second


def sample_trace(connection, scan, payload):
    return integrate.trace_samples(connection, scan, payload.get('band'), scan.window(payload),
                                   _baseline(scan, payload))


def cell_report(connection, scan, payload):
    cell, _ = Cell.orient(scan, payload)
    return {**samples.inspect_cell(connection, scan.name, cell),
            'flags': flags.inspect_cell(connection, scan, cell)}


def notice_report(connection, scan, payload):
    return flags.audit_notice(connection, scan, payload.get('notice'))


def generation(connection, scan, payload):
    selected = integer(payload.get('generation'), 'generation', minimum=1)
    return archive.generation_inventory(connection, scan, selected)


def snapshot(connection, scan, payload):
    return archive.snapshot(connection, scan, _bands(scan, payload, default_all=True))


def worklist(connection, scan, payload):
    return imaging.worklist(connection, scan.name, payload)


def verify_product(connection, scan, payload):
    band = scan.band_name(payload.get('band'))
    selected = integer(payload['generation'], 'generation', minimum=1) if 'generation' in payload else None
    return archive.verify_product(connection, scan, band, selected)


OPERATIONS = {
    'register': (register, True), 'ingest': (ingest, True), 'evidence': (evidence, False),
    'cover': (coverage.record, True), 'coverage': (inspect_coverage, False),
    'flag': (flag, True), 'flags': (list_flags, False), 'preview': (preview, False),
    'checkpoints': (checkpoints, False), 'release': (release, True), 'product': (product, False),
    'history': (history, False), 'claim': (imaging.claim, True), 'commit-image': (commit_image, True),
    'cancel-image': (cancel_image, True), 'image': (read_image, False), 'images': (inventory, False),
    'worker-clock': (worker_clock, False), 'acquisition': (acquisition, False),
    'flag-scope': (flag_scope, False), 'slice': (slice_band, False), 'compare': (compare, False),
    'summary': (summary, False), 'bundle': (bundle, False),
    'receiver-bins': (lambda _connection, scan, payload: layout.frequency_slice(scan, payload), False),
    'trace': (sample_trace, False), 'cell': (cell_report, False), 'notice-report': (notice_report, False),
    'generation': (generation, False), 'snapshot': (snapshot, False), 'worklist': (worklist, False),
    'verify-product': (verify_product, False),
}
