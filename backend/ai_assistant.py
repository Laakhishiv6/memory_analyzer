"""
Groq-powered disk analysis assistant.
Context is always built by the RAG pipeline (rag.py) before calling these functions.
"""

import os
from typing import Iterator

try:
    from groq import Groq
except ImportError:
    Groq = None

_MODEL = 'llama-3.3-70b-versatile'

_SYSTEM = (
    "You are a disk cleanup specialist with access to a user's exact file list. "
    "RULES:\n"
    "1. ALWAYS reference exact file paths — never give generic advice.\n"
    "2. Every answer must cite specific files from the data provided.\n"
    "3. For each file state: full path, size, what it is, safety to delete.\n"
    "4. Format file recommendations as:\n"
    "   🗑 <full path>  (<size>)\n"
    "   → <what it is and whether it is safe to delete>\n"
    "5. If the user asks a question like 'largest file', answer precisely from the data.\n"
    "6. Be concise and direct — no filler sentences."
)


def stream_analysis(full_context: str, api_key: str) -> Iterator[str]:
    """Initial analysis — uses the full scan summary from RAG."""
    if not Groq:
        yield '⚠  groq not installed — run:  pip install groq'; return

    client = Groq(api_key=api_key)
    prompt = (
        f"{full_context}\n\n"
        "Give me the top 5 specific things to delete right now, ranked by space saved.\n"
        "Use exact file paths from the list above. "
        "For each: full path, exact size, what it is, safety level."
    )
    _stream(client, prompt, 1200)
    yield from _stream(client, prompt, 1200)


def stream_question(question: str, query_context: str, api_key: str) -> Iterator[str]:
    """
    Answer a follow-up question.
    query_context is pre-built by DiskRAG.build_query_context(question)
    so it already contains only the files relevant to this specific question.
    """
    if not Groq:
        yield '⚠  groq not installed — run:  pip install groq'; return

    client = Groq(api_key=api_key)
    prompt = (
        f"{query_context}\n\n"
        f"User question: {question}\n\n"
        "Answer using ONLY the exact files listed above. "
        "Be specific — name files by their full path and size."
    )
    yield from _stream(client, prompt, 800)


def _stream(client, prompt: str, max_tokens: int) -> Iterator[str]:
    stream = client.chat.completions.create(
        model=_MODEL,
        messages=[
            {'role': 'system', 'content': _SYSTEM},
            {'role': 'user',   'content': prompt},
        ],
        max_tokens=max_tokens,
        temperature=0.1,
        stream=True,
    )
    for chunk in stream:
        text = chunk.choices[0].delta.content
        if text:
            yield text
