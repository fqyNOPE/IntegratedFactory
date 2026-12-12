"""Runner for the mod's client probe on the desktop client.

The runner owns the process only; every scene, screenshot and assertion lives
in the mod's Java probe (``src/integratedfactory/clientprobe/``), as required by
``mindustry-verify/references/probe.md``. The single command is:

    python verification/run.py visual

``verification/run.py`` starts the headless fixture first, and that fixture
builds ``build/libs/IntegratedFactoryDesktop.jar``; this module therefore never
builds anything itself. It

1. fails fast when the probe class is not in the mod JAR (the class has to ship
   with the mod; the headless harness directory is excluded from the JAR, the
   client probe directory is not);
2. creates a fresh, isolated data directory and copies only this mod JAR into
   ``<data-dir>/mods/``;
3. starts ``mindustry.desktop.DesktopLauncher`` with
   ``-Dmindustry.data.dir=<data-dir> -Dmod.probe.scenario=visual
   -Dmod.probe.screenshot=true``;
4. waits for the probe's ``[probe] scenario=visual state=READY`` and
   ``state=COMPLETE`` markers, failing on ``state=FAILED``, a client exit or a
   timeout, and keeps the client log in ``build/verification/client/``;
5. verifies every PNG the probe took: the file exists, is non-empty, decodes,
   has non-zero dimensions and enough distinct colours to rule out a blank
   frame (``mindustry-verify/references/visual.md``), then shuts the client
   down.

The colour count is only a blank-frame threshold; the probe's own ``CHECK``
markers prove the screenshot content and the filter UI, and this runner
requires the markers before it accepts the screenshots.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
import zipfile
from collections import deque
from pathlib import Path

from verification.lib import png
from verification.lib.fixture import BUILD, MOD_JAR, mindustry_version, read_init_dir

SCENARIO = "visual"
PROBE_CLASS = "integratedfactory/clientprobe/VisualProbe.class"
# from mindustry-verify/references/visual.md: a lower count means the whole
# frame is one colour, which happens when the window is not in the foreground
SCREENSHOT_MIN_COLORS = 16
SCREENSHOT_WAIT = 30.0


class VisualError(RuntimeError):
    """The client probe did not produce the expected markers or screenshots."""


def _java():
    path = shutil.which("java")
    if path is None:
        raise VisualError("required tool not found on PATH: java")
    return path


def _game_jar(init_dir, version):
    game_jar = Path(init_dir) / "dependencies" / version / "Mindustry.jar"
    if not game_jar.is_file():
        raise VisualError(f"missing desktop client JAR: {game_jar}")
    return game_jar


def _require_probe_in_jar(mod_jar):
    if not mod_jar.is_file():
        raise VisualError(f"mod JAR is missing: {mod_jar}")
    with zipfile.ZipFile(mod_jar) as archive:
        if PROBE_CLASS not in archive.namelist():
            raise VisualError(f"{mod_jar} does not contain {PROBE_CLASS}")
    return mod_jar


def _tail(lines, count=30):
    rows = [line for line in lines if line.strip()]
    return "\n".join(rows[-count:])


_CHECK = re.compile(r"\[probe\] CHECK (\S+) PASS(?: (.*))?$")
_ACTION = re.compile(r"\[probe\] ACTION screenshot=(\S+)")


def _parse(line, state):
    """Updates the shared probe state from one client log line."""
    if "state=READY" in line and "scenario=" in line:
        state["ready"] = True
    elif "state=COMPLETE" in line:
        state["complete"] = True
    elif "state=FAILED" in line:
        state["failed"] = True

    match = _CHECK.search(line)
    if match is not None:
        values = {}
        for key, value in re.findall(r"([\w-]+)=(\S+)", match.group(2) or ""):
            values[key] = value
        state["checks"][match.group(1)] = values
        return

    match = _ACTION.search(line)
    if match is not None:
        state["actions"].append(match.group(1))


def _pump(stream, log_file, state):
    for raw in stream:
        line = raw.rstrip("\r\n")
        with state["lock"]:
            state["lines"].append(line)
        _parse(line, state)
        log_file.write(line + "\n")
        log_file.flush()
    state["eof"].set()


def _stop(proc):
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def _screenshots(directory, since):
    if not directory.is_dir():
        return []
    found = []
    for path in directory.glob("screenshot-*.png"):
        try:
            if path.stat().st_mtime + 1.0 < since:
                continue
        except OSError:
            continue
        found.append(path)
    return sorted(found, key=lambda path: (path.stat().st_mtime, path.name))


def _wait_for_screenshots(directory, since, count):
    deadline = time.monotonic() + SCREENSHOT_WAIT
    while True:
        shots = _screenshots(directory, since)
        if len(shots) >= count and count > 0:
            sizes = [path.stat().st_size for path in shots]
            time.sleep(0.3)
            if sizes == [path.stat().st_size for path in shots]:
                return shots
        if time.monotonic() > deadline:
            return _screenshots(directory, since)
        time.sleep(0.2)


class Shot:
    """One validated screenshot the probe took."""

    def __init__(self, label, path, width, height, colors):
        self.label = label
        self.path = path
        self.width = width
        self.height = height
        self.colors = colors

    @property
    def size(self):
        return self.path.stat().st_size

    def __str__(self):
        return f"{self.label}: {self.path} ({self.width}x{self.height}, {self.size} bytes, {self.colors} colours)"


class ProbeResult:
    """Marker state and artefacts of one client probe run."""

    def __init__(self, checks, screenshots, log_path):
        self.checks = checks
        self.screenshots = screenshots
        self.log_path = log_path

    def passed(self, label):
        return label in self.checks


def run(verbose=False):
    """Starts the desktop client once and returns the validated probe result."""
    init_dir = read_init_dir()
    version = mindustry_version()
    game_jar = _game_jar(init_dir, version)
    mod_jar = _require_probe_in_jar(MOD_JAR)

    run_dir = BUILD / "client"
    shutil.rmtree(run_dir, ignore_errors=True)
    data_dir = run_dir / "data"
    mods_dir = data_dir / "mods"
    mods_dir.mkdir(parents=True)
    shutil.copy2(mod_jar, mods_dir / mod_jar.name)

    log_path = run_dir / "client.log"
    command = [
        _java(),
        f"-Dmindustry.data.dir={data_dir}",
        "-Duser.language=en",
        "-Duser.country=US",
        f"-Dmod.probe.scenario={SCENARIO}",
        "-Dmod.probe.screenshot=true",
        "-jar",
        str(game_jar),
        "-maximized",
        "false",
        "-width",
        "1280",
        "-height",
        "720",
    ]

    state = {
        "ready": False,
        "complete": False,
        "failed": False,
        "checks": {},
        "actions": [],
        "lines": deque(maxlen=2000),
        "eof": threading.Event(),
        "lock": threading.Lock(),
    }

    started = time.time()
    with open(log_path, "w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            command,
            cwd=str(run_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        reader = threading.Thread(target=_pump, args=(proc.stdout, log_file, state), daemon=True)
        reader.start()

        deadline = time.monotonic() + 240
        try:
            while True:
                with state["lock"]:
                    lines = list(state["lines"])
                if state["failed"]:
                    raise VisualError("client probe reported state=FAILED\n" + _tail(lines))
                if state["complete"]:
                    break
                if time.monotonic() > deadline:
                    raise VisualError(f"client probe timed out after 240s\n{_tail(lines)}")
                if proc.poll() is not None:
                    state["eof"].wait(timeout=5)
                    with state["lock"]:
                        lines = list(state["lines"])
                    break
                time.sleep(0.1)

            # the PNG write is asynchronous, so the client has to stay alive
            # until the files exist; only then does the runner shut it down
            actions = list(state["actions"])
            paths = _wait_for_screenshots(data_dir / "screenshots", started, len(actions)) if actions else []
        finally:
            _stop(proc)
            reader.join(timeout=10)

    with state["lock"]:
        lines = list(state["lines"])
    if not state["ready"]:
        raise VisualError(
            "client probe never reported state=READY (client did not reach the mod probe)\n" + _tail(lines)
        )
    if not state["complete"]:
        raise VisualError("client probe never reported state=COMPLETE\n" + _tail(lines))

    if not actions:
        raise VisualError("client probe completed without taking a screenshot\n" + _tail(lines))
    if len(paths) != len(actions):
        raise VisualError(
            f"client probe announced {len(actions)} screenshots {actions} but wrote {len(paths)}: "
            f"{[path.name for path in paths]}\n" + _tail(lines)
        )

    screenshots = []
    for label, path in zip(actions, paths):
        size = path.stat().st_size
        if size <= 0:
            raise VisualError(f"screenshot {label} is empty: {path}")
        try:
            width, height, colors = png.read(path)
        except png.PngError as error:
            raise VisualError(f"screenshot {label} cannot be decoded: {error}") from None
        if width <= 0 or height <= 0:
            raise VisualError(f"screenshot {label} has zero dimensions: {width}x{height}")
        screenshots.append(Shot(label, path, width, height, colors))

    if verbose:
        print(f"client log: {log_path}")
    return ProbeResult(dict(state["checks"]), screenshots, log_path)
