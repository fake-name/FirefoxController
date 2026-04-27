#!/usr/bin/env python3

"""
Extension Data Plane — WebSocket server + thread-safe response cache.

Replaces the mitmproxy-based data plane with a lightweight architecture:

  * A Firefox WebExtension captures response bodies in-process via
    ``browser.webRequest.filterResponseData`` and forwards them over
    a WebSocket to this server.

  * This module runs an asyncio WebSocket server in a daemon thread,
    receives JSON metadata + binary body frames, and stores them in a
    thread-safe ``ResponseCache``.

  * The synchronous main thread (Control Plane) reads cached responses
    via the ``ResponseCache`` API.

Thread safety is guaranteed by a :class:`threading.Lock` guarding every
dictionary access.
"""

import asyncio
import json
import logging
import threading
from typing import Optional, Dict, List, Any

log = logging.getLogger("FirefoxController.DataPlane")


class ResponseCache:
    """Thread-safe response cache bridging the async data plane thread
    and the synchronous Control Plane driver."""

    ENTRY_KEYS = frozenset({'url', 'mimetype', 'content', 'status_code', 'tab_id'})

    def __init__(self):
        self._url_cache: Dict[str, list] = {}
        self._lock = threading.Lock()

    def store_response(self, url: str, mimetype: str, body: bytes,
                       status: int = 0, tab_id: int = -1):
        with self._lock:
            entry = {
                'url': url,
                'mimetype': mimetype,
                'content': body,
                'status_code': status,
                'tab_id': tab_id,
            }
            if url not in self._url_cache:
                self._url_cache[url] = [entry]
            else:
                self._url_cache[url].append(entry)

    def get_fetched_urls(self) -> List[str]:
        with self._lock:
            return list(self._url_cache.keys())

    def get_content_for_url(self, url: str) -> Optional[List[Dict[str, Any]]]:
        with self._lock:
            entries = self._url_cache.get(url)
            if entries is not None:
                return list(entries)
            return None

    def clear_cache(self):
        with self._lock:
            self._url_cache.clear()

    def get_cache_size(self) -> int:
        with self._lock:
            return sum(len(entries) for entries in self._url_cache.values())


class _DataPlaneServer:
    """Async WebSocket server that receives captured responses from the
    Firefox extension and stores them in a :class:`ResponseCache`."""

    def __init__(self, cache: ResponseCache, port: int):
        self.cache = cache
        self.port = port
        self._extension_ready = threading.Event()
        self._stop_event = asyncio.Event()

    async def _handle_connection(self, websocket):
        log.info("Extension connected to data plane")
        pending_metadata = None

        try:
            async for message in websocket:
                if isinstance(message, str):
                    try:
                        metadata = json.loads(message)
                    except json.JSONDecodeError:
                        log.warning("Invalid JSON from extension")
                        continue

                    msg_type = metadata['type']
                    if msg_type == 'ready':
                        log.info("Extension reports ready")
                        self._extension_ready.set()
                    elif msg_type == 'response':
                        unknown = set(metadata.keys()) - {'type', 'url', 'mimetype', 'status', 'tab_id', 'body_length'}
                        if unknown:
                            log.warning("Unknown metadata keys from extension: %s", unknown)
                        pending_metadata = metadata
                    elif msg_type == 'error':
                        log.error("Extension error on %s: %s", metadata.get('url', '?'), metadata.get('message', 'unknown'))
                    else:
                        log.warning("Unknown message type from extension: %s", msg_type)

                elif isinstance(message, bytes):
                    if pending_metadata is not None:
                        self.cache.store_response(
                            url=pending_metadata['url'],
                            mimetype=pending_metadata['mimetype'],
                            body=message,
                            status=pending_metadata['status'],
                            tab_id=pending_metadata['tab_id'],
                        )
                        pending_metadata = None
                    else:
                        log.warning("Binary frame without preceding metadata")

        except Exception as e:
            log.debug("Extension connection error: %s", e)

    async def _run(self):
        import websockets

        async with websockets.serve(
            self._handle_connection,
            '127.0.0.1',
            self.port,
            max_size=None,
        ):
            log.info("Data plane server listening on 127.0.0.1:%d", self.port)
            await self._stop_event.wait()

    def stop(self):
        try:
            self._stop_event.set()
        except RuntimeError:
            pass

    def wait_for_extension(self, timeout: float = 10.0) -> bool:
        return self._extension_ready.wait(timeout=timeout)


def start_data_plane(port: int = None) -> tuple:
    """Start the data plane WebSocket server in a daemon thread.

    Args:
        port: TCP port for the server (None for auto-selection).

    Returns:
        Tuple of (ResponseCache, _DataPlaneServer, port).
    """
    if port is None:
        from .utils import find_available_port
        port = find_available_port()

    cache = ResponseCache()
    server = _DataPlaneServer(cache, port)

    def _run():
        asyncio.run(server._run())

    t = threading.Thread(target=_run, daemon=True, name="data-plane-server")
    t.start()

    log.info("Data plane started on 127.0.0.1:%d", port)
    return cache, server, port
