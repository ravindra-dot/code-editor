"""Short-lived Docker terminal sessions for the editor."""

import codecs
import json
import re
import subprocess
import threading
import time
import uuid

from run_code import MAX_CODE_BYTES, docker_command, validate_source, _remove_container

MAX_OUTPUT = 64 * 1024
MAX_INPUT = 16 * 1024
MAX_DURATION = 105
MAX_PROJECT_REQUEST = 448 * 1024
MAX_PROJECT_FILES = 40
ENTRY_EXTENSIONS = {"python": (".py",), "c": (".c",), "cpp": (".cpp", ".cc", ".cxx")}
FILE_EXTENSIONS = (".py", ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".hxx",
                   ".inl", ".txt", ".json", ".csv", ".md")
PATH_COMPONENT = re.compile(r"[A-Za-z0-9_ -][A-Za-z0-9_. -]*")
sessions = {}
sessions_lock = threading.Lock()


def validate_project(entry, files):
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_PROJECT_FILES:
        raise ValueError("A project must contain 1 to 40 supported text files")
    if not isinstance(entry, str) or entry not in files:
        raise ValueError("Choose a project entry file")
    language = next((name for name, extensions in ENTRY_EXTENSIONS.items()
                     if entry.lower().endswith(extensions)), None)
    if language is None:
        raise ValueError("The entry file must be Python, C, or C++ source")

    size = 0
    paths = set()
    for path, content in files.items():
        if (not isinstance(path, str) or len(path) > 240
                or not path.lower().endswith(FILE_EXTENSIONS)
                or not all(PATH_COMPONENT.fullmatch(part) for part in path.split("/"))):
            raise ValueError("Project paths must be relative and use supported filenames")
        if not isinstance(content, str) or "\x00" in content:
            raise ValueError("Project files must be text")
        try:
            size += len(content.encode("utf-8"))
        except UnicodeEncodeError as error:
            raise ValueError("Project files must contain valid UTF-8 text") from error
        if size > MAX_CODE_BYTES:
            raise ValueError("Project files may total at most 64 KiB")
        paths.add(path)
    for path in paths:
        while "/" in path:
            path = path.rsplit("/", 1)[0]
            if path in paths:
                raise ValueError("A project file cannot also be a folder")
    return language


class TerminalSession:
    def __init__(self, owner, payload):
        self.id = uuid.uuid4().hex
        self.owner = owner
        self.container_name = f"codesphere-terminal-{self.id}"
        self.output = bytearray()
        self.lock = threading.Lock()
        self.input_lock = threading.Lock()
        self.done = False
        self.stopped = False
        self.created = time.monotonic()
        self.process = subprocess.Popen(
            docker_command(self.container_name, interactive=True),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0,
        )
        try:
            header = memoryview(json.dumps(payload).encode() + b"\n")
            while header:
                header = header[self.process.stdin.write(header):]
        except OSError:
            pass
        threading.Thread(target=self._run, daemon=True).start()

    def _append(self, chunk):
        with self.lock:
            remaining = MAX_OUTPUT - len(self.output)
            self.output.extend(chunk[:remaining])
            exceeded = len(chunk) > remaining
        if exceeded:
            self.stop("\r\nOutput limit exceeded\r\n")

    def _drain(self, stream):
        while chunk := stream.read(4096):
            self._append(chunk)

    def _run(self):
        readers = [
            threading.Thread(target=self._drain, args=(self.process.stdout,), daemon=True),
            threading.Thread(target=self._drain, args=(self.process.stderr,), daemon=True),
        ]
        for reader in readers:
            reader.start()
        try:
            self.process.wait(timeout=MAX_DURATION)
        except subprocess.TimeoutExpired:
            self.stop("\r\nExecution timed out\r\n")
        for reader in readers:
            reader.join(timeout=2)
        with self.lock:
            self.done = True
        try:
            self.process.stdin.close()
            self.process.stdout.close()
            self.process.stderr.close()
        except OSError:
            pass

    def send(self, data):
        if not isinstance(data, str) or len(data.encode("utf-8")) > MAX_INPUT:
            raise ValueError("Input must be text up to 16 KiB")
        with self.input_lock:
            if self.done or self.stopped:
                raise ValueError("Program has finished")
            try:
                self.process.stdin.write(data.encode("utf-8"))
            except OSError as error:
                raise ValueError("Program has finished") from error

    def stop(self, message="\r\nStopped\r\n"):
        with self.lock:
            if self.stopped or self.done:
                return
            self.stopped = True
            remaining = MAX_OUTPUT - len(self.output)
            self.output.extend(message.encode()[:remaining])
        self.process.kill()
        _remove_container(self.container_name)

    def snapshot(self, offset):
        with self.lock:
            if offset < 0 or offset > len(self.output):
                raise ValueError("Invalid output offset")
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            output = decoder.decode(bytes(self.output[offset:]), final=self.done)
            pending = len(decoder.getstate()[0])
            return {
                "output": output,
                "offset": len(self.output) - pending,
                "done": self.done,
            }


def create_session(owner, language=None, code=None, *, entry=None, files=None):
    if entry is not None or files is not None:
        language = validate_project(entry, files)
        payload = {"language": language, "entry": entry, "files": files}
    else:
        validate_source(language, code)
        payload = {"language": language, "code": code}
    with sessions_lock:
        expired = [key for key, item in sessions.items() if item.done and time.monotonic() - item.created > 300]
        for key in expired:
            del sessions[key]
        active = sum(not item.done for item in sessions.values())
        if active >= 8:
            raise ValueError("Too many programs are running")
        if sum(not item.done and item.owner == owner for item in sessions.values()) >= 2:
            raise ValueError("Too many programs are running in this browser")
        item = TerminalSession(owner, payload)
        sessions[item.id] = item
        return item


def get_session(session_id, owner):
    with sessions_lock:
        item = sessions.get(session_id)
    if item is None or item.owner != owner:
        return None
    return item
