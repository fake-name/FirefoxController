#!/usr/bin/env python3
"""
Test script for automatic port selection feature
"""

import sys
import time
from FirefoxController import FirefoxRemoteDebugInterface

def test_auto_port_selection():
    """Test automatic port selection with port=None"""
    print("Test 1: Automatic port selection (port=None)")
    print("-" * 50)

    with FirefoxRemoteDebugInterface(port=None, headless=True) as firefox:
        print(f"[PASS] Firefox started successfully")
        print(f"[PASS] Auto-selected port: {firefox.port}")
        assert isinstance(firefox.port, int)
        print(f"[PASS] Port is a valid number: {isinstance(firefox.port, int)}")
        assert 1024 <= firefox.port <= 65535
        print(f"[PASS] Port is in valid range: {1024 <= firefox.port <= 65535}")

        # Try to navigate to verify it's working
        firefox.blocking_navigate("https://example.com", timeout=10)
        print(f"[PASS] Successfully navigated to example.com")

    print("[PASS] Test 1 PASSED\n")

def test_explicit_port():
    """Test explicit port still works"""
    print("Test 2: Explicit port selection (port=9500)")
    print("-" * 50)

    with FirefoxRemoteDebugInterface(port=9500, headless=True) as firefox:
        print(f"[PASS] Firefox started successfully")
        print(f"[PASS] Using specified port: {firefox.port}")
        assert firefox.port == 9500
        print(f"[PASS] Port matches requested: {firefox.port == 9500}")

    print("[PASS] Test 2 PASSED\n")

def test_multiple_instances():
    """Test multiple Firefox instances with auto port selection"""
    print("Test 3: Multiple instances with auto port selection")
    print("-" * 50)

    import tempfile
    import shutil

    temp_profile1 = tempfile.mkdtemp(prefix="firefox_test_1_")
    temp_profile2 = tempfile.mkdtemp(prefix="firefox_test_2_")

    try:
        with FirefoxRemoteDebugInterface(port=None, headless=True, profile_dir=temp_profile1) as firefox1:
            print(f"[PASS] Firefox instance 1 started on port: {firefox1.port}")

            with FirefoxRemoteDebugInterface(port=None, headless=True, profile_dir=temp_profile2) as firefox2:
                print(f"[PASS] Firefox instance 2 started on port: {firefox2.port}")
                assert firefox1.port != firefox2.port
                print(f"[PASS] Ports are different: {firefox1.port != firefox2.port}")

        print("[PASS] Test 3 PASSED\n")
    finally:
        shutil.rmtree(temp_profile1, ignore_errors=True)
        shutil.rmtree(temp_profile2, ignore_errors=True)

def test_default_port():
    """Test that default port (None) auto-selects a valid port"""
    print("Test 4: Default port value")
    print("-" * 50)

    with FirefoxRemoteDebugInterface(headless=True) as firefox:
        print(f"[PASS] Firefox started with default port")
        print(f"[PASS] Default port is: {firefox.port}")
        assert isinstance(firefox.port, int)
        assert 1024 <= firefox.port <= 65535
        print(f"[PASS] Port is in valid range")

    print("[PASS] Test 4 PASSED\n")

if __name__ == "__main__":
    print("=" * 50)
    print("Testing Automatic Port Selection Feature")
    print("=" * 50)
    print()

    tests = [
        ("Auto port selection", test_auto_port_selection),
        ("Explicit port", test_explicit_port),
        ("Multiple instances", test_multiple_instances),
        ("Default port", test_default_port),
    ]

    passed = 0
    total = len(tests)

    for test_name, test_fn in tests:
        try:
            test_fn()
            passed += 1
        except Exception as e:
            print(f"[FAIL] {test_name} FAILED: {e}\n")

    print("=" * 50)
    print("Test Summary")
    print("=" * 50)
    print(f"Total: {passed}/{total} tests passed")
    sys.exit(0 if passed == total else 1)
