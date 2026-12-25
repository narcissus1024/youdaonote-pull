(function () {
    "use strict";

    const params = new URLSearchParams(window.location.search);
    const token = params.get("token") || sessionStorage.getItem("ynote_token") || "";
    if (token) {
        sessionStorage.setItem("ynote_token", token);
    }

    const STATUS_LABELS = {
        added: "新增",
        updated: "更新",
        skipped: "跳过",
        failed: "失败",
    };

    const state = {
        info: null,
        tree: null,
        flatNotes: [],
        mode: "single",
        selectedNote: null,
        expanded: new Set(),
        exportRunning: false,
        jobId: null,
        pollTimer: null,
        lastPayload: null,
        currentJob: null,
        lastOutput: "",
    };

    const noteCountCache = new WeakMap();
    let toastTimer = null;

    function $(id) {
        return document.getElementById(id);
    }

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) {
            node.className = className;
        }
        if (text !== undefined && text !== null) {
            node.textContent = text;
        }
        return node;
    }

    function clear(node) {
        while (node.firstChild) {
            node.removeChild(node.firstChild);
        }
    }

    function apiError(message, status) {
        const err = new Error(message);
        err.status = status || 0;
        return err;
    }

    async function api(path, options) {
        const opts = options || {};
        const fetchOptions = {
            method: opts.method || "GET",
            headers: { "X-App-Token": token },
        };
        if (opts.body !== undefined) {
            fetchOptions.headers["Content-Type"] = "application/json";
            fetchOptions.body = JSON.stringify(opts.body);
        }
        let response;
        try {
            response = await fetch(path, fetchOptions);
        } catch (err) {
            throw apiError("无法连接本地服务，请确认应用仍在运行", 0);
        }
        let data = {};
        try {
            data = await response.json();
        } catch (err) {
            data = {};
        }
        if (!response.ok) {
            throw apiError(data.error || `请求失败（${response.status}）`, response.status);
        }
        return data;
    }

    function showToast(message, kind) {
        const toast = $("toast");
        toast.textContent = message;
        toast.className = "toast" + (kind === "success" ? " toast-success" : kind === "error" ? " toast-error" : "");
        if (toastTimer) {
            clearTimeout(toastTimer);
        }
        toastTimer = setTimeout(() => {
            toast.classList.add("hidden");
        }, 3200);
    }

    function setBusy(button, busy, busyText) {
        if (!button.dataset.label) {
            button.dataset.label = button.textContent;
        }
        button.disabled = busy;
        button.textContent = busy ? busyText || "处理中..." : button.dataset.label;
    }

    function openModal(id) {
        $(id).classList.remove("hidden");
    }

    function closeModal(id) {
        $(id).classList.add("hidden");
    }

    function setLoginError(message) {
        $("login-error").textContent = message || "";
    }

    function renderLoginState(info) {
        const platform = info.platform || (state.info && state.info.platform) || "";
        $("btn-reveal").textContent =
            platform === "windows" ? "在资源管理器中显示" : "在 Finder 中显示";
        const badge = $("login-badge");
        clear(badge);
        badge.appendChild(el("i", "dot"));
        badge.appendChild(document.createTextNode(info.logged_in ? "已登录" : "未登录"));
        badge.className = "badge " + (info.logged_in ? "badge-success" : "badge-warning");

        $("login-panel").classList.toggle("hidden", !!info.logged_in);
        if (info.logged_in) {
            setLoginError("");
        } else {
            const error = info.login_error || "";
            setLoginError(error === "尚未配置 Cookie" ? "" : error);
        }

        const config = (state.info && state.info.config) || {};
        if (document.activeElement !== $("output-dir")) {
            $("output-dir").value = config.local_dir || "";
        }
    }

    function flattenNotes(nodes) {
        const out = [];
        for (const node of nodes || []) {
            if (node.dir) {
                out.push(...flattenNotes(node.children));
            } else {
                out.push(node);
            }
        }
        return out;
    }

    function countNotes(node) {
        if (!node.dir) {
            return 1;
        }
        if (noteCountCache.has(node)) {
            return noteCountCache.get(node);
        }
        let count = 0;
        for (const child of node.children || []) {
            count += countNotes(child);
        }
        noteCountCache.set(node, count);
        return count;
    }

    function renderTree() {
        const container = $("note-list");
        clear(container);
        if (!state.info || !state.info.logged_in) {
            container.appendChild(el("div", "empty muted", "登录后加载笔记目录"));
            return;
        }
        if (!state.tree) {
            container.appendChild(el("div", "empty muted", "暂无目录数据"));
            return;
        }

        const query = $("note-search").value.trim().toLowerCase();
        if (query) {
            const matches = state.flatNotes.filter((note) => {
                return (
                    (note.path || "").toLowerCase().includes(query) ||
                    (note.name || "").toLowerCase().includes(query)
                );
            });
            if (!matches.length) {
                container.appendChild(el("div", "empty muted", "没有匹配的笔记"));
                return;
            }
            container.appendChild(el("div", "search-summary", `找到 ${matches.length} 篇笔记`));
            for (const note of matches) {
                container.appendChild(createNoteRow(note, true));
            }
            return;
        }

        const children = state.tree.children || [];
        if (!children.length) {
            container.appendChild(el("div", "empty muted", "没有找到笔记"));
            return;
        }
        for (const node of children) {
            container.appendChild(createTreeNode(node));
        }
    }

    function createTreeNode(node) {
        if (!node.dir) {
            return createNoteRow(node, false);
        }
        const wrapper = el("div", "tree-folder");
        const row = el("button", "tree-row folder-row");
        row.type = "button";
        const expanded = state.expanded.has(node.id);
        row.appendChild(el("span", "twisty", expanded ? "▾" : "▸"));
        row.appendChild(el("span", "folder-name", node.name));
        row.appendChild(el("span", "tree-count", String(countNotes(node))));
        row.addEventListener("click", () => {
            if (state.expanded.has(node.id)) {
                state.expanded.delete(node.id);
            } else {
                state.expanded.add(node.id);
            }
            renderTree();
        });
        wrapper.appendChild(row);
        if (expanded) {
            const childrenBox = el("div", "tree-children");
            for (const child of node.children || []) {
                childrenBox.appendChild(createTreeNode(child));
            }
            wrapper.appendChild(childrenBox);
        }
        return wrapper;
    }

    function createNoteRow(note, showPath) {
        const row = el("button", "tree-row note-row");
        row.type = "button";
        row.dataset.noteId = note.file_id;
        if (state.selectedNote && state.selectedNote.file_id === note.file_id) {
            row.classList.add("active");
        }
        row.title = note.path || note.name;
        row.appendChild(el("span", "note-dot"));
        const textBox = el("span", "note-text");
        textBox.appendChild(el("span", "note-name", note.name));
        if (showPath) {
            textBox.appendChild(el("span", "note-path", note.path || ""));
        }
        row.appendChild(textBox);
        row.addEventListener("click", () => selectNote(note));
        return row;
    }

    function selectNote(note) {
        state.selectedNote = note;
        renderSelectedNote();
        const rows = document.querySelectorAll(".note-row");
        rows.forEach((row) => {
            row.classList.toggle("active", row.dataset.noteId === note.file_id);
        });
        updateStartButton();
    }

    function renderSelectedNote() {
        const box = $("selected-note");
        clear(box);
        if (!state.selectedNote) {
            box.classList.add("hidden");
            return;
        }
        box.classList.remove("hidden");
        const info = el("div", "selected-info");
        info.appendChild(el("div", "selected-label", "已选择"));
        info.appendChild(el("div", "selected-name", state.selectedNote.name));
        info.appendChild(el("div", "selected-path", state.selectedNote.path || ""));
        const clearBtn = el("button", "btn btn-ghost btn-sm", "重新选择");
        clearBtn.type = "button";
        clearBtn.addEventListener("click", () => {
            state.selectedNote = null;
            renderSelectedNote();
            renderTree();
            updateStartButton();
        });
        box.appendChild(info);
        box.appendChild(clearBtn);
    }

    function renderDirectorySelect() {
        const select = $("dir-select");
        const previous = select.value;
        clear(select);
        const rootOption = el("option", "", "全部笔记（根目录）");
        rootOption.value = "";
        select.appendChild(rootOption);
        const topDirs = (state.tree && state.tree.top_dirs) || [];
        for (const dir of topDirs) {
            const option = el("option", "", dir.name);
            option.value = dir.name;
            select.appendChild(option);
        }
        const exists = Array.from(select.options).some((option) => option.value === previous);
        select.value = exists ? previous : "";
    }

    function setMode(mode) {
        state.mode = mode;
        $("tab-single").classList.toggle("active", mode === "single");
        $("tab-directory").classList.toggle("active", mode === "directory");
        $("single-pane").classList.toggle("hidden", mode !== "single");
        $("directory-pane").classList.toggle("hidden", mode !== "directory");
        updateStartButton();
    }

    function updateStartButton() {
        const loggedIn = !!(state.info && state.info.logged_in);
        const hasSelection =
            state.mode === "single" ? !!state.selectedNote : !!state.tree;
        const button = $("btn-start");
        button.disabled = !loggedIn || !hasSelection || state.exportRunning;
        button.textContent = state.exportRunning ? "正在导出..." : "开始导出";
    }

    async function loadNotes(refresh) {
        const container = $("note-list");
        clear(container);
        container.appendChild(el("div", "empty muted", "正在加载笔记目录..."));
        try {
            const tree = await api("/api/notes" + (refresh ? "?refresh=1" : ""));
            state.tree = tree;
            state.flatNotes = flattenNotes(tree.children || []);
            if (state.selectedNote) {
                state.selectedNote =
                    state.flatNotes.find((note) => note.file_id === state.selectedNote.file_id) || null;
            }
            state.expanded = new Set(
                (tree.children || []).filter((node) => node.dir).map((node) => node.id)
            );
            renderTree();
            renderDirectorySelect();
            renderSelectedNote();
            updateStartButton();
        } catch (err) {
            clear(container);
            container.appendChild(
                el(
                    "div",
                    "empty muted",
                    err.status === 401 ? "登录后加载笔记目录" : "加载失败，请点击刷新重试"
                )
            );
            handleApiError(err);
        }
    }

    async function refreshState(options) {
        const opts = options || {};
        try {
            const info = await api("/api/state");
            state.info = info;
            renderLoginState(info);
            if (info.logged_in) {
                await loadNotes(!!opts.refreshNotes);
            } else {
                state.tree = null;
                state.flatNotes = [];
                state.selectedNote = null;
                renderTree();
                renderDirectorySelect();
                renderSelectedNote();
                updateStartButton();
            }
        } catch (err) {
            handleApiError(err);
        }
    }

    function handleApiError(err, inResult) {
        if (err && err.status === 401) {
            if (state.info) {
                state.info.logged_in = false;
            }
            renderLoginState({ logged_in: false, login_error: err.message });
            state.tree = null;
            state.flatNotes = [];
            renderTree();
            updateStartButton();
        }
        if (inResult) {
            showResultError(err.message || "操作失败");
        } else if (err && err.status === 401) {
            showToast(err.message, "error");
        } else {
            showToast((err && err.message) || "操作失败", "error");
        }
    }

    function buildPayload() {
        return {
            mode: state.mode,
            note_id:
                state.mode === "single" && state.selectedNote
                    ? state.selectedNote.file_id
                    : "",
            ydnote_dir: state.mode === "directory" ? $("dir-select").value : "",
            local_dir: $("output-dir").value.trim(),
        };
    }

    async function handleStartExport() {
        if (state.exportRunning) {
            return;
        }
        const payload = buildPayload();
        if (state.mode === "single" && !payload.note_id) {
            showToast("请先选择一篇笔记", "error");
            return;
        }
        if (!payload.local_dir) {
            showToast("请填写输出目录", "error");
            return;
        }
        try {
            const precheck = await api("/api/export/precheck", {
                method: "POST",
                body: payload,
            });
            state.lastPayload = payload;
            if (precheck.conflicts && precheck.conflicts.length) {
                showConflictModal(precheck.conflicts, precheck.total);
            } else {
                await beginExport(payload);
            }
        } catch (err) {
            handleApiError(err);
        }
    }

    function showConflictModal(conflicts, total) {
        $("conflict-summary").textContent = `本次共 ${total} 篇笔记，检测到 ${conflicts.length} 个本地文件已存在。`;
        const list = $("conflict-list");
        clear(list);
        conflicts.slice(0, 50).forEach((path) => list.appendChild(el("li", "", path)));
        if (conflicts.length > 50) {
            list.appendChild(el("li", "", `……以及另外 ${conflicts.length - 50} 个文件`));
        }
        openModal("modal-conflict");
    }

    function resetResultPanel() {
        state.lastOutput = "";
        clear($("result-rows"));
        clear($("summary-chips"));
        $("progress-bar").style.width = "0%";
        $("progress-label").textContent = "正在导出...";
        $("progress-count").textContent = "";
        $("result-error").classList.add("hidden");
        $("result-error").textContent = "";
        $("result-actions").classList.add("hidden");
        $("result-output").textContent = "";
    }

    function showResultError(message) {
        $("result-idle").classList.add("hidden");
        $("result-progress").classList.remove("hidden");
        const box = $("result-error");
        box.textContent = message || "导出失败";
        box.classList.remove("hidden");
    }

    async function beginExport(payload) {
        state.exportRunning = true;
        updateStartButton();
        $("result-idle").classList.add("hidden");
        $("result-progress").classList.remove("hidden");
        resetResultPanel();
        try {
            const response = await api("/api/export", { method: "POST", body: payload });
            state.jobId = response.job_id;
            pollJob(response.job_id);
        } catch (err) {
            state.exportRunning = false;
            updateStartButton();
            showResultError(err.message || "导出失败");
            handleApiError(err, true);
        }
    }

    async function pollJob(jobId) {
        try {
            const job = await api(`/api/export/${jobId}`);
            if (state.jobId !== jobId) {
                return;
            }
            state.currentJob = job;
            renderJob(job);
            if (job.status === "running") {
                state.pollTimer = setTimeout(() => pollJob(jobId), 500);
            } else {
                state.exportRunning = false;
                updateStartButton();
                if (job.status === "error") {
                    showResultError(job.error || "导出失败");
                }
            }
        } catch (err) {
            state.exportRunning = false;
            updateStartButton();
            showResultError(err.message || "获取导出进度失败");
            handleApiError(err, true);
        }
    }

    function renderJob(job) {
        const running = job.status === "running";
        $("progress-label").textContent =
            job.status === "done" ? "导出完成" : job.status === "error" ? "导出失败" : "正在导出...";
        $("progress-count").textContent = `${job.completed} / ${job.total}`;
        const percent = job.total ? Math.round((job.completed / job.total) * 100) : 0;
        $("progress-bar").style.width = percent + "%";

        const summary = job.summary || {};
        const chips = $("summary-chips");
        clear(chips);
        for (const key of ["added", "updated", "skipped", "failed"]) {
            const chip = el("span", `chip chip-${key}`, `${STATUS_LABELS[key]} ${summary[key] || 0}`);
            chips.appendChild(chip);
        }

        const tbody = $("result-rows");
        clear(tbody);
        const results = job.results || [];
        if (!results.length && running) {
            const tr = el("tr");
            const td = el("td", "muted", "正在准备导出...");
            td.colSpan = 3;
            tr.appendChild(td);
            tbody.appendChild(tr);
        }
        for (const result of results) {
            const tr = el("tr");
            const statusTd = el("td");
            statusTd.appendChild(
                el("span", `status-pill status-${result.status}`, STATUS_LABELS[result.status] || result.status)
            );
            const nameTd = el("td", "", result.name);
            nameTd.title = result.path || "";
            const detailTd = el("td", "", result.error || result.path || "");
            detailTd.title = result.error || result.path || "";
            tr.appendChild(statusTd);
            tr.appendChild(nameTd);
            tr.appendChild(detailTd);
            tbody.appendChild(tr);
        }

        const errorBox = $("result-error");
        if (job.status === "error") {
            errorBox.textContent = job.error || "导出失败";
            errorBox.classList.remove("hidden");
        } else {
            errorBox.classList.add("hidden");
            errorBox.textContent = "";
        }

        if (job.status === "done") {
            state.lastOutput = job.output || "";
            $("result-output").textContent = job.output || "";
            $("result-output").title = job.output || "";
            $("result-actions").classList.remove("hidden");
        }
    }

    async function persistConfig(patch) {
        const current = (state.info && state.info.config) || {};
        const body = Object.assign(
            {
                local_dir: $("output-dir").value.trim(),
                smms_secret_token: current.smms_secret_token || "",
                is_relative_path: current.is_relative_path !== false,
            },
            patch || {}
        );
        const response = await api("/api/config", { method: "POST", body });
        if (state.info) {
            state.info.config = response.config;
        }
        if (response.config && response.config.local_dir) {
            $("output-dir").value = response.config.local_dir;
        }
        return response.config;
    }

    function openSettings() {
        const config = (state.info && state.info.config) || {};
        $("settings-smms").value = config.smms_secret_token || "";
        $("settings-relative").checked = config.is_relative_path !== false;
        $("settings-data-dir").textContent = (state.info && state.info.data_dir) || "";
        openModal("modal-settings");
    }

    async function handleSaveSettings() {
        try {
            await persistConfig({
                smms_secret_token: $("settings-smms").value.trim(),
                is_relative_path: $("settings-relative").checked,
            });
            closeModal("modal-settings");
            showToast("设置已保存", "success");
        } catch (err) {
            handleApiError(err);
        }
    }

    async function handleChooseDirectory() {
        try {
            const response = await api("/api/choose-dir", {
                method: "POST",
                body: { current_dir: $("output-dir").value.trim() },
            });
            if (response.path) {
                $("output-dir").value = response.path;
                await persistConfig({ local_dir: response.path });
            }
        } catch (err) {
            handleApiError(err);
        }
    }

    async function handleLogin() {
        const cookie = $("cookie-input").value.trim();
        if (!cookie) {
            setLoginError("请粘贴 Cookie 字符串");
            return;
        }
        const button = $("btn-login");
        setBusy(button, true, "验证中...");
        try {
            await api("/api/login", { method: "POST", body: { cookie } });
            $("cookie-input").value = "";
            setLoginError("");
            showToast("登录成功", "success");
            await refreshState({ refreshNotes: true });
        } catch (err) {
            setLoginError(err.message || "登录失败");
        } finally {
            setBusy(button, false, "验证并保存");
        }
    }

    async function handleLogout() {
        try {
            await api("/api/logout", { method: "POST", body: {} });
            closeModal("modal-settings");
            await refreshState();
            showToast("已清除 Cookie", "success");
        } catch (err) {
            handleApiError(err);
        }
    }

    async function handleOpenLogs() {
        openModal("modal-logs");
        const box = $("logs-content");
        box.textContent = "正在读取日志...";
        try {
            const response = await api("/api/logs?lines=300");
            box.textContent = response.content || "暂无日志";
            box.scrollTop = box.scrollHeight;
        } catch (err) {
            box.textContent = err.message || "读取日志失败";
        }
    }

    function handleQuit() {
        if (!window.confirm("确定退出本地应用吗？")) {
            return;
        }
        api("/api/quit", { method: "POST", body: {} }).catch(() => {});
        closeModal("modal-settings");
        const page = document.querySelector(".page");
        clear(page);
        const card = el("div", "card empty", "应用已退出，可以关闭此页面。");
        card.style.marginTop = "80px";
        page.appendChild(card);
    }

    function bindEvents() {
        $("btn-settings").addEventListener("click", openSettings);
        $("btn-login").addEventListener("click", handleLogin);
        $("cookie-input").addEventListener("keydown", (event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                handleLogin();
            }
        });

        document.querySelectorAll("[data-close-modal]").forEach((button) => {
            button.addEventListener("click", () => closeModal(button.dataset.closeModal));
        });
        document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
            backdrop.addEventListener("click", () => backdrop.parentElement.classList.add("hidden"));
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                document.querySelectorAll(".modal").forEach((modal) => modal.classList.add("hidden"));
            }
        });

        document.querySelectorAll(".seg-btn").forEach((button) => {
            button.addEventListener("click", () => setMode(button.dataset.mode));
        });
        $("note-search").addEventListener("input", () => renderTree());
        $("btn-refresh-notes").addEventListener("click", () => {
            if (state.info && state.info.logged_in) {
                loadNotes(true);
            }
        });
        $("btn-choose-dir").addEventListener("click", handleChooseDirectory);
        $("btn-start").addEventListener("click", handleStartExport);

        $("btn-conflict-cancel").addEventListener("click", () => closeModal("modal-conflict"));
        $("btn-conflict-skip").addEventListener("click", () => {
            closeModal("modal-conflict");
            if (state.lastPayload) {
                beginExport(Object.assign({}, state.lastPayload, { force: false, skip_existing: true }));
            }
        });
        $("btn-conflict-overwrite").addEventListener("click", () => {
            closeModal("modal-conflict");
            if (state.lastPayload) {
                beginExport(Object.assign({}, state.lastPayload, { force: true, skip_existing: false }));
            }
        });

        $("btn-open-logs").addEventListener("click", handleOpenLogs);
        $("btn-reveal").addEventListener("click", async () => {
            if (!state.lastOutput) {
                return;
            }
            try {
                await api("/api/reveal", { method: "POST", body: { path: state.lastOutput } });
            } catch (err) {
                handleApiError(err);
            }
        });

        $("btn-settings-save").addEventListener("click", handleSaveSettings);
        $("btn-settings-clear-cookie").addEventListener("click", () => {
            if (window.confirm("确定清除本地保存的 Cookie 吗？")) {
                handleLogout();
            }
        });
        $("btn-settings-relogin").addEventListener("click", () => {
            closeModal("modal-settings");
            $("login-panel").classList.remove("hidden");
            $("login-panel").scrollIntoView({ behavior: "smooth", block: "start" });
            $("cookie-input").focus();
        });
        $("btn-quit-app").addEventListener("click", handleQuit);
    }

    function init() {
        if (!token) {
            $("login-panel").classList.remove("hidden");
            setLoginError("缺少访问令牌，请从应用重新打开页面");
            return;
        }
        bindEvents();
        setMode("single");
        refreshState();
    }

    document.addEventListener("DOMContentLoaded", init);
})();
