#!/usr/bin/env python3

from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="FirefoxController",
    version="0.0.12",
    author="FirefoxController",
    author_email="",
    description="Python interface for Firefox Remote Debugging Protocol",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/fake-name/FirefoxController",
    packages=find_packages(),
    package_data={
        'FirefoxController': ['extension/*'],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: BSD License",
        "Operating System :: OS Independent",
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Internet :: WWW/HTTP :: Browsers",
    ],
    python_requires=">=3.8",
    install_requires=[
        "websockets>=8.1",
        "esprima",
        "escodegen",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "firefoxcontroller=FirefoxController.utils:main",
            "firefox-patch=FirefoxController.webdriver_patch:main",
        ],
    },
)