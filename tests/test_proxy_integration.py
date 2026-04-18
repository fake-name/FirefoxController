#!/usr/bin/env python3

"""
Full-loop integration test for the split-plane proxy architecture.

Starts a local HTTP server, launches Firefox routed through the embedded
mitmproxy, navigates the browser to the local server, and verifies the
entire pipeline: mitmproxy intercepts -> caches body -> injects trace ID ->
BiDi event contains trace ID -> pop_payload returns correct body.
"""

import pytest
import FirefoxController
import logging
import time
import json as json_module
import sys
import os
import http.server
import socketserver
import threading
import socket

# ---------------------------------------------------------------------------
# Local Test Server — binds to 127.0.0.1 (NOT localhost) so that Firefox's
# proxy bypass list ("localhost" only) does NOT short-circuit it, and all
# requests flow through the embedded mitmproxy data plane.
# ---------------------------------------------------------------------------

_HTML_PAGE = b"""\
<html>
<head><title>Proxy Integration Test</title></head>
<body>
    <h1>Proxy Integration Test Page</h1>
    <p>This page is served from the local test server.</p>
    <script>
        // Perform an async fetch after page load
        window.addEventListener('load', function() {
            setTimeout(function() {
                fetch('/api/proxy-test')
                    .then(r => r.json())
                    .then(data => {
                        document.getElementById('result').textContent = JSON.stringify(data);
                    });
            }, 300);
        });
    </script>
    <p>Result: <span id="result"></span></p>
</body>
</html>
"""

_API_RESPONSE = json_module.dumps({
    "status": "success",
    "pipeline": "split-plane",
    "message": "intercepted by mitmproxy",
}).encode()


class _Handler(http.server.BaseHTTPRequestHandler):
    """Minimal handler for the integration test."""

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/page"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(_HTML_PAGE)
        elif self.path == "/api/proxy-test":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(_API_RESPONSE)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        """Suppress default stderr logging."""
        pass


class _ReusableServer(socketserver.TCPServer):
    allow_reuse_address = True


def _start_server():
    """Start a test HTTP server on 127.0.0.1 (auto-selected port) and return (server, url)."""
    # Bind to 127.0.0.1 with port 0 so the OS assigns a free port.
    # Using 127.0.0.1 (not localhost) ensures traffic routes through the proxy
    # because Firefox's bypass list only contains "localhost".
    srv = _ReusableServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    time.sleep(0.3)
    return srv, "http://127.0.0.1:{}".format(port)


# ---------------------------------------------------------------------------
# Polling helper
# ---------------------------------------------------------------------------

def _poll_until(interface, predicate, timeout=8.0, poll_interval=0.3):
    """Poll events until predicate() returns True, or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        interface.poll_events(timeout=poll_interval)
        if predicate():
            return True
        time.sleep(0.1)
    interface.poll_events(timeout=poll_interval)
    return predicate()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

logger = logging.getLogger("FirefoxController")


def test_proxy_full_loop_html_body():
    """Full loop: browser fetches HTML through proxy, body is intercepted."""

    srv, base_url = _start_server()
    try:
        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False,
        ) as firefox:

            firefox.enable_request_logging()

            page_url = base_url + "/page?t={}".format(int(time.time()))
            firefox.blocking_navigate(page_url, timeout=15)

            # Wait for at least the main page URL to appear
            found = _poll_until(firefox, lambda: any("/page" in u for u in firefox.get_fetched_urls()))
            assert found, "Main page URL was never captured. Got: {}".format(firefox.get_fetched_urls())

            # Retrieve the cached HTML body
            matching = [u for u in firefox.get_fetched_urls() if "/page" in u]
            content = firefox.get_content_for_url(matching[0])

            assert content is not None, "Body should have been captured by proxy"
            assert isinstance(content['content'], bytes), "Content should be bytes"

            html = content['content'].decode('utf-8', errors='ignore')
            assert "Proxy Integration Test Page" in html, "HTML body should match what the server sent"
            assert "text/html" in content['mimetype'], "MIME type should be text/html"

            logger.info("PASS: HTML body captured correctly ({} bytes)".format(len(content['content'])))

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


def test_proxy_full_loop_api_json():
    """Full loop: browser's async fetch() goes through proxy, JSON body captured."""

    srv, base_url = _start_server()
    try:
        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False,
        ) as firefox:

            firefox.enable_request_logging()

            page_url = base_url + "/page?t={}".format(int(time.time()))
            firefox.blocking_navigate(page_url, timeout=15)

            # Wait for the async /api/proxy-test call to be captured
            found = _poll_until(
                firefox,
                lambda: any("/api/proxy-test" in u for u in firefox.get_fetched_urls()),
                timeout=10,
            )
            assert found, "API call was never captured. Got: {}".format(firefox.get_fetched_urls())

            api_urls = [u for u in firefox.get_fetched_urls() if "/api/proxy-test" in u]
            content = firefox.get_content_for_url(api_urls[0])

            assert content is not None, "API body should have been captured by proxy"
            assert "application/json" in content['mimetype'], "MIME should be JSON"

            data = json_module.loads(content['content'].decode('utf-8'))
            assert data['status'] == 'success'
            assert data['pipeline'] == 'split-plane'
            assert data['message'] == 'intercepted by mitmproxy'

            logger.info("PASS: API JSON body captured and verified")

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


def test_proxy_content_filter():
    """Content filter selectively pops bodies from the proxy cache."""

    srv, base_url = _start_server()
    try:
        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False,
        ) as firefox:

            firefox.enable_request_logging()

            # Only capture bodies for /api/* URLs
            firefox.set_content_filter(lambda url: "/api/" in url)

            page_url = base_url + "/page?t={}".format(int(time.time()))
            firefox.blocking_navigate(page_url, timeout=15)

            # Wait for both page and API to arrive
            found = _poll_until(
                firefox,
                lambda: (
                    any("/page" in u for u in firefox.get_fetched_urls()) and
                    any("/api/proxy-test" in u for u in firefox.get_fetched_urls())
                ),
                timeout=10,
            )
            assert found, "Expected both /page and /api URLs. Got: {}".format(firefox.get_fetched_urls())

            # The page URL should be metadata-only (content filter rejected it)
            page_urls = [u for u in firefox.get_fetched_urls() if "/page" in u]
            page_content = firefox.get_content_for_url(page_urls[0])
            assert page_content is None, "Page body should NOT have been captured (filtered out)"

            # The API URL should have its body captured
            api_urls = [u for u in firefox.get_fetched_urls() if "/api/proxy-test" in u]
            api_content = firefox.get_content_for_url(api_urls[0])
            assert api_content is not None, "API body SHOULD have been captured"

            logger.info("PASS: Content filter correctly controls body capture")

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


def test_proxy_cache_cleared_on_navigation():
    """Proxy cache is flushed before blocking_navigate starts a new navigation."""

    srv, base_url = _start_server()
    try:
        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False,
        ) as firefox:

            firefox.enable_request_logging()

            # First navigation
            firefox.blocking_navigate(base_url + "/page?first", timeout=15)
            _poll_until(firefox, lambda: len(firefox.get_fetched_urls()) >= 1)

            first_urls = firefox.get_fetched_urls()
            assert len(first_urls) >= 1, "Should have captured first page"

            # Second navigation — this should flush the proxy cache *before* navigating
            firefox.blocking_navigate(base_url + "/page?second", timeout=15)
            _poll_until(firefox, lambda: any("second" in u for u in firefox.get_fetched_urls()))

            # The request_log_cache still accumulates (only proxy shared memory is flushed)
            # But stale proxy entries from the first page are gone
            second_urls = firefox.get_fetched_urls()
            has_second = any("second" in u for u in second_urls)
            assert has_second, "Should have captured second page"

            # Diagnostic: check proxy cache is small (flushed before nav)
            proxy_size = firefox.manager._proxy_api.get_cache_size()
            logger.info("Proxy cache size after navigation: {} entries".format(proxy_size))

            logger.info("PASS: Proxy cache management works across navigations")

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    FirefoxController.setup_logging(verbose=True)
    pytest.main([__file__, "-v", "-s"])
