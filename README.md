# Memory Analyzer

A WinDirStat-style disk space analyzer with a Groq AI assistant — built entirely in Python.

![Python](https://img.shields.io/badge/Python-3.10+-blue) ![PyQt5](https://img.shields.io/badge/UI-PyQt5-green) ![Groq](https://img.shields.io/badge/AI-Groq%20LLaMA%203.3-orange)

---

## Features

| Feature | Description |
|---|---|
| **Treemap** | Colorful blocks sized by file size, colored by extension type |
| **Largest Files list** | Full-path table with Physical Size, Logical Size, Last Change |
| **File Types panel** | Every extension ranked by space with color swatch + description |
| **Duplicate detector** | Size-prefilter then MD5 — only hashes files that share a size |
| **Large file finder** | Lists files above a configurable MB threshold |
| **Cleanup suggestions** | Spots cache folders, node_modules, log files |
| **🤖 AI Assistant** | Groq-powered cleanup recommendations in under 5 seconds |
| **CLI tool** | `analyse.py` — terminal report with no extra dependencies |

---

## Setup

### 1. Install Python 3.10+
Download from https://python.org — make sure it is added to PATH.

### 2. Install dependencies

```
cd memory_analyser\frontend
pip install -r requirements.txt
```

Installs: `PyQt5`, `matplotlib`, `squarify`, `groq`

### 3. Get a Groq API key (free)

1. Go to **console.groq.com**
2. Create a free account
3. Navigate to **API Keys → Create Key**
4. Copy the key (starts with `gsk_…`)

Either paste it into the **Groq API Key** field in the app, or set it as an environment variable:

```
set GROQ_API_KEY=gsk_your_key_here
```

---

## Run the GUI

```
cd memory_analyser\frontend
python main.py
```

### Steps

1. Type a folder path in the top bar (e.g. `C:\Users\YourName` or `D:\`) or click **…** to browse
2. Press **Scan**
3. The treemap, file list, and file type panel fill in automatically
4. Click any block in the treemap to highlight it in the file list
5. Switch to the **Analysis** tab for large files, duplicates, and cleanup suggestions
6. Switch to the **🤖 AI** tab — analysis starts automatically if your API key is set

### AI Assistant

- **Auto-analyze**: triggers immediately after every scan if an API key is present
- **Ask questions**: type any question in the input at the bottom, e.g.:
  - *"What is safe to delete?"*
  - *"Why is my C drive 90% full?"*
  - *"Which folder is growing the fastest?"*
- Responses stream word-by-word — first tokens appear in under 1 second, full answer in 2–4 seconds

---

## Run the CLI analyzer

```
cd memory_analyser
python analyse.py C:\Users\YourName
```

Optional flags:

```
python analyse.py C:\  --top 30        # show top 30 entries
python analyse.py D:\  --min-mb 500    # only files larger than 500 MB
```

Output includes a summary, largest files, largest directories, file type breakdown, and cleanup predictions.

---

## Project Structure

```
memory_analyser/
├── analyse.py                  # standalone CLI (no extra deps)
├── backend/
│   ├── scanner.py              # os.scandir-based fast scanner, duplicate & cleanup logic
│   ├── ai_assistant.py         # Groq streaming client (llama-3.3-70b-versatile)
│   └── requirements.txt
└── frontend/
    ├── main.py                 # main window — WinDirStat layout + AI integration
    ├── treemap_widget.py       # matplotlib treemap embedded in Qt
    ├── filetype_panel.py       # extension list with color swatches + descriptions
    ├── ai_panel.py             # Groq AI chat widget with streaming display
    ├── bottom_panel.py         # large files / duplicates / cleanup tabs
    ├── scan_worker.py          # QThread workers: Scan, LargeFiles, Duplicates, Cleanup, AI
    └── requirements.txt        # PyQt5, matplotlib, squarify, groq
```

---

## How the scanner is fast

The scanner uses `os.scandir()` with a manual stack instead of `os.walk()` + `os.stat()`.

On Windows, `DirEntry.stat(follow_symlinks=False)` is **free** — the file size and timestamps are returned inside `FindNextFile` as part of the directory listing, so there is no extra syscall per file. This is the same mechanism WinDirStat uses. For a 500 GB drive with 200,000 files, the scan typically completes in **10–30 seconds**.

Duplicate detection uses a **two-pass approach** — first groups files by size (cheap), then only MD5-hashes files that share a size, skipping the vast majority.

---

## Why Groq for AI?

Groq runs LLaMA 3.3 70B on custom LPU hardware. Typical performance:

| Metric | Value |
|---|---|
| First token latency | < 0.5 s |
| Full analysis (1 000 tokens) | 2–4 s |
| Free tier | 14 400 requests / day |

The model receives a compact scan summary (top 15 files, top 10 extensions, cleanup candidates) and returns prioritized, space-saving recommendations with safety ratings.
