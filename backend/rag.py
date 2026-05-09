"""
RAG (Retrieval-Augmented Generation) pipeline for disk scan data.

Index: flat list of file nodes with precomputed metadata.
Retrieval: keyword + intent scoring — returns the most relevant files for a query.
Generation: builds a focused context string sent to the LLM.
"""

import os
import time
import re
from datetime import datetime
from typing import List, Dict

# ── intent keyword maps ───────────────────────────────────────────────────────

_SIZE_KEYWORDS   = {'large','largest','biggest','big','huge','heavy','top','most','space'}
_OLD_KEYWORDS    = {'old','oldest','ancient','last','modified','date','when','recent'}
_DEL_KEYWORDS    = {'delete','remove','clean','cleanup','safe','junk','waste','free','unnecessary'}
_EXT_CATEGORIES  = {
    'video':      {'.mp4','.mkv','.avi','.mov','.wmv','.flv','.webm','.m4v'},
    'image':      {'.jpg','.jpeg','.png','.gif','.bmp','.svg','.webp','.tiff'},
    'audio':      {'.mp3','.wav','.flac','.aac','.ogg','.wma','.m4a'},
    'document':   {'.pdf','.doc','.docx','.xls','.xlsx','.ppt','.pptx','.txt','.csv'},
    'executable': {'.exe','.msi','.bat','.cmd','.ps1'},
    'archive':    {'.zip','.rar','.7z','.tar','.gz','.bz2','.xz'},
    'installer':  {'.exe','.msi','.pkg','.deb','.rpm'},
    'log':        {'.log','.txt'},
    'temp':       {'.tmp','.bak','.old','.orig','.swp'},
}
_FOLDER_KEYWORDS = {
    'download': 'download', 'downloads': 'download',
    'desktop':  'desktop',  'document':  'document',
    'documents':'document',  'music':    'music',
    'video':    'video',    'videos':    'video',
    'picture':  'picture',  'pictures':  'picture',
    'appdata':  'appdata',  'temp':      'temp',
    'cache':    'cache',    'roaming':   'roaming',
    'local':    'local',
}
_SAFE_DELETE_EXTS = {'.msi','.exe','.tmp','.log','.bak','.zip',
                     '.tar','.gz','.rar','.7z','.old','.orig'}


def _fmt(b: float) -> str:
    for u in ['B','KB','MB','GB','TB']:
        if b < 1024: return f'{b:.1f} {u}'
        b /= 1024
    return f'{b:.1f} PB'


# ── index ─────────────────────────────────────────────────────────────────────

class DiskRAG:
    """
    Built once after a scan completes.
    All retrieval is in-memory — no external vector DB needed.
    """

    def __init__(self, scan_data: dict, ext_data: list, total: int):
        self.total      = total
        self.root_path  = scan_data.get('path', '')
        self.file_count = scan_data.get('file_count', 0)
        self.dir_count  = scan_data.get('dir_count', 0)
        self.ext_data   = ext_data        # [{extension, size, count, color}]

        # ── flat file index ───────────────────────────────────────────────────
        self._files: List[dict] = []
        stack = [scan_data]
        while stack:
            node = stack.pop()
            if not node['is_dir']:
                self._files.append(node)
            else:
                stack.extend(node.get('children') or [])

        self._files.sort(key=lambda f: f['size'], reverse=True)

        # ── extension → [files] map ───────────────────────────────────────────
        self._by_ext: Dict[str, List[dict]] = {}
        for f in self._files:
            ext = (f.get('extension') or '').lower()
            self._by_ext.setdefault(ext, []).append(f)

    # ── retrieval ─────────────────────────────────────────────────────────────

    def retrieve(self, query: str, n: int = 20) -> List[dict]:
        """Score every file against the query intent; return top-n."""
        tokens = set(re.findall(r'\w+', query.lower()))

        # Detect intents
        wants_size    = bool(tokens & _SIZE_KEYWORDS)
        wants_old     = bool(tokens & _OLD_KEYWORDS)
        wants_delete  = bool(tokens & _DEL_KEYWORDS)
        ext_cats      = [cat for cat, kws in _EXT_CATEGORIES.items()
                         if tokens & {cat, cat+'s'}]
        folder_hints  = [_FOLDER_KEYWORDS[t] for t in tokens
                         if t in _FOLDER_KEYWORDS]
        # Bare extension like ".exe" or "exe"
        bare_exts     = {('.' + t if not t.startswith('.') else t)
                         for t in tokens if len(t) >= 2 and t.isalpha()}

        scored = []
        now    = time.time()

        for f in self._files:
            score      = 0.0
            path_lower = f['path'].lower()
            name_lower = f['name'].lower()
            ext_lower  = (f.get('extension') or '').lower()
            size       = f['size']
            mtime      = f.get('mtime') or 0

            # ── size intent: rank by GB ───────────────────────────────────────
            if wants_size:
                score += size / (1024 ** 3) * 20

            # ── age intent: rank older files higher ───────────────────────────
            if wants_old and mtime:
                age_days = (now - mtime) / 86400
                score += min(age_days / 30, 15)

            # ── extension category match ──────────────────────────────────────
            for cat in ext_cats:
                if ext_lower in _EXT_CATEGORIES[cat]:
                    score += 15

            # ── bare extension match (.exe, .mp4…) ────────────────────────────
            if ext_lower in bare_exts:
                score += 12

            # ── folder/path segment match ─────────────────────────────────────
            for hint in folder_hints:
                if hint in path_lower:
                    score += 10

            # ── arbitrary token match in path or name ─────────────────────────
            for t in tokens:
                if len(t) > 3:
                    if t in name_lower:
                        score += 8
                    elif t in path_lower:
                        score += 4

            # ── deletable intent boost ────────────────────────────────────────
            if wants_delete and ext_lower in _SAFE_DELETE_EXTS:
                score += 6

            # Always include very large files with a baseline score
            if size > 100 * 1024 * 1024:   # >100 MB
                score += 1

            if score > 0:
                scored.append((score, f))

        if not scored:
            # Fallback: return top-n by size
            return self._files[:n]

        scored.sort(key=lambda x: (-x[0], -x[1]['size']))
        return [f for _, f in scored[:n]]

    # ── context builder ───────────────────────────────────────────────────────

    def build_query_context(self, query: str) -> str:
        """
        Build a concise, query-targeted context for the LLM.
        Only includes files relevant to what the user is asking.
        """
        relevant = self.retrieve(query)
        tokens   = set(re.findall(r'\w+', query.lower()))
        wants_old = bool(tokens & _OLD_KEYWORDS)

        lines = [
            f"DISK: {self.root_path}",
            f"TOTAL: {_fmt(self.total)}  |  "
            f"{self.file_count:,} files  |  {self.dir_count:,} folders",
            '',
            f"RETRIEVED {len(relevant)} FILES MOST RELEVANT TO: \"{query}\"",
            '',
        ]
        for i, f in enumerate(relevant, 1):
            mtime  = f.get('mtime')
            age    = ''
            if wants_old and mtime:
                days = int((time.time() - mtime) / 86400)
                age  = f'  (last modified {days}d ago)'
            lines.append(
                f"  {i:>2}. {_fmt(f['size']):>10}  {f['path']}{age}"
            )

        return '\n'.join(lines)

    def build_full_context(self) -> str:
        """Full context used for the initial analysis (not a follow-up query)."""
        lines = [
            f"SCANNED PATH : {self.root_path}",
            f"TOTAL SIZE   : {_fmt(self.total)}",
            f"FILES        : {self.file_count:,}",
            f"FOLDERS      : {self.dir_count:,}",
            '',
            'TOP 20 LARGEST FILES:',
        ]
        for i, f in enumerate(self._files[:20], 1):
            lines.append(f"  {i:>2}. {_fmt(f['size']):>10}  {f['path']}")

        lines += ['', 'TOP 10 EXTENSIONS BY TOTAL SIZE:']
        for i, e in enumerate(self.ext_data[:10], 1):
            pct = e['size'] / self.total * 100 if self.total else 0
            lines.append(
                f"  {i:>2}. {e['extension'] or '(none)':12} "
                f"{_fmt(e['size']):>10}  {pct:.1f}%  ({e['count']:,} files)"
            )

        return '\n'.join(lines)
