from pathlib import Path
from tempfile import TemporaryDirectory

from radiostitch.archive.contracts import Product, ProductKey
from radiostitch.archive.index import set_current
from radiostitch.console import dispatch, initialize
from radiostitch.database import connect, DomainError
from radiostitch.observatory import demo, missing_antenna
from support import ArchiveCase


class TestArchive(ArchiveCase):
    def test_first_release_can_be_read_by_generation_after_late_notice(self):
        original = self.release('low')['low']
        self.op('flag', **missing_antenna())
        self.assertEqual(self.op('product', band='low', generation=1), original)
        self.assertEqual(original['weight'], 6)

    def test_early_notice_applies_to_unreleased_band(self):
        self.op('flag', **missing_antenna())
        released = self.release('mid')['mid']
        self.assertEqual(released['weight'], 1)
        self.assertEqual(self.op('product', band='mid'), released)

    def test_partial_release_does_not_publish_incomplete_bands(self):
        self.seed()
        self.cover('low')
        with self.assertRaises(DomainError):
            self.op('release', bands=['low', 'mid'])
        self.assertEqual(self.op('history'), [])
        self.op('release', bands=['low'])
        self.assertEqual(self.op('summary')['released'], dict(low=True, mid=False, high=False))

    def test_next_generation_retains_predecessor(self):
        original = self.release('low')['low']
        self.op('flag', **missing_antenna())
        fresh = self.op('preview')['low']
        set_current(self.db, Product(ProductKey('mosaic', 'low', 2), fresh))
        self.assertEqual(self.op('product', band='low')['weight'], 3)
        self.assertEqual(self.op('product', band='low', generation=1), original)
        self.assertEqual([row['current'] for row in self.op('history')], [False, True])
        with self.assertRaisesRegex(DomainError, 'must advance'):
            set_current(self.db, Product(ProductKey('mosaic', 'low', 1), fresh))

    def test_release_retry_returns_same_existing_product(self):
        first = self.release('low')
        self.assertEqual(self.op('release', bands=['low']), first)
        self.assertEqual(len(self.op('history')), 1)

    def test_reopening_restores_integrated_products_and_claim_inputs(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'mosaic.db'
            expected = demo(path)
            with connect(path) as connection:
                initialize(connection)
                product = dispatch(connection, 'product', {'scan': 'mosaic', 'band': 'low'})
                receipt = dispatch(connection, 'image', {'scan': 'mosaic', 'ticket': 'joint'})
            self.assertEqual(product, expected['released']['low'])
            self.assertEqual(receipt, expected['images']['joint'])

    def test_generation_inventory_can_read_mixed_live_and_historical_products(self):
        self.release('low', 'high')
        archived = self.op('generation', generation=1)
        self.op('flag', **missing_antenna())
        updated = self.op('preview')['low']
        set_current(self.db, Product(ProductKey('mosaic', 'low', 2), updated))
        inventory = self.op('generation', generation=1)
        self.assertEqual(inventory['historical'], ['low'])
        self.assertEqual(inventory['current'], ['high'])
        self.assertEqual(inventory['products'], archived['products'])
        self.assertEqual(self.op('snapshot')['generations'], [1, 2])

    def test_archive_witness_audit_recalculates_historical_weights_from_raw_rows(self):
        self.release('low')
        self.op('flag', **missing_antenna())
        result = self.op('verify-product', band='low', generation=1)
        self.assertTrue(result['balanced'])
        self.assertEqual(result['witness_errors'], [])
        self.assertEqual(result['mismatches'], {})

    def test_witness_audit_detects_inconsistent_totals_in_imported_product(self):
        self.release('low')
        product = self.op('preview')['low']
        set_current(self.db, Product(ProductKey('mosaic', 'low', 2), {**product, 'weight': 123}))
        audit = self.op('verify-product', band='low', generation=2)
        self.assertFalse(audit['balanced'])
        self.assertEqual(audit['mismatches']['weight'], {'computed': 6, 'stored': 123})
