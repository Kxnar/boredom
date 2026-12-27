"""Exercise urllib's HTTP parsing with an in-memory server and no sockets."""

from hashlib import sha256
from http.client import HTTPSConnection
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch
from urllib.request import ProxyHandler, build_opener

import fetch_words

WORDS = b"apple\npear\n"
OK = b"HTTP/1.1 200 OK\r\n\r\n" + WORDS
BUSY = b"HTTP/1.1 503 Service Unavailable\r\n\r\n"
SHORT = b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\napple"


class WordDownloads(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "answers.txt"
        self.enterContext(patch.object(fetch_words, "DATA", root))
        self.sleep = self.enterContext(patch.object(fetch_words, "sleep"))
        opener = build_opener(ProxyHandler({}))
        self.enterContext(patch.object(fetch_words, "urlopen", opener.open))

    def serve(self, *responses):
        replies = iter(responses)

        def connect(client):
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            client.sock = Mock()
            client.sock.makefile.return_value = BytesIO(reply)

        self.enterContext(patch.object(HTTPSConnection, "connect", connect))

    def build(self):
        fetch_words.build(self.path.name, None, "fixture", sha256(WORDS).hexdigest())

    def test_transient_failures_then_cached_success(self):
        self.serve(ConnectionRefusedError(), b"HTTP/1.1 429 Too Many Requests\r\n\r\n", BUSY, OK)
        self.build()
        self.build()  # A verified cache hit must not request another response.
        self.assertEqual(self.path.read_bytes(), WORDS)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2), call(4)])

    def test_interrupted_download_retries_without_publishing_partial_data(self):
        self.serve(SHORT, SHORT, SHORT, SHORT)
        with self.assertRaisesRegex(SystemExit, "answers.txt after 4 attempts"):
            self.build()
        self.assertEqual(self.sleep.call_count, 3)
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_exhausted_retries_report_one_line(self):
        self.serve(BUSY, BUSY, BUSY, BUSY)
        with self.assertRaises(SystemExit) as failure:
            self.build()
        message = str(failure.exception)
        self.assertEqual(len(message.splitlines()), 1)
        self.assertRegex(message, r"answers\.txt after 4 attempts .*503")
        self.assertFalse(self.path.exists())

    def test_permanent_failures_stop_immediately(self):
        for reply, message in [
            (b"HTTP/1.1 404 Not Found\r\n\r\n", "404"),
            (OK + b"wrong", "Unexpected word list"),
        ]:
            with self.subTest(message=message):
                self.serve(reply)
                with self.assertRaisesRegex(SystemExit, message):
                    self.build()
                self.sleep.assert_not_called()
                self.assertFalse(self.path.exists())

    def test_interrupted_write_leaves_no_file(self):
        self.serve(OK)

        def interrupt(path, data):
            with path.open("wb") as out:
                out.write(data[:2])
                raise KeyboardInterrupt

        with patch.object(Path, "write_bytes", interrupt), self.assertRaises(KeyboardInterrupt):
            self.build()
        self.assertEqual(list(self.path.parent.iterdir()), [])
