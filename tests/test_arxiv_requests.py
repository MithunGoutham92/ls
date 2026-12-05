"""Offline request-management regressions; clocks and network are controlled."""
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch
from email.message import Message

import arxiv_api as api

ATOM = b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/2401.00001v2</id><title>Fixture title</title>
<summary>Fixture abstract.</summary></entry></feed>'''
EMPTY = b'<feed xmlns="http://www.w3.org/2005/Atom" />'


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = patch.object(api, '_CACHE_DIR', Path(self.tmp.name))
        self.cache.start()
        self.now = 1000.0
        self.clock = patch.object(api.time, 'time', side_effect=lambda: self.now)
        self.clock.start()
        self.sleep = patch.object(api.time, 'sleep', side_effect=self.advance)
        self.sleeper = self.sleep.start()
        self.network = patch.object(api.urllib.request, 'urlopen')
        self.urlopen = self.network.start()
        self.urlopen.return_value.__enter__.return_value.read.return_value = ATOM

    def advance(self, seconds):
        self.now += seconds

    def tearDown(self):
        self.network.stop()
        self.sleep.stop()
        self.clock.stop()
        self.cache.stop()
        self.tmp.cleanup()

    def test_success_is_cached_by_canonical_parameters(self):
        first = api.request_arxiv({'id_list': '2401.00001', 'start': 0})
        first[0]['title'] = 'Caller mutation'
        second = api.request_arxiv({'start': 0, 'id_list': '2401.00001'})
        self.assertEqual(second[0]['title'], 'Fixture title')
        self.assertEqual(self.urlopen.call_count, 1)

    def test_requests_are_spaced_and_pagination_has_distinct_cache_keys(self):
        api.request_arxiv({'start': 0})
        api.request_arxiv({'start': 50})
        self.assertEqual(self.urlopen.call_count, 2)
        self.assertGreaterEqual(self.sleeper.call_args.args[0], 3)

    def test_slow_request_still_leaves_three_seconds_after_completion(self):
        response = self.urlopen.return_value
        def slow_response(*args, **kwargs):
            self.now += 5
            return response
        self.urlopen.side_effect = slow_response
        api.request_arxiv({'start': 0})
        api.request_arxiv({'start': 50})
        self.assertAlmostEqual(self.sleeper.call_args.args[0], 3.1)

    def test_retry_after_is_respected(self):
        headers = Message()
        headers['Retry-After'] = '12'
        error = urllib.error.HTTPError('https://export.arxiv.org', 429, 'Too Many Requests', headers, None)
        self.urlopen.side_effect = [error, self.urlopen.return_value]
        self.assertTrue(api.request_arxiv({'start': 0}))
        self.assertGreaterEqual(self.sleeper.call_args.args[0], 12)

    def test_retry_after_date(self):
        self.assertEqual(api._retry_after('Thu, 01 Jan 1970 00:17:00 GMT'), 20)

    def test_bounded_retries_and_exponential_backoff(self):
        self.urlopen.side_effect = urllib.error.HTTPError('url', 503, 'Busy', {}, None)
        with self.assertRaises(api.ArxivAPIError):
            api.request_arxiv({'start': 0})
        self.assertEqual(self.urlopen.call_count, 4)
        waits = [c.args[0] for c in self.sleeper.call_args_list]
        self.assertEqual(len(waits), 3)
        for actual, expected in zip(waits, [3.1, 6, 12]):
            self.assertAlmostEqual(actual, expected)

    def test_long_retry_after_is_persisted_without_sending_another_request(self):
        self.urlopen.side_effect = urllib.error.HTTPError('url', 429, 'Busy', {'Retry-After': '120'}, None)
        with self.assertRaisesRegex(api.ArxivAPIError, 'cooldown'):
            api.request_arxiv({'start': 0})
        with self.assertRaisesRegex(api.ArxivAPIError, 'cooldown'):
            api.request_arxiv({'start': 1})
        self.assertEqual(self.urlopen.call_count, 1)

    def test_failed_lookup_is_not_a_broken_doi(self):
        self.urlopen.side_effect = urllib.error.HTTPError('url', 503, 'Busy', {}, None)
        with self.assertRaises(api.ArxivAPIError):
            api.verify_recommended_papers(['10.48550/arXiv.2401.00001'])

    def test_successful_empty_lookup_is_broken(self):
        self.urlopen.return_value.__enter__.return_value.read.return_value = EMPTY
        rows = api.verify_recommended_papers(['10.48550/arXiv.2401.00001'])
        self.assertEqual(rows[0]['status'], 'broken')

    def test_malformed_feed_and_api_error_entry_are_not_empty_results(self):
        for data in (b'<html>busy</html>', b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors</id><summary>Error</summary></entry></feed>'):
            self.urlopen.return_value.__enter__.return_value.read.return_value = data
            with self.assertRaises(api.ArxivAPIError):
                api.request_arxiv({'start': 0})

    def test_identifier_versions_and_pdf_urls(self):
        for identifier in ('https://arxiv.org/pdf/2401.00001v2.pdf',
                           'https://www.arxiv.org/abs/2401.00001v2',
                           '10.48550/arXiv.2401.00001v2'):
            self.assertEqual(api.extract_arxiv_id(identifier), '2401.00001')


if __name__ == '__main__':
    unittest.main()
