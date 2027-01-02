import asyncio
import io
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pyrogram import Client, raw

from Tools.upload_client import UploadClient


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def test_large_file_on_slow_connection(self):
        active = peak = 0
        parts = []

        async def invoke(query, timeout=15):
            nonlocal active, peak
            if isinstance(query, raw.functions.upload.SaveBigFilePart):
                if timeout < 60:
                    raise TimeoutError("slow connection")
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0.01)
                parts.append(query.file_part)
                active -= 1
            else:
                self.assertEqual(timeout, 15)
            return True

        session = SimpleNamespace(is_media=True, invoke=invoke)
        client = UploadClient("test", in_memory=True)
        client.storage.dc_id = AsyncMock(return_value=1)
        with patch.object(Client, "get_session", AsyncMock(return_value=session)):
            uploaded = await client.save_file(io.BytesIO(bytes(11 * 1024 * 1024)))
            self.assertEqual(peak, 2)
            self.assertEqual(sorted(parts), list(range(22)))
            self.assertEqual(uploaded.parts, 22)
            wrapped = session.invoke
            await client.save_file(io.BytesIO(b"small"))
            self.assertIs(session.invoke, wrapped)

    async def test_reconnect_retunes_only_new_transport(self):
        session = SimpleNamespace(is_media=True, invoke=AsyncMock(),
                                  connection=SimpleNamespace(protocol=object()))
        client = UploadClient("test", in_memory=True)
        part = raw.functions.upload.SaveBigFilePart(
            file_id=1, file_part=0, file_total_parts=1, bytes=b"x"
        )
        with patch.object(Client, "get_session", AsyncMock(return_value=session)), \
                patch("Tools.upload_client._tune_socket") as tune:
            media = await client.get_session(is_media=True)
            await media.invoke(part)
            await media.invoke(part)
            tune.assert_called_once()
            session.connection.protocol = object()
            await media.invoke(part)
            self.assertEqual(tune.call_count, 2)
