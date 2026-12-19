"""Exercise the daily controller without a browser, account or real scheduler."""
from contextlib import redirect_stdout
from datetime import datetime
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import bb_sync as bb
import daily_sync as daily
from study_queue import StudyQueue


class DailySyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / '.state/study-handoff/daily-sync.json'
        self.latest = self.root / 'reports/latest.json'
        self.config = dict(base_url='https://example.org', course_selection_mode='all')
        bb.write_json(self.root / 'config.json', self.config)
        self.enterContext(patch.object(bb, 'ROOT', self.root))
        self.clock = self.enterContext(patch.object(daily, 'datetime'))
        self.clock.now.return_value = datetime(2026, 10, 27, 21, tzinfo=daily.CHINA)
        self.child = self.enterContext(patch.object(daily.subprocess, 'run'))
        self.results = []
        self.child.side_effect = self.publish

    def publish(self, command, **kwargs):
        result = self.results.pop(0)
        if result is None:
            return subprocess.CompletedProcess(command, 1)
        run_id = command[command.index('--run-id') + 1]
        status = result.get('status', 'synced')
        report = dict(run_id=run_id, status=status, complete=status == 'synced',
                      finished_at=bb.now(), counts=dict(pages=1, downloaded=0))
        code = result.pop('returncode', bb.exit_code(status))
        report.update(result)
        bb.write_json(self.latest, report)
        return subprocess.CompletedProcess(command, code)

    def saved(self):
        return json.loads(self.state.read_text(encoding='utf-8'))

    def test_dry_run_does_not_create_state_or_lock(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(daily.main(['--dry-run']), 0)
        self.child.assert_not_called()
        self.assertFalse((self.root / '.state').exists())

    def test_download_only_and_no_duplicate_evening_run(self):
        self.results = [{}]
        actual = daily.run(self.root)
        self.assertTrue(actual['complete'])
        self.assertFalse(actual['queue_initialized'])
        self.assertFalse((self.state.parent / 'state.json').exists())
        self.assertFalse(daily.run(self.root)['due'])
        self.child.assert_called_once()

    def test_not_due_still_reviews_an_initialized_queue(self):
        queue = StudyQueue(self.root)
        queue.init()
        self.results = [{}]
        actual = daily.run(self.root)
        self.assertEqual(actual['added'], 0)
        self.assertTrue(Path(actual['handoff_review_path']).is_file())
        later = daily.run(self.root)
        self.assertFalse(later['due'])
        self.assertEqual(later['ready_handoff_count'], 0)
        self.child.assert_called_once()

    def test_cli_codes_and_queue_scan_are_independent_of_handled_date(self):
        StudyQueue(self.root).init()
        for status, pages, code, handled in [('partial', 1, 2, True), ('paused', 0, 0, True),
                                             ('auth_required', 0, 3, True), ('failed', 0, 1, False),
                                             ('interrupted', 1, 1, False)]:
            with self.subTest(status=status):
                bb.write_json(self.state, dict(installed_date='2026-10-26', added=9, pending_count=77))
                self.results = [dict(status=status, counts=dict(pages=pages))]
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(daily.main([]), code)
                state = self.saved()
                self.assertEqual(state['status'], status)
                self.assertFalse(state['complete'])
                self.assertEqual('handled_date' in state, handled)
                self.assertEqual(state.get('added'), 0 if status == 'partial' else None)
                self.assertEqual(state.get('pending_count'), 0 if status == 'partial' else None)
                self.assertTrue(Path(state['handoff_review_path']).is_file())

    def test_rejects_zero_pages_stale_foreign_and_inconsistent_reports(self):
        for report in [dict(status='partial', counts=dict(pages=0)), dict(counts=dict(pages=0)),
                       dict(finished_at=None), dict(run_id='manual'), dict(returncode=1),
                       dict(complete=False), None]:
            with self.subTest(report=report):
                self.results = [report]
                state = daily.run(self.root)
                self.assertEqual(state['status'], 'failed')
                self.assertNotIn('handled_date', state)
                self.assertFalse(state['complete'])

    def test_connection_closed_retry_requires_its_own_report(self):
        first = dict(status='failed', counts=dict(pages=0), issues=[dict(message='ERR_CONNECTION_CLOSED')])
        self.results = [first, None]
        state = daily.run(self.root)
        self.assertEqual(state['status'], 'failed')
        self.assertNotIn('handled_date', state)
        self.results = [first, {}]
        state = daily.run(self.root)
        self.assertEqual(state['status'], 'synced')
        self.assertNotEqual(state['retry_of'], state['run_id'])
        self.assertEqual(['--headed' in call.args[0] for call in self.child.call_args_list],
                         [False, True, False, True])

    def test_already_headed_does_not_open_another_window(self):
        bb.write_json(self.root / 'config.json', dict(self.config, sync_headed=True))
        self.results = [dict(status='failed', counts=dict(pages=0),
                             issues=[dict(message='ERR_CONNECTION_CLOSED')])]
        self.assertEqual(daily.run(self.root)['status'], 'failed')
        self.child.assert_called_once()

    def test_failed_launch_is_not_left_running(self):
        self.child.side_effect = OSError()
        daily.run(self.root)
        self.assertEqual(self.saved()['status'], 'failed')
        self.assertNotIn('handled_date', self.saved())

    def test_review_failure_preserves_the_download_result(self):
        self.results = [{}]
        with patch.object(daily, 'review_queue', side_effect=RuntimeError('busy')):
            with self.assertRaises(RuntimeError):
                daily.run(self.root)
        self.assertTrue(self.saved()['complete'])
        self.assertEqual(self.saved()['handled_date'], '2026-10-27')
