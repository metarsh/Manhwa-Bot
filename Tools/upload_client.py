"""Bound large Telegram uploads without retrying message delivery."""
import asyncio

from pyrogram import Client, raw


class UploadClient(Client):
    async def get_session(self, *args, **kwargs):
        session = await super().get_session(*args, **kwargs)
        if not session.is_media or getattr(session, "_upload_limited", False):
            return session

        # Kurigram shares a media session across four 512 KiB workers.
        # Limit only large file parts, keeping downloads and small files unchanged.
        invoke = session.invoke
        slots = asyncio.Semaphore(2)

        async def invoke_part(query, *args, **kwargs):
            if not isinstance(query, raw.functions.upload.SaveBigFilePart):
                return await invoke(query, *args, **kwargs)
            if len(args) < 2:
                kwargs.setdefault("timeout", 60)
            async with slots:
                return await invoke(query, *args, **kwargs)

        session.invoke = invoke_part
        session._upload_limited = True
        return session
