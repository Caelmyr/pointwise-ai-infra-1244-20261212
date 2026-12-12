from radiostitch.observatory import missing_antenna, mosaic, sample
from support import ArchiveCase


class TestIntegration(ArchiveCase):
    def test_weighted_reduction_uses_valid_weight_and_conjugation(self):
        self.seed()
        product = self.op('preview')['low']
        self.assertEqual((product['real_sum'], product['imag_sum'], product['weight']), (30, 6, 6))
        self.assertEqual(product['mean'], ['5', '1'])
        self.assertEqual(product['baselines'][1]['real_sum'], 18)

    def test_large_cancellation_keeps_the_exact_small_residue(self):
        rows = [sample('low', tick, 'a', 'b', real, real, 1)
                for tick, real in enumerate([10**18, 1, -10**18])]
        self.op('ingest', samples=rows)
        self.assertEqual(self.op('preview')['low']['mean'], ['1/3', '1/3'])

    def test_all_masked_product_has_no_mean(self):
        self.seed()
        self.op('flag', **{**missing_antenna(), 'start': 0, 'end': 3})
        product = self.op('preview')['low']
        self.assertFalse(product['available'])
        self.assertEqual(product['weight'], 0)
        self.assertEqual(product['evidence'], [])
        self.assertIsNone(product['mean'])

    def test_tail_block_contributes_once(self):
        self.seed()
        check = self.op('checkpoints', band='low', block_size=2)
        self.assertEqual([row['through'] for row in check['checkpoints']], [2, 3])
        self.assertEqual(check['checkpoints'][-1]['weight'], 6)
        self.assertEqual(check['product'], self.op('preview')['low'])

    def test_slice_folds_retained_cells_with_original_timestamps(self):
        self.seed()
        self.op('flag', **missing_antenna())
        data = self.op('slice', band='low', start=1, end=3)
        self.assertEqual((data['weight'], data['masked']), (1, 1))
        self.assertEqual(data['evidence'][0]['tick'], 2)

    def test_batch_invariance(self):
        rows = mosaic()
        self.op('ingest', samples=rows[2:4])
        self.op('ingest', samples=rows[4:] + rows[:1])
        self.op('ingest', samples=rows[:2])
        actual = self.op('preview')
        self.db.execute('DELETE FROM correlation_heads')
        self.db.execute('DELETE FROM correlations')
        self.op('ingest', samples=list(reversed(rows)))
        self.assertEqual(self.op('preview'), actual)

    def test_mean_equality_does_not_imply_evidence_equality(self):
        self.seed()
        before = self.op('preview')['mid']
        self.op('flag', **missing_antenna())
        after = self.op('preview')['mid']
        self.assertEqual(before['mean'], after['mean'])
        self.assertEqual((before['weight'], after['weight']), (2, 1))
        self.assertNotEqual(before['evidence'], after['evidence'])

    def test_trace_and_slice_isolate_one_baseline_in_both_directions(self):
        self.seed()
        coordinates = dict(band='low', start=0, end=3, first='c', second='a')
        trace = self.op('trace', **coordinates)
        self.assertEqual(trace['baseline'], ['a', 'c'])
        self.assertEqual([item['sample']['tick'] for item in trace['records']], [0, 2])
        sums = [sum(item[axis] for item in trace['records']) for axis in ('real_sum', 'imag_sum')]
        actual = self.op('slice', **coordinates)
        self.assertEqual(sums, [actual['real_sum'], actual['imag_sum']])
        self.assertEqual(sums, [18, 0])
