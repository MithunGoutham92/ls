"""Check portable CA loading without disabling TLS checks or calling the network."""
import ssl
import urllib.error
import unittest
from unittest.mock import MagicMock, patch

from arxiv_api import request_arxiv


ATOM = b'<feed xmlns="http://www.w3.org/2005/Atom" />'


class ArxivTlsTests(unittest.TestCase):
    @patch("arxiv_api.urllib.request.urlopen")
    def test_request_uses_a_verified_context_with_public_roots(self, urlopen):
        urlopen.return_value.__enter__.return_value.read.return_value = ATOM
        self.assertEqual(request_arxiv({"id_list": "1706.03762"}), [])
        context = urlopen.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreater(context.cert_store_stats()["x509_ca"], 0)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 30)

    @patch("arxiv_api.urllib.request.urlopen")
    @patch("arxiv_api.ssl.create_default_context")
    def test_default_trust_is_preserved_when_extra_roots_are_loaded(self, create_context, urlopen):
        context = MagicMock()
        create_context.return_value = context
        urlopen.return_value.__enter__.return_value.read.return_value = ATOM
        request_arxiv({"id_list": "1706.03762"})
        create_context.assert_called_once_with()
        context.load_verify_locations.assert_called_once()
        self.assertIs(urlopen.call_args.kwargs["context"], context)

    @patch("arxiv_api.urllib.request.urlopen")
    def test_certificate_failure_is_explained_without_unverified_retry(self, urlopen):
        urlopen.side_effect = urllib.error.URLError(
            ssl.SSLCertVerificationError(1, "certificate verify failed"))
        with self.assertRaisesRegex(ConnectionError, "Could not verify arXiv"):
            request_arxiv({"id_list": "1706.03762"})
        self.assertEqual(urlopen.call_count, 1)

    @patch("arxiv_api.urllib.request.urlopen")
    def test_other_network_errors_are_not_misreported_as_certificate_failures(self, urlopen):
        error = urllib.error.URLError("Network unavailable")
        urlopen.side_effect = error
        with self.assertRaises(urllib.error.URLError) as caught:
            request_arxiv({"id_list": "1706.03762"})
        self.assertIs(caught.exception, error)


if __name__ == "__main__":
    unittest.main()
