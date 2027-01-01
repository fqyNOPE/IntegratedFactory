"""Headless verification fixture for the Integrated Factory mod.

One fixture -> one Mindustry server process. Starting the fixture:

1. builds the mod JAR with the machine's shared Gradle launcher (offline);
2. compiles the in-repository harness under
   ``src/integratedfactory/verification/`` against the local
   ``server-release.jar``;
3. starts the real Arc headless backend in an isolated data directory whose
   ``config/mods/`` contains the built mod JAR;
4. speaks newline-delimited JSON with the harness on stdin/stdout.

Every generated file lives under ``build/verification/`` (git-ignored), so a run
leaves the tracked tree untouched and repeated runs start from a clean state.
The machine-specific resource path is read from
``.mindustry-init/config.properties``; no path is hard-coded here.

Case-facing API (all coordinates are tile coordinates):

``reset(width, height)``
    Replace the world with a blank map of that size.
``place(x, y, block, team="sharded", rotation=0)``
    Write a block directly with ``Tile.setBlock``. ``(x, y)`` is the tile passed
    to ``Tile.setBlock``; for
    multi-tile blocks that makes it the anchor the game itself uses (for a 2x2
    block the lower-left tile). This is raw fixture setup and deliberately does
    not run placement validation; use ``can_place`` / ``begin_place`` to test
    normal player placement.
``can_place(x, y, block, team="sharded", rotation=0)``
    Ask the game's public ``Build.validPlace`` validation without changing tiles.
``begin_place(x, y, block, team="sharded", rotation=0, finish=False)``
    Start a normal placement through ``Build.beginPlace`` (which validates and
    creates the real ConstructBlock). With ``finish=True``, complete it through
    the vanilla ConstructBlock completion method; otherwise leave it pending.
``finish_place(x, y, block, team="sharded")``
    Complete one construction that ``begin_place`` already started.
``remove(x, y)``
    Remove whatever occupies that tile, including a whole multiblock.
``tick(count)``
    Advance the game logic by ``count`` frames.
``read(x, y, fields=())``
    Return the tile state: block name, whether it has a building, its center
    tile and the building snapshot (items, liquids, power, requested fields).
``building(x, y, fields=())``
    Convenience wrapper returning only the building snapshot, or None.
``set(x, y, items=..., liquids=..., power=..., fields=...)``
    Seed observable state for a case.
``config(x, y, name, kind="item")``
    Apply a content configuration to the building, as a player would.
``boost(x, y, intensity=2.0, duration=60.0)``
    Ask the game's real ``Building.applyBoost`` to overdrive one building, as a
    projector would; returns the live ``timeScale`` before and after the call.
``rotate(x, y, rotation)``
    Change the live rotation of an existing building in place, without removing
    or re-placing any block; returns the block and the rotation before/after.
``decide_structure(candidates)``
    Run the production candidate-ownership decision on synthetic candidate
    inputs (no world construction); each candidate has ``legalCount``,
    ``preferredLegal`` and a list of facing rings ``[x, y, width, height]``.
``structure_probe(x, y)``
    Read the runtime-only structure counters of the core at ``(x, y)`` through
    the mod's read-only probe bridge; changes no game state.
``structure_reference(x, y)``
    Run the complete pre-tier candidate evaluation read-only through the test
    bridge and return its candidate fields; changes no game state or counters.
``structure_production(x, y)``
    Run the production tiered candidate evaluation read-only through the test
    bridge and return its candidate fields; changes no game state or counters.
``collect_candidates(entries)``
    Feed synthetic candidate rows through the production collector and return
    its candidate fields, including the Ring objects it actually created.
``content(name, kind="block")``
    Resolve a content name without raising; returns ``{"found": bool, ...}``.
``tech_tree()``
    Return every tech node with its content, direct parent, root and costs.
``save(name="verification")`` / ``load(name="verification")``
    Write the current world with the game's own save writer, then reload it and
    start play again, so a case can compare state across a real save round trip.
``log_lines()``
    Return the game log lines captured so far.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "build" / "verification"
HARNESS_SRC = REPO / "src" / "integratedfactory" / "verification"
MOD_JAR = REPO / "build" / "libs" / "IntegratedFactoryDesktop.jar"

READY_PREFIX = "@@READY@@ "
RESPONSE_PREFIX = "@@RSP@@ "


class FixtureError(RuntimeError):
    """The fixture could not start, or a harness command failed."""


def _tool(name):
    path = shutil.which(name)
    if path is None:
        raise FixtureError(f"required tool not found on PATH: {name}")
    return path


def read_init_dir():
    """Returns the local ``mindustry-init`` resource pool from the ignored config file."""
    config = REPO / ".mindustry-init" / "config.properties"
    if not config.is_file():
        raise FixtureError(f"missing {config}; run mindustry-init for this machine first")
    for line in config.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("mindustryInitDir="):
            value = line.split("=", 1)[1].strip()
            if value:
                return Path(value)
    raise FixtureError(f"no mindustryInitDir in {config}")


def mindustry_version():
    """Returns the ``mindustryVersion`` declared in ``build.gradle``."""
    build_file = REPO / "build.gradle"
    match = re.search(r'mindustryVersion\s*=\s*"([^"]+)"', build_file.read_text(encoding="utf-8"))
    if match is None:
        raise FixtureError("cannot read mindustryVersion from build.gradle")
    return match.group(1)


def _gradle_launcher(init_dir):
    wrapper = REPO / "gradle" / "wrapper" / "gradle-wrapper.properties"
    match = re.search(r"gradle-([0-9.]+)-(?:bin|all)\.zip", wrapper.read_text(encoding="utf-8"))
    if match is None:
        raise FixtureError("cannot read the Gradle version from gradle-wrapper.properties")
    name = "gradle.bat" if os.name == "nt" else "gradle"
    launcher = init_dir / "dependencies" / "gradle" / match.group(1) / "bin" / name
    if not launcher.is_file():
        raise FixtureError(f"missing shared Gradle launcher: {launcher}")
    return launcher


def _tail(text, lines=30):
    rows = [row for row in text.splitlines() if row.strip()]
    return "\n".join(rows[-lines:])


def _build_mod(init_dir):
    gradle = _gradle_launcher(init_dir)
    command = [str(gradle), "-p", str(REPO), "jar", "--no-daemon", "--offline", "--console=plain"]
    result = subprocess.run(
        command,
        cwd=str(REPO),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=600,
        check=False,
    )
    if result.returncode != 0:
        raise FixtureError("gradle jar failed (exit {}):\n{}".format(result.returncode, _tail(result.stdout + result.stderr)))
    if _built_mod_jar() is None:
        raise FixtureError("gradle jar succeeded but no *Desktop.jar is under build/libs")


def _built_mod_jar():
    """Returns the project's built desktop JAR, whatever its directory-derived name is."""
    libs = REPO / "build" / "libs"
    preferred = libs / "IntegratedFactoryDesktop.jar"
    if preferred.is_file():
        return preferred
    if not libs.is_dir():
        return None
    jars = sorted(libs.glob("*Desktop.jar"))
    return jars[0] if jars else None


def _compile_harness(server_jar):
    javac = _tool("javac")
    sources = sorted(HARNESS_SRC.rglob("*.java"))
    if not sources:
        raise FixtureError(f"no harness sources under {HARNESS_SRC}")
    classes = BUILD / "classes"
    shutil.rmtree(classes, ignore_errors=True)
    classes.mkdir(parents=True)
    command = [javac, "-encoding", "UTF-8", "-cp", str(server_jar), "-d", str(classes), *map(str, sources)]
    result = subprocess.run(
        command,
        cwd=str(REPO),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=300,
        check=False,
    )
    if result.returncode != 0:
        raise FixtureError("harness compilation failed (exit {}):\n{}".format(result.returncode, _tail(result.stdout + result.stderr)))
    return classes


def _safe_name(name):
    return re.sub(r"[^A-Za-z0-9_.+-]", "_", name)


class Fixture:
    """One headless Mindustry process shared by every case of one run."""

    def __init__(self, case, verbose=False, timeout=300):
        self.case = case
        self.verbose = verbose
        self.timeout = timeout
        self.proc = None
        self.log_path = None
        self._responses = queue.Queue()
        self._ready = queue.Queue()
        self._lines = []
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._log_file = None
        self._next_id = 0
        self._threads = []

    # -- lifecycle ---------------------------------------------------------

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, tb):
        self.stop()
        return False

    def start(self):
        global MOD_JAR
        init_dir = read_init_dir()
        version = mindustry_version()
        pool = init_dir / "dependencies" / version
        server_jar = pool / "server-release.jar"
        dependency_jar = pool / "dependencies.jar"
        for required in (server_jar, dependency_jar):
            if not required.is_file():
                raise FixtureError(f"missing Mindustry resource: {required}")

        BUILD.mkdir(parents=True, exist_ok=True)
        _build_mod(init_dir)
        MOD_JAR = _built_mod_jar()
        if MOD_JAR is None:
            raise FixtureError("gradle jar succeeded but no *Desktop.jar is under build/libs")
        classes = _compile_harness(server_jar)

        run_dir = BUILD / "runs" / _safe_name(self.case)
        shutil.rmtree(run_dir, ignore_errors=True)
        (run_dir / "config" / "mods").mkdir(parents=True)
        shutil.copy2(MOD_JAR, run_dir / "config" / "mods" / MOD_JAR.name)

        logs = BUILD / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        self.log_path = logs / f"{_safe_name(self.case)}.log"
        self._log_file = open(self.log_path, "w", encoding="utf-8")

        java = _tool("java")
        command = [
            java,
            "-Duser.language=en",
            "-Duser.country=US",
            "-cp",
            f"{classes}{os.pathsep}{server_jar}",
            "integratedfactory.verification.HeadlessServer",
        ]
        self.proc = subprocess.Popen(
            command,
            cwd=str(run_dir),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._start_reader(self.proc.stdout, "stdout")
        self._start_reader(self.proc.stderr, "stderr")

        try:
            ready = self._ready.get(timeout=180)
        except queue.Empty:
            detail = self._tail()
            self.stop()
            raise FixtureError("headless server did not become ready within 180s:\n" + detail) from None
        if ready.get("error"):
            self.stop()
            raise FixtureError("headless server failed to boot: " + ready["error"])
        return self

    def stop(self):
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    self.request("quit")
                except FixtureError:
                    pass
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
        finally:
            self.proc = None
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except OSError:
                    pass
            with self._log_lock:
                if self._log_file is not None:
                    self._log_file.close()
                    self._log_file = None

    def _start_reader(self, stream, name):
        thread = threading.Thread(target=self._read_stream, args=(stream, name), daemon=True)
        thread.start()
        self._threads.append(thread)

    def _read_stream(self, stream, name):
        try:
            for raw in stream:
                line = raw.rstrip("\r\n")
                if name == "stdout" and line.startswith(READY_PREFIX):
                    try:
                        self._ready.put(json.loads(line[len(READY_PREFIX):]))
                    except ValueError:
                        self._ready.put({"error": f"malformed ready line: {line}"})
                elif name == "stdout" and line.startswith(RESPONSE_PREFIX):
                    try:
                        self._responses.put(json.loads(line[len(RESPONSE_PREFIX):]))
                    except ValueError:
                        self._responses.put({"id": None, "ok": False, "error": f"malformed response: {line}"})
                else:
                    self._record(line)
        finally:
            if name == "stdout":
                self._responses.put({"__eof__": True})

    def _record(self, line):
        self._lines.append(line)
        if len(self._lines) > 400:
            del self._lines[:200]
        with self._log_lock:
            if self._log_file is not None:
                self._log_file.write(line + "\n")
                self._log_file.flush()
        if self.verbose:
            print(line)

    def _tail(self, lines=25):
        tail = "\n".join(self._lines[-lines:])
        if self.log_path is not None:
            tail += f"\n[game log] {self.log_path}"
        return tail

    # -- protocol ----------------------------------------------------------

    def request(self, command, **payload):
        """Sends one command and returns its parsed response."""
        if self.proc is None or self.proc.poll() is not None:
            raise FixtureError(f"headless server is not running ({command})\n" + self._tail())
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            message = {"id": request_id, "cmd": command}
            message.update(payload)
            try:
                self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
            except OSError as error:
                raise FixtureError(f"cannot write to headless server: {error}\n" + self._tail()) from None

            deadline = time.monotonic() + self.timeout
            while True:
                remaining = deadline - time.monotonic()
                try:
                    response = self._responses.get(timeout=max(remaining, 0.01))
                except queue.Empty:
                    raise FixtureError(f"no response for '{command}' within {self.timeout}s\n" + self._tail()) from None
                if response.get("__eof__"):
                    raise FixtureError(f"headless server exited while handling '{command}'\n" + self._tail()) from None
                if response.get("id") != request_id:
                    continue
                if not response.get("ok"):
                    raise FixtureError(f"'{command}' failed: {response.get('error')}")
                return response

    # -- commands ----------------------------------------------------------

    def blocks(self):
        """Returns the registered block counts and the mod block names."""
        return self.request("blocks")

    def reset(self, width=48, height=48):
        """Replaces the world with a blank ``width x height`` map."""
        return self.request("reset", width=width, height=height)

    def place(self, x, y, block, team="sharded", rotation=0):
        """Writes ``block`` directly with ``Tile.setBlock``, bypassing placement validation."""
        return self.request("place", x=x, y=y, block=block, team=team, rotation=rotation)

    def can_place(self, x, y, block, team="sharded", rotation=0):
        """Calls the game's public ``Build.validPlace`` validation; changes nothing."""
        return self.request("canPlace", x=x, y=y, block=block, team=team, rotation=rotation)["valid"]

    def begin_place(self, x, y, block, team="sharded", rotation=0, finish=False):
        """Starts normal placement through ``Build.beginPlace``; optionally completes it."""
        return self.request("beginPlace", x=x, y=y, block=block, team=team, rotation=rotation, finish=finish)

    def finish_place(self, x, y, block, team="sharded"):
        """Completes a pending normal construction started by ``begin_place``."""
        return self.request("finishPlace", x=x, y=y, block=block, team=team)

    def remove(self, x, y):
        """Removes the building on that tile, including a whole multiblock."""
        return self.request("remove", x=x, y=y)

    def tick(self, count=1):
        """Advances the game logic by ``count`` frames."""
        return self.request("tick", count=count)

    def read(self, x, y, fields=()):
        """Returns the raw tile/building state at that tile."""
        return self.request("read", x=x, y=y, fields=list(fields))

    def building(self, x, y, fields=()):
        """Returns the building snapshot at that tile, or None when empty."""
        return self.read(x, y, fields).get("building")

    def set(self, x, y, items=None, liquids=None, power=None, fields=None):
        """Seeds item, liquid, power or custom-field state on a building."""
        payload = {}
        if items is not None:
            payload["items"] = items
        if liquids is not None:
            payload["liquids"] = liquids
        if power is not None:
            payload["power"] = power
        if fields is not None:
            payload["fields"] = fields
        return self.request("set", x=x, y=y, **payload)

    def config(self, x, y, name, kind="item"):
        """Configures the building with a content value, like a player would."""
        return self.request("config", x=x, y=y, name=name, kind=kind)

    def content(self, name, kind="block"):
        """Resolves a content name; ``{"found": False}`` when nothing has that name."""
        return self.request("content", name=name, kind=kind)

    def tech_tree(self):
        """Returns every tech node with its content, direct parent, root and costs."""
        return self.request("techTree")["nodes"]

    def boost(self, x, y, intensity=2.0, duration=60.0):
        """Calls the game's real ``Building.applyBoost`` on the building at (x, y)."""
        return self.request("boost", x=x, y=y, intensity=intensity, duration=duration)

    def rotate(self, x, y, rotation):
        """Changes the live rotation of an existing building in place."""
        return self.request("rotate", x=x, y=y, rotation=rotation)

    def decide_structure(self, candidates):
        """Runs the production ownership decision on synthetic candidates."""
        return self.request("decideStructure", candidates=candidates)["results"]

    def structure_probe(self, x, y):
        """Reads the runtime-only structure counters through the read-only bridge."""
        return self.request("structureProbe", x=x, y=y)["counters"]

    def structure_reference(self, x, y):
        """Runs the read-only complete candidate reference path through the bridge."""
        return self.request("structureReference", x=x, y=y)["candidate"]

    def structure_production(self, x, y):
        """Runs the read-only production tiered candidate evaluation through the bridge."""
        return self.request("structureProduction", x=x, y=y)["candidate"]

    def collect_candidates(self, entries):
        """Runs the production candidate collector on synthetic candidate rows."""
        return self.request("collectCandidates", candidates=entries)["candidate"]

    def save(self, name="verification"):
        """Writes the world to ``<run dir>/<name>.msav`` with the game's save writer."""
        return self.request("save", name=name)

    def load(self, name="verification"):
        """Reloads that save and starts play again; every building is replaced."""
        return self.request("load", name=name)

    def log_lines(self):
        """Returns a copy of the game log lines captured so far."""
        return list(self._lines)
