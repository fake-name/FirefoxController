#!/usr/bin/env python3

"""
Full-loop integration test for the extension data plane architecture.

Starts a local HTTP server, launches Firefox with the response capture
extension, navigates the browser to the local server, and verifies the
entire pipeline: extension captures response body -> forwards over
WebSocket -> Python data plane stores in cache -> API returns correct data.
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

_HTML_PAGE = b"""\
<html>
<head><title>Data Plane Integration Test</title></head>
<body>
    <h1>Data Plane Integration Test Page</h1>
    <p>This page is served from the local test server.</p>
    <script>
        window.addEventListener('load', function() {
            setTimeout(function() {
                fetch('/api/data-plane-test')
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
    "pipeline": "extension-data-plane",
    "message": "captured by StreamFilter",
}).encode()


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path.startswith("/page"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(_HTML_PAGE)
        elif self.path == "/api/data-plane-test":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(_API_RESPONSE)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass


class _ReusableServer(socketserver.TCPServer):
    allow_reuse_address = True


def _start_server():
    srv = _ReusableServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    time.sleep(0.3)
    return srv, "http://127.0.0.1:{}".format(port)


def _poll_until(interface, predicate, timeout=8.0, poll_interval=0.3):
    deadline = time.time() + timeout
    while time.time() < deadline:
        interface.poll_events(timeout=poll_interval)
        if predicate():
            return True
        time.sleep(0.1)
    interface.poll_events(timeout=poll_interval)
    return predicate()


logger = logging.getLogger("FirefoxController")


def test_data_plane_full_loop_html_body():
    """Full loop: browser fetches HTML, extension captures body."""

    srv, base_url = _start_server()
    try:
        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False,
        ) as firefox:

            firefox.enable_request_logging()

            page_url = base_url + "/page?t={}".format(int(time.time()))
            firefox.blocking_navigate(page_url, timeout=15)

            found = _poll_until(firefox, lambda: any("/page" in u for u in firefox.get_fetched_urls()))
            assert found, "Main page URL was never captured. Got: {}".format(firefox.get_fetched_urls())

            matching = [u for u in firefox.get_fetched_urls() if "/page" in u]
            content = firefox.get_content_for_url(matching[0])

            assert content is not None, "Body should have been captured by extension"
            assert isinstance(content['content'], bytes), "Content should be bytes"

            html = content['content'].decode('utf-8', errors='ignore')
            assert "Data Plane Integration Test Page" in html, "HTML body should match"
            assert "text/html" in content['mimetype'], "MIME type should be text/html"

            logger.info("PASS: HTML body captured correctly ({} bytes)".format(len(content['content'])))

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


def test_data_plane_full_loop_api_json():
    """Full loop: browser's async fetch() is captured, JSON body retrieved."""

    srv, base_url = _start_server()
    try:
        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False,
        ) as firefox:

            firefox.enable_request_logging()

            page_url = base_url + "/page?t={}".format(int(time.time()))
            firefox.blocking_navigate(page_url, timeout=15)

            found = _poll_until(
                firefox,
                lambda: any("/api/data-plane-test" in u for u in firefox.get_fetched_urls()),
                timeout=10,
            )
            assert found, "API call was never captured. Got: {}".format(firefox.get_fetched_urls())

            api_urls = [u for u in firefox.get_fetched_urls() if "/api/data-plane-test" in u]
            content = firefox.get_content_for_url(api_urls[0])

            assert content is not None, "API body should have been captured"
            assert "application/json" in content['mimetype'], "MIME should be JSON"

            data = json_module.loads(content['content'].decode('utf-8'))
            assert data['status'] == 'success'
            assert data['pipeline'] == 'extension-data-plane'

            logger.info("PASS: API JSON body captured and verified")

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


def test_data_plane_cache_cleared_on_navigation():
    """Cache is cleared when clear_request_log_cache() is called."""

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

            # Clear cache explicitly
            firefox.clear_request_log_cache()
            assert len(firefox.get_fetched_urls()) == 0, "Cache should be empty after clear"

            # Second navigation
            firefox.blocking_navigate(base_url + "/page?second", timeout=15)
            _poll_until(firefox, lambda: any("second" in u for u in firefox.get_fetched_urls()))

            second_urls = firefox.get_fetched_urls()
            has_second = any("second" in u for u in second_urls)
            assert has_second, "Should have captured second page"

            logger.info("PASS: Cache management works across navigations")

            firefox.disable_request_logging()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    FirefoxController.setup_logging(verbose=True)
    pytest.main([__file__, "-v", "-s"])
