import select
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy
import pytest

from cycv.ocr_worker import OCRWorker

FAKE_WORKER = """
import json, socket, struct, sys
s = socket.socket(fileno=int(sys.argv[1]))
def send(value):
    data = json.dumps(value).encode()
    s.sendall(struct.pack('!I', len(data)) + data)
def read(size):
    result = b''
    while len(result) < size:
        part = s.recv(size - len(result))
        if not part:
            return b''
        result += part
    return result
send({'ready': True})
while header := read(4):
    data = read(struct.unpack('!I', header)[0])
    if not data:
        break
    send({'text': 'recognized'})
"""


def test_ocr_process_can_be_closed_and_restarted_without_native_runtime():
    worker = OCRWorker([sys.executable, "-c", FAKE_WORKER])
    try:
        assert worker.recognize(numpy.zeros((8, 8), dtype=numpy.uint8)) == "recognized"
        process = worker._process
        assert process.poll() is None
    finally:
        worker.close()
    assert process.poll() is not None
    with pytest.raises(RuntimeError, match="closed"):
        worker.start()
    replacement = OCRWorker([sys.executable, "-c", FAKE_WORKER])
    try:
        assert (
            replacement.recognize(numpy.zeros((8, 8), dtype=numpy.uint8))
            == "recognized"
        )
        assert replacement._process.pid != process.pid
    finally:
        replacement.close()


def test_ocr_close_interrupts_initialization():
    worker = OCRWorker([sys.executable, "-c", "import time; time.sleep(60)"])
    errors = []

    def start():
        try:
            worker.start()
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=start)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while worker._process is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert worker._process is not None
        process = worker._process
        worker.close()
        thread.join(5)
        assert not thread.is_alive()
        assert errors
        assert process.poll() is not None
    finally:
        worker.close()
        thread.join(5)


def test_ocr_child_exits_if_its_supervisor_dies():
    child_code = """
import os, sys, time
from cycv.ocr_worker import _parent_death_signal
_parent_death_signal(int(sys.argv[1]))
print(os.getpid(), flush=True)
time.sleep(60)
"""
    parent_code = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, '-c', sys.argv[1], str(os.getpid())], stdout=subprocess.PIPE, text=True)
print(child.stdout.readline().strip(), flush=True)
time.sleep(60)
"""
    supervisor = subprocess.Popen(
        [sys.executable, "-c", parent_code, child_code],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert select.select([supervisor.stdout], [], [], 10)[0]
        child_pid = int(supervisor.stdout.readline())
        assert Path(f"/proc/{child_pid}").exists()
        supervisor.terminate()
        supervisor.wait(timeout=5)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                state = Path(f"/proc/{child_pid}/stat").read_text().split(") ", 1)[1][0]
            except FileNotFoundError:
                break
            if state == "Z":
                break
            time.sleep(0.05)
        else:
            pytest.fail("OCR child survived its supervisor.")
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait(timeout=5)
        supervisor.stdout.close()
