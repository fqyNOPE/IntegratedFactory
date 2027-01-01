"""The built mod JAR contains every block sprite, both bundles and the manifest."""

import zipfile

from verification.lib.checks import check, check_true
from verification.lib.fixture import MOD_JAR

SPRITES = (
    "integrated-shell",
    "integrated-shell-large",
    "factory-core",
    "item-input-port",
    "item-output-port",
    "liquid-input-port",
    "liquid-output-port",
)
BUNDLES = ("bundles/bundle.properties", "bundles/bundle_zh_CN.properties")

def test_jar_entries(fx):
    check_true("jar.exists", MOD_JAR.is_file())
    with zipfile.ZipFile(MOD_JAR) as archive:
        entries = set(archive.namelist())

    for name in SPRITES:
        check(f"jar.sprite-{name}", f"sprites/{name}.png" in entries, True)
    for bundle in BUNDLES:
        check(f"jar.bundle-{bundle.split('/')[-1]}", bundle in entries, True)
    check("jar.mod-hjson", "mod.hjson" in entries, True)
