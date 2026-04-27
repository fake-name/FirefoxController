#!/usr/bin/env python3

"""
Firefox binary patching utility.

Patches Firefox to:
  1. Remove WebDriver detectability (replace 'webdriver' string in libxul)
  2. Allow unsigned extensions (set MOZ_REQUIRE_SIGNING=false in omni.ja)

Usage:
    # Check and patch (run with sudo/admin if needed):
    sudo python /path/to/FirefoxController/webdriver_patch.py

    # Or if installed as a package:
    sudo firefox-patch
"""

import os
import sys
import shutil

IS_WINDOWS = sys.platform == 'win32'
IS_LINUX = sys.platform.startswith('linux')


class WebDriverPatchError(Exception):
    pass


class FirefoxPatchError(Exception):
    pass


# ── WebDriver detection patch (libxul) ──────────────────────────────────────

def _get_xul_library_name():
    if IS_WINDOWS:
        return "xul.dll"
    elif IS_LINUX:
        return "libxul.so"
    raise WebDriverPatchError("Unsupported platform: {}".format(sys.platform))


def find_firefox_libxul():
    xul_name = _get_xul_library_name()

    firefox_binary = shutil.which("firefox") or shutil.which("firefox.exe")
    if firefox_binary:
        firefox_dir = os.path.dirname(os.path.realpath(firefox_binary))
        xul_path = os.path.join(firefox_dir, xul_name)
        if os.path.exists(xul_path):
            return xul_path

    if IS_WINDOWS:
        paths = [
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Mozilla Firefox", xul_name),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), "Mozilla Firefox", xul_name),
        ]
    elif IS_LINUX:
        paths = [
            "/usr/lib/firefox/libxul.so",
            "/usr/lib64/firefox/libxul.so",
            "/usr/lib/firefox-esr/libxul.so",
            "/opt/firefox/libxul.so",
            "/snap/firefox/current/usr/lib/firefox/libxul.so",
        ]
    else:
        return None

    for p in paths:
        if os.path.exists(p):
            return p
    return None


def check_webdriver_needs_patching(libxul_path=None):
    if libxul_path is None:
        libxul_path = find_firefox_libxul()
    if libxul_path is None:
        return False, None, "Firefox libxul not found"

    try:
        with open(libxul_path, 'rb') as f:
            content = f.read()
    except Exception as e:
        return False, libxul_path, "Cannot read libxul: {}".format(e)

    if b'webdriver' in content:
        return True, libxul_path, "libxul contains 'webdriver' and needs patching"
    return False, libxul_path, "libxul already patched or doesn't contain 'webdriver'"


def patch_libxul(libxul_path=None):
    if libxul_path is None:
        libxul_path = find_firefox_libxul()
    if libxul_path is None:
        raise WebDriverPatchError(
            "Could not find Firefox's libxul. Please ensure Firefox is installed and in your PATH.")

    try:
        with open(libxul_path, 'rb') as f:
            content = f.read()
    except PermissionError:
        raise WebDriverPatchError("Permission denied reading {}".format(libxul_path))
    except Exception as e:
        raise WebDriverPatchError("Failed to read {}: {}".format(libxul_path, e))

    if b'webdriver' not in content:
        return True

    backup_path = libxul_path + '.bak'
    if not os.path.exists(backup_path):
        try:
            shutil.copy2(libxul_path, backup_path)
        except PermissionError:
            raise WebDriverPatchError("Permission denied creating backup at {}. Try running with sudo/admin.".format(backup_path))
        except Exception as e:
            raise WebDriverPatchError("Failed to create backup at {}: {}".format(backup_path, e))

    patched = content.replace(b'webdriver', b'webderper')

    try:
        with open(libxul_path, 'wb') as f:
            f.write(patched)
    except PermissionError:
        raise WebDriverPatchError("Permission denied writing to {}. Try running with sudo/admin.".format(libxul_path))
    except Exception as e:
        raise WebDriverPatchError("Failed to write {}: {}".format(libxul_path, e))

    return True


# ── omni.ja patch (unsigned extensions) ─────────────────────────────────────

def check_omni_needs_patching(omni_path=None, preset=None):
    from .omni_patch import check_omni_needs_patching as _check
    return _check(omni_path, preset)


def patch_omni_ja(omni_path=None, preset=None, backup=True):
    from .omni_patch import patch_omni_ja as _patch
    return _patch(omni_path, preset, backup)


# ── Unified interface ───────────────────────────────────────────────────────

def check_needs_patching(patch_webdriver=True, patch_omni=True):
    results = {}

    if patch_webdriver:
        results['webdriver'] = check_webdriver_needs_patching()

    if patch_omni:
        results['omni'] = check_omni_needs_patching()

    return results


def patch_all(patch_webdriver=True, patch_omni=True):
    errors = []

    if patch_webdriver:
        needs, libxul_path, msg = check_webdriver_needs_patching()
        if needs:
            if libxul_path and os.access(libxul_path, os.W_OK):
                try:
                    patch_libxul(libxul_path)
                except WebDriverPatchError as e:
                    errors.append(("webdriver", str(e)))
            else:
                errors.append(("webdriver",
                    "libxul needs patching but is not writable. "
                    "Run with sudo/admin or: firefox-patch"))

    if patch_omni:
        needs, omni_path, msg = check_omni_needs_patching()
        if needs:
            if omni_path and os.access(omni_path, os.W_OK):
                try:
                    patch_omni_ja(omni_path)
                except Exception as e:
                    errors.append(("omni", str(e)))
            else:
                errors.append(("omni",
                    "omni.ja needs patching but is not writable. "
                    "Run with sudo/admin or: firefox-patch"))

    return errors


def check_and_raise_if_needed(patch_webdriver=True, patch_omni=True):
    errors = patch_all(patch_webdriver, patch_omni)
    if errors:
        parts = []
        for kind, msg in errors:
            parts.append("[{}] {}".format(kind, msg))
        raise WebDriverPatchError("\n".join(parts))


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Patch Firefox for automation use")
    parser.add_argument("--no-webdriver", action="store_true", help="Skip WebDriver detection patch")
    parser.add_argument("--no-omni", action="store_true", help="Skip omni.ja unsigned extension patch")
    args = parser.parse_args()

    patch_webdriver = not args.no_webdriver
    patch_omni = not args.no_omni

    print("Firefox Patch Utility")
    print("=" * 40)

    results = check_needs_patching(patch_webdriver, patch_omni)

    if patch_webdriver:
        needs, path, msg = results.get('webdriver', (False, None, "skipped"))
        if path:
            print("libxul: {}".format(path))
        print("  Status: {}".format(msg))

    if patch_omni:
        needs, path, msg = results.get('omni', (False, None, "skipped"))
        if path:
            print("omni.ja: {}".format(path))
        print("  Status: {}".format(msg))

    any_needs = any(r[0] for r in results.values())
    if not any_needs:
        print("\nNo patching needed.")
        sys.exit(0)

    print("\nAttempting to patch...")

    errors = patch_all(patch_webdriver, patch_omni)

    if errors:
        print("\nErrors:")
        for kind, msg in errors:
            print("  [{}] {}".format(kind, msg))
        if IS_WINDOWS:
            print("\nTry running as Administrator:")
        else:
            print("\nTry running with sudo:")
        print("    firefox-patch")
        sys.exit(1)

    print("SUCCESS: All patches applied.")

    if patch_omni:
        print("\nIMPORTANT: Clear Firefox's startup cache for omni.ja changes to take effect:")
        if IS_WINDOWS:
            print("  - Go to about:support and click 'Clear startup cache...'")
        else:
            print("  rm -rf ~/.cache/mozilla/firefox/*/startupCache")

    sys.exit(0)


if __name__ == "__main__":
    main()
