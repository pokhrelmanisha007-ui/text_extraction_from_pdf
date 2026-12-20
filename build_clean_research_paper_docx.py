import hashlib
import io
import re
from pathlib import Path

import fitz
from docx import Document
from docx.shared import Inches
from pdfminer.high_level import extract_text
from PIL import Image, ImageOps

REMOVE_ABSTRACT = True  # Set to False if you want to keep the Abstract section

REF_RE = re.compile(
    r"(?im)^[ \t]*(?:\d+[.)]?\s*)?(references|bibliography|works cited|literature cited)[ \t]*$"
)
APPENDIX_RE = re.compile(
    r"(?im)^[ \t]*(?:"
    r"appendix(?:\s+[a-z0-9]+)?|"
    r"supporting information|"
    r"supplementary material(?:s)?|"
    r"[a-d]\.\s+appendix|"
    r"[a-d]\s+[A-Z][A-Za-z0-9\-]*(?:\s+[A-Za-z0-9\-]+){0,6}"
    r")[ \t]*$"
)
ABSTRACT_BLOCK_RE = re.compile(
    r"(?ims)^\s*abstract\b.*?(?=\n\s*(?:1\.?\s+introduction|introduction|contents)\b)"
)
CID_RE = re.compile(r"\(cid:\d+\)")
HYPHEN_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")
ARXIV_STAMP_RE = re.compile(r"(?im)^.*arXiv:\d{4}\.\d{4,5}(?:v\d+)?.*$")
STANDALONE_PAGE_NUM_RE = re.compile(r"(?m)^[ \t]*[-–—]?\s*\d{1,3}\s*[-–—]?[ \t]*$")


def normalize_text(raw: str) -> str:
    text = raw.replace("\x0c", "\n").replace("\u00a0", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = ARXIV_STAMP_RE.sub("", text)
    text = CID_RE.sub(" ", text)
    text = HYPHEN_RE.sub(r"\1\2", text)
    text = STANDALONE_PAGE_NUM_RE.sub("", text)

    paragraphs = []
    for block in re.split(r"\n{2,}", text):
        cleaned = re.sub(r"\s+", " ", block).strip()
        cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
        if (
            cleaned
            and not (paragraphs and cleaned == paragraphs[-1])
            and not re.fullmatch(r"\d{1,3}", cleaned)
        ):
            paragraphs.append(cleaned)
    return "\n\n".join(paragraphs)


def strip_references(text: str):
    if REMOVE_ABSTRACT:
        text = ABSTRACT_BLOCK_RE.sub("", text).strip()

    match = REF_RE.search(text)
    if not match:
        return text, False, False

    body = text[: match.start()].rstrip()
    tail = text[match.end() :]
    app_match = APPENDIX_RE.search(tail)
    if app_match:
        return f"{body}\n\n{tail[app_match.start():].strip()}", True, True
    return body, True, False


def find_cutoff_page(pdf_path: Path) -> int:
    with fitz.open(pdf_path) as doc:
        for idx, page in enumerate(doc):
            if REF_RE.search(page.get_text("text") or ""):
                return idx
        return len(doc)


def extract_figures(pdf_path: Path, out_dir: Path, cutoff_idx: int):
    out_dir.mkdir(exist_ok=True)
    seen_raw = set()
    figures = []
    kept = 0

    with fitz.open(pdf_path) as doc:
        for page_idx in range(min(cutoff_idx, len(doc))):
            page = doc[page_idx]
            for img_info in page.get_images(full=True):
                xref = img_info[0]
                data = doc.extract_image(xref)
                raw_bytes = data.get("image")
                if not raw_bytes:
                    continue

                digest = hashlib.md5(raw_bytes).hexdigest()
                if digest in seen_raw:
                    continue
                seen_raw.add(digest)

                w, h = int(data.get("width", 0)), int(data.get("height", 0))
                if w < 250 or h < 200:
                    continue

                with Image.open(io.BytesIO(raw_bytes)) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    if max(im.size) > 1200:
                        im.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    im.save(buf, format="JPEG", quality=82, optimize=True)
                    jpg_bytes = buf.getvalue()

                    kept += 1
                    out_file = out_dir / f"{pdf_path.stem}_p{page_idx + 1}_fig{kept}.jpg"
                    out_file.write_bytes(jpg_bytes)
                    figures.append((page_idx + 1, jpg_bytes))
    return figures


def main():
    raw_dir = Path("raw_papers")
    clean_dir = Path("clean_papers")
    images_dir = Path("extracted_images")
    clean_dir.mkdir(exist_ok=True)

    pdfs = sorted(raw_dir.glob("*.pdf"))
    if not pdfs:
        raise SystemExit("No PDFs found in raw_papers/")

    for pdf_path in pdfs:
        try:
            raw = extract_text(str(pdf_path))
            clean, refs_removed, app_kept = strip_references(normalize_text(raw))
            cutoff_idx = find_cutoff_page(pdf_path) if refs_removed else 999999
            figures = extract_figures(pdf_path, images_dir, cutoff_idx)

            doc = Document()
            doc.add_heading(pdf_path.stem, level=1)

            for para in clean.split("\n\n"):
                para = para.strip()
                if para:
                    p = doc.add_paragraph(para)
                    p.paragraph_format.space_after = 0

            doc.add_heading("Extracted Figures", level=1)
            if not figures:
                doc.add_paragraph("No figures met the size and pre-reference filtering criteria.")
            else:
                for i, (page_num, jpg_bytes) in enumerate(figures, start=1):
                    doc.add_paragraph(f"Figure {i} (Source Page {page_num})")
                    doc.add_picture(io.BytesIO(jpg_bytes), width=Inches(6.0))

            out_path = clean_dir / f"{pdf_path.stem}_clean.docx"
            doc.save(str(out_path))
            print(
                f"Saved {out_path} | refs_removed={refs_removed} | "
                f"appendix_kept={app_kept} | figures={len(figures)}"
            )
        except Exception as exc:
            print(f"SKIPPED {pdf_path.name} | error={type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
