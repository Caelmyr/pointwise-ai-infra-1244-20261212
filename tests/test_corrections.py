"""Late-flag corrections and imaging adoption protection."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from radiostitch.console import dispatch, initialize
from radiostitch.database import connect, DomainError
from radiostitch.observatory import missing_antenna, mosaic, plan
from support import ArchiveCase

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / 'examples'


class TestLateFlagCorrection(ArchiveCase):
    def release_all(self):
        return self.release('low', 'mid', 'high')

    def test_released_bands_are_corrected_from_effective_evidence(self):
        self.release_all()
        result = self.op('flag', **missing_antenna())
        self.assertEqual(result['correction']['affected'], ['low', 'mid'])
        low = self.op('product', band='low')
        self.assertEqual((low['generation'], low['weight'], low['mean']), (2, 3, ['6', '0']))
        mid = self.op('product', band='mid')
        self.assertEqual((mid['generation'], mid['weight'], mid['mean']), (2, 1, ['17', '1']))
        self.assertEqual(self.op('product', band='low', generation=1)['weight'], 6)

    def test_equal_mean_still_forces_replacement(self):
        self.release_all()
        before = self.op('product', band='mid')
        self.op('flag', **missing_antenna())
        after = self.op('product', band='mid')
        self.assertEqual(before['mean'], after['mean'])
        self.assertNotEqual(before['evidence'], after['evidence'])
        self.assertEqual((before['generation'], after['generation']), (1, 2))

    def test_committed_joint_pulls_connected_band_into_correction(self):
        self.release_all()
        self.hold('joint', 'low', 'high')
        self.seal('joint')
        result = self.op('flag', **{**missing_antenna(), 'bands': ['low']})
        self.assertEqual(result['correction']['affected'], ['low'])
        self.assertEqual(result['correction']['released'], ['high', 'low'])
        high = self.op('product', band='high')
        self.assertEqual((high['generation'], high['weight']), (2, 3))
        self.assertFalse(self.op('image', ticket='joint')['usable'])

    def test_held_ticket_does_not_expand_correction_scope(self):
        self.release_all()
        self.hold('joint', 'low', 'high')
        result = self.op('flag', **{**missing_antenna(), 'bands': ['low']})
        self.assertEqual(result['correction']['released'], ['low'])
        self.assertEqual(self.op('product', band='high')['generation'], 1)

    def test_correction_scope_follows_committed_joints_transitively(self):
        self.release_all()
        self.hold('first', 'low', 'high')
        self.seal('first')
        self.hold('second', 'high', 'mid')
        self.seal('second')
        result = self.op('flag', **{**missing_antenna(), 'bands': ['low']})
        self.assertEqual(result['correction']['released'], ['high', 'low', 'mid'])

    def test_unusable_committed_image_does_not_expand_scope(self):
        self.release_all()
        self.hold('joint', 'low', 'mid')
        self.seal('joint')
        first = self.op('flag', **{**missing_antenna(), 'bands': ['low']})
        self.assertEqual(first['correction']['released'], ['low', 'mid'])
        second = self.op('flag', **{**missing_antenna(), 'notice': 'b-hub', 'antenna': 'b',
                                    'bands': ['high'], 'start': 1, 'end': 3})
        self.assertEqual(second['correction']['released'], ['high'])
        self.assertEqual(second['correction']['generation'], 3)
        self.assertEqual(self.op('product', band='low')['generation'], 2)

    def test_unrelated_corrections_get_distinct_generations(self):
        self.release_all()
        self.op('flag', **{**missing_antenna(), 'bands': ['low']})
        self.op('flag', **{**missing_antenna(), 'notice': 'b-hub', 'antenna': 'b',
                           'bands': ['mid'], 'start': 1, 'end': 2})
        self.assertEqual(self.op('product', band='low')['generation'], 2)
        self.assertEqual(self.op('product', band='mid')['generation'], 3)
        with self.assertRaisesRegex(DomainError, 'single generation'):
            self.hold('mixed', 'low', 'mid')

    def test_replayed_notice_does_not_release_again(self):
        self.release_all()
        self.op('flag', **missing_antenna())
        replay = self.op('flag', **missing_antenna())
        self.assertFalse(replay['stored'])
        self.assertIsNone(replay['correction'])
        self.assertEqual([row['generation'] for row in self.op('history') if row['band'] == 'low'],
                         [1, 2])

    def test_notice_without_witness_change_keeps_current_references(self):
        self.release_all()
        result = self.op('flag', **{**missing_antenna(), 'antenna': 'b', 'start': 0, 'end': 1})
        self.assertTrue(result['stored'])
        self.assertIsNone(result['correction'])
        self.assertEqual([row['generation'] for row in self.op('history')], [1, 1, 1])

    def test_second_notice_over_already_masked_cells_changes_nothing(self):
        self.release_all()
        self.op('flag', **missing_antenna())
        twin = self.op('flag', **{**missing_antenna(), 'notice': 'twin', 'antenna': 'b'})
        self.assertIsNone(twin['correction'])
        self.assertEqual(self.op('product', band='low')['generation'], 2)

    def test_empty_band_leaves_a_queryable_unclaimable_product(self):
        self.release_all()
        result = self.op('flag', **{**missing_antenna(), 'start': 0, 'end': 3})
        self.assertEqual(result['correction']['affected'], ['low', 'mid'])
        low = self.op('product', band='low')
        self.assertEqual((low['weight'], low['available'], low['mean']), (0, False, None))
        self.assertEqual(self.op('snapshot')['unusable'], ['low'])
        with self.assertRaisesRegex(DomainError, 'usable data'):
            self.hold('empty', 'low')

    def test_unreleased_band_still_releases_under_coverage_at_generation_one(self):
        self.release('low')
        self.op('flag', **missing_antenna())
        self.cover('mid')
        released = self.op('release', bands=['mid'])['mid']
        self.assertEqual((released['generation'], released['weight']), (1, 1))

    def test_same_input_any_sharding_gives_same_correction_and_adoption(self):
        rows = mosaic()
        shards = [[rows], [rows[:1], rows[1:3], rows[3:]], [list(reversed(rows)) + rows[:2]]]
        outcomes = []
        for pieces in shards:
            with connect(':memory:') as db:
                initialize(db)
                dispatch(db, 'register', plan())
                for piece in pieces:
                    dispatch(db, 'ingest', {'scan': 'mosaic', 'samples': piece})
                dispatch(db, 'cover', {'scan': 'mosaic', 'spans': [
                    dict(band=band, start=0, end=3, worker='w') for band in ('low', 'mid', 'high')]})
                dispatch(db, 'release', {'scan': 'mosaic', 'bands': ['low', 'mid', 'high']})
                dispatch(db, 'claim', {'scan': 'mosaic', 'ticket': 'joint', 'imager': 'night',
                                       'bands': ['low', 'high']})
                notice = dispatch(db, 'flag', {'scan': 'mosaic', **missing_antenna()})
                again = dispatch(db, 'flag', {'scan': 'mosaic', **missing_antenna()})
                outcomes.append((notice, again,
                                 dispatch(db, 'product', {'scan': 'mosaic', 'band': 'low'}),
                                 dispatch(db, 'product', {'scan': 'mosaic', 'band': 'mid'}),
                                 dispatch(db, 'product', {'scan': 'mosaic', 'band': 'high'}),
                                 dispatch(db, 'images', {'scan': 'mosaic'})))
        for outcome in outcomes[1:]:
            self.assertEqual(outcome, outcomes[0])


class TestImagingAdoption(ArchiveCase):
    def seed_correction(self):
        self.release('low', 'mid', 'high')
        self.hold('joint', 'low', 'high')
        self.seal('joint')
        self.hold('pending', 'mid', 'high')
        self.op('flag', **missing_antenna())

    def test_committed_receipt_reports_current_usability(self):
        self.seed_correction()
        images = {item['ticket']: item for item in self.op('images')}
        self.assertFalse(images['joint']['usable'])
        self.assertEqual(images['joint']['state'], 'committed')
        self.assertEqual(images['joint']['inputs'],
                         [dict(band='high', generation=1), dict(band='low', generation=1)])
        self.assertFalse(images['pending']['usable'])
        self.assertEqual(images['pending']['state'], 'held')

    def test_stale_held_ticket_cannot_commit_and_stays_held(self):
        self.seed_correction()
        with self.assertRaisesRegex(DomainError, 'no longer the current'):
            self.seal('pending')
        receipt = self.op('image', ticket='pending')
        self.assertEqual(receipt['state'], 'held')
        with self.assertRaisesRegex(DomainError, 'no longer the current'):
            self.seal('pending')

    def test_continuation_uses_a_new_ticket_at_the_new_generation(self):
        self.seed_correction()
        receipt = self.hold('pending-2', 'mid', 'high')
        self.assertEqual([item['generation'] for item in receipt['inputs']], [2, 2])
        committed = self.seal('pending-2')
        self.assertEqual(committed['state'], 'committed')
        self.assertTrue(committed['usable'])

    def test_committed_replay_reads_original_receipt_with_current_usability(self):
        self.seed_correction()
        checksum = hashlib.sha256('joint.fits'.encode()).hexdigest()
        replay = self.op('commit-image', ticket='joint', imager='night',
                         artifact='joint.fits', sha256=checksum)
        self.assertEqual(replay['state'], 'committed')
        self.assertEqual(replay['inputs'],
                         [dict(band='high', generation=1), dict(band='low', generation=1)])
        self.assertFalse(replay['usable'])

    def test_usability_is_visible_in_worklist_and_bundle(self):
        self.seed_correction()
        page = self.op('worklist', imager='night')
        self.assertEqual({item['ticket']: item['usable'] for item in page['receipts']},
                         {'joint': False, 'pending': False})
        bundle = self.op('bundle', ticket='pending', imager='night')
        self.assertFalse(bundle['usable'])
        self.assertEqual([item['generation'] for item in bundle['products']], [1, 1])

    def test_single_band_image_of_connected_band_loses_usability(self):
        self.release('low', 'mid', 'high')
        self.hold('joint', 'low', 'high')
        self.seal('joint')
        self.hold('clean', 'high')
        self.seal('clean')
        self.op('flag', **{**missing_antenna(), 'bands': ['low']})
        self.assertFalse(self.op('image', ticket='clean')['usable'])
        redo = self.hold('clean-2', 'high')
        self.assertEqual(redo['inputs'], [dict(band='high', generation=2)])


class TestCorrectionRestart(unittest.TestCase):
    """The README walkthrough, driven through separate CLI processes."""

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'mosaic.sqlite'
        result = self.run_cli('demo')
        self.assertEqual(result.returncode, 0, result.stderr)

    def run_cli(self, operation, payload_file=None, payload=None, expect_error=False):
        args = [sys.executable, '-m', 'radiostitch', '--db', str(self.path), operation]
        if payload_file is not None:
            args.append(str(payload_file))
        result = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                                capture_output=True, text=True,
                                env={'PYTHONPATH': str(ROOT / 'src'), 'PATH': '/usr/bin:/bin'})
        if expect_error:
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, '')
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    @staticmethod
    def body(result):
        return json.loads(result.stdout)

    def test_readme_walkthrough(self):
        flag = self.body(self.run_cli('flag', EXAMPLES / 'late-antenna.json'))
        self.assertTrue(flag['stored'])
        self.assertEqual(flag['correction'], {'generation': 2, 'affected': ['low', 'mid'],
                                              'released': ['high', 'low', 'mid']})

        low = self.body(self.run_cli('product', EXAMPLES / 'low.json'))
        self.assertEqual((low['generation'], low['weight'], low['mean']), (2, 3, ['6', '0']))
        first = self.body(self.run_cli('product', payload={'scan': 'mosaic', 'band': 'low',
                                                           'generation': 1}))
        self.assertEqual(first['weight'], 6)
        preview = self.body(self.run_cli('preview', EXAMPLES / 'low.json'))
        self.assertEqual((preview['mid']['weight'], preview['mid']['mean']), (1, ['17', '1']))

        images = {item['ticket']: item
                  for item in self.body(self.run_cli('images', EXAMPLES / 'mosaic.json'))}
        self.assertFalse(images['joint']['usable'])
        self.assertFalse(images['clean']['usable'])
        self.assertEqual(images['pending']['state'], 'held')

        claim = self.body(self.run_cli('claim', payload={'scan': 'mosaic', 'ticket': 'rejoint',
                                                         'imager': 'map-room',
                                                         'bands': ['low', 'high']}))
        self.assertEqual([item['generation'] for item in claim['inputs']], [2, 2])

        rejected = self.run_cli('commit-image', EXAMPLES / 'pending-image.json', expect_error=True)
        self.assertEqual(json.loads(rejected.stderr)['status'], 409)
        pending = self.body(self.run_cli('image', EXAMPLES / 'pending-image.json'))
        self.assertEqual(pending['state'], 'held')

    def test_claim_and_commit_after_restart(self):
        self.run_cli('flag', EXAMPLES / 'late-antenna.json')
        claim = self.body(self.run_cli('claim', payload={'scan': 'mosaic', 'ticket': 'rejoint',
                                                         'imager': 'map-room',
                                                         'bands': ['low', 'high']}))
        self.assertEqual([item['generation'] for item in claim['inputs']], [2, 2])
        seal = {'scan': 'mosaic', 'ticket': 'rejoint', 'imager': 'map-room',
                'artifact': 'rejoint.tile', 'sha256': hashlib.sha256(b'rejoint').hexdigest()}
        committed = self.body(self.run_cli('commit-image', payload=seal))
        self.assertEqual(committed['state'], 'committed')
        self.assertTrue(committed['usable'])
        self.assertEqual(self.body(self.run_cli('commit-image', payload=seal)), committed)

    def test_committed_seal_replay_reflects_current_usability_after_restart(self):
        joint_seal = {'scan': 'mosaic', 'ticket': 'joint', 'imager': 'map-room',
                      'artifact': 'joint.tile',
                      'sha256': 'cf9f1f5fca6236205d8f6b5251692b9b7ed0d04c3e22c613aba1f64d2736d5bf'}
        original = self.body(self.run_cli('commit-image', payload=joint_seal))
        self.assertTrue(original['usable'])
        self.run_cli('flag', EXAMPLES / 'late-antenna.json')
        replay = self.body(self.run_cli('commit-image', payload=joint_seal))
        self.assertEqual(replay['inputs'], original['inputs'])
        self.assertEqual(replay['artifact'], original['artifact'])
        self.assertFalse(replay['usable'])

    def test_http_service_on_same_database_judges_the_same(self):
        import threading
        import urllib.request

        from radiostitch.http_api import server

        self.run_cli('flag', EXAMPLES / 'late-antenna.json')
        httpd = server(str(self.path), '127.0.0.1', 0)
        thread = threading.Thread(target=httpd.serve_forever)
        self.addCleanup(httpd.server_close)
        try:
            thread.start()
            port = httpd.server_address[1]

            def post(operation, payload):
                request = urllib.request.Request(
                    f'http://127.0.0.1:{port}/v1/{operation}', data=json.dumps(payload).encode(),
                    headers={'Content-Type': 'application/json'}, method='POST')
                try:
                    with urllib.request.urlopen(request) as response:
                        return response.status, json.loads(response.read())
                except urllib.error.HTTPError as exc:
                    return exc.code, json.loads(exc.read())

            status, joint = post('image', {'scan': 'mosaic', 'ticket': 'joint'})
            self.assertEqual(status, 200)
            self.assertEqual(joint['state'], 'committed')
            self.assertFalse(joint['usable'])
            status, error = post('commit-image', json.loads(
                (EXAMPLES / 'pending-image.json').read_text(encoding='utf-8')))
            self.assertEqual(status, 409)
            self.assertIn('no longer the current', error['error'])
            status, claim = post('claim', {'scan': 'mosaic', 'ticket': 'rejoint',
                                           'imager': 'map-room', 'bands': ['low', 'high']})
            self.assertEqual(status, 200)
            self.assertEqual([item['generation'] for item in claim['inputs']], [2, 2])
        finally:
            httpd.shutdown()
            thread.join()
