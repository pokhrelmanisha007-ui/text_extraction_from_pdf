import re
from pathlib import Path
from pdfminer.high_level import extract_text

REF_RE = re.compile(
    r"(?im)^[ \t]*(?:\d+[.)]?\s*)?(references|bibliography|works cited|literature cited)[ \t]*$"
)
APPENDIX_RE = re.compile(
    r"(?im)^[ \t]*(?:appendix(?:\s+[a-z0-9]+)?|supporting information|supplementary material(?:s)?)[ \t]*$"
)
HYPHEN_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")


def normalize_text(raw: str) -> str:
    text = raw.replace("\x0c", "\n")
    text = re.sub(r"\r\n?", "\n", text)
    text = HYPHEN_RE.sub(r"\1\2", text)

    paragraphs = []
    for block in re.split(r"\n{2,}", text):
        cleaned = re.sub(r"[ \t]*\n[ \t]*", " ", block.strip())
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
        if cleaned:
            paragraphs.append(cleaned)
    return "\n\n".join(paragraphs)


def strip_references(text: str):
    match = REF_RE.search(text)
    if not match:
        return text, False, False

    body = text[: match.start()].rstrip()
    tail = text[match.end() :]
    app_match = APPENDIX_RE.search(tail)
    if app_match:
        return f"{body}\n\n{tail[app_match.start():].strip()}", True, True
    return body, True, False


pdf = next(Path("raw_papers").glob("*.pdf"))
raw = extract_text(str(pdf))
norm = normalize_text(raw)
clean, refs_removed, app_kept = strip_references(norm)

print("File:", pdf.name)
print(f"Chars: {len(raw)} -> {len(clean)}")
print(f"References removed: {refs_removed} | Appendix preserved: {app_kept}")
print("--- PREVIEW ---")
print(clean[:800])
