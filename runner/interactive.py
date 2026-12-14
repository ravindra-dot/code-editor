"""Bridge Docker stdin/stdout to an interactive program on a Linux PTY."""

import json
import os
import pty
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

MAX_OUTPUT = 64 * 1024
MAX_HEADER = 448 * 1024
RUN_SECONDS = 90
CPP_EXTENSIONS = {".cpp", ".cc", ".cxx"}
PYTHON_PROJECT = """
import runpy
import sys
from pathlib import Path

entry = Path(sys.argv[1])
sys.argv = sys.argv[1:]
sys.path[:0] = [str(entry.parent), str(Path.cwd())]
runpy.run_path(str(entry), run_name="__main__")
"""


def write(data):
    os.write(1, data)


def read_header():
    header = bytearray()
    while len(header) <= MAX_HEADER:
        char = os.read(0, 1)
        if not char:
            raise ValueError("Missing program")
        if char == b"\n":
            return json.loads(header)
        header.extend(char)
    raise ValueError("Program is too large")


def prepare_sources(payload, language):
    if "files" in payload:
        root = Path("/work/project")
        root.mkdir()
        files = payload["files"]
        entry = payload["entry"]
        if not isinstance(files, dict) or entry not in files:
            raise ValueError("Invalid project")
        for name, content in files.items():
            if any(part in ("", ".", "..") for part in name.split("/")):
                raise ValueError("Invalid project path")
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as file:
                file.write(content)
        source = root / entry
        if language == "python":
            return root, [source]
        extensions = {".c"} if language == "c" else CPP_EXTENSIONS
        sources = [source]
        sources.extend(root / name for name in sorted(files)
                       if name != entry and Path(name).suffix.lower() in extensions)
        return root, sources

    code = payload["code"]
    if not isinstance(code, str):
        raise ValueError("Invalid program")
    extension = {"python": "py", "c": "c", "cpp": "cpp"}[language]
    root = Path("/work")
    source = root / f"main.{extension}"
    source.write_text(code, encoding="utf-8")
    return root, [source]


def main():
    payload = read_header()
    language = payload["language"]
    if language not in ("python", "c", "cpp"):
        raise ValueError("Invalid program")
    root, sources = prepare_sources(payload, language)
    os.chdir(root)
    if language != "python":
        compiler = "gcc" if language == "c" else "g++"
        program = "/work/program"
        try:
            result = subprocess.run(
                [compiler, "-x", "c" if language == "c" else "c++", *sources,
                 "-I", root, "-I/usr/include/eigen3", "-o", program],
                capture_output=True, timeout=10, check=False,
            )
        except subprocess.TimeoutExpired:
            write(b"Compilation timed out\r\n")
            return
        if result.returncode:
            write((result.stdout + result.stderr)[:MAX_OUTPUT])
            return
        argv = [program]
    elif "files" in payload:
        argv = ["python", "-I", "-B", "-u", "-c", PYTHON_PROJECT, str(sources[0])]
    else:
        argv = ["python", "-I", "-u", str(sources[0])]
    pid, master = pty.fork()
    if pid == 0:
        os.execvp(argv[0], argv)
    output_size = 0
    deadline = time.monotonic() + RUN_SECONDS
    child_done = False
    try:
        while True:
            if not child_done:
                child, _ = os.waitpid(pid, os.WNOHANG)
                child_done = bool(child)
            if child_done:
                # Drain the PTY before reporting completion.
                readable, _, _ = select.select([master], [], [], 0.1)
                if not readable:
                    break
            if time.monotonic() >= deadline:
                os.killpg(pid, signal.SIGKILL)
                write(b"\r\nExecution timed out\r\n")
                break
            readable, _, _ = select.select(([master] if child_done else [0, master]), [], [], 0.1)
            if 0 in readable:
                incoming = os.read(0, 4096)
                if incoming:
                    try:
                        os.write(master, incoming)
                    except OSError:
                        pass
            if master in readable:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                output_size += len(chunk)
                if output_size > MAX_OUTPUT:
                    os.killpg(pid, signal.SIGKILL)
                    write(b"\r\nOutput limit exceeded\r\n")
                    break
                write(chunk)
    finally:
        os.close(master)
        if not child_done:
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as error:
        write((str(error) + "\r\n").encode())
