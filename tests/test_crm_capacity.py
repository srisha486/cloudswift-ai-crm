"""No network or real CRM data. One event loop like a single Uvicorn worker."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from security_limits import DemoLimits
from crm_capacity import QuotaPause, quota_error


class Burst(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.release = asyncio.Event()
        self.active = self.peak = 0

    async def app(self, scope, receive, send):
        if scope["method"] == "POST":
            await receive()
            self.active += 1
            self.peak = max(self.active, self.peak)
            try:
                await self.release.wait()
            finally:
                self.active -= 1
        await send({"type":"http.response.start","status":200})

    async def call(self, limiter, method="POST"):
        messages = []
        async def receive():
            return {"type":"http.request","body":b"{}"}
        async def send(msg):
            messages.append(msg)
        await limiter({"type":"http","method":method}, receive, send)
        return messages[0]

    async def wait_until(self, check):
        async with asyncio.timeout(2):
            while not check():
                await asyncio.sleep(0)

    async def test_five_users(self):
        limit = DemoLimits(self.app)
        tasks = [asyncio.create_task(self.call(limit)) for _ in range(5)]
        await self.wait_until(lambda: self.active == 3 and limit.waiting == 2)
        self.assertEqual((await self.call(limit,"GET"))["status"],200)
        self.release.set()
        self.assertEqual([x["status"] for x in await asyncio.gather(*tasks)], [200]*5)
        self.assertEqual(self.peak,3)

    async def test_queue_cancel_and_overflow(self):
        limit = DemoLimits(self.app,concurrency=1,queue_size=1)
        one = asyncio.create_task(self.call(limit))
        two = asyncio.create_task(self.call(limit))
        await self.wait_until(lambda: self.active == limit.waiting == 1)
        result = await self.call(limit)
        self.assertEqual(result["status"],429)
        self.assertEqual(dict(result["headers"])[b"x-crm-limit"],b"busy")
        two.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await two
        self.assertEqual(limit.waiting,0)
        self.release.set()
        await one
        self.assertEqual((await self.call(limit))["status"],200)

    async def test_queue_timeout(self):
        limit = DemoLimits(self.app,concurrency=1,wait_seconds=.01)
        one = asyncio.create_task(self.call(limit))
        await self.wait_until(lambda: self.active == 1)
        result = await self.call(limit)
        self.assertEqual(result["status"],429)
        self.assertEqual(limit.waiting,0)
        self.release.set()
        await one

    async def test_minute_checked_after_wait(self):
        limit = DemoLimits(self.app,concurrency=1,per_minute=2)
        tasks = [asyncio.create_task(self.call(limit)) for _ in range(3)]
        await self.wait_until(lambda: limit.waiting == 2)
        self.release.set()
        results = await asyncio.gather(*tasks)
        self.assertEqual(sorted(x["status"] for x in results),[200,200,429])
        headers = dict(next(x for x in results if x["status"] == 429)["headers"])
        self.assertEqual(headers[b"x-crm-limit"], b"minute")
        self.assertTrue(1 <= int(headers[b"retry-after"]) <= 60)


class FakeError(Exception):
    def __init__(self, code):
        self.code = code


class Provider(unittest.TestCase):
    def setUp(self):
        import gemini_service as ai
        self.ai = ai
        self.client = Mock()
        self.send = self.client.models.generate_content
        self.ok = SimpleNamespace(text="yes")
        for obj in (patch.object(ai,"_cooldown",{}),patch.object(ai,"APIError",FakeError),
                    patch.object(ai,"model_names",return_value=("one","two")),
                    patch.object(ai.time,"sleep")):
            obj.start()
            self.addCleanup(obj.stop)

    def ask(self):
        return self.ai.generate(self.client,contents="demo",shared=True)

    def test_skip_paused_model(self):
        self.send.side_effect = [FakeError(429),self.ok,self.ok]
        self.ask()
        self.ask()
        self.assertEqual([x.kwargs["model"] for x in self.send.call_args_list],["one","two","two"])

    def test_pause_then_resume(self):
        self.send.side_effect = [FakeError(429),FakeError(429),self.ok]
        with patch.object(self.ai.time,"monotonic",return_value=10):
            for _ in range(2):
                with self.assertRaises(QuotaPause) as exc:
                    self.ask()
                self.assertEqual(quota_error(exc.exception).headers["X-CRM-Limit"],"gemini")
        self.assertEqual(self.send.call_count,2)
        with patch.object(self.ai.time,"monotonic",return_value=71):
            self.assertIs(self.ask(),self.ok)

    def test_attempt_cap(self):
        self.send.side_effect = FakeError(503)
        with self.assertRaises(RuntimeError):
            self.ask()
        self.assertEqual(self.send.call_count,3)

    def test_sdk_settings(self):
        from google.genai.types import HttpOptions
        settings = HttpOptions(**self.ai.http_options())
        self.assertEqual(settings.timeout,22000)
        self.assertEqual(settings.retry_options.attempts,1)
