# Chatbot AI Tư Vấn Mua Laptop & Thiết Bị Học Tập

Hệ thống web chatbot ứng dụng kiến trúc **RAG (Retrieval-Augmented Generation)** hỗ trợ học sinh, sinh viên tra cứu thông số kỹ thuật, lựa chọn laptop, phụ kiện điện tử và dụng cụ học tập theo nhu cầu và ngân sách, đồng thời hỗ trợ hỏi đáp trực tiếp trên tài liệu PDF do người dùng tải lên.

---

## 1. Kiến trúc hệ thống & Luồng xử lý

Hệ thống được tổ chức theo mô hình **Client – Server** gồm 3 tầng chính:

1. **Frontend (`chatbot-frontend/`):** Ứng dụng **ReactJS (Vite)** chạy tại cổng `5173`. Hỗ trợ hai chế độ hoạt động:
   - **Khách vãng lai (Guest):** Chat tư vấn và hỏi đáp trên file PDF; lịch sử lưu tạm trên `localStorage` của trình duyệt.
   - **Thành viên (Authenticated):** Đăng ký, đăng nhập, quản lý tài khoản và đồng bộ lịch sử hội thoại vĩnh viễn qua JWT (`Bearer Token`).
2. **API Gateway & Bảo mật (`chatbot-backend/main.py`, `security.py`):** **Uvicorn** (ASGI Server) tiếp nhận kết nối HTTP tại cổng `8000` và chuyển cho **FastAPI** kiểm duyệt CORS, xác thực JWT và kiểm tra dữ liệu đầu vào bằng Pydantic.
3. **Lõi AI, Truy xuất & Lưu trữ (`rag_core.py`, `database.py`, `build_vectordb.py`):**
   - **Luồng tri thức nền (Static RAG):** Câu hỏi của người dùng được biến đổi thành vector 768 chiều bằng mô hình nhúng tiếng Việt cục bộ `keepitreal/vietnamese-sbert` để truy vấn các đoạn văn bản liên quan nhất từ **ChromaDB** (`chroma_db/`), sau đó gửi kèm ngữ cảnh sang **Google Gemini** để sinh câu trả lời kèm trích dẫn nguồn.
   - **Luồng đọc tài liệu theo phiên (Ephemeral Document Q&A):** Khi người dùng tải file PDF qua `/api/read-pdf`, hệ thống trích xuất văn bản bằng `PyPDFLoader` (giới hạn 60.000 ký tự) và lưu tạm trên **RAM (`_docs`)** gắn với `doc_id` cùng thời gian sống **TTL 60 phút** — giúp phản hồi tức thì, tránh làm nhiễu kho `chroma_db/` dùng chung và không để lại rác dữ liệu trên ổ đĩa.
   - **Lưu trữ bền vững:** **SQLite** (`chatbot.db`) lưu thông tin người dùng, hội thoại và tin nhắn với ràng buộc khóa ngoại `ON DELETE CASCADE`.

---

## 2. Cấu trúc thư mục dự án

```text
├── .gitignore
├── README.md
├── chatbot-backend/
│   ├── data/                      # Kho tri thức nguồn dạng Markdown (*.md)
│   ├── tests/                     # Bộ kiểm thử tự động ngoại tuyến
│   │   ├── fakes.py               # Giả lập Gemini, ChromaDB & Embedding
│   │   ├── sample.pdf             # Tài liệu PDF mẫu phục vụ kiểm thử
│   │   ├── test_backend.py        # 76 phép kiểm thử tích hợp API & bảo mật
│   │   └── test_markdown_chunks.py# 12 phép kiểm thử đơn vị bộ chia Markdown
│   ├── build_vectordb.py          # Script chia nhỏ file Markdown và dựng ChromaDB
│   ├── database.py                # Quản lý kết nối và truy vấn SQLite
│   ├── main.py                    # Khởi tạo FastAPI, middleware và các REST API
│   ├── rag_core.py                # Pipeline RAG, quản lý PDF trên RAM & gọi Gemini
│   ├── security.py                # Băm mật khẩu (scrypt) và xử lý JWT (HS256)
│   ├── requirements.txt           # Danh sách thư viện Python
│   └── .env.example               # Mẫu cấu hình biến môi trường
└── chatbot-frontend/
    ├── src/                       # Mã nguồn giao diện ReactJS
    ├── index.html
    └── package.json               # Danh sách thư viện Node.js
```

---

## 3. Cơ chế bảo mật & Kiểm soát truy cập

- **Băm mật khẩu một chiều:** Sử dụng `hashlib.scrypt` kết hợp muối ngẫu nhiên (`os.urandom`) riêng cho từng tài khoản và so sánh chuỗi băm bằng `hmac.compare_digest`.
- **Quản lý phiên phi trạng thái (Stateless JWT):** Token ký bằng thuật toán `HS256`, chỉ chứa định danh người dùng (`sub`), phiên bản token (`tv`) và thời hạn (`exp`). Khi người dùng đổi mật khẩu, `token_version` tăng lên để vô hiệu hóa ngay lập tức toàn bộ token cũ.
- **Cô lập dữ liệu theo quyền sở hữu (Ownership Isolation):** Hệ thống không phân chia vai trò quản trị trên giao diện web; mọi thao tác xem, đổi tên hoặc xóa lịch sử hội thoại đều được kiểm tra khớp chặt chẽ với `user_id` trích xuất từ JWT.
- **Chống tấn công dò mật khẩu & Injection:** Giới hạn tối đa 5 lần đăng nhập sai liên tiếp (trả về mã lỗi `429`), thống nhất thông báo lỗi khi sai tài khoản/mật khẩu và sử dụng truy vấn tham số hóa (Parameterized Queries) trên SQLite.

---

## 4. Hướng dẫn cài đặt và chạy dự án

### Yêu cầu môi trường

- **Python 3.11 hoặc 3.12** (khuyến nghị, tương thích đầy đủ với PyTorch và ChromaDB)
- **Node.js 18+** và **npm**
- **Google Gemini API Key**

### Bước 1: Thiết lập và chạy Backend

```bash
cd chatbot-backend

# 1. Tạo và kích hoạt môi trường ảo
python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

# 2. Cài đặt thư viện
pip install -r requirements.txt

# 3. Tạo file cấu hình môi trường từ file mẫu và điền GEMINI_API_KEY, JWT_SECRET
cp .env.example .env

# 4. Xây dựng cơ sở dữ liệu vector ChromaDB từ thư mục data/
python build_vectordb.py

# 5. Khởi chạy máy chủ API tại [http://127.0.0.1:8000](http://127.0.0.1:8000)
uvicorn main:app --reload
```

### Bước 2: Thiết lập và chạy Frontend

Mở một cửa sổ terminal mới tại thư mục gốc của dự án:

```bash
cd chatbot-frontend

# 1. Cài đặt thư viện
npm install

# 2. Khởi chạy giao diện tại http://localhost:5173
npm run dev
```

---

## 5. Kiểm thử tự động (Automated Testing)

Dự án tích hợp sẵn bộ kiểm thử tự động trong `chatbot-backend/tests/` sử dụng cơ chế giả lập (`fakes.py`) nên có thể chạy ngoại tuyến hoàn toàn mà không cần kết nối Internet hay tiêu tốn hạn mức Gemini API:

```bash
cd chatbot-backend
# Đảm bảo đã kích hoạt môi trường ảo (venv)
python tests/test_backend.py
python tests/test_markdown_chunks.py
```

Kết quả đạt chuẩn khi terminal hiển thị đầy đủ:

- `BACKEND: 76 phép kiểm tra đều PASS`
- `MARKDOWN: 12 phép kiểm tra đều PASS`

---

## 6. Danh sách API chính

| Phương thức | Đường dẫn                   | Xác thực     | Chức năng                                            |
| :---------- | :-------------------------- | :----------- | :--------------------------------------------------- |
| `POST`      | `/api/auth/register`        | Công khai    | Đăng ký tài khoản mới                                |
| `POST`      | `/api/auth/login`           | Công khai    | Đăng nhập và nhận JWT                                |
| `GET`       | `/api/auth/me`              | Bắt buộc JWT | Lấy thông tin tài khoản hiện tại                     |
| `PATCH`     | `/api/auth/me`              | Bắt buộc JWT | Cập nhật tên hiển thị                                |
| `POST`      | `/api/auth/change-password` | Bắt buộc JWT | Đổi mật khẩu và cấp lại JWT mới                      |
| `POST`      | `/api/auth/delete-account`  | Bắt buộc JWT | Xóa vĩnh viễn tài khoản và toàn bộ dữ liệu           |
| `POST`      | `/api/chat`                 | Tùy chọn JWT | Gửi câu hỏi tư vấn (RAG hoặc hỏi tiếp trên `doc_id`) |
| `POST`      | `/api/read-pdf`             | Tùy chọn JWT | Tải lên file PDF vào RAM và hỏi đáp nội dung         |
| `GET`       | `/api/conversations`        | Bắt buộc JWT | Lấy danh sách hội thoại của người dùng               |
| `GET`       | `/api/conversations/{id}`   | Bắt buộc JWT | Xem chi tiết tin nhắn trong một hội thoại            |
| `DELETE`    | `/api/conversations/{id}`   | Bắt buộc JWT | Xóa một hội thoại (`CASCADE` tin nhắn)               |
| `DELETE`    | `/api/conversations`        | Bắt buộc JWT | Xóa toàn bộ lịch sử hội thoại                        |
