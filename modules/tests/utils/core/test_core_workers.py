"""The core's worker processes: one function over many inputs, run beside the caller, its results in input order.

The functions they run live in a package written to a temporary folder whose top ``__init__`` refuses to run, as a
node pack's would load ComfyUI: a worker imports the function's own module alone."""
from __future__ import annotations

import importlib.util
import logging
import os
import sys
import time
from pathlib import Path

import pytest

from modules.utils.core import workers

JOBS = '''
import os
import sys
import time


def square(value):
    return value * value


def who(_value):
    return {"pid": os.getpid(), "threads": os.environ.get("OMP_NUM_THREADS"), "loaded": sorted(sys.modules)}


def refuse(value):
    if value == 2:
        raise ValueError(f"no {value}")
    return value


def vanish(value):
    if value == 1:
        os._exit(7)
    return value


def mark(value):
    folder, index = value
    with open(os.path.join(folder, str(index)), "w") as made:
        made.write("read")
    return index


def chatter(value):
    print("said on stdout")
    os.write(1, b"said on the stdout handle\\n")
    sys.stderr.write("said on stderr\\n")
    return value


def linger(value):
    time.sleep(60)
    return value


def garble(value):
    os.write(2, b"caf\\xe9 in no codec's bytes\\n" + b"x" * 70000 + b"\\n")
    return value
'''


@pytest.fixture(scope="module")
def jobs(tmp_path_factory):
    """The jobs module, loaded here by its file alone; its package's __init__ refuses to run, as a worker must never
    run it."""
    root = tmp_path_factory.mktemp("pack")
    folder = root / "pack" / "inner"
    folder.mkdir(parents=True)
    (root / "pack" / "__init__.py").write_text("raise ImportError('a package __init__ ran')\n", encoding="utf-8")
    (folder / "__init__.py").write_text("raise ImportError('a package __init__ ran')\n", encoding="utf-8")
    (folder / "jobs.py").write_text(JOBS, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("loaded_jobs", folder / "jobs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_results_come_in_input_order_from_processes_of_their_own(jobs):
    with workers.Workers(jobs.square, range(12), count=3) as running:
        assert list(running) == [value * value for value in range(12)]
    with workers.Workers(jobs.who, range(6), count=3) as running:
        seen = list(running)
    pids = {each["pid"] for each in seen}
    assert os.getpid() not in pids and len(pids) > 1, "beside the caller, more than one"
    assert all(each["threads"] == "1" for each in seen), "each worker's numeric libraries run one thread"
    loaded = seen[0]["loaded"]
    assert "pack.inner.jobs" in loaded and "loaded_jobs" not in loaded


def test_no_more_workers_start_than_inputs(jobs):
    with workers.Workers(jobs.who, [0], count=4) as running:
        assert len(running.processes) == 1
        list(running)


def test_workers_read_as_soon_as_they_start_before_any_result_is_asked(jobs, tmp_path):
    """The point of them: the caller works on (Whisper hears) while they read."""
    with workers.Workers(jobs.mark, [[str(tmp_path), index] for index in range(4)], count=2) as running:
        deadline = time.monotonic() + 60
        while len(list(tmp_path.iterdir())) < 4 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert sorted(path.name for path in tmp_path.iterdir()) == ["0", "1", "2", "3"]
        assert list(running) == [0, 1, 2, 3]


def test_a_failed_call_raises_at_its_input_with_the_workers_traceback(jobs):
    with workers.Workers(jobs.refuse, range(4), count=2) as running:
        results = iter(running)
        assert [next(results), next(results)] == [0, 1]
        with pytest.raises(workers.WorkerFailed, match=r"(?s)refuse\(2\).*ValueError: no 2"):
            next(results)


def test_a_worker_that_dies_is_named_and_never_waited_on_forever(jobs):
    with workers.Workers(jobs.vanish, range(3), count=1) as running:
        with pytest.raises(workers.WorkerFailed, match=r"vanish\(1\).*exited with 7"):
            list(running)


def test_leaving_early_stops_every_worker(jobs):
    with pytest.raises(KeyboardInterrupt):
        with workers.Workers(jobs.linger, range(4), count=2) as running:
            processes = list(running.processes)
            raise KeyboardInterrupt  # ComfyUI's interrupt, as a BaseException
    assert all(process.poll() is not None for process in processes)


def test_what_a_worker_says_never_breaks_its_results_and_reaches_the_log(jobs, caplog):
    with caplog.at_level(logging.WARNING, logger=workers.__name__):
        with workers.Workers(jobs.chatter, range(3), count=1) as running:
            assert list(running) == [0, 1, 2]
    said = caplog.text
    assert "said on stdout" in said and "said on the stdout handle" in said and "said on stderr" in said


def drained(running, seconds=60):
    """``running``'s results, or a failure when they have not all come in ``seconds``: a hung pool fails its test."""
    import threading

    got = {}
    reader = threading.Thread(target=lambda: got.update(results=list(running)), daemon=True)
    reader.start()
    reader.join(seconds)
    assert "results" in got, "the pool hung"
    return got["results"]


def test_a_worker_saying_bytes_no_codec_reads_never_hangs_the_pool(jobs, caplog):
    """The review of 14 December 2026: a byte strict UTF-8 refuses on a worker's stderr ended the thread draining it,
    the worker then blocked on a full pipe and the caller waited for good."""
    with caplog.at_level(logging.WARNING, logger=workers.__name__):
        with workers.Workers(jobs.garble, range(3), count=1) as running:
            assert drained(running) == [0, 1, 2]
    assert "caf" in caplog.text


def test_a_pool_is_read_once_inside_its_with_block(jobs):
    pool = workers.Workers(jobs.square, range(2), count=1)
    with pytest.raises(RuntimeError, match="inside its with block"):
        list(pool)
    with pool as running:
        assert list(running) == [0, 1]
        with pytest.raises(RuntimeError, match="read once"):
            list(running)
    with pytest.raises(RuntimeError, match="inside its with block"):
        list(pool)


@pytest.mark.parametrize("function, refusal", [
    (lambda value: value, "module-level function"),
    (len, "module-level function"),
])
def test_only_a_module_level_function_is_run(function, refusal):
    with pytest.raises(ValueError, match=refusal):
        workers.Workers(function, [1], count=1)


def test_an_input_that_is_no_json_is_refused_before_any_worker_starts(jobs):
    with pytest.raises(TypeError, match="JSON"):
        workers.Workers(jobs.square, [object()], count=1)
