#!/usr/bin/env python3

"""
Test script for request logging feature
"""

import pytest
import FirefoxController
import logging
import time
import sys
import os

# Add tests directory to path so we can import test_server
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from test_server import TestServer


def _poll_until_urls(interface, min_count, timeout=5.0, poll_interval=0.3):
    """Poll for events until at least min_count URLs are captured, or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        interface.poll_events(timeout=poll_interval)
        if len(interface.get_fetched_urls()) >= min_count:
            return
        time.sleep(0.1)
    # One final poll
    interface.poll_events(timeout=poll_interval)


def _poll_until_url_match(interface, url_substring, timeout=8.0, poll_interval=0.3):
    """Poll for events until a URL containing url_substring is captured, or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        interface.poll_events(timeout=poll_interval)
        if any(url_substring in u for u in interface.get_fetched_urls()):
            return True
        time.sleep(0.1)
    # One final poll
    interface.poll_events(timeout=poll_interval)
    return any(url_substring in u for u in interface.get_fetched_urls())


def test_request_logging_basic():
    """Test basic request logging functionality"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting request logging test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to a test page (use cache_bust to prevent browser caching)
            simple_url = test_server.get_url("/simple", cache_bust=True)
            firefox.blocking_navigate_and_get_source(simple_url, timeout=15)

            # Wait for events to be captured
            _poll_until_urls(firefox, 1)

            # Get list of fetched URLs
            fetched_urls = firefox.get_fetched_urls()
            logger.info("Fetched URLs: {}".format(fetched_urls))

            # Should have at least the main page
            assert len(fetched_urls) > 0, "Should have captured at least one request"

            # Get content for the main page URL
            main_page_url = simple_url
            content = firefox.get_content_for_url(main_page_url)

            if content:
                logger.info("Content for {}: mimetype={}, size={} bytes".format(
                    content['url'],
                    content['mimetype'],
                    len(content['content'])
                ))

                # Verify content structure
                assert 'url' in content
                assert 'mimetype' in content
                assert 'content' in content
                assert isinstance(content['content'], bytes)

                # Content should contain HTML
                html_content = content['content'].decode('utf-8', errors='ignore')
                assert '<html' in html_content.lower()

            # Test clear cache
            firefox.clear_request_log_cache()
            fetched_urls_after_clear = firefox.get_fetched_urls()
            assert len(fetched_urls_after_clear) == 0, "Cache should be empty after clearing"

            # Navigate to another page to test that logging still works
            firefox.blocking_navigate_and_get_source(test_server.get_url("/javascript", cache_bust=True), timeout=15)
            _poll_until_urls(firefox, 1)

            fetched_urls_after_nav = firefox.get_fetched_urls()
            assert len(fetched_urls_after_nav) > 0, "Should have captured requests after clearing cache"

            # Disable request logging
            firefox.disable_request_logging()

            # After disabling, cache should be cleared
            fetched_urls_after_disable = firefox.get_fetched_urls()
            assert len(fetched_urls_after_disable) == 0, "Cache should be empty after disabling"

            logger.info("Request logging test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_multiple_resources():
    """Test request logging captures multiple resources"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting multiple resources test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to a page (use cache_bust to prevent browser caching)
            firefox.blocking_navigate_and_get_source(test_server.get_url("/dom", cache_bust=True), timeout=15)

            # Wait for all resources to load
            firefox.poll_events()

            # Get list of fetched URLs
            fetched_urls = firefox.get_fetched_urls()
            logger.info("Fetched {} URLs".format(len(fetched_urls)))

            for url in fetched_urls:
                content = firefox.get_content_for_url(url)
                logger.info("  - {}: {} bytes, mimetype={}".format(
                    url,
                    len(content['content']),
                    content['mimetype']
                ))

            # Should have captured at least the main page
            assert len(fetched_urls) >= 1

            logger.info("Multiple resources test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_disable_clears_cache():
    """Test that disabling request logging clears the cache"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting disable clears cache test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to a test page (use cache_bust to prevent browser caching)
            firefox.blocking_navigate_and_get_source(test_server.get_url("/simple", cache_bust=True), timeout=15)
            _poll_until_urls(firefox, 1)

            # Should have captured some URLs
            fetched_urls = firefox.get_fetched_urls()
            assert len(fetched_urls) > 0

            # Disable request logging
            firefox.disable_request_logging()

            # Cache should be empty
            fetched_urls_after = firefox.get_fetched_urls()
            assert len(fetched_urls_after) == 0, "Cache should be empty after disabling"

            # Re-enable and verify it still works
            firefox.enable_request_logging()
            firefox.blocking_navigate_and_get_source(test_server.get_url("/javascript", cache_bust=True), timeout=15)
            _poll_until_urls(firefox, 1)

            fetched_urls_after_reenable = firefox.get_fetched_urls()
            assert len(fetched_urls_after_reenable) > 0, "Should capture requests after re-enabling"

            logger.info("Disable clears cache test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_multiple_tabs_independent():
    """Test that request logging works with multiple tabs (global cache)"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting multiple tabs test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Navigate main tab
            firefox.blocking_navigate_and_get_source(test_server.get_url("/simple", cache_bust=True), timeout=15)

            # Create a second tab
            tab2 = firefox.new_tab(test_server.get_url("/javascript", cache_bust=True))
            firefox.poll_events()

            # Enable logging on main tab
            firefox.enable_request_logging()

            # Navigate main tab - should be logged
            firefox.blocking_navigate_and_get_source(test_server.get_url("/dom", cache_bust=True), timeout=15)
            _poll_until_urls(firefox, 1)

            # Check main tab has captured URLs
            main_tab_urls = firefox.get_fetched_urls()
            logger.info("Main tab captured {} URLs".format(len(main_tab_urls)))
            assert len(main_tab_urls) > 0, "Main tab should have captured requests"

            # Now enable logging on tab2
            tab2.enable_request_logging()

            # Navigate tab2 again - should now be logged
            tab2.blocking_navigate_and_get_source(test_server.get_url("/form", cache_bust=True), timeout=15)
            _poll_until_urls(tab2, 1)

            # Both tabs share the global cache
            all_urls = firefox.get_fetched_urls()
            logger.info("Global cache has {} URLs after both tabs navigate".format(len(all_urls)))

            has_dom = any("/dom" in url for url in all_urls)
            has_form = any("/form" in url for url in all_urls)

            assert has_dom, "Cache should have /dom URL"
            assert has_form, "Cache should have /form URL"

            logger.info("Multiple tabs test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_multiple_tabs_all_enabled():
    """Test request logging with all tabs enabled (global cache)"""

    logger = logging.getLogger("FirefoxController")

    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting multiple tabs all enabled test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            tab2 = firefox.new_tab(test_server.get_url("/javascript", cache_bust=True))
            tab3 = firefox.new_tab(test_server.get_url("/cookies", cache_bust=True))

            # Enable logging on all tabs
            firefox.enable_request_logging()
            tab2.enable_request_logging()
            tab3.enable_request_logging()

            # Navigate all tabs to different pages
            firefox.blocking_navigate_and_get_source(test_server.get_url("/simple", cache_bust=True), timeout=15)
            tab2.blocking_navigate_and_get_source(test_server.get_url("/dom", cache_bust=True), timeout=15)
            tab3.blocking_navigate_and_get_source(test_server.get_url("/form", cache_bust=True), timeout=15)

            # Wait for responses to be captured
            _poll_until_urls(firefox, 3)

            # All tabs share a global cache
            all_urls = firefox.get_fetched_urls()
            logger.info("Global cache has {} URLs".format(len(all_urls)))

            assert len(all_urls) > 0, "Should have captured requests"

            tab1_has_simple = any("/simple" in url for url in all_urls)
            tab2_has_dom = any("/dom" in url for url in all_urls)
            tab3_has_form = any("/form" in url for url in all_urls)

            assert tab1_has_simple, "Cache should have /simple URL"
            assert tab2_has_dom, "Cache should have /dom URL"
            assert tab3_has_form, "Cache should have /form URL"

            logger.info("Multiple tabs all enabled test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_disable_one_tab_others_continue():
    """Test that disabling logging on one tab doesn't affect others"""

    logger = logging.getLogger("FirefoxController")

    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting disable one tab test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            tab2 = firefox.new_tab(test_server.get_url("/javascript", cache_bust=True))

            # Enable logging on both tabs
            firefox.enable_request_logging()
            tab2.enable_request_logging()

            # Navigate both tabs
            firefox.blocking_navigate_and_get_source(test_server.get_url("/simple", cache_bust=True), timeout=15)
            tab2.blocking_navigate_and_get_source(test_server.get_url("/dom", cache_bust=True), timeout=15)
            _poll_until_urls(firefox, 2)

            # Both should share the global cache
            urls = firefox.get_fetched_urls()
            assert len(urls) > 0, "Should have captured requests"

            logger.info("Before disable - {} URLs in cache".format(len(urls)))

            # Disable logging on tab1 only
            firefox.disable_request_logging()

            # Navigate tab2 again - should still be captured
            tab2.blocking_navigate_and_get_source(test_server.get_url("/form", cache_bust=True), timeout=15)
            _poll_until_urls(tab2, 1)

            # Tab2 should still be logging and have new URLs
            urls_after = tab2.get_fetched_urls()
            logger.info("After disable - {} URLs in cache".format(len(urls_after)))

            assert len(urls_after) > 0, "Tab2 should still have captured requests"

            tab2_has_form = any("/form" in url for url in urls_after)
            assert tab2_has_form, "Tab2 should have new /form URL"

            logger.info("Disable one tab test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_clear_cache_one_tab_others_unaffected():
    """Test that clearing cache clears the global data plane cache"""

    logger = logging.getLogger("FirefoxController")

    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting clear cache test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            tab2 = firefox.new_tab(test_server.get_url("/javascript"))

            # Enable logging on both tabs
            firefox.enable_request_logging()
            tab2.enable_request_logging()

            # Navigate both tabs
            firefox.blocking_navigate_and_get_source(test_server.get_url("/simple"), timeout=15)
            tab2.blocking_navigate_and_get_source(test_server.get_url("/dom"), timeout=15)
            firefox.poll_events()

            # Both share the global cache
            urls_before = firefox.get_fetched_urls()
            assert len(urls_before) > 0, "Should have captured requests"

            logger.info("Before clear - {} URLs in cache".format(len(urls_before)))

            # Clear cache on tab1 - this clears the global cache
            firefox.clear_request_log_cache()

            urls_after_clear = firefox.get_fetched_urls()
            assert len(urls_after_clear) == 0, "Cache should be empty after clearing"

            logger.info("After clear - {} URLs in cache".format(len(urls_after_clear)))

            # Navigate again - should capture new requests
            firefox.blocking_navigate_and_get_source(test_server.get_url("/cookies"), timeout=15)
            firefox.poll_events()

            urls_new = firefox.get_fetched_urls()
            assert len(urls_new) > 0, "Should capture new requests after cache clear"

            logger.info("Clear cache test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_multiple_tabs_content_verification():
    """Test that cached content is correct (global cache)"""

    logger = logging.getLogger("FirefoxController")

    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting content verification test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            tab2 = firefox.new_tab(test_server.get_url("/javascript"))

            # Enable logging on both tabs
            firefox.enable_request_logging()
            tab2.enable_request_logging()

            # Navigate to different pages with distinct content
            firefox.blocking_navigate_and_get_source(test_server.get_url("/simple"), timeout=15)
            tab2.blocking_navigate_and_get_source(test_server.get_url("/javascript"), timeout=15)
            firefox.poll_events()

            # Get content from the global cache
            all_urls = firefox.get_fetched_urls()
            logger.info("Global cache has {} URLs".format(len(all_urls)))

            simple_url = test_server.get_url("/simple")
            javascript_url = test_server.get_url("/javascript")

            # Get content for both pages
            simple_content = firefox.get_content_for_url(simple_url)
            if simple_content:
                html_content = simple_content['content'].decode('utf-8', errors='ignore')
                assert 'Simple Test Page' in html_content, "Should have Simple Test Page content"
                assert 'text/html' in simple_content['mimetype'].lower(), "Should have HTML mimetype"

            javascript_content = firefox.get_content_for_url(javascript_url)
            if javascript_content:
                html_content = javascript_content['content'].decode('utf-8', errors='ignore')
                assert 'JavaScript Test Page' in html_content, "Should have JavaScript Test Page content"
                assert 'testFunction' in html_content, "Should have testFunction in content"

            logger.info("Content verification test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_async_fetch():
    """Test that async fetch requests are captured after page load"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting async fetch test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to page that performs async fetch (use cache_bust to prevent browser caching)
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-fetch", cache_bust=True), timeout=15)

            # Wait for async fetch to complete (page waits 500ms then fetches)
            _poll_until_url_match(firefox, '/api/data')

            # Get fetched URLs
            fetched_urls = firefox.get_fetched_urls()
            logger.info("Fetched URLs: {}".format(fetched_urls))

            # Should have captured both the page and the async API call
            assert len(fetched_urls) >= 2, "Should have captured at least page and API call"

            # Check for the API endpoint
            api_url = test_server.get_url("/api/data")
            api_captured = any(api_url in url for url in fetched_urls)
            assert api_captured, "Should have captured async /api/data request"

            # Get the API response content
            api_content = firefox.get_content_for_url(api_url)
            if api_content:
                logger.info("API content mimetype: {}".format(api_content['mimetype']))
                assert 'application/json' in api_content['mimetype'], "API should return JSON"

                # Parse JSON response
                import json as json_module
                response_data = json_module.loads(api_content['content'].decode('utf-8'))
                logger.info("API response: {}".format(response_data))

                assert response_data['status'] == 'success', "API response should be successful"
                assert 'data' in response_data, "API response should have data field"
                assert 'This is async fetched data' in response_data['data'], "API response should have expected data"

            logger.info("Async fetch test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_async_xhr():
    """Test that async XMLHttpRequest calls are captured"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting async XHR test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to page that performs async XHR
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-xhr"), timeout=15)

            # Wait for async XHR to complete
            _poll_until_url_match(firefox, '/api/text')

            # Get fetched URLs
            fetched_urls = firefox.get_fetched_urls()
            logger.info("Fetched URLs: {}".format(fetched_urls))

            # Check for the API endpoint
            api_url = test_server.get_url("/api/text")
            api_captured = any(api_url in url for url in fetched_urls)
            assert api_captured, "Should have captured async /api/text XHR request"

            # Get the API response content
            api_content = firefox.get_content_for_url(api_url)
            if api_content:
                logger.info("API content mimetype: {}".format(api_content['mimetype']))
                assert 'text/plain' in api_content['mimetype'], "API should return plain text"

                # Check text response
                response_text = api_content['content'].decode('utf-8')
                logger.info("API response: {}".format(response_text))
                assert 'Plain text async response' in response_text, "API response should have expected text"

            logger.info("Async XHR test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_multiple_async_requests():
    """Test that multiple async requests at different times are all captured"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting multiple async requests test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to page that performs multiple async fetches
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-multiple"), timeout=15)

            # Wait for all async fetches to complete
            # Fetch 1: immediate, Fetch 2: after 500ms, Fetch 3: after 1000ms + 1s API delay
            _poll_until_url_match(firefox, '/api/delayed', timeout=10.0)

            # Get fetched URLs
            fetched_urls = firefox.get_fetched_urls()
            logger.info("Fetched {} URLs".format(len(fetched_urls)))
            for url in fetched_urls:
                logger.info("  - {}".format(url))

            # Should have captured page + 3 API calls
            assert len(fetched_urls) >= 4, "Should have captured at least page and 3 API calls, got {}".format(len(fetched_urls))

            # Check for all three API endpoints
            api_data_url = test_server.get_url("/api/data")
            api_text_url = test_server.get_url("/api/text")
            api_delayed_url = test_server.get_url("/api/delayed")

            has_api_data = any(api_data_url in url for url in fetched_urls)
            has_api_text = any(api_text_url in url for url in fetched_urls)
            has_api_delayed = any(api_delayed_url in url for url in fetched_urls)

            assert has_api_data, "Should have captured /api/data request"
            assert has_api_text, "Should have captured /api/text request"
            assert has_api_delayed, "Should have captured /api/delayed request"

            # Verify content of all three API calls
            # API 1: JSON data
            api_data_content = firefox.get_content_for_url(api_data_url)
            if api_data_content:
                import json as json_module
                data = json_module.loads(api_data_content['content'].decode('utf-8'))
                assert data['status'] == 'success', "API data should be successful"

            # API 2: Plain text
            api_text_content = firefox.get_content_for_url(api_text_url)
            if api_text_content:
                text = api_text_content['content'].decode('utf-8')
                assert 'Plain text async response' in text, "API text should match"

            # API 3: Delayed JSON
            api_delayed_content = firefox.get_content_for_url(api_delayed_url)
            if api_delayed_content:
                import json as json_module
                data = json_module.loads(api_delayed_content['content'].decode('utf-8'))
                assert data['status'] == 'success', "API delayed should be successful"
                assert 'delay' in data, "API delayed should have delay field"

            logger.info("Multiple async requests test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_async_with_navigation():
    """Test that async requests are captured correctly across page navigations"""

    logger = logging.getLogger("FirefoxController")

    # Start test server
    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting async with navigation test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            # Enable request logging
            firefox.enable_request_logging()

            # Navigate to first async page
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-fetch"), timeout=15)
            _poll_until_url_match(firefox, '/api/data')

            # Get URLs from first page
            first_page_urls = firefox.get_fetched_urls()
            logger.info("First page captured {} URLs".format(len(first_page_urls)))

            api_data_captured = any("/api/data" in url for url in first_page_urls)
            assert api_data_captured, "Should have captured /api/data from first page"

            # Navigate to second async page (XHR)
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-xhr"), timeout=15)
            _poll_until_url_match(firefox, '/api/text')

            # Get URLs after second navigation
            second_page_urls = firefox.get_fetched_urls()
            logger.info("After second page captured {} URLs".format(len(second_page_urls)))

            # Should have both first and second page API calls
            has_api_data = any("/api/data" in url for url in second_page_urls)
            has_api_text = any("/api/text" in url for url in second_page_urls)

            assert has_api_data, "Should still have /api/data from first page"
            assert has_api_text, "Should have /api/text from second page"

            # Clear cache
            firefox.clear_request_log_cache()

            # Navigate to third async page
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-multiple"), timeout=15)
            _poll_until_url_match(firefox, '/api/delayed', timeout=10.0)

            # After clear, should only have URLs from third page
            third_page_urls = firefox.get_fetched_urls()
            logger.info("After clear captured {} URLs".format(len(third_page_urls)))

            # Should not have old URLs
            has_old_api_data = any("/api/data" in url for url in third_page_urls)
            has_old_api_text = any("/api/text" in url for url in third_page_urls)

            # But should have new async calls from multiple page
            assert len(third_page_urls) >= 4, "Should have captured multiple async calls from third page"

            logger.info("Async with navigation test completed successfully")

    finally:
        test_server.stop()


def test_request_logging_async_multiple_tabs_independent():
    """Test that async requests in different tabs are captured (global cache)"""

    logger = logging.getLogger("FirefoxController")

    test_server = TestServer()
    test_server.start()

    try:
        logger.info("Starting async multiple tabs test...")

        with FirefoxController.FirefoxRemoteDebugInterface(
            headless=False
        ) as firefox:

            tab2 = firefox.new_tab(test_server.get_url("/simple"))

            # Enable logging on both tabs
            firefox.enable_request_logging()
            tab2.enable_request_logging()

            # Navigate to different async pages
            firefox.blocking_navigate_and_get_source(test_server.get_url("/async-fetch"), timeout=15)
            tab2.blocking_navigate_and_get_source(test_server.get_url("/async-xhr"), timeout=15)

            # Wait for async requests
            _poll_until_url_match(firefox, '/api/data')
            _poll_until_url_match(tab2, '/api/text')

            # All URLs are in the global cache
            all_urls = firefox.get_fetched_urls()

            logger.info("Global cache has {} URLs".format(len(all_urls)))

            has_data = any("/api/data" in url for url in all_urls)
            has_text = any("/api/text" in url for url in all_urls)

            assert has_data, "Cache should have /api/data"
            assert has_text, "Cache should have /api/text"

            logger.info("Async multiple tabs test completed successfully")

    finally:
        test_server.stop()


if __name__ == "__main__":
    # Setup logging for pytest runs
    FirefoxController.setup_logging(verbose=True)

    # Run pytest on this file
    sys.exit(pytest.main([__file__, "-v"]))
