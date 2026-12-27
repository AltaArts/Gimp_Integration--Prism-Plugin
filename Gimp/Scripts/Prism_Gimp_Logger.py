import datetime
import json
import os
import threading
from contextlib import contextmanager
from functools import lru_cache


PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_FILENAME = "Prism_Gimp_Log.log"
_threadLock = threading.RLock()


def getLogPath():
    return os.path.join(PLUGIN_ROOT, "Log", LOG_FILENAME)


def getBackupLogPath():
    name, extension = os.path.splitext(LOG_FILENAME)
    return os.path.join(PLUGIN_ROOT, "Log", f"{name}_old{extension}")


@lru_cache(maxsize=1)
def getLogMaxBytes():
    with open(os.path.join(PLUGIN_ROOT, "Prism_Gimp_Settings.json"), "r", encoding="utf-8") as handle:
        maxBytes = int(json.load(handle)["log_maxBytes"])
    if maxBytes <= 0:
        raise ValueError("'log_maxBytes' must be greater than zero.")
    return maxBytes


@contextmanager
def _logLock():
    # A separate, persistent lock file keeps the lock valid across log rotation.
    with _threadLock:
        os.makedirs(os.path.dirname(getLogPath()), exist_ok=True)
        fd = os.open(getLogPath() + ".lock", os.O_CREAT | os.O_RDWR, 0o666)
        try:
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
            os.lseek(fd, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == "nt":
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _appendLogText(text):
    data = text.encode("utf-8", errors="replace")
    with _logLock():
        path = getLogPath()
        try:
            currentSize = os.path.getsize(path)
        except FileNotFoundError:
            currentSize = 0
        if data and currentSize and currentSize + len(data) >= getLogMaxBytes():
            os.replace(path, getBackupLogPath())
        with open(path, "ab") as handle:
            handle.write(data)


def _formatLogLine(message, source_label, **fields):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    details = " ".join(f"{key}={value!r}" for key, value in fields.items())
    line = f"[{timestamp}] [{source_label}] {message}"
    if details:
        line = f"{line} | {details}"
    return f"{line}\n"


class _LogStream:
    def write(self, data):
        if not data:
            return 0
        text = str(data)
        _appendLogText(text)
        return len(text)

    def flush(self):
        return None


class _Logger:
    def __init__(self, source):
        self.source = source

    def debug(self, message, **fields):
        _appendLogText(_formatLogLine(message, self.source, **fields))
        
    def warning(self, message, **fields):
        _appendLogText(_formatLogLine(f"ERROR: {message}", self.source, **fields))

    def ensureLogFile(self):
        _appendLogText("")

    def getLogPath(self):
        return getLogPath()

    def getBackupLogPath(self):
        return getBackupLogPath()

    def getLogMaxBytes(self):
        return getLogMaxBytes()

    def getStream(self):
        return _LogStream()


def getLogger(source):
    """Return a logger for a component name."""
    return _Logger(source)
