"""The built mod JAR contains the seven block sprites and both bundles (AC-1).

AC-1 asks for ``gradle jar`` followed by ``jar tf
build/libs/IntegratedFactoryDesktop.jar``: the archive must contain seven
``sprites/*.png`` entries and the two bundle files, and the build must have
exited 0. The fixture builds the JAR before any case runs and raises
``FixtureError`` when Gradle fails, so reaching this case already proves the
first half. The entries themselves are read here with the standard-library
``zipfile`` module, which is the same observation as ``jar tf`` without
starting another JVM.

    python verification/run.py jar

Each ``check`` line names one archive entry.
"""

import struct
import zipfile

from verification.lib.checks import check, check_true
from verification.lib.fixture import MOD_JAR

SPRITES = {
    "integrated-shell",
    "integrated-shell-large",
    "factory-core",
    "item-input-port",
    "item-output-port",
    "liquid-input-port",
    "liquid-output-port",
}

BUNDLES = ("bundles/bundle.properties", "bundles/bundle_zh_CN.properties")
SHELL_LARGE_KEY = "block.integrated-factory-integrated-shell-large"
SHELL_LARGE_NAMES = {
    "bundles/bundle.properties": "2×2 Integrated Shell",
    "bundles/bundle_zh_CN.properties": "2×2 集成外壳",
}


def test_jar_entries(fx):
    """Reads the archive the fixture built and checks the AC-1 entries."""
    check_true("jar.exists", MOD_JAR.is_file())

    with zipfile.ZipFile(MOD_JAR) as archive:
        entries = set(archive.namelist())
        sprite = archive.read("sprites/integrated-shell-large.png") if "sprites/integrated-shell-large.png" in entries else b""
        bundle_text = {
            bundle: archive.read(bundle).decode("utf-8")
            for bundle in BUNDLES
            if bundle in entries
        }

    for name in sorted(SPRITES):
        check(f"jar.sprite-{name}", f"sprites/{name}.png" in entries, True)

    # the 2x2 shell has its own 64x64 placeholder sprite, not a copy of the
    # 1x1 sprite under another name
    size = struct.unpack(">II", sprite[16:24]) if len(sprite) >= 24 else None
    check("jar.sprite-integrated-shell-large-size", size, (64, 64))

    for bundle in BUNDLES:
        check(f"jar.bundle-{bundle.split('/')[-1]}", bundle in entries, True)
        text = bundle_text.get(bundle, "")
        language = "zh" if bundle.endswith("_zh_CN.properties") else "en"
        check(f"jar.bundle-name-integrated-shell-large-{language}",
              f"{SHELL_LARGE_KEY}.name={SHELL_LARGE_NAMES[bundle]}" in text, True)
        check(f"jar.bundle-description-integrated-shell-large-{language}",
              f"{SHELL_LARGE_KEY}.description=" in text, True)

    # the build puts the mod manifest at the archive root; a JAR without it
    # would still load as a zip but never as a mod
    check("jar.mod-hjson", "mod.hjson" in entries, True)
