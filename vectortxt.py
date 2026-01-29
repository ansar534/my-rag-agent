"""
Vector Store Setup (Improved)
- REBUILD_DB flag to force rebuild
- Better chunk IDs
- Parses per-PDF-per-TXT with page markers
- Stores metadata: source_pdf, page_start/page_end, chunk_index
"""

import os
import re
import csv
import shutil
from typing import List, Dict, Tuple

from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter


# -------------------------
# Configuration
# -------------------------
TXT_FOLDER = "datatxt"
CSV_FOLDER = "data"
DB_LOCATION = "./chroma_langchain_db"
COLLECTION_NAME = "restaurant_data"
EMBEDDING_MODEL = "mxbai-embed-large"

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

REBUILD_DB = False  # set True to force rebuild when you change data/chunking


# -------------------------
# Helpers
# -------------------------
PAGE_RE = re.compile(r"^--- Page (\d+) ---\s*$", re.MULTILINE)


def split_text_by_pages(full_text: str) -> List[Tuple[int, str]]:
    """
    Returns list of (page_number, page_text) from a TXT created by txtconvertor.py.
    """
    matches = list(PAGE_RE.finditer(full_text))
    if not matches:
        return [(1, full_text)]

    pages = []
    for i, m in enumerate(matches):
        page_no = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(full_text)
        page_text = full_text[start:end].strip()
        pages.append((page_no, page_text))
    return pages


def build_documents_from_txt(file_path: str, filename: str, splitter) -> Tuple[List[Document], List[str]]:
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Try to infer original PDF name from header line
    source_pdf = None
    for line in content.splitlines()[:5]:
        if line.startswith("SOURCE_PDF:"):
            source_pdf = line.split("SOURCE_PDF:", 1)[1].strip()
            break
    if not source_pdf:
        source_pdf = filename.replace(".txt", ".pdf")

    pages = split_text_by_pages(content)
    docs, ids = [], []

    # Chunk per page to keep page metadata meaningful
    for (page_no, page_text) in pages:
        if not page_text or page_text.strip() in ["[NO_TEXT_EXTRACTED]"]:
            continue

        chunks = splitter.split_text(page_text)
        for chunk_i, chunk in enumerate(chunks, 1):
            if not chunk.strip():
                continue

            doc_id = f"{os.path.splitext(filename)[0]}_p{page_no}_c{chunk_i}"
            doc = Document(
                page_content=chunk,
                metadata={
                    "source": filename,            # txt file name
                    "source_pdf": source_pdf,      # original pdf name
                    "page": page_no,
                    "chunk": chunk_i,
                    "type": "content"
                }
            )
            docs.append(doc)
            ids.append(doc_id)

    return docs, ids


def build_documents_from_csv(csv_path: str, csv_file: str) -> Tuple[List[Document], List[str]]:
    docs, ids = [], []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader, 1):
            # If it's a review-like schema
            if "Review" in row or "review" in (k.lower() for k in row.keys()):
                content = (
                    f"Title: {row.get('Title', 'No Title')}\n"
                    f"Date: {row.get('Date', 'Unknown')}\n"
                    f"Rating: {row.get('Rating', 'N/A')}\n"
                    f"Review: {row.get('Review', row.get('review', ''))}\n"
                ).strip()
                meta = {
                    "source": csv_file,
                    "type": "review",
                    "title": row.get("Title", "No Title"),
                    "date": row.get("Date", "Unknown"),
                    "rating": row.get("Rating", "N/A"),
                    "row": idx
                }
            else:
                # Generic row serialization
                content = " | ".join([f"{k}: {v}" for k, v in row.items()]).strip()
                meta = {
                    "source": csv_file,
                    "type": "data",
                    "row": idx
                }

            doc_id = f"{os.path.splitext(csv_file)[0]}_row_{idx}"
            docs.append(Document(page_content=content, metadata=meta))
            ids.append(doc_id)

    return docs, ids


# -------------------------
# Main build/load
# -------------------------
print("🚀 Vector DB Setup\n")

if REBUILD_DB and os.path.exists(DB_LOCATION):
    print("🧹 REBUILD_DB=True → deleting existing DB folder...")
    shutil.rmtree(DB_LOCATION, ignore_errors=True)

embeddings = OllamaEmbeddings(model=EMBEDDING_MODEL)

# Connect/create
vector_store = Chroma(
    collection_name=COLLECTION_NAME,
    persist_directory=DB_LOCATION,
    embedding_function=embeddings
)

# Determine if we should add docs:
# If collection is empty or DB folder doesn't exist, we add.
try:
    existing_count = vector_store._collection.count()
except Exception:
    existing_count = 0

add_documents = (existing_count == 0)

print(f"📦 DB location: {DB_LOCATION}")
print(f"📚 Existing docs in collection: {existing_count}")
print(f"➕ Will add documents: {add_documents}\n")

documents: List[Document] = []
ids: List[str] = []

splitter = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
    length_function=len,
    separators=["\n\n", "\n", ".", "!", "?", ",", " ", ""]
)

if add_documents:
    # TXT files
    if os.path.exists(TXT_FOLDER):
        txt_files = [f for f in os.listdir(TXT_FOLDER) if f.lower().endswith(".txt")]
        print(f"📄 TXT files found: {len(txt_files)} in {TXT_FOLDER}")
        for f_name in txt_files:
            path = os.path.join(TXT_FOLDER, f_name)
            try:
                docs, doc_ids = build_documents_from_txt(path, f_name, splitter)
                documents.extend(docs)
                ids.extend(doc_ids)
                print(f"  ✅ {f_name}: {len(docs)} chunks")
            except Exception as e:
                print(f"  ❌ {f_name}: {e}")
    else:
        print(f"⚠️  TXT folder not found: {TXT_FOLDER}")

    # CSV files
    csv_candidates = []
    for folder in [CSV_FOLDER, TXT_FOLDER, "."]:
        if os.path.exists(folder):
            csv_candidates.extend(
                [(os.path.join(folder, x), x) for x in os.listdir(folder) if x.lower().endswith(".csv")]
            )

    # de-dupe by full path
    seen = set()
    csv_files = []
    for p, name in csv_candidates:
        if p not in seen:
            seen.add(p)
            csv_files.append((p, name))

    if csv_files:
        print(f"\n📊 CSV files found: {len(csv_files)}")
        for csv_path, csv_name in csv_files:
            try:
                docs, doc_ids = build_documents_from_csv(csv_path, csv_name)
                documents.extend(docs)
                ids.extend(doc_ids)
                print(f"  ✅ {csv_name}: {len(docs)} rows")
            except Exception as e:
                print(f"  ❌ {csv_name}: {e}")

    print(f"\n📌 Total docs to add: {len(documents)}")

    if documents:
        print("📥 Adding docs to Chroma...")
        vector_store.add_documents(documents=documents, ids=ids)
        print("✅ Added successfully!\n")
    else:
        print("⚠️  No documents created. Nothing added.\n")

# Retriever
retriever = vector_store.as_retriever(
    search_type="similarity",
    search_kwargs={"k": 6}
)

print("✅ Vector store is ready.\n")
