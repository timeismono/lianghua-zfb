import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from server import Handler, infer


class Runtime(unittest.TestCase):
    def test_fail_closed(self):
        import server
        from unittest.mock import patch
        with patch.object(server, 'MODEL', 'bad'), self.assertRaises(PermissionError):
            infer({})

    def test_transport(self):
        with HTTPServer(('127.0.0.1', 0), Handler) as service:
            thread = threading.Thread(target=service.serve_forever, daemon=True)
            thread.start()
            try:
                url = 'http://127.0.0.1:%s' % service.server_port
                # Unknown/unset MODEL must fail closed, not report healthy.
                with self.assertRaises(urllib.error.HTTPError) as health_error:
                    urllib.request.urlopen(url+'/health')
                self.assertEqual(health_error.exception.code, 503)
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(url+'/infer', b'bad')
                self.assertEqual(e.exception.code, 403)  # C01-R1 formal gate
            finally:
                service.shutdown()
                thread.join()
