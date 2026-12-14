# CodeSphere

[![Tests](https://github.com/ravindra-dot/code-editor/actions/workflows/tests.yml/badge.svg)](https://github.com/ravindra-dot/code-editor/actions/workflows/tests.yml)

**A browser-based code editor for Python, C, and C++, with interactive program input and a separate HTML/CSS/JavaScript preview.**

CodeSphere is set up to run locally. Flask serves the pages, Monaco powers the code editor, and xterm.js provides interactive input and output. Each Python, C, or C++ run starts a short-lived Docker container.

## Features

| Feature | What it does |
| --- | --- |
| Python, C, and C++ editor | Syntax highlighting, suggestions, snippets, language selection, local drafts, and a theme toggle. |
| Folder workspace | Open a local folder, edit its files in tabs, and run a project from a selected entry file. |
| Interactive runs | Stream output, type input into a running program, and stop it from the browser. |
| Web preview | Edit HTML, CSS, and JavaScript in a separate page with a sandboxed iframe preview. |
| Accounts and history | Save code and revisit recent activity with local SQLite storage. |
| Restricted execution | Run each submitted program in a fresh Linux container with resource and time limits. |

The runner image includes Python, GCC, G++, NumPy, pandas, Matplotlib, Pillow, SymPy, Eigen, and nlohmann/json. Programs cannot install packages or use the network. Generated images and other files are not returned to the browser; the execution API returns text output.

## Quick start

**Requirements:** Python, Docker Desktop or Docker Engine, and a browser. On Windows, Docker Desktop must use Linux containers. The host does not need GCC or G++.

From the repository root:

```powershell
docker build --pull -t codesphere-runner:latest ./runner
python -m pip install -r requirements.txt
python backend/app.py
```

Open <http://127.0.0.1:5500>. Docker must be running when you execute Python, C, or C++ programs. The HTML/CSS/JavaScript preview works without Docker. Frontend assets load from CDNs, so the browser needs an internet connection for the editor libraries and styling.

The app creates `data/codesphere.sqlite3` and a local Flask secret under the ignored `data/` directory. Set `CODESPHERE_DB_PATH` to use another local database path. Do not commit either file.

## Use the editors

1. Visit `/editor` and choose Python, C, or C++. Write a program and select **Run Code**. Type in the terminal when your program asks for input.
2. For a project, select **Open Folder**. Open files from the sidebar, choose the entry file under **Run from**, and select **Run Code**. A project can contain up to 40 supported text files totaling 64 KiB. Folder edits live in the current tab. Use **Download file** to keep an edited copy.
3. Visit `/html-editor` for the HTML/CSS/JavaScript preview. Its iframe uses `sandbox="allow-scripts"`.
4. Create an account to save individual Python, C, or C++ snippets and see recent activity. You can edit and run code without signing in.

If execution returns **503**, start Docker Desktop and build the `codesphere-runner:latest` image with the command above.

## Project layout

```text
backend/             Flask routes, SQLite, and Docker session management
frontend/
  templates/         Jinja pages for the editors, accounts, and saved snippets
  static/            Browser JavaScript and images
runner/              Dockerfile and in-container execution code
tests/               Unit tests and Docker smoke tests
requirements.txt     Python dependencies for the Flask app
```

- [`backend/app.py`](backend/app.py) provides authentication, save, execution, and terminal routes.
- [`backend/database.py`](backend/database.py) stores accounts, recent activity, and saved snippets in SQLite.
- [`backend/run_code.py`](backend/run_code.py) and [`backend/interactive.py`](backend/interactive.py) start and manage restricted containers.
- [`frontend/`](frontend/) contains the Jinja pages and browser scripts.
- [`runner/`](runner/) contains the Docker image and in-container execution code.

The runner uses a read-only image filesystem, a non-root user, no network or host mounts, dropped capabilities, temporary working directories, and limits on CPU, memory, processes, output, and time.

## Tests

Run the host-side suite:

```powershell
python -B -m unittest discover -s tests -v
```

With the runner image built and Docker running, exercise Python, C, C++, and interactive input:

```powershell
python -B tests/docker_smoke.py
python -B tests/interactive_smoke.py
```

`python -B tests/live_integration.py` checks signup, login, execution, profile, projects, and saved history using a disposable SQLite database.

Hosting the full application requires a machine that can run Flask and Linux Docker containers and retain the SQLite database. The quick-start command runs Flask's local development server.

## Contributing

Bug reports and focused improvements are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Please report security issues using the instructions in [SECURITY.md](SECURITY.md).

## License

CodeSphere is available under the [MIT License](LICENSE).
