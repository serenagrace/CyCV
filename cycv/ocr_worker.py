"""Isolated OCR process and bounded local transport."""

import ctypes
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading

import cv2
import numpy

MAX_FRAME = 16 * 1024 * 1024
MAX_REPLY = 2 * 1024 * 1024


class OCRUnavailable(RuntimeError):
    """The isolated OCR process could not complete a request."""


def _read(sock, size):
    chunks = []
    while size:
        chunk = sock.recv(size)
        if not chunk:
            raise RuntimeError("OCR worker disconnected.")
        chunks.append(chunk)
        size -= len(chunk)
    return b"".join(chunks)


def _receive(sock, limit):
    size = struct.unpack("!I", _read(sock, 4))[0]
    if size > limit:
        raise RuntimeError("OCR worker message is too large.")
    return _read(sock, size)


def _send(sock, data, limit):
    if len(data) > limit:
        raise RuntimeError("OCR worker message is too large.")
    sock.sendall(struct.pack("!I", len(data)) + data)


class OCRWorker:
    def __init__(self, command=None):
        self.command = command or [sys.executable, "-m", "cycv.ocr_worker"]
        self._lock = threading.Lock()
        self._socket = None
        self._process = None
        self._closed = False
        self._ready = False
        self._close_done = threading.Event()
        self._close_error = None

    def start(self):
        with self._lock:
            if self._closed:
                raise RuntimeError("OCR worker is closed.")
            if self._process is None:
                parent, child = socket.socketpair()
                try:
                    self._process = subprocess.Popen(
                        [*self.command, str(child.fileno()), str(os.getpid())],
                        pass_fds=(child.fileno(),),
                        stdin=subprocess.DEVNULL,
                    )
                except BaseException:
                    parent.close()
                    child.close()
                    raise
                child.close()
                parent.settimeout(120)
                self._socket = parent
            sock = self._socket
            ready = self._ready
        if not ready:
            response = json.loads(_receive(sock, MAX_REPLY))
            if not response.get("ready"):
                raise RuntimeError(response.get("error", "OCR worker failed to start."))
            with self._lock:
                if self._closed:
                    raise RuntimeError("OCR worker is closed.")
                self._ready = True
        return self

    def recognize(self, gray):
        try:
            self.start()
            ok, image = cv2.imencode(".png", gray)
            if not ok:
                raise RuntimeError("Could not encode OCR image.")
            sock = self._socket
            _send(sock, image.tobytes(), MAX_FRAME)
            response = json.loads(_receive(sock, MAX_REPLY))
            if not isinstance(response, dict) or (
                "error" not in response and not isinstance(response.get("text"), str)
            ):
                raise RuntimeError("Invalid OCR worker response.")
        except (OSError, RuntimeError, ValueError) as error:
            raise OCRUnavailable("The OCR worker is unavailable.") from error
        if "error" in response:
            raise RuntimeError(response["error"])
        return response["text"]

    def close(self):
        with self._lock:
            first = not self._closed
            if first:
                self._closed = True
                sock, process = self._socket, self._process
        if not first:
            self._close_done.wait()
            if self._close_error is not None:
                raise RuntimeError("OCR worker cleanup failed.") from self._close_error
            return
        try:
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                sock.close()
            if process is not None:
                if process.poll() is None:
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        try:
                            process.kill()
                        except ProcessLookupError:
                            pass
                        process.wait(timeout=5)
                else:
                    process.wait(timeout=5)
        except BaseException as error:
            self._close_error = error
            raise
        finally:
            self._close_done.set()


def _parent_death_signal(parent):
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Could not set OCR parent-death signal.")
    if os.getppid() != parent:
        raise RuntimeError("OCR supervisor exited.")


def main():
    sock = socket.socket(fileno=int(sys.argv[1]))
    _parent_death_signal(int(sys.argv[2]))
    try:
        try:
            from cycv.cv import _recognize_engine, build_ocr

            engine = build_ocr()
        except Exception as error:
            _send(
                sock,
                json.dumps(
                    {"ready": False, "error": str(error) or type(error).__name__}
                ).encode(),
                MAX_REPLY,
            )
            return
        _send(sock, b'{"ready":true}', MAX_REPLY)
        while True:
            data = _receive(sock, MAX_FRAME)
            try:
                gray = cv2.imdecode(
                    numpy.frombuffer(data, dtype=numpy.uint8), cv2.IMREAD_GRAYSCALE
                )
                if gray is None:
                    raise ValueError("Invalid OCR image.")
                result = {"text": _recognize_engine(engine, gray)}
            except Exception as error:
                result = {"error": str(error) or type(error).__name__}
            _send(sock, json.dumps(result).encode(), MAX_REPLY)
    except (OSError, RuntimeError):
        pass
    finally:
        sock.close()


if __name__ == "__main__":
    main()
