"""Bound large Telegram uploads without retrying message delivery."""
import asyncio
import socket

from loguru import logger

from pyrogram import Client, raw


def _tune_socket(protocol):
    """Enable BBR on this media connection only, if supported by the OS."""
    writer = getattr(protocol, "writer", None)
    if writer is None or not hasattr(socket, "TCP_CONGESTION"):
        return
    sock = writer.get_extra_info("socket")
    if sock is None:
        return
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_CONGESTION, b"bbr")
    except OSError as exc:
        logger.debug("Keeping default TCP congestion control: {}", exc)


class UploadClient(Client):
    async def get_session(self, *args, **kwargs):
        session = await super().get_session(*args, **kwargs)
        if not session.is_media or getattr(session, "_upload_limited", False):
            return session

        # Kurigram shares a media session across four 512 KiB workers.
        # Limit only large file parts, keeping downloads and small files unchanged.
        invoke = session.invoke
        slots = asyncio.Semaphore(2)

        protocol = None

        async def invoke_part(query, *args, **kwargs):
            if not isinstance(query, raw.functions.upload.SaveBigFilePart):
                return await invoke(query, *args, **kwargs)
            nonlocal protocol
            current = getattr(getattr(session, "connection", None), "protocol", None)
            if current is not protocol:
                _tune_socket(current)
                protocol = current
            if len(args) < 2:
                kwargs.setdefault("timeout", 60)
            async with slots:
                return await invoke(query, *args, **kwargs)

        session.invoke = invoke_part
        session._upload_limited = True
        return session
