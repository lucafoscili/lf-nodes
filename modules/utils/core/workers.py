"""One function over many inputs, run by Python processes of their own while the caller works on, its results handed
back in input order.

A worker is a fresh interpreter of the caller's own Python that imports the function's module alone: the packages above
it are registered by their folders without running their ``__init__`` files, which in a ComfyUI node pack load ComfyUI
itself (multiprocessing's spawn would rerun the caller's main module in each worker, ComfyUI's ``main.py`` with every
node pack's start-up). Each worker reads one input at a time, the next as soon as it is done, from the moment the pool
starts, so the work runs while the caller does its own (a GPU model's), and results are only waited on when asked for.

Inputs and results travel as JSON lines over the worker's pipes, so both must be JSON (a float's round trip is
exact). Whatever a worker prints, on either stream, reaches this module's log as a warning, never its results. A call
that raises fails its own input, its traceback in the message; a worker that dies fails the input it held, and the
pool's next result; leaving the ``with`` block (an interrupt included) stops every worker. Each worker's numeric
libraries (OpenMP, MKL, OpenBLAS: torch's and numpy's) run one thread, so a pool of N takes N cores.

Owns: running one module-level function over many inputs in worker processes, results in input order (Workers).
"""
from __future__ import annotations

import collections
import importlib
import importlib.machinery
import importlib.util
import inspect
import json
import logging
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path

_LOG = logging.getLogger(__name__)
ONE_THREAD = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")
_TAIL = 20  # a dead worker's last lines its failure names


class WorkerFailed(RuntimeError):
    """A worker's call raised, or the worker died."""


def importable(function) -> tuple[Path, str]:
    """The folder a fresh interpreter imports ``function``'s module from and the module's dotted name there: its file
    and the package folders above it (each holding an ``__init__.py`` and named as a module can be). Refused for what
    no worker can import by name: a lambda, a nested function, a built-in."""
    name = getattr(function, "__qualname__", "")
    if not inspect.isfunction(function) or not name.isidentifier():
        raise ValueError(f"A worker runs a module-level function, not {function!r}.")
    file = Path(inspect.getfile(function)).resolve()
    parts, folder = [file.stem], file.parent
    while (folder / "__init__.py").is_file() and folder.name.isidentifier():
        parts.insert(0, folder.name)
        folder = folder.parent
    return folder, ".".join(parts)


class Workers:
    """``function`` over each of ``inputs`` in up to ``count`` worker processes, started on entering the ``with`` block;
    iterating it yields each result in input order, waiting for those not yet read. ``processes`` are the workers."""

    def __init__(self, function, inputs, *, count: int):
        self._root, self._module = importable(function)
        self._name = function.__qualname__
        self._inputs = list(inputs)
        self._lines = []
        for value in self._inputs:
            try:
                self._lines.append(json.dumps(value))
            except (TypeError, ValueError) as error:
                raise TypeError(f"A worker's input travels as JSON, which {value!r} is not: {error}") from None
        self._count = max(1, min(int(count), len(self._inputs)))
        self._done = threading.Condition()
        self._results: dict[int, tuple[bool, object]] = {}
        self._next = 0
        self._broken: str | None = None
        self._started = self._closed = self._read = False
        self._feeding = 0
        self._threads: list[threading.Thread] = []
        self.processes: list[subprocess.Popen] = []

    def __enter__(self):
        if self._started:
            raise RuntimeError("A pool of workers starts once.")
        self._started = True
        environment = {**os.environ, **{name: "1" for name in ONE_THREAD}}
        try:
            for number in range(self._count):
                # -X utf8: the worker's streams in UTF-8 even where an embedded Python's isolated mode ignores
                # PYTHONIOENCODING; what a native library prints in another codec is read with its bytes escaped
                process = subprocess.Popen(
                    [sys.executable, "-X", "utf8", __file__, str(self._root), self._module, self._name],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment,
                    text=True, encoding="utf-8", errors="backslashreplace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.processes.append(process)
                said = collections.deque(maxlen=_TAIL)
                listener = threading.Thread(target=self._said, args=(process, number, said), daemon=True,
                                            name=f"lf-worker-{number}-said")
                feeder = threading.Thread(target=self._feed, args=(process, listener, said), daemon=True,
                                          name=f"lf-worker-{number}")
                with self._done:
                    self._feeding += 1
                for thread in (listener, feeder):
                    thread.start()
                    self._threads.append(thread)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_exception):
        self.close()

    def __iter__(self):
        if not self._started or self._closed:
            raise RuntimeError("A pool of workers is read inside its with block.")
        if self._read:
            raise RuntimeError("A pool of workers is read once.")
        self._read = True
        return self._in_order()

    def _in_order(self):
        for index in range(len(self._inputs)):
            with self._done:
                while index not in self._results and self._broken is None and self._feeding and not self._closed:
                    self._done.wait()
                if index not in self._results:
                    raise WorkerFailed(self._broken or f"{self._name}({self._lines[index]}): no worker is left to "
                                                       "read it.")
                ok, value = self._results.pop(index)
            if not ok:
                raise WorkerFailed(f"{self._name}({self._lines[index]}) raised in its worker:\n{value}")
            yield value

    def close(self):
        """Stop every worker, whatever it holds, and its threads."""
        with self._done:
            self._closed = True
            self._done.notify_all()
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.wait()
        for thread in self._threads:
            thread.join()
        for process in self.processes:
            for stream in (process.stdin, process.stdout, process.stderr):
                try:
                    stream.close()
                except OSError:
                    pass

    def _break(self, why: str):
        with self._done:
            if not self._closed and self._broken is None:
                self._broken = why
            self._done.notify_all()

    def _feed(self, process, listener, said):
        """One worker's inputs, the next as soon as it answers the last; whatever stops it, the pool hears."""
        index = None
        try:
            while True:
                with self._done:
                    if self._closed or self._broken is not None or self._next >= len(self._inputs):
                        break
                    index, self._next = self._next, self._next + 1
                try:
                    process.stdin.write(self._lines[index] + "\n")
                    process.stdin.flush()
                    answer = process.stdout.readline()
                except OSError:
                    answer = ""
                if not answer:
                    code = process.wait()
                    listener.join(5)  # its last words, read to their end
                    tail = "".join(said).strip()
                    self._break(f"{self._name}({self._lines[index]}): its worker exited with {code}"
                                + (f", its last words:\n{tail}" if tail else "."))
                    break
                ok, value = json.loads(answer)
                with self._done:
                    self._results[index] = (bool(ok), value)
                    self._done.notify_all()
        except BaseException as error:
            held = f"{self._name}({self._lines[index]})" if index is not None else self._name
            self._break(f"{held}: its worker's answer could not be read: {error!r}")
        finally:
            with self._done:
                self._feeding -= 1
                self._done.notify_all()
            try:
                process.stdin.close()
            except OSError:
                pass

    def _said(self, process, number, said):
        """What a worker prints, to this module's log, its last lines kept for its failure."""
        try:
            for line in process.stderr:
                said.append(line)
                if line.strip():
                    _LOG.warning("%s worker %s: %s", self._name, number, line.rstrip())
        except BaseException as error:
            self._break(f"{self._name}: what worker {number} printed could not be read: {error!r}")
            if process.poll() is None:
                process.kill()  # a worker no one hears would block on its full pipe


def _serve(root: str, module: str, name: str):
    """A worker: ``module``'s ``name`` over each JSON line on stdin, a ``[ok, result or traceback]`` line back for each.
    What the function prints goes to stderr; stdout carries the answers alone."""
    answers = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    here = os.path.dirname(os.path.abspath(__file__))
    if sys.path and os.path.abspath(sys.path[0] or os.curdir) == here:
        sys.path.pop(0)  # the core's own folder, whose modules' names are no top-level module's
    sys.path.insert(0, root)
    parts = module.split(".")
    for depth in range(1, len(parts)):
        package = ".".join(parts[:depth])
        spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
        spec.submodule_search_locations = [os.path.join(root, *parts[:depth])]
        sys.modules[package] = importlib.util.module_from_spec(spec)
    function = getattr(importlib.import_module(module), name)
    for line in sys.stdin:
        try:
            answer = json.dumps([True, function(json.loads(line))])
        except Exception:
            answer = json.dumps([False, traceback.format_exc()])
        answers.write(answer + "\n")
        answers.flush()


if __name__ == "__main__":
    _serve(*sys.argv[1:4])
