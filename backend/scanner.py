import os
import hashlib
from typing import Dict, List, Tuple

SKIP_DIRS = {
    '.git', '__pycache__', '$Recycle.Bin',
    'System Volume Information', 'Recovery', 'Config.Msi',
    'WpSystem', 'MSOCache',
}

FILE_TYPE_MAP = {
    'video':      {'.mp4', '.avi', '.mkv', '.mov', '.wmv', '.flv', '.webm', '.m4v'},
    'image':      {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.svg', '.webp', '.ico', '.tiff'},
    'audio':      {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.wma', '.m4a'},
    'document':   {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
                   '.txt', '.md', '.csv', '.rtf'},
    'executable': {'.exe', '.msi', '.bat', '.sh', '.cmd', '.ps1'},
    'archive':    {'.zip', '.tar', '.gz', '.rar', '.7z', '.bz2', '.xz'},
    'code':       {'.py', '.js', '.ts', '.tsx', '.jsx', '.html', '.css',
                   '.java', '.cpp', '.c', '.go', '.rs', '.rb', '.php',
                   '.cs', '.json', '.yaml', '.yml'},
}

COLORS = {
    'video':      '#3B82F6',
    'image':      '#22C55E',
    'audio':      '#A855F7',
    'document':   '#EAB308',
    'executable': '#EF4444',
    'archive':    '#F97316',
    'code':       '#06B6D4',
    'other':      '#6B7280',
}

_EXT_CAT: Dict[str, str] = {
    ext: cat
    for cat, exts in FILE_TYPE_MAP.items()
    for ext in exts
}


def get_category(ext: str) -> str:
    return _EXT_CAT.get(ext.lower(), 'other')


def get_color(ext: str) -> str:
    return COLORS[get_category(ext)]


# ── fast directory scanner ────────────────────────────────────────────────────

def scan_directory(path: str, max_depth: int = 8, progress_cb=None) -> dict:
    """
    Scan a directory tree using os.scandir with a manual stack (no recursion).

    On Windows, DirEntry.stat(follow_symlinks=False) is FREE — the OS returns
    size and timestamps inside FindNextFile, so there is no extra syscall per
    file.  This is the same mechanism that makes WinDirStat fast.

    progress_cb: optional callable(file_count) called every 1 000 files.
    """
    path = os.path.normpath(os.path.abspath(path))

    node_map:    Dict[str, dict] = {}
    visit_order: List[str]       = []   # DFS order  →  reversed = bottom-up
    file_count = 0

    # Stack entries: (dirpath, depth)
    stack: List[Tuple[str, int]] = [(path, 0)]

    while stack:
        dirpath, depth = stack.pop()
        direct_size = 0
        children: List[dict] = []

        try:
            with os.scandir(dirpath) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            name = entry.name
                            if name in SKIP_DIRS:
                                continue
                            if depth == 0 and name.startswith('$'):
                                continue
                            if depth + 1 < max_depth:
                                stack.append((entry.path, depth + 1))

                        elif entry.is_file(follow_symlinks=False):
                            # entry.stat() is cached from FindNextFile on Windows
                            st    = entry.stat(follow_symlinks=False)
                            sz    = st.st_size
                            mtime = st.st_mtime
                            name  = entry.name
                            ext   = os.path.splitext(name)[1]

                            children.append({
                                'name':      name,
                                'path':      entry.path,
                                'size':      sz,
                                'mtime':     mtime,
                                'is_dir':    False,
                                'extension': ext,
                                'category':  get_category(ext),
                                'color':     get_color(ext),
                                'children':  None,
                            })
                            direct_size += sz
                            file_count  += 1

                            if progress_cb and file_count % 1000 == 0:
                                progress_cb(file_count)

                    except OSError:
                        continue
        except OSError:
            pass

        node_map[dirpath] = {
            'name':      os.path.basename(dirpath) or dirpath,
            'path':      dirpath,
            'size':      direct_size,
            'is_dir':    True,
            'extension': '',
            'category':  'folder',
            'color':     '#64748B',
            'children':  children,
        }
        visit_order.append(dirpath)

    # Bottom-up: attach each sub-directory to its parent, bubble sizes up
    for dirpath in reversed(visit_order):
        parent = os.path.dirname(dirpath)
        if parent != dirpath and parent in node_map:
            child_node = node_map[dirpath]
            node_map[parent]['children'].append(child_node)
            node_map[parent]['size'] += child_node['size']

    if progress_cb:
        progress_cb(file_count)

    return node_map.get(path, {
        'name':      os.path.basename(path) or path,
        'path':      path,
        'size':      0,
        'is_dir':    True,
        'extension': '',
        'category':  'folder',
        'color':     '#64748B',
        'children':  [],
    })


# ── duplicate detection ───────────────────────────────────────────────────────

def _md5(path: str, chunk: int = 131072) -> str:
    h = hashlib.md5()
    with open(path, 'rb') as f:
        while buf := f.read(chunk):
            h.update(buf)
    return h.hexdigest()


def find_duplicates(path: str, max_file_mb: int = 500) -> List[dict]:
    max_bytes = max_file_mb * 1_048_576

    # First pass: group by size (cheap) — skip sizes with only one file
    size_groups: Dict[int, List[str]] = {}
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            fp = os.path.join(root, fname)
            try:
                sz = os.path.getsize(fp)
                if 0 < sz <= max_bytes:
                    size_groups.setdefault(sz, []).append(fp)
            except OSError:
                continue

    # Second pass: MD5 only for files that share a size
    hash_map: Dict[str, List[str]] = {}
    for sz, paths in size_groups.items():
        if len(paths) < 2:
            continue
        for fp in paths:
            try:
                h = _md5(fp)
                hash_map.setdefault(h, []).append(fp)
            except (PermissionError, OSError):
                continue

    result = []
    for h, paths in hash_map.items():
        if len(paths) > 1:
            try:
                sz = os.path.getsize(paths[0])
                result.append({
                    'hash':         h,
                    'files':        paths,
                    'size':         sz,
                    'total_wasted': sz * (len(paths) - 1),
                })
            except OSError:
                continue

    return sorted(result, key=lambda x: x['total_wasted'], reverse=True)


# ── large file finder ─────────────────────────────────────────────────────────

def find_large_files(path: str, min_size_mb: float = 50) -> List[dict]:
    min_bytes = int(min_size_mb * 1_048_576)
    result = []

    stack: List[str] = [path]
    while stack:
        dirpath = stack.pop()
        try:
            with os.scandir(dirpath) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in SKIP_DIRS:
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if st.st_size >= min_bytes:
                                ext = os.path.splitext(entry.name)[1]
                                result.append({
                                    'name':     entry.name,
                                    'path':     entry.path,
                                    'size':     st.st_size,
                                    'extension': ext,
                                    'category': get_category(ext),
                                    'color':    get_color(ext),
                                })
                    except OSError:
                        continue
        except OSError:
            pass

    return sorted(result, key=lambda x: x['size'], reverse=True)


# ── cleanup suggestions ───────────────────────────────────────────────────────

def _dir_size(path: str) -> int:
    total = 0
    stack: List[str] = [path]
    while stack:
        dirpath = stack.pop()
        try:
            with os.scandir(dirpath) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            pass
    return total


def get_cleanup_suggestions(path: str) -> List[dict]:
    CACHE    = {'node_modules', '.cache', '__pycache__', '.tmp',
                'Temp', 'temp', '.pytest_cache', 'dist', 'build'}
    LOG_EXTS = {'.log'}

    cache_items: List[dict] = []
    log_items:   List[dict] = []

    for root, dirs, files in os.walk(path):
        removable = [d for d in dirs if d in CACHE]
        for d in removable:
            dp = os.path.join(root, d)
            cache_items.append({'path': dp, 'size': _dir_size(dp)})
        dirs[:] = [d for d in dirs if d not in CACHE and d not in SKIP_DIRS]

        for fname in files:
            if os.path.splitext(fname)[1].lower() in LOG_EXTS:
                fp = os.path.join(root, fname)
                try:
                    log_items.append({'path': fp,
                                      'size': os.path.getsize(fp)})
                except OSError:
                    pass

    def _fmt(b):
        for u in ['B', 'KB', 'MB', 'GB']:
            if b < 1024:
                return f'{b:.1f} {u}'
            b /= 1024
        return f'{b:.1f} TB'

    suggestions = []
    if cache_items:
        total = sum(x['size'] for x in cache_items)
        suggestions.append({
            'category':    'Cache / Build Artifacts',
            'description': f'Cache dirs consuming {_fmt(total)}',
            'files':       [x['path'] for x in cache_items],
            'total_size':  total,
        })
    if log_items:
        total = sum(x['size'] for x in log_items)
        suggestions.append({
            'category':    'Log Files',
            'description': f'Log files consuming {_fmt(total)}',
            'files':       [x['path'] for x in log_items],
            'total_size':  total,
        })
    return suggestions
