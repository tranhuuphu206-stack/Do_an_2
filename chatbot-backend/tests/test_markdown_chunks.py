"""Kiểm thử cách build_vectordb.py chia file Markdown thành các đoạn (không cần tải model).

Chạy:  cd chatbot-backend  rồi  python tests/test_markdown_chunks.py
"""
import os, sys, tempfile
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import build_vectordb as bv

n = 0
def check(name, cond, extra=""):
    global n
    print(("PASS" if cond else "FAIL"), name, (extra if not cond else ""))
    if not cond: sys.exit(1)
    n += 1

tmp = Path(tempfile.mkdtemp())
(tmp / "sub").mkdir()
long_text = " ".join(f"Câu số {i} nói về cấu hình máy." for i in range(120))   # dài hơn 900 ký tự
(tmp / "a.md").write_bytes(("\ufeff" + """Lời mở đầu trước tiêu đề.

# Laptop

## RAM

Nên chọn 16GB.

## Tổng quan

### Pin

Chọn pin trên 50Wh.

## Bảng giá

| Nhóm | Giá |
|---|---|
| Cơ bản | 10-15 triệu |
| Đồ họa | 25-50 triệu |

## Mục dài

""" + long_text + "\n").encode("utf-8"))
(tmp / "sub" / "b.md").write_text("# Phụ kiện\n\nChuột không dây giá 150-600 nghìn.\n", encoding="utf-8")
(tmp / "ghi_chu.txt").write_text("# không phải md\n\nbỏ qua", encoding="utf-8")
(tmp / "rong.md").write_text("# Chỉ có tiêu đề\n", encoding="utf-8")

files, chunks = bv.load_markdown_chunks(tmp)
secs = [c.metadata["section"] for c in chunks]
check("chỉ đọc file .md (kể cả thư mục con), bỏ qua .txt", sorted(f.name for f in files) == ["a.md", "b.md", "rong.md"])
check("file chỉ có tiêu đề không tạo đoạn nào", not any("Chỉ có tiêu đề" in s for s in secs))
check("BOM ở đầu file không làm hỏng", all("\ufeff" not in c.page_content for c in chunks))
check("chữ trước tiêu đề đầu tiên lấy tên file làm tên mục", "a" in secs and any("Lời mở đầu" in c.page_content for c in chunks if c.metadata["section"] == "a"))
check("tên mục dạng đường dẫn tiêu đề", "Laptop › RAM" in secs and "Laptop › Tổng quan › Pin" in secs, str(secs))
check("mục chỉ có tiêu đề con ('Tổng quan') bị bỏ", "Laptop › Tổng quan" not in secs)
ram = [c for c in chunks if c.metadata["section"] == "Laptop › RAM"][0]
check("đoạn bắt đầu bằng 'Mục: ...' rồi tới nội dung", ram.page_content == "Mục: Laptop › RAM\nNên chọn 16GB.", ram.page_content)
table = [c for c in chunks if c.metadata["section"] == "Laptop › Bảng giá"][0]
check("bảng giữ nguyên trong 1 đoạn", "Cơ bản" in table.page_content and "25-50 triệu" in table.page_content)
longs = [c for c in chunks if c.metadata["section"] == "Laptop › Mục dài"]
check("mục quá dài bị cắt thành nhiều đoạn", len(longs) >= 3, str(len(longs)))
check("  mỗi đoạn cắt vẫn mang tên mục và không vượt giới hạn quá nhiều", all(c.page_content.startswith("Mục: Laptop › Mục dài\n") and len(c.page_content) <= bv.MAX_CHUNK_CHARS + 60 for c in longs), str([len(c.page_content) for c in longs]))
check("metadata nguồn là đường dẫn file", all(c.metadata["source"].endswith(".md") for c in chunks))
check("file ở thư mục con được đọc", "Phụ kiện" in secs)
print(f"\nMARKDOWN: {n} phép kiểm tra đều PASS")
