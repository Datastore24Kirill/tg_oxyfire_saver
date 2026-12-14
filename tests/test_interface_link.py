from unittest import TestCase
from unittest.mock import Mock, patch
from io import BytesIO
from interface_link import follow_service


class LinkTest(TestCase):
    def test_change_only_after_valid_health_and_only_once(self):
        stop, window, path = Mock(), Mock(), Mock()
        stop.wait.side_effect = [False]*7 + [True]
        stop.is_set.return_value = False
        path.read_text.side_effect = ['8765', '', '65536', '60512', '60512', '60512', '60512', '60512']
        with patch('interface_link._http.open', side_effect=[
            TimeoutError(), BytesIO(b'{"ok":true}'),
            BytesIO(b'{"ok":true,"service":"tg-oxyfire-saver"}')
        ]) as health:
            follow_service(window, path, 8765, stop)
        self.assertEqual(health.call_count, 3)
        window.load_url.assert_called_once_with('http://127.0.0.1:60512/')
