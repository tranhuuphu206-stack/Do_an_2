import shutil
import sys
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PERSIST_DIR = BASE_DIR / "chroma_db"
EMBEDDING_MODEL = "keepitreal/vietnamese-sbert"  # PHẢI giống với rag_core.py

MAX_CHUNK_CHARS = 900  # mục dài hơn mức này sẽ bị cắt nhỏ
CHUNK_OVERLAP = 100
MIN_CHUNK_CHARS = 40  # đoạn ngắn hơn mức này sẽ bị cảnh báo
HEADERS = [("#", "h1"), ("##", "h2"), ("###", "h3")]


def load_markdown_chunks(data_dir):
    """Đọc mọi file .md trong data_dir và trả về danh sách Document (mỗi cái là 1 đoạn)."""
    files = sorted(Path(data_dir).rglob("*.md"))
    header_splitter = MarkdownHeaderTextSplitter(HEADERS, strip_headers=True)
    size_splitter = RecursiveCharacterTextSplitter(
        chunk_size=MAX_CHUNK_CHARS,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    chunks = []
    for path in files:
        # utf-8-sig: Notepad hay lưu thêm ký tự BOM ở đầu file, cách này bỏ nó đi
        text = path.read_text(encoding="utf-8-sig")
        for section in header_splitter.split_text(text):
            body = section.page_content.strip()
            if not body:  # mục chỉ có tiêu đề, không có nội dung
                continue
            parts = [
                section.metadata.get(k) for k in ("h1", "h2", "h3") if section.metadata.get(k)
            ]
            # Phần chữ trước tiêu đề đầu tiên: lấy tên file làm tên mục
            section_path = " › ".join(parts) if parts else path.stem
            pieces = size_splitter.split_text(body) if len(body) > MAX_CHUNK_CHARS else [body]
            for piece in pieces:
                chunks.append(
                    Document(
                        # Ghi tên mục vào đầu mỗi đoạn để việc tìm kiếm hiểu được ngữ cảnh
                        page_content=f"Mục: {section_path}\n{piece}",
                        metadata={"source": str(path), "section": section_path},
                    )
                )
    return files, chunks


def print_summary(files, chunks):
    lengths = [len(c.page_content) for c in chunks]
    print(f"Đã đọc {len(files)} file .md -> {len(chunks)} đoạn.")
    if lengths:
        print(
            f"Độ dài đoạn: nhỏ nhất {min(lengths)}, trung bình {sum(lengths) // len(lengths)}, "
            f"lớn nhất {max(lengths)} ký tự."
        )
    short = [c for c in chunks if len(c.page_content) < MIN_CHUNK_CHARS + 10]
    for c in short:
        print(f"  ⚠ Đoạn rất ngắn ở mục '{c.metadata['section']}': nên bổ sung nội dung hoặc gộp mục.")


def main():
    preview = "--preview" in sys.argv

    if not DATA_DIR.exists():
        sys.exit(f"Không thấy thư mục {DATA_DIR}. Hãy tạo thư mục 'data' và bỏ file .md vào.")
    files, chunks = load_markdown_chunks(DATA_DIR)
    if not files:
        sys.exit(f"Không có file .md nào trong {DATA_DIR}.")
    if not chunks:
        sys.exit("Các file .md đều trống, chưa có nội dung để lưu.")

    print_summary(files, chunks)

    if preview:
        for i, c in enumerate(chunks, 1):
            print(f"\n----- Đoạn {i} ({c.metadata['source']}) -----\n{c.page_content}")
        print("\n(--preview: chưa ghi gì vào chroma_db)")
        return

    # Import nặng (tải model) để sau, để chế độ --preview chạy nhanh
    from langchain_community.vectorstores import Chroma
    from langchain_huggingface import HuggingFaceEmbeddings

    # Xóa bản cũ để không bị trùng dữ liệu (Chroma.from_documents chỉ cộng thêm vào bản cũ)
    if PERSIST_DIR.exists():
        try:
            shutil.rmtree(PERSIST_DIR)
        except PermissionError:
            sys.exit(
                "Không xóa được chroma_db cũ vì đang được dùng. "
                "Hãy tắt backend (uvicorn) rồi chạy lại lệnh này."
            )

    print("\nĐang nhúng và lưu vào ChromaDB (lần đầu có thể mất vài phút để tải model)...")
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=str(PERSIST_DIR),
    )
    print(f"\nĐã lưu thành công {len(chunks)} đoạn vào {PERSIST_DIR}")


if __name__ == "__main__":
    main()
