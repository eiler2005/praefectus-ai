from datetime import datetime, timezone
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


AUDIT = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'modules/security-audit/bin/security-audit.py'))


class SecurityAuditTests(unittest.TestCase):
    def test_ssh_event_categories_do_not_include_addresses(self):
        counts = AUDIT['ssh_counts']([
            'Accepted publickey for fixture from 192.0.2.1 port 50000 ssh2',
            'Failed password for fixture from 192.0.2.2 port 50001 ssh2',
            'Invalid user fixture from 192.0.2.2 port 50002',
            'Connection closed by 192.0.2.3 port 50003 [preauth]',
        ])
        self.assertEqual(counts, {'accepted': 1, 'rejected': 1, 'invalid_user': 1, 'preauth': 1})

    def test_exposure_fingerprint_is_stable_and_detects_drift(self):
        exposure = AUDIT['exposure']
        before = exposure(['listener-a', 'listener-b'])
        self.assertEqual(before, exposure(['listener-b', 'listener-a', 'listener-b']))
        self.assertNotEqual(before, exposure(['listener-b', 'listener-c']))

    def test_reports_are_private_and_complete(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary) / 'private'
            AUDIT['save_report'](directory, 'audit.json', {'status': 'failed'})
            report = directory / 'audit.json'
            self.assertEqual(report.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(report.read_text()), {'status': 'failed'})

    def test_daily_archive_retains_previous_day_for_drift_and_prunes_old_reports(self):
        archive = AUDIT['archive_report']
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            old = {'hosts': {'local': {'listeners': {'count': 1}}}}
            AUDIT['save_report'](directory, '2026-01-01.json', old)
            AUDIT['save_report'](directory, '2026-06-03.json', old)
            AUDIT['save_report'](directory, 'notes.json', {})
            now = datetime(2026, 6, 4, tzinfo=timezone.utc)
            with patch.dict(archive.__globals__, {'collect': lambda days: {'listeners': {'count': 2}}}):
                archive(directory, now, 7)
                archive(directory, now, 7)
            self.assertFalse((directory / '2026-01-01.json').exists())
            self.assertTrue((directory / 'notes.json').exists())
            report = json.loads((directory / '2026-06-04.json').read_text())
            self.assertTrue(report['hosts']['local']['exposure_drift']['listeners'])
