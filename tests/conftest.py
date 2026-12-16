#
# svc-commerce-simpson-strong-tie, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Puts PartCAD's 'plugin_models' where the plugin's sandbox has it, and finds the plugin 'us' enriches.

A plugin runs in a sandbox that has PartCAD's wrappers on its path, and imports
'plugin_models' from there. The tests do the same: from $PARTCAD_WRAPPERS when
it is set, else from the 'partcad' that is installed ('pip install --no-deps
partcad' is enough: only the file is needed), else from a PartCAD checkout
beside this one.

The American range is //pub/svc/commerce/sap's sap_commerce.py, enriched: the
tests of it find the script at $SAP_COMMERCE, else in a checkout of
github.com/partcad/svc-commerce-sap beside this one or inside it, and are
skipped where there is none.
"""

import importlib.util
import os
import pathlib
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_PACKAGE = os.path.dirname(_HERE)


def _wrappers():
    said = os.environ.get("PARTCAD_WRAPPERS")
    if said:
        return said
    try:
        spec = importlib.util.find_spec("partcad")
    except (ImportError, ValueError):
        spec = None
    if spec is not None and spec.origin:
        return os.path.join(os.path.dirname(spec.origin), "wrappers")
    return os.path.join(_PACKAGE, os.pardir, "partcad", "src", "partcad", "wrappers")


_PATH = os.path.abspath(_wrappers())
if not os.path.exists(os.path.join(_PATH, "plugin_models.py")):
    raise RuntimeError("PartCAD's plugin_models.py is not in %s: install partcad, or set PARTCAD_WRAPPERS" % _PATH)
if _PATH not in sys.path:
    sys.path.insert(0, _PATH)


def _sap_commerce():
    said = os.environ.get("SAP_COMMERCE")
    candidates = [said] if said else []
    candidates += [
        os.path.join(_PACKAGE, os.pardir, "svc-commerce-sap", "sap_commerce.py"),
        os.path.join(_PACKAGE, "svc-commerce-sap", "sap_commerce.py"),
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return pathlib.Path(candidate).resolve()
    return None


@pytest.fixture(scope="session")
def sap_commerce():
    """The path of //pub/svc/commerce/sap's plugin script."""
    found = _sap_commerce()
    if found is None:
        pytest.skip("no sap_commerce.py: check out svc-commerce-sap beside this one, or set SAP_COMMERCE")
    return found
