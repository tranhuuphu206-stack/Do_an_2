import logging
import os
import re
import tempfile
import threading
import time
import uuid
from typing import List, Literal, Optional

import jwt
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

import database
import security
from rag_core import (
    answer_from_document,
    ask,
    build_rag_chain,
    extract_pdf_text,
)

MAX_PDF_BYTES = 10 * 1024 * 1024  # 10MB
USERNAME_RE = re.compile(r"[A-Za-z0-9_.-]{3,30}")

app = FastAPI(title="Laptop & Thiết bị học tập API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

database.init_db()
rag_chain = build_rag_chain()


# ---------------------------------------------------------------------------
# Chuẩn hóa mọi lỗi HTTP / Validation về dạng {"reply": "..."} cho frontend
# ---------------------------------------------------------------------------
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    msg = exc.detail if isinstance(exc.detail, str) else "Yêu cầu không hợp lệ."
    if exc.status_code == 404 and msg == "Not Found":
        msg = "Không tìm thấy đường dẫn API."
    return JSONResponse(status_code=exc.status_code, content={"reply": msg})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"reply": "Dữ liệu gửi lên không hợp lệ, vui lòng kiểm tra lại."},
    )


# ---------------------------------------------------------------------------
# Chống dò mật khẩu: sai quá 5 lần trong 5 phút -> 429
# ---------------------------------------------------------------------------
MAX_LOGIN_FAILS = 5
LOGIN_WINDOW_SECONDS = 300
_login_fails = {}
_login_lock = threading.Lock()


def _check_rate_limit(username_key: str):
    now = time.time()
    with _login_lock:
        recent = [t for t in _login_fails.get(username_key, []) if now - t < LOGIN_WINDOW_SECONDS]
        _login_fails[username_key] = recent
        if len(recent) >= MAX_LOGIN_FAILS:
            raise HTTPException(
                status_code=429,
                detail="Bạn đã nhập sai mật khẩu quá 5 lần. Vui lòng thử lại sau ít phút.",
            )


def _record_login_fail(username_key: str):
    now = time.time()
    with _login_lock:
        recent = [t for t in _login_fails.get(username_key, []) if now - t < LOGIN_WINDOW_SECONDS]
        recent.append(now)
        _login_fails[username_key] = recent


def _clear_login_fail(username_key: str):
    with _login_lock:
        _login_fails.pop(username_key, None)


# ---------------------------------------------------------------------------
# Xác thực JWT (bắt buộc hoặc tùy chọn cho khách)
# ---------------------------------------------------------------------------
def _public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
        "created_at": user["created_at"],
    }


def _parse_bearer_user(auth_header: Optional[str]) -> dict:
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bạn cần đăng nhập để thực hiện thao tác này.")
    token = auth_header[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Token không hợp lệ.")

    payload = security.decode_token(token)
    if payload is None:
        # Phân biệt token hết hạn với token giả mạo
        try:
            unverified = jwt.decode(
                token,
                security.SECRET_KEY,
                algorithms=[security.ALGORITHM],
                options={"verify_exp": False},
            )
            if unverified.get("exp", 0) < time.time():
                raise HTTPException(
                    status_code=401,
                    detail="Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.",
                )
        except HTTPException:
            raise
        except Exception:
            pass
        raise HTTPException(status_code=401, detail="Token không hợp lệ.")

    try:
        user_id = int(payload["sub"])
        token_version = int(payload["tv"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Token không hợp lệ.")

    user = database.get_user_by_id(user_id)
    if not user or user["token_version"] != token_version:
        raise HTTPException(
            status_code=401,
            detail="Phiên đăng nhập không còn hiệu lực, vui lòng đăng nhập lại.",
        )
    return user


def require_user(request: Request) -> dict:
    return _parse_bearer_user(request.headers.get("Authorization"))


def optional_user(request: Request) -> Optional[dict]:
    auth_header = request.headers.get("Authorization")
    if auth_header is None:
        return None
    return _parse_bearer_user(auth_header)


# ---------------------------------------------------------------------------
# Bộ nhớ tạm cho file PDF (gắn user_id để cô lập giữa các tài khoản)
# ---------------------------------------------------------------------------
DOC_TTL_SECONDS = 60 * 60
MAX_DOCS = 20
_docs = {}
_docs_lock = threading.Lock()


def save_doc(user_id, name, text, pages, truncated):
    now = time.time()
    with _docs_lock:
        for k in [k for k, v in _docs.items() if now - v["last_used"] > DOC_TTL_SECONDS]:
            del _docs[k]
        while len(_docs) >= MAX_DOCS:
            del _docs[min(_docs, key=lambda k: _docs[k]["last_used"])]
        doc_id = uuid.uuid4().hex
        _docs[doc_id] = {
            "user_id": user_id,
            "name": name,
            "text": text,
            "pages": pages,
            "truncated": truncated,
            "last_used": now,
        }
    return doc_id


def get_doc(doc_id, user_id):
    now = time.time()
    with _docs_lock:
        doc = _docs.get(doc_id)
        if doc is None or doc["user_id"] != user_id:
            return None
        if now - doc["last_used"] > DOC_TTL_SECONDS:
            del _docs[doc_id]
            return None
        doc["last_used"] = now
        return doc


# ---------------------------------------------------------------------------
# Models dữ liệu
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str


class UpdateProfileRequest(BaseModel):
    display_name: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class DeleteAccountRequest(BaseModel):
    password: str


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=6000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: List[HistoryItem] = Field(default_factory=list)
    doc_id: Optional[str] = None
    conversation_id: Optional[str] = None


# ---------------------------------------------------------------------------
# API Tài khoản & Xác thực
# ---------------------------------------------------------------------------
@app.post("/api/auth/register", status_code=201)
def register_endpoint(req: RegisterRequest):
    if not USERNAME_RE.fullmatch(req.username):
        return JSONResponse(
            status_code=400,
            content={"reply": "Tên đăng nhập gồm 3–30 ký tự: chữ không dấu, số và dấu . _ -"},
        )
    if len(req.password) < 8 or len(req.password) > 128:
        return JSONResponse(
            status_code=400,
            content={"reply": "Mật khẩu phải từ 8 đến 128 ký tự."},
        )

    dn = (req.display_name or "").strip()
    if len(dn) > 40:
        return JSONResponse(
            status_code=400,
            content={"reply": "Tên hiển thị tối đa 40 ký tự."},
        )
    if not dn:
        dn = req.username

    pw_hash = security.hash_password(req.password)
    user = database.create_user(req.username, dn, pw_hash)
    if user is None:
        return JSONResponse(
            status_code=409,
            content={"reply": "Tên đăng nhập này đã có người sử dụng."},
        )

    token = security.create_token(user["id"], user["token_version"])
    return {"token": token, "user": _public_user(user)}


@app.post("/api/auth/login")
def login_endpoint(req: LoginRequest):
    key = req.username.strip().lower()
    _check_rate_limit(key)

    user = database.get_user_by_username(req.username.strip())
    stored_hash = user["password_hash"] if user else security.DUMMY_HASH
    valid = security.verify_password(req.password, stored_hash)

    if not user or not valid:
        _record_login_fail(key)
        return JSONResponse(
            status_code=401,
            content={"reply": "Sai tên đăng nhập hoặc mật khẩu."},
        )

    _clear_login_fail(key)
    token = security.create_token(user["id"], user["token_version"])
    return {"token": token, "user": _public_user(user)}


@app.get("/api/auth/me")
def me_endpoint(user: dict = Depends(require_user)):
    return {"user": _public_user(user)}


@app.patch("/api/auth/me")
def update_profile_endpoint(
    req: UpdateProfileRequest, user: dict = Depends(require_user)
):
    dn = req.display_name.strip()
    if not dn or len(dn) > 40:
        return JSONResponse(
            status_code=400,
            content={"reply": "Tên hiển thị phải từ 1 đến 40 ký tự."},
        )
    updated = database.update_display_name(user["id"], dn)
    return {"user": _public_user(updated)}


@app.post("/api/auth/change-password")
def change_password_endpoint(
    req: ChangePasswordRequest, user: dict = Depends(require_user)
):
    if not security.verify_password(req.current_password, user["password_hash"]):
        return JSONResponse(
            status_code=400,
            content={"reply": "Mật khẩu hiện tại không đúng."},
        )
    if len(req.new_password) < 8 or len(req.new_password) > 128:
        return JSONResponse(
            status_code=400,
            content={"reply": "Mật khẩu mới phải từ 8 đến 128 ký tự."},
        )
    if req.new_password == req.current_password:
        return JSONResponse(
            status_code=400,
            content={"reply": "Mật khẩu mới phải khác mật khẩu hiện tại."},
        )

    updated = database.update_password(
        user["id"], security.hash_password(req.new_password)
    )
    new_token = security.create_token(updated["id"], updated["token_version"])
    return {"token": new_token, "user": _public_user(updated)}


@app.post("/api/auth/delete-account")
def delete_account_endpoint(
    req: DeleteAccountRequest, user: dict = Depends(require_user)
):
    if not security.verify_password(req.password, user["password_hash"]):
        return JSONResponse(
            status_code=400,
            content={"reply": "Mật khẩu xác nhận không đúng."},
        )
    with _docs_lock:
        for k in [k for k, v in _docs.items() if v["user_id"] == user["id"]]:
            del _docs[k]
    database.delete_user(user["id"])
    return {"ok": True}


# ---------------------------------------------------------------------------
# API Lịch sử trò chuyện
# ---------------------------------------------------------------------------
@app.get("/api/conversations")
def list_conversations_endpoint(user: dict = Depends(require_user)):
    return {"conversations": database.list_conversations(user["id"])}


@app.get("/api/conversations/{conv_id}")
def get_conversation_endpoint(conv_id: str, user: dict = Depends(require_user)):
    conv = database.get_conversation(user["id"], conv_id)
    if not conv:
        return JSONResponse(
            status_code=404,
            content={"reply": "Không tìm thấy cuộc trò chuyện."},
        )
    return {**conv, "messages": database.get_messages(conv_id)}


@app.delete("/api/conversations/{conv_id}")
def delete_conversation_endpoint(conv_id: str, user: dict = Depends(require_user)):
    if not database.delete_conversation(user["id"], conv_id):
        return JSONResponse(
            status_code=404,
            content={"reply": "Không tìm thấy cuộc trò chuyện."},
        )
    return {"ok": True}


@app.delete("/api/conversations")
def delete_all_conversations_endpoint(user: dict = Depends(require_user)):
    deleted = database.delete_all_conversations(user["id"])
    return {"deleted": deleted}


# ---------------------------------------------------------------------------
# API Chat & Đọc PDF
# ---------------------------------------------------------------------------
def _make_title(text: str) -> str:
    clean = text.strip()
    return clean[:38] + ("..." if len(clean) > 38 else "")


def _ai_error_response(exc: Exception, fallback_msg: str) -> JSONResponse:
    msg = str(exc).lower()
    if "503" in msg or "unavailable" in msg or "high demand" in msg:
        return JSONResponse(
            status_code=503,
            content={"reply": "Hệ thống AI đang quá tải tạm thời, bạn vui lòng thử lại sau ít giây."},
        )
    if "429" in msg or "resource_exhausted" in msg or "quota" in msg:
        return JSONResponse(
            status_code=429,
            content={"reply": "Hệ thống đã hết hạn mức gọi AI tạm thời, bạn vui lòng thử lại sau."},
        )
    if "404" in msg or "not_found" in msg or "no longer available" in msg:
        return JSONResponse(
            status_code=500,
            content={"reply": "Model AI không khả dụng, quản trị viên cần cập nhật tên model."},
        )
    return JSONResponse(status_code=500, content={"reply": fallback_msg})


@app.post("/api/chat")
def chat_endpoint(req: ChatRequest, user: Optional[dict] = Depends(optional_user)):
    user_id = user["id"] if user else None
    conv = None
    if user and req.conversation_id:
        conv = database.get_conversation(user_id, req.conversation_id)
        if not conv:
            return JSONResponse(
                status_code=404,
                content={"reply": "Không tìm thấy cuộc trò chuyện."},
            )

    history = [{"role": h.role, "content": h.content} for h in req.history]
    try:
        if req.doc_id:
            doc = get_doc(req.doc_id, user_id)
            if doc is None:
                return JSONResponse(
                    status_code=410,
                    content={
                        "reply": "File bạn đã chọn đã hết hạn hoặc server vừa khởi động lại. "
                        "Hãy bấm Chức năng 2 để chọn lại file.",
                        "doc_expired": True,
                    },
                )
            reply = answer_from_document(
                doc["text"], req.question, history, doc["truncated"]
            )
            sources = [f"{doc['name']} ({doc['pages']} trang)"]
        else:
            result = ask(rag_chain, req.question, history)
            reply = result["answer"]
            sources = result["sources"]
    except Exception as exc:
        logging.exception("Lỗi khi xử lý câu hỏi")
        return _ai_error_response(exc, "Hệ thống đang gặp sự cố, bạn vui lòng thử lại sau.")

    resp = {"reply": reply, "sources": sources}
    if user:
        if conv is None:
            conv = database.create_conversation(user_id, _make_title(req.question))
        updated_at = database.add_exchange(
            conv["id"], req.question.strip(), reply, sources, doc_scope=req.doc_id
        )
        resp["conversation"] = {
            "id": conv["id"],
            "title": conv["title"],
            "updated_at": updated_at,
        }
    return resp


@app.post("/api/read-pdf")
def read_pdf_endpoint(
    file: UploadFile = File(...),
    question: str = Form(""),
    conversation_id: str = Form(""),
    user: Optional[dict] = Depends(optional_user),
):
    user_id = user["id"] if user else None
    conv = None
    if user and conversation_id.strip():
        conv = database.get_conversation(user_id, conversation_id.strip())
        if not conv:
            return JSONResponse(
                status_code=404,
                content={"reply": "Không tìm thấy cuộc trò chuyện."},
            )

    if not (file.filename or "").lower().endswith(".pdf"):
        return JSONResponse(status_code=400, content={"reply": "Chỉ nhận file PDF."})

    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        return JSONResponse(
            status_code=400, content={"reply": "File lớn hơn 10MB, hãy chọn file nhỏ hơn."}
        )
    if not data.startswith(b"%PDF-"):
        return JSONResponse(status_code=400, content={"reply": "File không phải PDF hợp lệ."})

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        doc = extract_pdf_text(tmp_path)
        if not doc["text"]:
            return JSONResponse(
                status_code=400,
                content={
                    "reply": "Không đọc được chữ trong file này (có thể là file scan hoặc toàn ảnh).",
                    "sources": [],
                },
            )
        q_clean = question.strip()
        reply = answer_from_document(doc["text"], q_clean, [], doc["truncated"])
        doc_id = save_doc(
            user_id, file.filename, doc["text"], doc["pages"], doc["truncated"]
        )
        sources = [f"{file.filename} ({doc['pages']} trang)"]
    except Exception as exc:
        logging.exception("Lỗi khi đọc PDF")
        return _ai_error_response(exc, "Không đọc được file PDF này. Bạn thử file khác nhé.")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

    resp = {"reply": reply, "sources": sources, "doc_id": doc_id}
    if user:
        user_msg_text = (
            f'Đọc file "{file.filename}" và trả lời: {q_clean}'
            if q_clean
            else f'Đọc file "{file.filename}"'
        )
        if conv is None:
            conv = database.create_conversation(user_id, _make_title(user_msg_text))
        updated_at = database.add_exchange(
            conv["id"], user_msg_text, reply, sources, doc_scope=doc_id
        )
        resp["conversation"] = {
            "id": conv["id"],
            "title": conv["title"],
            "updated_at": updated_at,
        }
    return resp