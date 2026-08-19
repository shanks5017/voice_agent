import functools
import json
import os
from pathlib import Path

from liteparse import LiteParse

# ---------------------------------------------------------------------------
# Security: define what is ALWAYS blocked, no matter where the file lives.
# The agent can read files anywhere on the OS EXCEPT these.
# ---------------------------------------------------------------------------

# Directories that are always off-limits (OS internals, credential stores)
_BLOCKED_DIR_NAMES = {
    "Windows", "System32", "SysWOW64", "Program Files", "Program Files (x86)",
    "ProgramData", "Recovery", "$Recycle.Bin", "$WINDOWS.~BT",
    ".ssh", ".gnupg",
}

# File types that are never readable (secrets, credentials, executables, binaries)
_BLOCKED_EXTENSIONS = {
    ".key", ".pem", ".p12", ".pfx", ".cer", ".crt",
    ".exe", ".dll", ".sys", ".bat", ".cmd", ".ps1",
    ".sqlite", ".db", ".vscdb",
}

# Filenames that are always blocked by exact name (no extension tricks)
_BLOCKED_FILENAMES = {
    ".env", ".gitcredentials", ".netrc", "id_rsa", "id_ed25519",
    "credentials", "secrets",
}

_MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB hard cap


def _check_path_allowed(path: str | Path, must_be_file: bool = False) -> Path:
    """Resolve path and raise ValueError if it hits a security boundary."""
    p = Path(path).resolve()

    # Block by exact filename (e.g. .env, id_rsa)
    if p.name.lower() in _BLOCKED_FILENAMES or p.name in _BLOCKED_FILENAMES:
        raise ValueError(f"Access denied: '{p.name}' is a protected file.")

    # Block by extension (e.g. .exe, .pem, .key)
    if p.suffix.lower() in _BLOCKED_EXTENSIONS:
        raise ValueError(f"Access denied: file type '{p.suffix}' is not allowed.")

    # Block if any component of the path is a protected system directory
    for part in p.parts:
        if part in _BLOCKED_DIR_NAMES:
            raise ValueError(f"Access denied: path passes through restricted directory '{part}'.")

    return p



DIRS_TO_AVOID = {
    ".venv",
    "__pycache__",
    "node_modules",
    ".ruff_cache",
    ".pytest_cache",
    "dist",
    "bin",
}


@functools.lru_cache(maxsize=1)
def get_liteparse() -> LiteParse:
    return LiteParse()


def parse_file(file_path: str, return_json: bool = False) -> str:
    safe_path = _check_path_allowed(file_path, must_be_file=True)
    parser = get_liteparse()
    result = parser.parse(str(safe_path))
    if return_json:
        return json.dumps(result.pages, indent=2)
    return result.text


def parse_folder(
    input_folder: str, output_folder: str, extension_filter: str | None = None
) -> str:
    _check_path_allowed(input_folder)
    _check_path_allowed(output_folder)
    parser = get_liteparse()
    result = parser.batch_parse(
        input_folder, output_folder, extension_filter=extension_filter
    )
    files = [os.path.join(result.output_dir, f) for f in os.listdir(result.output_dir)]
    return f"These are the parsed text files:\n-{'\n-'.join(files)}\n. Use the 'read_file' tool to read one or more of them."


def read_file(file_path: str) -> str:
    safe_path = _check_path_allowed(file_path)
    size = safe_path.stat().st_size
    if size > _MAX_FILE_SIZE_BYTES:
        return f"Error: File is too large ({size // 1024} KB). Maximum allowed is {_MAX_FILE_SIZE_BYTES // 1024} KB."
    with open(safe_path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def list_directory(folder_path: str = None) -> str:
    if folder_path is None:
        folder_path = str(Path.cwd())

    try:
        path = _check_path_allowed(folder_path)
    except ValueError as e:
        return f"Error: {e}"

    if not path.exists():
        return f"Error: The path {folder_path} does not exist."
    if not path.is_dir():
        return f"Error: The path {folder_path} is a file, not a directory."

    fls = []
    for root, dirs, files in os.walk(path):
        relative = os.path.relpath(root, path)
        depth = 0 if relative == "." else len(relative.split(os.sep))
        if depth >= 2:
            dirs.clear()
            continue
        dirs[:] = [
            d for d in dirs
            if d not in DIRS_TO_AVOID
            and not d.startswith('.')
            and d not in _BLOCKED_DIR_NAMES
        ]
        for f in files:
            fls.append(os.path.join(root, f))
    return f"Files in {folder_path} (up to depth 2):\n- " + "\n- ".join(fls)

def get_open_windows() -> str:
    import pygetwindow as gw
    titles = gw.getAllTitles()
    # Filter out empty titles and basic system window titles
    ignore_list = ["Default IME", "MSCTFIME", "Voice Document Assistant", "Program Manager"]
    active_titles = [t for t in titles if t.strip() and not any(i in t for i in ignore_list)]
    return "Currently open window titles:\n- " + "\n- ".join(active_titles[:15])

import time
import glob
from urllib.parse import unquote


def _read_workspace_mru(db_path: str) -> tuple[str | None, list[str]]:
    """Return (active_file, all_files) where active_file is MRU[0] — the focused tab."""
    import sqlite3
    import json as _json

    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT value FROM ItemTable WHERE key='memento/workbench.parts.editor'")
        row = cur.fetchone()
        conn.close()
        if not row:
            return None, []

        data = _json.loads(row[0])
        state = data.get('editorpart.state', {})
        all_files: list[str] = []
        mru_file: str | None = None

        def _traverse(node: object) -> None:
            nonlocal mru_file
            if isinstance(node, dict):
                if node.get('type') == 'leaf':
                    leaf_data = node.get('data', {})
                    editors = leaf_data.get('editors', [])
                    mru_order = leaf_data.get('mru', [])
                    paths: list[str | None] = []
                    for ed in editors:
                        try:
                            v = _json.loads(ed.get('value', '{}'))
                            res = v.get('resourceJSON') or v.get('resource')
                            if res:
                                p = (res.get('path') or res.get('fsPath')) if isinstance(res, dict) else res
                                if p:
                                    p = unquote(str(p)).replace('/', os.sep).lstrip(os.sep)
                                    paths.append(p if len(p) > 1 and p[1] == ':' else None)
                                else:
                                    paths.append(None)
                            else:
                                paths.append(None)
                        except Exception:
                            paths.append(None)

                    all_files.extend([p for p in paths if p])

                    # MRU[0] is the index into `editors` of the most-recently active tab
                    if mru_order and paths:
                        idx = mru_order[0]
                        if idx < len(paths) and paths[idx]:
                            mru_file = paths[idx]

                for v in node.values():
                    _traverse(v)
            elif isinstance(node, list):
                for item in node:
                    _traverse(item)

        _traverse(state)
        return mru_file, all_files
    except Exception:
        return None, []


def get_vscode_context() -> str:
    """
    Get the file the user is currently looking at in VS Code.

    Strategy (in priority order):
    1. Find the workspace whose state.vscdb was modified most recently —
       VS Code writes this DB every time you switch tabs.
    2. Read MRU[0] from that workspace — that is the focused tab.
    3. List all open tabs across all workspaces.
    4. Also include VS Code's global recent-files history and Windows Recent.
    """
    import sqlite3
    import json as _json

    result_lines: list[str] = []
    vscode_user = os.path.expandvars(r'%APPDATA%\Code\User')
    workspace_storage = os.path.join(vscode_user, 'workspaceStorage')

    # --- Step 1 & 2: Find active file from most-recently-written workspace DB ---
    active_file: str | None = None
    all_open_files: list[str] = []

    if os.path.exists(workspace_storage):
        # Sort ALL workspace DBs by their own mtime (not the folder mtime)
        dbs: list[tuple[float, str]] = []
        for ws in os.listdir(workspace_storage):
            db = os.path.join(workspace_storage, ws, 'state.vscdb')
            if os.path.exists(db):
                dbs.append((os.path.getmtime(db), db))
        dbs.sort(reverse=True)  # most recently written first

        for _, db_path in dbs:
            mru, files = _read_workspace_mru(db_path)
            if active_file is None and mru:
                active_file = mru   # first workspace with a real active file wins
            if files:
                all_open_files.extend(files)
                break  # Only get tabs from the single most recently active project!

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_files: list[str] = []
    for f in all_open_files:
        if f not in seen:
            seen.add(f)
            unique_files.append(f)

    if active_file:
        result_lines.append(f"Currently focused file (active VS Code tab): {active_file}")
    else:
        result_lines.append("No active VS Code tab detected.")

    if unique_files:
        result_lines.append("\nAll open VS Code tabs (across all workspaces):")
        for f in unique_files:
            result_lines.append(f"  - {f}")

    # --- Step 3: VS Code global recent-files history ---
    global_db = os.path.join(vscode_user, 'globalStorage', 'state.vscdb')
    if os.path.exists(global_db):
        try:
            conn = sqlite3.connect(global_db)
            cur = conn.cursor()
            cur.execute("SELECT value FROM ItemTable WHERE key='history.recentlyOpenedPathsList'")
            row = cur.fetchone()
            conn.close()
            if row:
                data = _json.loads(row[0])
                result_lines.append("\nRecently opened workspaces/files in VS Code:")
                for e in data.get('entries', [])[:6]:
                    try:
                        uri = (e.get('fileUri') or e.get('folderUri') or
                               (e.get('workspace') or {}).get('configPath', ''))
                        if uri:
                            clean = unquote(str(uri)).replace('file:///', '').replace('/', os.sep)
                            clean.encode('ascii')  # skip non-ASCII paths silently
                            result_lines.append(f"  - {clean}")
                    except (UnicodeEncodeError, UnicodeDecodeError):
                        pass
        except Exception:
            pass

    # --- Step 4: Windows Recent files (safety net for non-VS Code files) ---
    recent_dir = os.path.expandvars(r'%APPDATA%\Microsoft\Windows\Recent')
    if os.path.exists(recent_dir):
        lnk_files = sorted(
            glob.glob(os.path.join(recent_dir, '*.lnk')),
            key=os.path.getmtime,
            reverse=True,
        )
        recent_names: list[str] = []
        for lnk in lnk_files:
            name = os.path.basename(lnk)[:-4]
            if not name.startswith('http') and '---' not in name:
                recent_names.append(name)
            if len(recent_names) >= 5:
                break
        if recent_names:
            result_lines.append("\nRecently opened files (Windows Recent):")
            for n in recent_names:
                result_lines.append(f"  - {n}")

    return '\n'.join(result_lines)



def search_filesystem(name: str) -> str:
    """Searches the local filesystem for a file or folder by name."""
    results = []
    
    paths_to_search = [
        os.getcwd(),
        os.path.expanduser("~"),
        "D:\\",
        "C:\\"
    ]
    
    start_time = time.time()
    MAX_SEARCH_TIME = 20  # Limit search to 20 seconds
    
    for base_path in paths_to_search:
        if not os.path.exists(base_path):
            continue
        try:
            for root, dirs, files in os.walk(base_path):
                if time.time() - start_time > MAX_SEARCH_TIME:
                    if results:
                        out = [f"Found {len(results)} matches for '{name}' (Search timed out after {MAX_SEARCH_TIME}s):"]
                        for r in results:
                            out.append(f"- {r}")
                        return "\n".join(out)
                    return f"Search timed out after {MAX_SEARCH_TIME}s. Could not find '{name}'."
                
                name_lower = name.lower()
                
                for d in dirs:
                    if d.lower() == name_lower:
                        results.append(os.path.join(root, d))
                        
                for f in files:
                    if f.lower() == name_lower:
                        results.append(os.path.join(root, f))
                
                if len(results) >= 5:
                    break
        except Exception:
            pass
            
        if len(results) >= 5:
            break
            
    if not results:
        return f"Could not find any file or folder named '{name}'."
    
    out = [f"Found {len(results)} matches for '{name}':"]
    for r in results:
        out.append(f"- {r}")
    return "\n".join(out)
