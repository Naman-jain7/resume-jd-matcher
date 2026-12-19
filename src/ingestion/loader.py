from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

import os
import pdfplumber

from pdfminer.pdfdocument import PDFEncryptionError
from pdfminer.psparser import PSEOF, PSSyntaxError
from pdfminer.pdfparser import PDFSyntaxError
from pdfplumber.utils.exceptions import PdfminerException

MAX_FILE_BYTES = int(os.getenv("MATCHER_FILE_BYTES", 10 * 1024**2))
MAX_BATCH_BYTES = int(os.getenv("MATCHER_BATCH_BYTES", 40 * 1024**2))
MAX_XML_BYTES = int(os.getenv("MATCHER_XML_BYTES", 8 * 1024**2))
MAX_PAGES = int(os.getenv("MATCHER_PAGES", 20))
PARSE_SECONDS = int(os.getenv("MATCHER_PARSE_SECONDS", 30))

PDF_CONTENT_TYPE = "application/pdf"
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SUPPORTED_FILE_TYPES = {PDF_CONTENT_TYPE, DOCX_CONTENT_TYPE}


class ResumeInputError(ValueError):
    """The uploaded resume cannot be read as the submitted format."""


def load_resume(file_obj, content_type: str, quality=None) -> str:
    if content_type == PDF_CONTENT_TYPE:
        try:
            return load_pdf_streamlit(file_obj, quality)
        except PDFEncryptionError as exc:
            raise ResumeInputError("Upload a PDF without password protection.") from exc
        except PdfminerException as exc:
            if isinstance(exc.__context__, PDFEncryptionError):
                raise ResumeInputError("Upload a PDF without password protection.") from exc
            raise ResumeInputError("The uploaded file is not a readable PDF.") from exc
        except (PDFSyntaxError, PSSyntaxError, PSEOF) as exc:
            raise ResumeInputError("The uploaded file is not a readable PDF.") from exc
    if content_type == DOCX_CONTENT_TYPE:
        return load_docx(file_obj, quality)
    raise ResumeInputError("Upload a PDF or DOCX resume.")


def load_docx(file_obj, quality=None) -> str:
    """Extract paragraph and table text from the Word document body in order."""
    try:
        with ZipFile(file_obj) as document:
            if quality is not None:
                quality.outside_body_text = any(name.startswith(("word/header","word/footer")) and name.endswith(".xml") for name in document.namelist())
            if document.getinfo("word/document.xml").file_size > MAX_XML_BYTES:
                raise ResumeInputError("The expanded DOCX body exceeds the size limit.")
            root = ElementTree.fromstring(document.read("word/document.xml"))
    except (BadZipFile, KeyError, ElementTree.ParseError, RuntimeError) as exc:
        raise ResumeInputError("The uploaded file is not a readable DOCX.") from exc

    namespace = root.tag.removesuffix("document")
    if namespace not in {
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}",
        "{http://purl.oclc.org/ooxml/wordprocessingml/main}",
    }:
        raise ResumeInputError("The uploaded file is not a readable DOCX.")

    def paragraphs(element):
        for paragraph in element.iter(namespace + "p"):
            parts = []
            for node in paragraph.iter():
                if node.tag == namespace + "t":
                    parts.append(node.text or "")
                elif node.tag == namespace + "tab":
                    parts.append("\t")
                elif node.tag in {namespace + "br", namespace + "cr"}:
                    parts.append("\n")
            text = "".join(parts).strip()
            if text:
                yield text

    body = root.find(namespace + "body")
    if body is None:
        raise ResumeInputError("The uploaded file is not a readable DOCX.")
    blocks = []
    for block in body:
        if block.tag == namespace + "tbl":
            rows = [
                [" ".join(paragraphs(cell)) for cell in row.findall(namespace + "tc")]
                for row in block.findall(namespace + "tr")
            ]
            if any(any(row) for row in rows):
                blocks.append(_format_table(rows))
        else:
            blocks.extend(paragraphs(block))
    if not blocks:
        raise ResumeInputError("No readable text was found in the DOCX resume.")
    return "\n\n".join(blocks)


def _format_table(rows) -> str:
    cleaned = [
        [" ".join(cell.split()).replace("|", r"\|") if cell else "" for cell in row]
        for row in rows
    ]
    cleaned.insert(1, ["---"] * len(cleaned[0]))
    return "\n".join("| " + " | ".join(row) + " |" for row in cleaned)

def load_pdf_streamlit(file_obj, quality=None) -> str:
    """
    Extract structured text from a PDF using pdfplumber.

    Designed for Streamlit's file uploader (returns a BytesIO-compatible object).
    Preserves spatial layout by grouping words into visual line-blocks based on
    their vertical (y) position. Tables are extracted as structured data and
    rendered as markdown tables inline at the correct page position.

    Args:
        file_obj: Streamlit UploadedFile / any BytesIO-compatible object.

    Returns:
        A single string with markdown-like structural markers:
          - "## Page N" header per page
          - Tables rendered as markdown (| col | col |)
          - Text blocks reconstructed from spatial word groupings
    """
    output_pages = []

    with pdfplumber.open(file_obj) as pdf:
        if len(pdf.pages) > MAX_PAGES:
            raise ResumeInputError(f"PDF exceeds {MAX_PAGES} pages.")
        for page_num, page in enumerate(pdf.pages, start=1):

            # ------------------------------------------------------------------
            # 1. Extract tables and record their bounding-box y-ranges so we
            #    can skip words that fall inside a table cell (avoid duplication)
            # ------------------------------------------------------------------
            table_bboxes = []
            table_blocks  = []  # list of (y_top, markdown_string) for each table

            for table in page.find_tables():
                rows = table.extract()
                if not any(any(cell and cell.strip() for cell in row) for row in rows):
                    continue
                table_bboxes.append(table.bbox)
                table_blocks.append((table.bbox[1], _format_table(rows)))

            # ------------------------------------------------------------------
            # 2. Extract words and skip any that live inside a table bbox
            # ------------------------------------------------------------------
            words = page.extract_words(
                x_tolerance=3,       # words within 3pt horizontally → same token
                y_tolerance=3,       # words within 3pt vertically   → same line
                keep_blank_chars=False,
                use_text_flow=True,  # respect reading-order flow
            )

            def _in_table(word):
                x = (word["x0"] + word["x1"]) / 2
                y = (word["top"] + word["bottom"]) / 2
                return any(x0 <= x < x1 and top <= y < bottom
                           for x0, top, x1, bottom in table_bboxes)

            filtered_words = [w for w in words if not _in_table(w)]

            # ------------------------------------------------------------------
            # 3. Group words into visual lines using y-position proximity
            #    (words whose "top" values are within LINE_TOL pts → same line)
            # ------------------------------------------------------------------
            LINE_TOL = 4   # points; tweak if lines merge / split incorrectly

            lines: dict[float, list] = {}   # anchor_y → [word, ...]
            anchor_ys: list[float]   = []

            for word in filtered_words:
                y = word["top"]
                matched = None
                for ay in anchor_ys:
                    if abs(y - ay) <= LINE_TOL:
                        matched = ay
                        break
                if matched is None:
                    anchor_ys.append(y)
                    lines[y] = [word]
                else:
                    lines[matched].append(word)

            # Sort anchor_ys top → bottom, then sort words left → right per line
            text_blocks = []
            for ay in sorted(anchor_ys):
                line_words = sorted(lines[ay], key=lambda w: w["x0"])
                fragments = [line_words[0]["text"]]
                for previous, word in zip(line_words, line_words[1:]):
                    # Keep side-by-side text blocks from becoming one sentence.
                    separator = "\n" if word["x0"] - previous["x1"] >= 36 else " "
                    fragments.extend((separator, word["text"]))
                line_text = "".join(fragments)
                text_blocks.append((ay, line_text))

            # ------------------------------------------------------------------
            # 4. Merge text blocks and table blocks in top-to-bottom order
            # ------------------------------------------------------------------
            all_blocks = text_blocks + table_blocks
            all_blocks.sort(key=lambda b: b[0])

            page_content = "\n".join(content for _, content in all_blocks)

            # ------------------------------------------------------------------
            # 5. Add page header and collect
            # ------------------------------------------------------------------
            if quality is not None:
                if not page_content.strip():
                    quality.skipped_pages.append(page_num)
                elif len(page_content.strip()) < 40:
                    quality.sparse_pages.append(page_num)
            if page_content.strip():
                output_pages.append(f"## Page {page_num}\n\n{page_content}")

    if not output_pages:
        raise ResumeInputError(
            "No readable text was found in the PDF. Upload a text-based PDF or DOCX."
        )
    return "\n\n".join(output_pages)
