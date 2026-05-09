#!/usr/bin/env python3
"""
Memory Analyser — CLI
Ranks files and directories from largest to smallest on any drive.

Usage:
  python analyse.py C:\\
  python analyse.py D:\\Projects --top 30
  python analyse.py . --min-mb 10
"""

import os
import sys
import time
import argparse
import shutil
from collections import defaultdict

# ── Windows: enable ANSI colour + UTF-8 output ───────────────────────────────
if sys.platform == 'win32':
    os.system('')   # activates VT100 on Windows 10+
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# ── ANSI colour helpers ───────────────────────────────────────────────────────
R  = '\033[0m'      # reset
B  = '\033[1m'      # bold
DIM= '\033[2m'
RED= '\033[91m'
YEL= '\033[93m'
GRN= '\033[92m'
CYN= '\033[96m'
BLU= '\033[94m'
WHT= '\033[97m'

# ── file type map ─────────────────────────────────────────────────────────────
_TYPES = {
    'Video':       {'.mp4','.avi','.mkv','.mov','.wmv','.flv','.webm','.m4v'},
    'Images':      {'.jpg','.jpeg','.png','.gif','.bmp','.webp','.svg','.tiff'},
    'Audio':       {'.mp3','.wav','.flac','.aac','.ogg','.wma','.m4a'},
    'Documents':   {'.pdf','.doc','.docx','.xls','.xlsx','.ppt','.pptx',
                    '.txt','.md','.csv','.rtf'},
    'Executables': {'.exe','.msi','.bat','.sh','.cmd','.ps1'},
    'Archives':    {'.zip','.tar','.gz','.rar','.7z','.bz2','.xz'},
    'Code':        {'.py','.js','.ts','.jsx','.tsx','.java','.cpp','.c',
                    '.go','.rs','.rb','.php','.cs','.html','.css'},
    'Databases':   {'.db','.sqlite','.sqlite3','.mdb','.accdb'},
}

_EXT_TO_TYPE: dict[str, str] = {}
for _t, _exts in _TYPES.items():
    for _e in _exts:
        _EXT_TO_TYPE[_e] = _t

_SKIP_DIRS = {
    '.git', '__pycache__', 'node_modules',
    '$Recycle.Bin', 'System Volume Information',
    '.git', 'hiberfil.sys',
}

# ── utilities ─────────────────────────────────────────────────────────────────

def fmt(b: float) -> str:
    for u in ['B', 'KB', 'MB', 'GB', 'TB']:
        if abs(b) < 1024:
            return f'{b:>7.1f} {u}'
        b /= 1024
    return f'{b:>7.1f} PB'


def size_color(b: float) -> str:
    gb = b / 1_073_741_824
    if gb >= 1:   return RED
    if gb >= 0.1: return YEL
    if gb >= 0.01:return CYN
    return WHT


def bar(val: float, max_val: float, width: int = 28) -> str:
    if max_val <= 0:
        return '░' * width
    filled = round(width * val / max_val)
    return f'{GRN}{"█" * filled}{DIM}{"░" * (width - filled)}{R}'


def sep(title: str = '') -> None:
    line = '─' * 72
    if title:
        pad = (70 - len(title)) // 2
        print(f'\n{B}{BLU}┌{line}┐{R}')
        print(f'{B}{BLU}│{" " * pad}{WHT}{title}{" " * (70 - pad - len(title))}{BLU}│{R}')
        print(f'{B}{BLU}└{line}┘{R}')
    else:
        print(f'{DIM}{line}{R}')


# ── scanning ──────────────────────────────────────────────────────────────────

def scan(root: str) -> tuple[list[dict], dict[str, int]]:
    """
    Walk root recursively and return:
      files     — list of {path, name, size, ext}
      dir_sizes — {dir_path: cumulative_size}
    """
    files: list[dict] = []
    dir_sizes: dict[str, int] = defaultdict(int)
    count = 0
    t0 = time.time()

    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]

        for fname in filenames:
            fpath = os.path.join(dirpath, fname)
            try:
                size = os.path.getsize(fpath)
            except (PermissionError, OSError):
                continue

            ext = os.path.splitext(fname)[1].lower()
            files.append({
                'path': fpath,
                'name': fname,
                'size': size,
                'ext':  ext,
                'dir':  dirpath,
            })

            # Bubble size up through every ancestor directory
            cur = dirpath
            while True:
                dir_sizes[cur] += size
                parent = os.path.dirname(cur)
                if parent == cur:
                    break
                cur = parent

            count += 1
            if count % 2000 == 0:
                elapsed = time.time() - t0
                print(f'\r  {CYN}Scanning…{R}  {WHT}{count:,}{R} files  '
                      f'{DIM}({elapsed:.1f}s){R}   ', end='', flush=True)

    elapsed = time.time() - t0
    print(f'\r  {GRN}✔ Scanned{R}  {WHT}{count:,}{R} files  '
          f'{DIM}in {elapsed:.1f}s{R}          ')
    return files, dict(dir_sizes)


# ── report sections ───────────────────────────────────────────────────────────

def show_summary(root: str, files: list[dict], dir_sizes: dict[str, int]) -> int:
    sep('  SUMMARY  ')
    total = sum(f['size'] for f in files)

    print(f'  {DIM}Path         :{R} {YEL}{root}{R}')
    print(f'  {DIM}Total files  :{R} {WHT}{B}{len(files):,}{R}')
    print(f'  {DIM}Total folders:{R} {WHT}{B}{len(dir_sizes):,}{R}')
    print(f'  {DIM}Data scanned :{R} {GRN}{B}{fmt(total).strip()}{R}')

    try:
        du = shutil.disk_usage(root)
        pct_used = du.used / du.total * 100
        pct_free = du.free / du.total * 100
        used_bar = bar(du.used, du.total, 40)
        print()
        print(f'  {DIM}Disk total   :{R} {WHT}{fmt(du.total).strip()}{R}')
        print(f'  {DIM}Disk used    :{R} {YEL}{fmt(du.used).strip()}{R}  ({pct_used:.1f}%)')
        print(f'  {DIM}Disk free    :{R} {GRN}{fmt(du.free).strip()}{R}  ({pct_free:.1f}%)')
        print(f'  {used_bar}')
    except Exception:
        pass

    return total


def show_largest_files(files: list[dict], top_n: int, min_bytes: int) -> None:
    sep(f'  TOP {top_n} LARGEST FILES  ')
    ranked = sorted(
        [f for f in files if f['size'] >= min_bytes],
        key=lambda x: x['size'], reverse=True
    )[:top_n]

    if not ranked:
        print(f'  {DIM}No files above the size threshold.{R}')
        return

    max_sz = ranked[0]['size']
    for i, f in enumerate(ranked, 1):
        col = size_color(f['size'])
        b   = bar(f['size'], max_sz, 26)
        typ = _EXT_TO_TYPE.get(f['ext'], 'Other')
        print(f'  {DIM}{i:>2}.{R}  {col}{B}{fmt(f["size"])}{R}  {b}  {WHT}{f["name"]}{R}')
        print(f'       {DIM}[{typ}]  {f["path"]}{R}')


def show_largest_dirs(dir_sizes: dict[str, int], top_n: int) -> None:
    sep(f'  TOP {top_n} LARGEST DIRECTORIES  ')
    ranked = sorted(dir_sizes.items(), key=lambda x: x[1], reverse=True)[:top_n]

    if not ranked:
        print(f'  {DIM}No directories found.{R}')
        return

    max_sz = ranked[0][1]
    for i, (dpath, dsize) in enumerate(ranked, 1):
        col   = size_color(dsize)
        b     = bar(dsize, max_sz, 26)
        dname = os.path.basename(dpath) or dpath
        print(f'  {DIM}{i:>2}.{R}  {col}{B}{fmt(dsize)}{R}  {b}  {WHT}{dname}{R}')
        print(f'       {DIM}{dpath}{R}')


def show_type_breakdown(files: list[dict], total: int) -> None:
    sep('  FILE TYPE BREAKDOWN  ')
    type_size  = defaultdict(int)
    type_count = defaultdict(int)
    for f in files:
        t = _EXT_TO_TYPE.get(f['ext'], 'Other')
        type_size[t]  += f['size']
        type_count[t] += 1

    ranked = sorted(type_size.items(), key=lambda x: x[1], reverse=True)
    max_sz = ranked[0][1] if ranked else 1

    print(f'  {"Category":<14}  {"Size":>10}  {"% Disk":>6}  '
          f'{"Files":>7}  {"Bar"}')
    print(f'  {DIM}{"─"*66}{R}')
    for tname, tsize in ranked:
        pct = tsize / total * 100 if total else 0
        col = size_color(tsize)
        b   = bar(tsize, max_sz, 20)
        print(f'  {col}{tname:<14}{R}  {col}{fmt(tsize)}{R}  '
              f'{DIM}{pct:>5.1f}%{R}  {WHT}{type_count[tname]:>7,}{R}  {b}')


def show_ext_breakdown(files: list[dict], total: int, top_n: int = 15) -> None:
    sep(f'  TOP {top_n} EXTENSIONS BY SIZE  ')
    ext_size  = defaultdict(int)
    ext_count = defaultdict(int)
    for f in files:
        key = f['ext'] or '(none)'
        ext_size[key]  += f['size']
        ext_count[key] += 1

    ranked = sorted(ext_size.items(), key=lambda x: x[1], reverse=True)[:top_n]
    max_sz = ranked[0][1] if ranked else 1

    print(f'  {"Extension":<12}  {"Size":>10}  {"% Total":>7}  {"Count":>7}  Bar')
    print(f'  {DIM}{"─"*66}{R}')
    for ext, esize in ranked:
        pct = esize / total * 100 if total else 0
        col = size_color(esize)
        b   = bar(esize, max_sz, 20)
        print(f'  {CYN}{ext:<12}{R}  {col}{fmt(esize)}{R}  '
              f'{DIM}{pct:>6.1f}%{R}  {WHT}{ext_count[ext]:>7,}{R}  {b}')


def show_prediction(files: list[dict], dir_sizes: dict[str, int], total: int) -> None:
    """Highlight space hogs and quick-win cleanup targets."""
    sep('  PREDICTIONS & INSIGHTS  ')

    # Largest single file vs total
    if files:
        biggest = max(files, key=lambda x: x['size'])
        pct = biggest['size'] / total * 100 if total else 0
        print(f'  {YEL}▶{R} Largest single file takes up {B}{pct:.1f}%{R} of scanned space.')
        print(f'     {DIM}{biggest["path"]}{R}')

    # Top 3 dirs eat how much
    top3 = sorted(dir_sizes.items(), key=lambda x: x[1], reverse=True)[:3]
    top3_total = sum(s for _, s in top3)
    pct3 = top3_total / total * 100 if total else 0
    print(f'\n  {YEL}▶{R} Top 3 directories account for {B}{pct3:.1f}%{R} of space:')
    for dp, ds in top3:
        print(f'     {DIM}{dp}{R}  →  {size_color(ds)}{fmt(ds).strip()}{R}')

    # Which type dominates?
    type_size = defaultdict(int)
    for f in files:
        type_size[_EXT_TO_TYPE.get(f['ext'], 'Other')] += f['size']
    dominant = max(type_size, key=lambda t: type_size[t]) if type_size else None
    if dominant:
        dpct = type_size[dominant] / total * 100 if total else 0
        print(f'\n  {YEL}▶{R} Dominant file type: {B}{dominant}{R}  '
              f'({dpct:.1f}% of total)')

    # Cache / temp hint
    cache_dirs = [
        (dp, ds) for dp, ds in dir_sizes.items()
        if any(kw in os.path.basename(dp).lower()
               for kw in ('cache', '__pycache__', 'temp', 'tmp', 'log'))
    ]
    if cache_dirs:
        cache_total = sum(s for _, s in cache_dirs)
        print(f'\n  {GRN}▶{R} Potential cleanup: cache/temp folders use '
              f'{B}{fmt(cache_total).strip()}{R}')
        for dp, ds in sorted(cache_dirs, key=lambda x: x[1], reverse=True)[:4]:
            print(f'     {DIM}{dp}{R}  →  {size_color(ds)}{fmt(ds).strip()}{R}')

    # Files > 1 GB
    huge = [f for f in files if f['size'] >= 1_073_741_824]
    if huge:
        print(f'\n  {RED}▶{R} {B}{len(huge)}{R} file(s) larger than 1 GB  '
              f'(total {fmt(sum(f["size"] for f in huge)).strip()})')


# ── entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description='Memory Analyser — rank files & directories largest → smallest'
    )
    parser.add_argument('path',    nargs='?', default='.',
                        help='Drive or folder to scan  (default: current dir)')
    parser.add_argument('--top',   type=int,   default=20,
                        help='Number of top results to show  (default: 20)')
    parser.add_argument('--min-mb',type=float, default=1.0,
                        help='Min file size in MB to include in files list  (default: 1)')
    args = parser.parse_args()

    path = os.path.abspath(args.path)
    if not os.path.isdir(path):
        print(f'{RED}Error: not a valid directory → {path}{R}')
        sys.exit(1)

    # Header
    print(f'\n{B}{CYN}╔══════════════════════════════════════════════╗{R}')
    print(f'{B}{CYN}║         MEMORY  ANALYSER  (Python CLI)       ║{R}')
    print(f'{B}{CYN}╚══════════════════════════════════════════════╝{R}')

    files, dir_sizes = scan(path)

    if not files:
        print(f'{YEL}No files found (check permissions or path).{R}')
        sys.exit(0)

    total = show_summary(path, files, dir_sizes)
    show_largest_files(files, args.top, int(args.min_mb * 1_048_576))
    show_largest_dirs(dir_sizes, args.top)
    show_type_breakdown(files, total)
    show_ext_breakdown(files, total)
    show_prediction(files, dir_sizes, total)

    sep()
    print()


if __name__ == '__main__':
    main()
