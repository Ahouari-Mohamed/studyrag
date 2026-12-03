import os
import re
from collections import Counter
from math import ceil
from pathlib import Path

import fitz
import tiktoken
from docling.document_converter import DocumentConverter


# ============================================================
# 1. CHUNKING CONFIGURATION
# ============================================================

CHUNK_TOKENS = int(os.getenv("CHUNK_TOKENS", "400"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
_enc = tiktoken.get_encoding("cl100k_base")

# Obvious standalone page counters such as "7 / 52".
_PAGE_NUMBER_RE = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")


# ============================================================
# 2. DOCLING INITIALIZATION
# ============================================================

_converter = None


def get_converter():
    """Initialize the Docling converter once and reuse it."""
    global _converter

    if _converter is None:
        print("[parser] Initializing Docling...", flush=True)
        _converter = DocumentConverter()
        print("[parser] Docling initialized successfully.", flush=True)

    return _converter


# ============================================================
# 3. TEXT CLEANING AND CHUNKING
# ============================================================

def _normalize_block(text: str) -> str:
    """Normalize whitespace without changing the extracted characters."""
    text = text.replace("\u00a0", " ").replace("\u00ad", "")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return " ".join(line for line in lines if line)


def _split_text(text: str) -> list[str]:
    """Split one long text block into overlapping token windows."""
    tokens = _enc.encode(text)
    if not tokens:
        return []

    chunks = []
    step = max(1, CHUNK_TOKENS - CHUNK_OVERLAP)

    for start in range(0, len(tokens), step):
        piece = _enc.decode(tokens[start:start + CHUNK_TOKENS]).strip()
        if piece:
            chunks.append(piece)
        if start + CHUNK_TOKENS >= len(tokens):
            break

    return chunks


def _chunk_paragraphs(paragraphs: list[tuple[str, int | None]]) -> list[dict]:
    """
    Combine short paragraphs/elements and split long content near paragraph
    boundaries. The page value is the page where each chunk starts.
    """
    chunks = []
    current_parts = []
    current_tokens = 0
    current_page = None

    def emit():
        nonlocal current_parts, current_tokens, current_page

        text = "\n".join(part for part in current_parts if part).strip()
        if text:
            chunks.append({"text": text, "page": current_page})

        # Keep a small tail as overlap for the next chunk.
        tail = _enc.encode(text)[-CHUNK_OVERLAP:] if CHUNK_OVERLAP > 0 else []
        overlap_text = _enc.decode(tail).strip() if tail else ""
        current_parts = [overlap_text] if overlap_text else []
        current_tokens = len(tail)
        current_page = None

    for paragraph, page in paragraphs:
        paragraph = paragraph.strip()
        if not paragraph:
            continue

        tokens = _enc.encode(paragraph)
        if not tokens:
            continue

        # A single oversized paragraph must be split independently.
        if len(tokens) > CHUNK_TOKENS:
            if current_parts:
                emit()

            pieces = _split_text(paragraph)
            for index, piece in enumerate(pieces):
                chunks.append({"text": piece, "page": page})
            current_parts = []
            current_tokens = 0
            current_page = None
            continue

        if current_parts and current_tokens + len(tokens) > CHUNK_TOKENS:
            emit()

        if current_page is None:
            current_page = page

        current_parts.append(paragraph)
        current_tokens += len(tokens)

    text = "\n".join(part for part in current_parts if part).strip()
    if text:
        chunks.append({"text": text, "page": current_page})

    return chunks


# ============================================================
# 4. PDF PARSING
# ============================================================

def _parse_pdf(path: str) -> list[dict]:
    """
    Extract PDF text blocks in reading order, remove obvious repeated
    page furniture, then chunk across page boundaries. Scanned PDFs
    still require OCR and are not supported by this parser.
    """
    print(f"[parser] Extracting PDF with PyMuPDF: {path}", flush=True)

    page_blocks = []
    total_characters = 0

    with fitz.open(path) as pdf:
        page_count = len(pdf)
        print(f"[parser] PDF pages: {page_count}", flush=True)

        for page_index, page in enumerate(pdf):
            page_number = page_index + 1
            blocks_for_page = []

            # Text blocks preserve paragraph-like grouping better than
            # extracting the entire page as one flat string.
            for block in page.get_text("blocks", sort=True):
                if len(block) < 5 or (len(block) > 6 and block[6] != 0):
                    continue

                text = _normalize_block(block[4])
                if not text or _PAGE_NUMBER_RE.match(text):
                    continue

                total_characters += len(text)
                blocks_for_page.append({
                    "text": text,
                    "page": page_number,
                    "top": float(block[1]),
                    "bottom": float(block[3]),
                    "page_height": float(page.rect.height),
                })

            page_blocks.append(blocks_for_page)

    # Remove only exact text blocks repeated in the top/bottom margin
    # on several pages. This avoids deleting repeated terms in body text.
    furniture_counts = Counter()
    for blocks in page_blocks:
        for block in blocks:
            in_margin = (
                block["top"] <= 55
                or block["bottom"] >= block["page_height"] - 45
            )
            if in_margin and len(block["text"]) <= 120:
                furniture_counts[block["text"]] += 1

    repeat_threshold = max(3, ceil(page_count * 0.30))
    repeated_furniture = {
        text for text, count in furniture_counts.items()
        if count >= repeat_threshold
    }

    paragraphs = []
    for blocks in page_blocks:
        for block in blocks:
            if block["text"] in repeated_furniture:
                continue
            paragraphs.append((block["text"], block["page"]))

    chunks = _chunk_paragraphs(paragraphs)

    if not chunks:
        raise ValueError(
            f"No selectable text extracted from PDF: {path}. "
            "OCR fallback is not implemented yet."
        )

    print(
        f"[parser] PDF extracted: {total_characters} characters, "
        f"{len(chunks)} chunks",
        flush=True,
    )
    return chunks


# ============================================================
# 5. PPTX AND DOCX PARSING
# ============================================================

def _parse_with_docling(path: str) -> list[dict]:
    """Extract structured text with Docling and combine short elements."""
    converter = get_converter()
    print(f"[parser] Parsing with Docling: {path}", flush=True)

    result = converter.convert(path)
    paragraphs = []

    for item, _level in result.document.iterate_items():
        text = getattr(item, "text", None)
        if not text or not text.strip():
            continue

        page = None
        provenance = getattr(item, "prov", None)
        if provenance:
            page = provenance[0].page_no

        normalized = _normalize_block(text)
        if normalized:
            paragraphs.append((normalized, page))

    return _chunk_paragraphs(paragraphs)


# ============================================================
# 6. MAIN DOCUMENT PARSING FUNCTION
# ============================================================

def parse_and_chunk(path: str) -> list[dict]:
    """Parse a supported document and return text chunks with page metadata."""
    print(f"[parser] Processing: {path}", flush=True)

    extension = Path(path).suffix.lower()

    if extension == ".pdf":
        chunks = _parse_pdf(path)
    elif extension in {".pptx", ".docx"}:
        chunks = _parse_with_docling(path)
    else:
        raise ValueError(f"Unsupported file extension: {extension}")

    print(
        f"[parser] Extracted {len(chunks)} chunks from {path}",
        flush=True,
    )
    return chunks
