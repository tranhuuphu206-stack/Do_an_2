"""Kiểm thử backend (không cần mạng, không cần API key): Gemini và Chroma được giả lập.

Chạy:  cd chatbot-backend  rồi  python tests/test_backend.py
Cần:   pip install httpx   (TestClient của FastAPI dùng httpx)
"""
import os, sys, tempfile, time, sqlite3, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)                    # để import fakes
sys.path.insert(0, os.path.dirname(HERE))   # để import main, database, security
tmpdir = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(tmpdir, "test.db")
os.environ["JWT_SECRET"] = "x" * 48
import fakes; fakes.install()
import jwt
from fastapi.testclient import TestClient
import main, database, security

c = TestClient(main.app)
n_pass = 0
def check(name, cond, extra=""):
    global n_pass
    print(("PASS" if cond else "FAIL"), name, (extra if not cond else ""))
    if not cond: sys.exit(1)
    n_pass += 1
def reg(u, p="matkhau123", dn=None):
    return c.post("/api/auth/register", json={"username":u,"password":p,"display_name":dn})
def H(tok): return {"Authorization": f"Bearer {tok}"}

# ---------- đăng ký ----------
r = reg("phu", dn="Trần Hữu Phú"); j = r.json()
check("đăng ký thành công (201)", r.status_code==201 and j["user"]["username"]=="phu" and j["user"]["display_name"]=="Trần Hữu Phú" and j["token"])
check("  không lộ mật khẩu/hash trong phản hồi", "password" not in json.dumps(j))
tokA = j["token"]
r = reg("PHU"); check("trùng tên (không phân biệt hoa/thường) -> 409", r.status_code==409, r.text)
check("tên có ký tự lạ -> 400", reg("a b").status_code==400 and reg("ab").status_code==400 and reg("phú").status_code==400)
check("mật khẩu ngắn -> 400", reg("user2","1234567").status_code==400)
check("tên có xuống dòng không lọt regex", reg("abc\n").status_code in (201,400) and database.get_user_by_username("abc\n") is None)
check("tên hiển thị trống -> dùng username", reg("user3").json()["user"]["display_name"]=="user3")
with database.db() as cn:
    h = cn.execute("select password_hash from users where username='phu'").fetchone()[0]
check("mật khẩu được băm (scrypt), không lưu chữ thường", h.startswith("scrypt$") and "matkhau123" not in h)
reg("same1", "samepass123"); reg("same2", "samepass123")
with database.db() as cn:
    hs = [r[0] for r in cn.execute("select password_hash from users where username in ('same1','same2')")]
check("cùng mật khẩu nhưng hash khác nhau (muối riêng)", hs[0]!=hs[1])

# ---------- đăng nhập ----------
r = c.post("/api/auth/login", json={"username":"PHU","password":"matkhau123"}); j=r.json()
check("đăng nhập đúng (tên không phân biệt hoa/thường)", r.status_code==200 and j["user"]["username"]=="phu")
r = c.post("/api/auth/login", json={"username":"phu","password":"saimk"})
check("sai mật khẩu -> 401", r.status_code==401 and r.json()["reply"]=="Sai tên đăng nhập hoặc mật khẩu.")
r2 = c.post("/api/auth/login", json={"username":"khongco","password":"saimk"})
check("tên không tồn tại -> cùng thông báo (không lộ tên nào có)", r2.status_code==401 and r2.json()==r.json())
r = c.post("/api/auth/login", json={"username":"' OR 1=1 --","password":"x"})
check("SQL injection vào ô tên -> 401, DB nguyên vẹn", r.status_code==401 and database.get_user_by_username("phu") is not None)
# giới hạn đăng nhập sai
for i in range(5): c.post("/api/auth/login", json={"username":"victim","password":"sai"})
r = c.post("/api/auth/login", json={"username":"victim","password":"sai"})
check("sai quá 5 lần -> 429", r.status_code==429, str(r.status_code))
reg("victim2"); 
for i in range(3): c.post("/api/auth/login", json={"username":"victim2","password":"sai"})
r = c.post("/api/auth/login", json={"username":"victim2","password":"matkhau123"})
check("sai ít hơn 5 lần rồi đúng -> vào được", r.status_code==200)

# ---------- token ----------
r = c.get("/api/auth/me", headers=H(tokA)); check("/me với token đúng", r.status_code==200 and r.json()["user"]["username"]=="phu")
check("/me không token -> 401", c.get("/api/auth/me").status_code==401)
check("/me token rác -> 401", c.get("/api/auth/me", headers=H("abc.def.ghi")).status_code==401)
bad = jwt.encode({"sub":"1","tv":0,"exp":int(time.time())+999}, "khoa-khac-"*5, algorithm="HS256")
check("token ký bằng khóa khác -> 401", c.get("/api/auth/me", headers=H(bad)).status_code==401)
exp = jwt.encode({"sub":"1","tv":0,"exp":int(time.time())-10}, os.environ["JWT_SECRET"], algorithm="HS256")
r = c.get("/api/auth/me", headers=H(exp)); check("token hết hạn -> 401", r.status_code==401 and "hết hạn" in r.json()["reply"])
none_tok = jwt.encode({"sub":"1","tv":0}, "", algorithm="none")
check("token alg=none -> 401", c.get("/api/auth/me", headers=H(none_tok)).status_code==401)
check("Authorization sai dạng -> 401", c.get("/api/auth/me", headers={"Authorization":"Basic xxx"}).status_code==401)

# ---------- chat khách (không đăng nhập) ----------
r = c.post("/api/chat", json={"question":"RAM bao nhiêu?"}); j=r.json()
check("khách chat bình thường, không lưu DB", r.status_code==200 and j["reply"].startswith("ANSWER") and "conversation" not in j)
with database.db() as cn: check("  DB chưa có tin nhắn nào", cn.execute("select count(*) from messages").fetchone()[0]==0)
check("token sai khi chat -> 401 (frontend sẽ đăng xuất)", c.post("/api/chat", json={"question":"a"}, headers=H("rac")).status_code==401)

# ---------- chat khi đã đăng nhập: lưu theo tài khoản ----------
r = c.post("/api/chat", json={"question":"Sinh viên nên mua laptop nào?"}, headers=H(tokA)); j=r.json()
conv = j["conversation"]
check("chat đăng nhập -> tạo cuộc trò chuyện", r.status_code==200 and len(conv["id"])==32 and conv["title"]=="Sinh viên nên mua laptop nào?")
r = c.post("/api/chat", json={"question":"giá bao nhiêu?","conversation_id":conv["id"],
        "history":[{"role":"user","content":"Sinh viên nên mua laptop nào?"},{"role":"assistant","content":j["reply"]}]}, headers=H(tokA)); j2=r.json()
check("câu 2 nối vào cùng cuộc trò chuyện, vẫn nhớ hội thoại", j2["conversation"]["id"]==conv["id"] and "hist=2" in j2["reply"])
r = c.get(f"/api/conversations/{conv['id']}", headers=H(tokA)); j3=r.json()
check("đọc lại: 4 tin theo đúng thứ tự", [m["role"] for m in j3["messages"]]==["user","bot","user","bot"] and j3["messages"][2]["text"]=="giá bao nhiêu?")
check("  có nguồn tham khảo", j3["messages"][1]["sources"]==["Laptop.pdf (trang 4)"])
r = c.get("/api/conversations", headers=H(tokA)); lst = r.json()["conversations"]
check("danh sách cuộc trò chuyện", len(lst)==1 and lst[0]["id"]==conv["id"])
long_q = "x"*100
r = c.post("/api/chat", json={"question":long_q}, headers=H(tokA)); t = r.json()["conversation"]["title"]
check("tiêu đề dài bị cắt 38 ký tự + ...", t==("x"*38+"..."))
check("danh sách mới nhất ở đầu", c.get("/api/conversations", headers=H(tokA)).json()["conversations"][0]["title"]==t)

# ---------- cách ly dữ liệu giữa các tài khoản ----------
tokB = reg("ban_b").json()["token"]
check("B không thấy hội thoại của A", c.get("/api/conversations", headers=H(tokB)).json()["conversations"]==[])
check("B đọc hội thoại của A -> 404", c.get(f"/api/conversations/{conv['id']}", headers=H(tokB)).status_code==404)
check("B xóa hội thoại của A -> 404", c.delete(f"/api/conversations/{conv['id']}", headers=H(tokB)).status_code==404)
check("B chat vào hội thoại của A -> 404", c.post("/api/chat", json={"question":"hack","conversation_id":conv["id"]}, headers=H(tokB)).status_code==404)
with database.db() as cn: n = cn.execute("select count(*) from messages where conversation_id=?", (conv["id"],)).fetchone()[0]
check("  hội thoại của A không bị thay đổi", n==4, str(n))
check("khách không xem được lịch sử -> 401", c.get("/api/conversations").status_code==401)
check("id hội thoại chứa SQL -> 404 an toàn", c.get("/api/conversations/' OR '1'='1", headers=H(tokA)).status_code==404)

# ---------- lỗi AI không lưu vào lịch sử ----------
with database.db() as cn: before = cn.execute("select count(*) from messages").fetchone()[0]
fakes.FAIL["primary"] = "503 UNAVAILABLE high demand"
r = c.post("/api/chat", json={"question":"a","conversation_id":conv["id"]}, headers=H(tokA))
fakes.FAIL["primary"] = None
with database.db() as cn: after = cn.execute("select count(*) from messages").fetchone()[0]
check("AI quá tải -> 503 và không lưu tin nhắn nào", r.status_code==503 and before==after)

# ---------- đọc PDF khi đã đăng nhập ----------
pdf = open(os.path.join(HERE, "sample.pdf"), "rb").read()
r = c.post("/api/read-pdf", files={"file":("tai_lieu.pdf",pdf,"application/pdf")}, data={"question":"RAM mấy GB?","conversation_id":""}, headers=H(tokA)); j=r.json()
check("đọc PDF lưu thành hội thoại mới", r.status_code==200 and j["doc_id"] and j["conversation"]["title"].startswith('Đọc file "tai_lieu.pdf"'))
msgs = c.get(f"/api/conversations/{j['conversation']['id']}", headers=H(tokA)).json()["messages"]
check("  tin nhắn lưu kèm mã file (docId)", len(msgs)==2 and msgs[0]["docId"]==j["doc_id"] and msgs[1]["docId"]==j["doc_id"] and msgs[0]["text"]=='Đọc file "tai_lieu.pdf" và trả lời: RAM mấy GB?')
r = c.post("/api/chat", json={"question":"còn pin?","doc_id":j["doc_id"],"conversation_id":j["conversation"]["id"]}, headers=H(tokA))
check("hỏi tiếp trên file, lưu cùng hội thoại", r.json()["conversation"]["id"]==j["conversation"]["id"] and r.json()["reply"].startswith("DOC"))
r = c.post("/api/read-pdf", files={"file":("a.pdf",pdf,"application/pdf")}, data={"conversation_id":conv["id"]}, headers=H(tokB))
check("B đọc PDF vào hội thoại của A -> 404", r.status_code==404)
r = c.post("/api/read-pdf", files={"file":("a.pdf",pdf,"application/pdf")}); check("khách đọc PDF vẫn được, không lưu DB", r.status_code==200 and "conversation" not in r.json())

# ---------- quản lý tài khoản ----------
r = c.patch("/api/auth/me", json={"display_name":"  Tên Mới  "}, headers=H(tokA))
check("đổi tên hiển thị", r.status_code==200 and r.json()["user"]["display_name"]=="Tên Mới")
check("tên hiển thị rỗng/quá dài -> 400", c.patch("/api/auth/me", json={"display_name":"  "}, headers=H(tokA)).status_code==400 and c.patch("/api/auth/me", json={"display_name":"a"*41}, headers=H(tokA)).status_code==400)
r = c.post("/api/auth/change-password", json={"current_password":"sai","new_password":"matkhaumoi1"}, headers=H(tokA))
check("đổi mật khẩu: sai mật khẩu cũ -> 400 (không phải 401)", r.status_code==400)
check("đổi mật khẩu: mới quá ngắn -> 400", c.post("/api/auth/change-password", json={"current_password":"matkhau123","new_password":"123"}, headers=H(tokA)).status_code==400)
check("đổi mật khẩu: trùng mật khẩu cũ -> 400", c.post("/api/auth/change-password", json={"current_password":"matkhau123","new_password":"matkhau123"}, headers=H(tokA)).status_code==400)
r = c.post("/api/auth/change-password", json={"current_password":"matkhau123","new_password":"matkhaumoi1"}, headers=H(tokA)); j=r.json(); tokA2=j["token"]
check("đổi mật khẩu thành công, nhận token mới", r.status_code==200 and tokA2 and tokA2!=tokA)
check("  token cũ hết hiệu lực ngay", c.get("/api/auth/me", headers=H(tokA)).status_code==401)
check("  token mới dùng được", c.get("/api/auth/me", headers=H(tokA2)).status_code==200)
check("  đăng nhập bằng mật khẩu cũ thất bại, mật khẩu mới thành công",
      c.post("/api/auth/login", json={"username":"phu","password":"matkhau123"}).status_code==401 and
      c.post("/api/auth/login", json={"username":"phu","password":"matkhaumoi1"}).status_code==200)

# xóa 1 cuộc trò chuyện, xóa tất cả
check("xóa 1 cuộc trò chuyện", c.delete(f"/api/conversations/{conv['id']}", headers=H(tokA2)).status_code==200 and c.get(f"/api/conversations/{conv['id']}", headers=H(tokA2)).status_code==404)
with database.db() as cn: orphan = cn.execute("select count(*) from messages where conversation_id=?", (conv["id"],)).fetchone()[0]
check("  tin nhắn bị xóa theo (CASCADE)", orphan==0)
nlist = len(c.get("/api/conversations", headers=H(tokA2)).json()["conversations"])
r = c.delete("/api/conversations", headers=H(tokA2))
check("xóa toàn bộ lịch sử", r.status_code==200 and r.json()["deleted"]==nlist and c.get("/api/conversations", headers=H(tokA2)).json()["conversations"]==[])
tokB_conv = c.post("/api/chat", json={"question":"của B"}, headers=H(tokB)).json()["conversation"]["id"]
check("  lịch sử của B không bị ảnh hưởng", len(c.get("/api/conversations", headers=H(tokB)).json()["conversations"])==1)

# xóa tài khoản
check("xóa tài khoản: sai mật khẩu -> 400", c.post("/api/auth/delete-account", json={"password":"sai"}, headers=H(tokA2)).status_code==400)
c.post("/api/chat", json={"question":"sắp bị xóa"}, headers=H(tokA2))
uid = main.database.get_user_by_username("phu")["id"]
r = c.post("/api/auth/delete-account", json={"password":"matkhaumoi1"}, headers=H(tokA2))
check("xóa tài khoản đúng mật khẩu", r.status_code==200 and database.get_user_by_username("phu") is None)
with database.db() as cn:
    left = cn.execute("select count(*) from conversations where user_id=?", (uid,)).fetchone()[0]
check("  dữ liệu của tài khoản bị xóa sạch", left==0)
check("  token cũ không dùng được nữa", c.get("/api/auth/me", headers=H(tokA2)).status_code==401)
check("  tài khoản B còn nguyên", len(c.get("/api/conversations", headers=H(tokB)).json()["conversations"])==1)
check("  tên cũ đăng ký lại được", reg("phu").status_code==201)

# ---------- CORS ----------
r = c.options("/api/chat", headers={"Origin":"http://localhost:5173","Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"authorization,content-type"})
check("CORS cho phép header Authorization từ cổng 5173", r.status_code==200 and "authorization" in r.headers.get("access-control-allow-headers","").lower() and r.headers.get("access-control-allow-origin")=="http://localhost:5173", str(r.headers))
r = c.options("/api/chat", headers={"Origin":"http://evil.example","Access-Control-Request-Method":"POST"})
check("CORS chặn origin lạ", r.headers.get("access-control-allow-origin") is None)
r = c.options("/api/conversations", headers={"Origin":"http://localhost:5173","Access-Control-Request-Method":"DELETE"})
check("CORS cho phép DELETE/PATCH", r.status_code==200 and "DELETE" in r.headers.get("access-control-allow-methods",""))

# ---------- lỗi từ Gemini được báo rõ ràng ----------
fakes.FAIL["primary"] = "503 UNAVAILABLE. This model is currently experiencing high demand."
r = c.post("/api/chat", json={"question":"RAM bao nhiêu?"})
check("Gemini quá tải (503) -> mã 503 kèm câu giải thích", r.status_code==503 and "quá tải" in r.json()["reply"], r.text)
fakes.FAIL["primary"] = "429 RESOURCE_EXHAUSTED quota"
check("hết hạn mức -> mã 429", c.post("/api/chat", json={"question":"a"}).status_code==429)
fakes.FAIL["primary"] = "404 NOT_FOUND model is no longer available"
r = c.post("/api/chat", json={"question":"a"})
check("model bị ngừng -> báo cần cập nhật tên model", r.status_code==500 and "cập nhật tên model" in r.json()["reply"], r.text)
fakes.FAIL["primary"] = None
check("hồi phục -> chạy lại bình thường", c.post("/api/chat", json={"question":"RAM bao nhiêu?"}).status_code==200)

# ---------- nhãn nguồn tham khảo: Markdown và PDF ----------
from langchain_core.documents import Document
import rag_core
check("nhãn nguồn Markdown: tên file › tên mục", rag_core._source_label(Document(page_content="x", metadata={"source":"data\\kien_thuc.md","section":"Laptop › RAM"}))=="kien_thuc.md › Laptop › RAM")
check("nhãn nguồn PDF: tên file (trang N)", rag_core._source_label(Document(page_content="x", metadata={"source":"D:\\data\\a.pdf","page":2}))=="a.pdf (trang 3)")
check("nhãn nguồn thiếu thông tin vẫn không lỗi", rag_core._source_label(Document(page_content="x", metadata={}))=="?")

# ---------- định dạng lỗi ----------
check("lỗi 422 có {reply}", "reply" in c.post("/api/chat", json={"question":""}).json())
check("lỗi 404 có {reply}", "reply" in c.get("/api/khong-co").json())
print(f"\nBACKEND: {n_pass} phép kiểm tra đều PASS")
