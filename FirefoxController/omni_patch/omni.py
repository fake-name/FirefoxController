import esprima
import escodegen
import io
import os
import shutil
import struct
import sys
import zipfile

from .patcher import patchAppConstants

IS_WINDOWS = sys.platform == 'win32'
IS_LINUX = sys.platform.startswith('linux')

APPCONSTANTS_PATH = "modules/AppConstants.sys.mjs"

DEFAULT_PRESET = {
    "MOZ_REQUIRE_SIGNING": False,
}


def find_omni_ja():
    if IS_WINDOWS:
        paths = [
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Mozilla Firefox", "omni.ja"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), "Mozilla Firefox", "omni.ja"),
        ]
    elif IS_LINUX:
        paths = [
            "/usr/lib/firefox/omni.ja",
            "/usr/lib64/firefox/omni.ja",
            "/usr/lib/firefox-esr/omni.ja",
            "/opt/firefox/omni.ja",
            "/snap/firefox/current/usr/lib/firefox/omni.ja",
        ]
    else:
        return None

    for p in paths:
        if os.path.isfile(p):
            return p

    firefox_binary = shutil.which("firefox") or shutil.which("firefox.exe")
    if firefox_binary:
        firefox_dir = os.path.dirname(os.path.realpath(firefox_binary))
        candidate = os.path.join(firefox_dir, "omni.ja")
        if os.path.isfile(candidate):
            return candidate

    return None


def _read_omni_entries(data):
    cd_offset = data.find(b'PK\x01\x02')
    if cd_offset < 0:
        raise ValueError("No central directory found in omni.ja")

    eocd_offset = data.rfind(b'PK\x05\x06')
    if eocd_offset < 0:
        raise ValueError("No EOCD found in omni.ja")

    cd_size = struct.unpack('<I', data[eocd_offset + 12:eocd_offset + 16])[0]
    cd_data = data[cd_offset:cd_offset + cd_size]

    entries = []
    pos = 0
    while pos < len(cd_data):
        if pos + 46 > len(cd_data):
            break
        sig = struct.unpack('<I', cd_data[pos:pos + 4])[0]
        if sig != 0x02014b50:
            break
        comp_method = struct.unpack('<H', cd_data[pos + 10:pos + 12])[0]
        comp_size = struct.unpack('<I', cd_data[pos + 20:pos + 24])[0]
        uncomp_size = struct.unpack('<I', cd_data[pos + 24:pos + 28])[0]
        fname_len = struct.unpack('<H', cd_data[pos + 28:pos + 30])[0]
        extra_len = struct.unpack('<H', cd_data[pos + 30:pos + 32])[0]
        comment_len = struct.unpack('<H', cd_data[pos + 32:pos + 34])[0]
        local_offset = struct.unpack('<I', cd_data[pos + 42:pos + 46])[0]
        fname = cd_data[pos + 46:pos + 46 + fname_len].decode('utf-8', errors='replace')

        lh = data[local_offset:local_offset + 30]
        lh_fname_len = struct.unpack('<H', lh[26:28])[0]
        lh_extra_len = struct.unpack('<H', lh[28:30])[0]
        data_start = local_offset + 30 + lh_fname_len + lh_extra_len
        file_data = bytes(data[data_start:data_start + comp_size])

        entries.append((fname, file_data, comp_method, uncomp_size))
        pos += 46 + fname_len + extra_len + comment_len

    return entries


def _read_file_from_omni(omni_path, filename):
    with open(omni_path, 'rb') as f:
        data = f.read()
    entries = _read_omni_entries(data)
    for fname, file_data, comp_method, uncomp_size in entries:
        if fname == filename:
            if comp_method == 0:
                return file_data
            else:
                import zlib
                return zlib.decompress(file_data, -15)
    return None


def _patch_omni_ja(omni_path, filename, patch_function, backup=True):
    with open(omni_path, 'rb') as f:
        data = f.read()

    entries = _read_omni_entries(data)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as zf:
        for fname, file_data, comp_method, uncomp_size in entries:
            if comp_method == 0:
                raw = file_data
            else:
                import zlib
                raw = zlib.decompress(file_data, -15)

            if fname == filename:
                raw = patch_function(raw)

            zf.writestr(fname, raw)

    if backup:
        backup_path = omni_path + '.bak'
        if not os.path.exists(backup_path):
            shutil.copy2(omni_path, backup_path)

    with open(omni_path, 'wb') as f:
        f.write(buf.getvalue())

    return True


def _check_appconstants_props(raw_bytes, preset):
    source = raw_bytes.decode('utf-8')
    ast = esprima.parse(source, {"comment": True, "sourceType": "module"})

    appConstantsExpr = _find_appconstants_expr(ast)
    if appConstantsExpr is None:
        raise KeyError("AppConstants")

    frozen = _unwrap_object_freeze(appConstantsExpr)
    if frozen is None:
        raise ValueError("AppConstants is not an ObjectExpression")

    mismatched = {}
    for prop in frozen.properties:
        if prop.key.type == "Identifier" and prop.key.name in preset:
            current = prop.value.value if prop.value.type == "Literal" else None
            if current != preset[prop.key.name]:
                mismatched[prop.key.name] = current
    return mismatched


def _find_appconstants_expr(ast):
    from .patcher import findThisAssignmentPropInProgram, findExportedVarInProgram
    expr = findThisAssignmentPropInProgram(ast, {"AppConstants"}).get("AppConstants")
    if expr is None:
        expr = findExportedVarInProgram(ast, {"AppConstants"}).get("AppConstants")
    return expr


def _unwrap_object_freeze(expr):
    if expr.type == "ObjectExpression":
        return expr
    if (expr.type == "CallExpression"
            and hasattr(expr, 'callee')
            and expr.callee.type == "MemberExpression"
            and hasattr(expr.callee, 'object')
            and expr.callee.object.type == "Identifier"
            and expr.callee.object.name == "Object"
            and hasattr(expr.callee, 'property')
            and expr.callee.property.type == "Identifier"
            and expr.callee.property.name == "freeze"
            and expr.arguments):
        arg = expr.arguments[0]
        if arg.type == "ObjectExpression":
            return arg
    return None


def check_omni_needs_patching(omni_path=None, preset=None):
    if omni_path is None:
        omni_path = find_omni_ja()
    if omni_path is None:
        return False, None, "omni.ja not found"

    if preset is None:
        preset = DEFAULT_PRESET

    try:
        raw = _read_file_from_omni(omni_path, APPCONSTANTS_PATH)
    except Exception as e:
        return False, omni_path, "Cannot read {} from omni.ja: {}".format(APPCONSTANTS_PATH, e)

    if raw is None:
        return False, omni_path, "{} not found in omni.ja".format(APPCONSTANTS_PATH)

    try:
        mismatched = _check_appconstants_props(raw, preset)
    except KeyError:
        return False, omni_path, "{} not found in omni.ja".format(APPCONSTANTS_PATH)
    except Exception as e:
        return False, omni_path, "Cannot analyze {}: {}".format(APPCONSTANTS_PATH, e)

    if mismatched:
        props = ", ".join("{}={}".format(k, v) for k, v in sorted(mismatched.items()))
        return True, omni_path, "omni.ja needs patching: {}".format(props)
    else:
        return False, omni_path, "omni.ja already patched"


def _patch_appconstants(raw_bytes, preset):
    source = raw_bytes.decode('utf-8')
    ast = esprima.parse(source, {"comment": True, "sourceType": "module"})
    unpatched = patchAppConstants(ast, preset)
    if not unpatched:
        return raw_bytes
    patched_source = escodegen.generate(esprima.toDict(ast))
    return patched_source.encode('utf-8')


def patch_omni_ja(omni_path=None, preset=None, backup=True):
    if omni_path is None:
        omni_path = find_omni_ja()
    if omni_path is None:
        raise FileNotFoundError("Could not find Firefox's omni.ja")

    if preset is None:
        preset = DEFAULT_PRESET

    needs, _, _ = check_omni_needs_patching(omni_path, preset)
    if not needs:
        return True

    def patch_fn(raw_bytes):
        return _patch_appconstants(raw_bytes, preset)

    return _patch_omni_ja(omni_path, APPCONSTANTS_PATH, patch_fn, backup=backup)
