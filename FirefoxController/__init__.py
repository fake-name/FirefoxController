#!/usr/bin/env python3

"""
FirefoxController - Main package initialization

This package provides a Python interface to control Firefox using its remote debugging protocol.
"""

# Patch Firefox's libxul.so on import to make WebDriver undetectable
from .webdriver_patch import WebDriverPatchError, check_and_raise_if_needed
# check_and_raise_if_needed()

from .interface import FirefoxRemoteDebugInterface
from .execution_manager import FirefoxExecutionManager
from .exceptions import (
    FirefoxControllerException,
    FirefoxStartupException,
    FirefoxConnectFailure,
    FirefoxCommunicationsError,
    FirefoxTabNotFoundError,
    FirefoxError,
    FirefoxDiedError,
    FirefoxNavigateTimedOut,
    FirefoxResponseNotReceived,
    BrowserOperationError,
    BrowserTimeoutError,
    BrowserNavigationError,
    BrowserContentError,
    BrowserDownloadError
)
from .bidi_types import (
    ConsoleLogEntry,
    LogLevel,
    LogSource,
    validate_log_level,
    validate_log_source
)

# Proxy data plane
from .proxy_api import (
    ThreadSafeProxyCacheAPI,
    start_embedded_proxy_sync,
)

# Import utility functions
from .utils import setup_logging, main, find_available_port

# Main exports — all names are defined above before __all__ is declared
__all__ = [
    'FirefoxRemoteDebugInterface',
    'FirefoxExecutionManager',
    'FirefoxControllerException',
    'FirefoxStartupException',
    'FirefoxConnectFailure',
    'FirefoxCommunicationsError',
    'FirefoxTabNotFoundError',
    'FirefoxError',
    'FirefoxDiedError',
    'FirefoxNavigateTimedOut',
    'FirefoxResponseNotReceived',
    'BrowserOperationError',
    'BrowserTimeoutError',
    'BrowserNavigationError',
    'BrowserContentError',
    'BrowserDownloadError',
    'WebDriverPatchError',
    'setup_logging',
    'main',
    'find_available_port',
    # Console logging types
    'ConsoleLogEntry',
    'LogLevel',
    'LogSource',
    'validate_log_level',
    'validate_log_source',
    # Proxy data plane
    'ThreadSafeProxyCacheAPI',
    'start_embedded_proxy_sync',
]