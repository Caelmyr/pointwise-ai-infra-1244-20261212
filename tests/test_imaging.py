from radiostitch.archive.contracts import Product, ProductKey
from radiostitch.archive.index import set_current
from radiostitch.database import DomainError
from radiostitch.observatory import missing_antenna
from support import ArchiveCase


class TestImaging(ArchiveCase):
    def test_claim_freezes_named_band_generations(self):
        self.release('high', 'low')
        receipt = self.hold('joint', 'high', 'low')
        self.assertEqual(receipt['inputs'], [dict(band='high', generation=1), dict(band='low', generation=1)])
        self.assertEqual(self.hold('joint', 'low', 'high'), receipt)
        self.assertEqual(self.seal('joint')['state'], 'committed')

    def test_image_claim_rejects_mixed_current_generations(self):
        self.release('high', 'low')
        self.op('flag', **missing_antenna())
        set_current(self.db, Product(ProductKey('mosaic', 'low', 2), self.op('preview')['low']))
        with self.assertRaisesRegex(DomainError, 'single generation'):
            self.hold('joint', 'high', 'low')
        self.assertEqual(self.op('images'), [])

    def test_all_masked_band_cannot_be_claimed(self):
        self.op('flag', **{**missing_antenna(), 'start': 0, 'end': 3})
        self.release('low')
        with self.assertRaisesRegex(DomainError, 'usable data'):
            self.hold('empty', 'low')

    def test_commit_is_idempotent_but_cannot_replace_artifact(self):
        self.release('low')
        self.hold('image', 'low')
        self.assertEqual(self.seal('image'), self.seal('image'))
        with self.assertRaisesRegex(DomainError, 'cannot change artifact'):
            self.seal('image', artifact='replaced.fits')

    def test_wrong_imager_cannot_commit_held_ticket(self):
        self.release('high')
        self.hold('image', 'high')
        with self.assertRaisesRegex(DomainError, 'another imager'):
            self.seal('image', imager='day')
        self.assertEqual(self.op('image', ticket='image')['state'], 'held')

    def test_cancelled_ticket_cannot_be_consumed(self):
        self.release('low')
        self.hold('image', 'low')
        self.op('cancel-image', ticket='image', imager='night')
        with self.assertRaisesRegex(DomainError, 'only a held'):
            self.seal('image')
        with self.assertRaisesRegex(DomainError, 'cancelled ticket'):
            self.op('bundle', ticket='image', imager='night')

    def test_bundle_returns_the_real_pixels_input_from_each_band(self):
        self.release('high', 'low')
        self.hold('joint', 'low', 'high')
        data = self.op('bundle', ticket='joint', imager='night')
        self.assertEqual([item['band'] for item in data['products']], ['high', 'low'])
        self.assertEqual([item['mean'] for item in data['products']], [['6', '4'], ['5', '1']])

    def test_artifact_cannot_be_registered_twice(self):
        self.release('low')
        self.hold('first', 'low')
        self.hold('second', 'low')
        self.seal('first', artifact='sky.fits')
        with self.assertRaisesRegex(DomainError, 'already been committed'):
            self.seal('second', artifact='sky.fits')

    def test_worklist_filters_and_paginates_by_ticket(self):
        self.release('low')
        for ticket in ('zeta', 'beta', 'alpha'):
            self.hold(ticket, 'low')
        self.op('claim', ticket='gamma', imager='day', bands=['low'])
        self.seal('beta')
        page = self.op('worklist', imager='night', state='held', limit=1)
        self.assertEqual([item['ticket'] for item in page['receipts']], ['alpha'])
        self.assertEqual(page['after'], 'alpha')
        tail = self.op('worklist', imager='night', state='held', limit=1, after=page['after'])
        self.assertEqual([item['ticket'] for item in tail['receipts']], ['zeta'])
        self.assertIsNone(tail['after'])
