"""
PDF to Text Converter (Improved)
- Converts each PDF in data/ into its own TXT file in datatxt/
- Adds page markers: --- Page X ---
- Uses OCR only for pages where extracted text is empty (optional)
"""

import os
from PyPDF2 import PdfReader

# Optional OCR support
try:
    from pdf2image import convert_from_path
    import pytesseract
    OCR_AVAILABLE = True
except Exception:
    OCR_AVAILABLE = False


INPUT_FOLDER = "data"
OUTPUT_FOLDER = "datatxt"
USE_OCR_FALLBACK = True  # set False if you don't want OCR fallback


def extract_page_text(reader, page_index: int) -> str:
    page = reader.pages[page_index]
    text = page.extract_text() or ""
    return text.strip()


def ocr_page(pdf_path: str, page_number_1_indexed: int) -> str:
    """
    OCR a single page using pdf2image + pytesseract.
    This converts ONLY the needed page for efficiency.
    """
    if not OCR_AVAILABLE:
        return ""

    try:
        # pdf2image uses 1-indexed first_page/last_page
        images = convert_from_path(
            pdf_path,
            first_page=page_number_1_indexed,
            last_page=page_number_1_indexed
        )
        if not images:
            return ""
        return (pytesseract.image_to_string(images[0]) or "").strip()
    except Exception:
        return ""


def convert_pdf_to_txt(pdf_path: str, out_txt_path: str, use_ocr: bool = True) -> None:
    reader = PdfReader(pdf_path)
    num_pages = len(reader.pages)

    lines = []
    lines.append(f"SOURCE_PDF: {os.path.basename(pdf_path)}")
    lines.append(f"TOTAL_PAGES: {num_pages}")
    lines.append("")

    for i in range(num_pages):
        page_no = i + 1
        lines.append(f"--- Page {page_no} ---")

        text = extract_page_text(reader, i)

        # OCR only if needed
        if not text and use_ocr and OCR_AVAILABLE:
            ocr_text = ocr_page(pdf_path, page_no)
            if ocr_text:
                lines.append("[OCR]")
                text = ocr_text

        if text:
            lines.append(text)
        else:
            lines.append("[NO_TEXT_EXTRACTED]")

        lines.append("")

    os.makedirs(os.path.dirname(out_txt_path), exist_ok=True)
    with open(out_txt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    print("\n" + "=" * 70)
    print("📄 PDF → TXT Converter (1 PDF → 1 TXT)")
    print("=" * 70 + "\n")

    if not os.path.exists(INPUT_FOLDER):
        print(f"❌ Input folder not found: {INPUT_FOLDER}")
        return

    os.makedirs(OUTPUT_FOLDER, exist_ok=True)

    pdf_files = [f for f in os.listdir(INPUT_FOLDER) if f.lower().endswith(".pdf")]
    if not pdf_files:
        print(f"⚠️  No PDFs found in {INPUT_FOLDER}")
        return

    print(f"📚 Found {len(pdf_files)} PDF(s). Output folder: {OUTPUT_FOLDER}")
    if USE_OCR_FALLBACK and not OCR_AVAILABLE:
        print("⚠️  OCR fallback enabled but OCR deps not available. OCR will be skipped.")
    print()

    for idx, pdf_name in enumerate(pdf_files, 1):
        pdf_path = os.path.join(INPUT_FOLDER, pdf_name)
        out_txt = os.path.join(OUTPUT_FOLDER, f"{os.path.splitext(pdf_name)[0]}.txt")

        print(f"[{idx}/{len(pdf_files)}] Converting: {pdf_name} -> {os.path.basename(out_txt)}")
        try:
            convert_pdf_to_txt(pdf_path, out_txt, use_ocr=USE_OCR_FALLBACK)
            print("    ✅ Done")
        except Exception as e:
            print(f"    ❌ Failed: {e}")

    print("\n✅ Conversion complete!\n")


if __name__ == "__main__":
    main()
