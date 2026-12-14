function createFolderWorkspace(editor) {
    const byId = id => document.getElementById(id);
    const picker = byId("folder-input");
    const openButton = byId("open-folder");
    const closeButton = byId("close-folder");
    const folderStatus = byId("folder-status");
    const tree = byId("project-tree");
    const tabs = byId("file-tabs");
    const entry = byId("project-entry");
    const download = byId("download-file");
    const singleModel = editor.getModel();
    const maxBytes = 64 * 1024;
    const encoder = new TextEncoder();
    let singleView;
    let project;

    function drawTree() {
        const root = document.createElement("ul");
        const directories = new Map([["", root]]);
        for (const path of project.files.keys()) {
            const parts = path.split("/");
            const filename = parts.pop();
            let parent = "";
            for (const part of parts) {
                const next = parent ? `${parent}/${part}` : part;
                if (!directories.has(next)) {
                    const item = document.createElement("li");
                    const details = document.createElement("details");
                    const summary = document.createElement("summary");
                    const list = document.createElement("ul");
                    summary.textContent = part;
                    details.open = true;
                    details.append(summary, list);
                    item.append(details);
                    directories.get(parent).append(item);
                    directories.set(next, list);
                }
                parent = next;
            }
            const item = document.createElement("li");
            item.append(fileButton(path, filename));
            directories.get(parent).append(item);
        }
        tree.replaceChildren(root);
    }

    function fileButton(path, filename) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = filename;
        button.title = path;
        button.dataset.path = path;
        button.addEventListener("click", () => openFile(path));
        return button;
    }

    function openFile(path) {
        if (project.active === path) return;
        if (project.active) project.files.get(project.active).view = editor.saveViewState();
        const file = project.files.get(path);
        if (!file.model) {
            const extension = path.split(".").pop().toLowerCase();
            const languages = {
                py: "python", c: "cpp", cpp: "cpp", cc: "cpp", cxx: "cpp",
                h: "cpp", hpp: "cpp", hh: "cpp", hxx: "cpp", inl: "cpp",
                json: "json", md: "markdown"
            };
            file.model = monaco.editor.createModel(file.content, languages[extension] || "plaintext");
            file.original = file.model.getValue();
            const tab = fileButton(path, path.split("/").pop());
            tab.className = "px-3 py-2";
            tab.setAttribute("aria-label", path);
            tabs.append(tab);
        }
        project.active = path;
        editor.setModel(file.model);
        if (file.view) editor.restoreViewState(file.view);
        for (const button of document.querySelectorAll("#project-tree button, #file-tabs button")) {
            button.setAttribute("aria-current", String(button.dataset.path === path));
        }
    }

    function hasEdits() {
        return project && Array.from(project.files.values()).some(file =>
            file.model && file.model.getValue() !== file.original);
    }

    function confirmClose() {
        return !hasEdits() || window.confirm("Close this folder and discard its in-browser edits?");
    }

    function showControls() {
        byId("folder-name").textContent = project ? project.name : "Single file";
        for (const element of [byId("entry-control"), tabs, closeButton, download]) {
            element.hidden = !project;
        }
        byId("language-select").hidden = Boolean(project);
        byId("save-button").hidden = Boolean(project);
        byId("editor-status").textContent = project
            ? "Edits are held in this tab. Download an edited file to keep a copy."
            : "Run without an account. Log in to save code.";
    }

    function closeFolder() {
        if (!project) return;
        const previous = project;
        project = null;
        editor.setModel(singleModel);
        if (singleView) editor.restoreViewState(singleView);
        for (const file of previous.files.values()) file.model?.dispose();
        tabs.replaceChildren();
        tree.replaceChildren();
        entry.replaceChildren();
        folderStatus.textContent = "";
        showControls();
    }

    closeButton.addEventListener("click", () => {
        if (confirmClose()) closeFolder();
    });
    openButton.addEventListener("click", () => picker.click());
    openButton.disabled = false;
    picker.addEventListener("change", async () => {
        const picked = Array.from(picker.files);
        picker.value = "";
        if (!picked.length || !confirmClose()) return;

        openButton.disabled = true;
        closeButton.disabled = true;
        folderStatus.textContent = "Opening folder…";
        try {
            const name = picked[0].webkitRelativePath.split("/")[0];
            const candidates = [];
            for (const file of picked) {
                const parts = file.webkitRelativePath.split("/").slice(1);
                const path = parts.join("/");
                if (!/\.(py|c|cpp|cc|cxx|h|hpp|hh|hxx|inl|txt|json|csv|md)$/i.test(path)
                    || parts.some(part => part.startsWith("."))) continue;
                if (path.length > 240 || parts.some(part => !/^[A-Za-z0-9_ -][A-Za-z0-9_. -]*$/.test(part))) {
                    throw new Error(`Unsupported filename: ${path}`);
                }
                candidates.push({ path, file });
            }
            if (candidates.length > 40 ||
                candidates.reduce((total, candidate) => total + candidate.file.size, 0) > maxBytes) {
                throw new Error("A folder can contain up to 40 supported files totaling 64 KiB.");
            }
            candidates.sort((first, second) => first.path.localeCompare(second.path));
            const entries = candidates.map(candidate => candidate.path).filter(path => /\.(py|c|cpp|cc|cxx)$/i.test(path));
            if (!entries.length) throw new Error("Choose a folder containing a Python, C, or C++ source file.");
            const decoder = new TextDecoder("utf-8", { fatal: true });
            const files = new Map(await Promise.all(candidates.map(async ({ path, file }) => {
                const content = decoder.decode(await file.arrayBuffer());
                if (content.includes("\0")) throw new Error(`Expected a text file: ${path}`);
                return [path, { content }];
            })));
            closeFolder();
            singleView = editor.saveViewState();
            project = { name, files, active: null };
            entry.replaceChildren(...entries.map(path => new Option(path, path)));
            entry.value = entries.find(path => /^main\./i.test(path)) || entries[0];
            drawTree();
            showControls();
            openFile(entry.value);
            folderStatus.textContent = picked.length === candidates.length ? ""
                : "Hidden files and unsupported file types were skipped.";
        } catch (error) {
            folderStatus.textContent = error.message;
        } finally {
            openButton.disabled = false;
            closeButton.disabled = false;
        }
    });

    download.addEventListener("click", () => {
        const blob = new Blob([editor.getValue()], { type: "text/plain;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = project.active.split("/").pop();
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
    });

    window.addEventListener("beforeunload", event => {
        if (hasEdits()) {
            event.preventDefault();
            event.returnValue = "";
        }
    });

    return {
        projectPayload() {
            if (!project) return null;
            const files = Object.fromEntries(Array.from(project.files, ([path, file]) =>
                [path, file.model ? file.model.getValue() : file.content]));
            const size = Object.values(files).reduce((total, content) => total + encoder.encode(content).length, 0);
            if (size > maxBytes) throw new Error("Project files may total at most 64 KiB.");
            return { entry: entry.value, files };
        },
        isSingleFile() {
            return editor.getModel() === singleModel;
        }
    };
}
