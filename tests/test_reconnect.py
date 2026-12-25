import asyncio
import unittest
from unittest.mock import Mock, AsyncMock
from core.service import DownloadService, TelegramUnavailable


class ReconnectTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.s = s = DownloadService.__new__(DownloadService)
        s._auth_state = 'ready'
        s._connection_lock = asyncio.Lock()
        s._tg_connected = False
        s._retry_at = 0
        s._connection_failures = 0
        s._refresh_watchers = False
        s._log = Mock()
        self.c = s._client = Mock()
        self.c.is_connected.return_value = False
        self.c.connect = AsyncMock()
        self.c.disconnect = AsyncMock()
        self.c.get_me = AsyncMock(return_value=object())

    async def test_simultaneous_workers_share_connection(self):
        self.c.connect.side_effect = lambda: setattr(self.c.is_connected, 'return_value', True)
        await asyncio.gather(*(self.s._ensure_connected() for _ in range(5)))
        self.c.connect.assert_awaited_once()
        self.c.get_me.assert_awaited_once()
        self.assertEqual(self.s._tg_status, 'online')

    async def test_timeout_backoff_then_recovery(self):
        self.c.connect.side_effect = [asyncio.TimeoutError(), None]
        for _ in range(2):
            with self.assertRaises(TelegramUnavailable):
                await self.s._ensure_connected()
        self.c.disconnect.assert_awaited_once()
        self.c.connect.assert_awaited_once()
        self.assertEqual(self.s._auth_state, 'ready')
        self.s._retry_at = 0
        await self.s._ensure_connected()
        self.assertTrue(self.s._tg_connected)

    async def test_stalled_keepalive_forces_new_connection(self):
        self.s._tg_connected = self.c.is_connected.return_value = True
        self.c.get_me.side_effect = asyncio.TimeoutError()
        with self.assertRaises(TelegramUnavailable):
            await self.s._ensure_connected(probe=True)
        self.c.disconnect.assert_awaited_once()
        self.assertFalse(self.s._tg_connected)

    async def test_worker_keeps_job_until_network_recovers(self):
        import threading
        from types import SimpleNamespace
        s = self.s
        s._q = asyncio.Queue()
        s._q.put_nowait('job')
        s._pause_event = None
        s._lock = threading.Lock()
        s._running_jobs = set()
        s._slot_cv = asyncio.Condition()
        s._active_downloads = 0
        s._concurrency = lambda: 1
        job = SimpleNamespace(status='queued', cancel_requested=False)
        s._jobs = {'job': job}
        s._ensure_connected = AsyncMock(side_effect=[TelegramUnavailable(), None])
        s._process = AsyncMock()
        worker = asyncio.create_task(s._worker())
        try:
            await asyncio.wait_for(s._q.join(), 3)
            s._process.assert_awaited_once_with('job')
            self.assertEqual(s._active_downloads, 0)
            self.assertFalse(s._running_jobs)
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    async def test_stale_client_replaced_once_and_watchers_restored(self):
        s = self.s
        self.c.connect.side_effect = asyncio.TimeoutError()
        fresh = Mock()
        fresh.is_connected.return_value = False
        fresh.connect = AsyncMock(side_effect=lambda: setattr(fresh.is_connected, 'return_value', True))
        fresh.get_me = AsyncMock(return_value=object())
        s._make_client = Mock(return_value=fresh)
        s._setup_watchers = AsyncMock()
        for _ in range(2):
            s._retry_at = 0
            with self.assertRaises(TelegramUnavailable):
                await s._ensure_connected()
        s._make_client.assert_called_once()
        s._setup_watchers.assert_not_awaited()
        s._retry_at = 0
        await asyncio.gather(*(s._ensure_connected() for _ in range(5)))
        fresh.connect.assert_awaited_once()
        s._setup_watchers.assert_awaited_once()
        self.assertEqual(s._tg_status, 'online')
        self.assertEqual(s._connection_failures, 0)
