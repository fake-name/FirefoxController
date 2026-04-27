#!/usr/bin/env python3

"""
Sync/Async Embedded Data Plane — mitmproxy-based response body interception.

This module provides an in-process, thread-bridged split-plane architecture:

  * A daemon thread runs mitmproxy's async event loop and intercepts HTTP
    responses, injecting an ``X-Mitm-Trace-Id`` correlation header and caching
    the decoded response body in shared memory.

  * The synchronous main thread (the Control Plane) pops payloads from the
    shared cache using the trace ID read from the browser's network events.

Thread safety is guaranteed by a :class:`threading.Lock` guarding every
dictionary access.
"""

import asyncio
import logging
import threading
import uuid
from typing import Optional, Dict

from mitmproxy import http
from mitmproxy.options import Options
from mitmproxy.tools.dump import DumpMaster

log = logging.getLogger("FirefoxController.ProxyAPI")


class ThreadSafeProxyCacheAPI:
    """Shared memory cache bridging the async mitmproxy thread and the sync driver.

    This class doubles as a mitmproxy *addon* (via its `response` method) and
    as the synchronous API consumed by the Control Plane thread.
    """

    def __init__(self):
        self._cache: Dict[str, bytes] = {}
        self._url_cache: Dict[str, list] = {}
        self._lock = threading.Lock()  # Bridges the Sync/Async gap safely

    # ------------------------------------------------------------------
    # ASYNC EXECUTION — Called by mitmproxy inside the daemon thread
    # ------------------------------------------------------------------

    def response(self, flow: http.HTTPFlow):
        """mitmproxy addon hook — called for every completed HTTP response.

        * Generates a unique ``X-Mitm-Trace-Id`` and injects it into the
          response headers returning to the browser.
        * Decodes the response body (handles gzip/brotli) and stores it in
          the thread-safe shared cache keyed by both trace ID and URL.
        * Multiple responses for the same URL are accumulated (not overwritten)
          so the consumer can inspect all variants.
        * Skips streaming responses and errored flows.
        * Call clear_cache() periodically to prevent unbounded memory growth.
        """
        # Ignore streaming media and failed requests
        if flow.response is None or flow.response.stream or flow.error:
            return

        trace_id = str(uuid.uuid4())
        flow.response.headers["x-mitm-trace-id"] = trace_id

        url = flow.request.url
        mimetype = flow.response.headers.get("content-type", "")

        # get_content(strict=False) decodes gzip/brotli to raw bytes
        content = flow.response.get_content(strict=False)
        if content:
            with self._lock:
                self._cache[trace_id] = content
                entry = {
                    'url': url,
                    'mimetype': mimetype,
                    'content': content
                }
                if url not in self._url_cache:
                    self._url_cache[url] = [entry]
                else:
                    self._url_cache[url].append(entry)

    # ------------------------------------------------------------------
    # SYNC EXECUTION — Called by the Main Thread (Control Plane driver)
    # ------------------------------------------------------------------

    def get_fetched_urls(self):
        with self._lock:
            return list(self._url_cache.keys())

    def get_content_for_url(self, url: str):
        with self._lock:
            return self._url_cache.get(url)

    def pop_payload(self, trace_id: str) -> Optional[bytes]:
        """Extract and IMMEDIATELY delete a cached payload to free memory.

        Args:
            trace_id: The ``X-Mitm-Trace-Id`` value from the response headers.

        Returns:
            The raw response body bytes, or ``None`` if no payload exists
            for the given trace ID.
        """
        with self._lock:
            return self._cache.pop(trace_id, None)

    def clear_cache(self):
        """Wipe the entire cache — used on navigation or shutdown."""
        with self._lock:
            self._cache.clear()
            self._url_cache.clear()

    def get_cache_size(self) -> int:
        """Return the number of entries currently in the cache (diagnostic)."""
        with self._lock:
            return len(self._cache)


# ----------------------------------------------------------------------
# DAEMON LIFECYCLE MANAGEMENT
# ----------------------------------------------------------------------

def _run_proxy_loop(api_instance: ThreadSafeProxyCacheAPI, port: int):
    """Run the asyncio event loop strictly inside the background thread.

    This function blocks forever (until the daemon thread is killed).  It must
    never be called from the main thread.
    """
    async def _start():
        opts = Options(listen_host='127.0.0.1', listen_port=port)
        master = DumpMaster(opts, with_termlog=False, with_dumper=False)
        master.addons.add(api_instance)
        await master.run()

    # Establish the asyncio loop for this background thread
    asyncio.run(_start())


def start_embedded_proxy_sync(port: int = 8080) -> ThreadSafeProxyCacheAPI:
    """Synchronous entrypoint — spawn mitmproxy in a daemon thread.

    This starts the mitmproxy interception proxy listening on
    ``127.0.0.1:<port>`` inside a background daemon thread and returns the
    thread-safe API handle that the synchronous Control Plane uses to retrieve
    cached payloads.

    Args:
        port: TCP port for the proxy to listen on (default ``8080``).

    Returns:
        A :class:`ThreadSafeProxyCacheAPI` instance shared between the daemon
        thread and the calling (main) thread.

    Raises:
        ImportError: If mitmproxy is not installed.
    """
    api = ThreadSafeProxyCacheAPI()
    t = threading.Thread(
        target=_run_proxy_loop,
        args=(api, port),
        daemon=True,  # Automatically dies when main thread closes
        name="mitmproxy-data-plane",
    )
    t.start()
    log.info("Embedded mitmproxy started on 127.0.0.1:%d (daemon thread)", port)
    return api
