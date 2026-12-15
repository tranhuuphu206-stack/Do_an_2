import { useEffect, useRef, useState } from "react";
import "./App.css";
import { api, clearToken, errorText, getToken, setToken } from "./api";
import AccountDialog from "./AccountDialog";
import AuthDialog from "./AuthDialog";

// Câu hỏi cứng cho "Chức năng 1" - sửa tại đây nếu muốn đổi câu hỏi
const FIXED_QUESTION = "Sinh viên nên mua laptop RAM bao nhiêu?";

const MAX_PDF_MB = 10;

// Chỉ gửi kèm tối đa 8 tin gần nhất (4 lượt hỏi - đáp) để bot nhớ hội thoại
const MAX_HISTORY = 8;

// Khóa lưu lịch sử chat của KHÁCH (chưa đăng nhập) trên trình duyệt.
// Khi đã đăng nhập, lịch sử được lưu trong database SQLite ở server.
const STORAGE_KEY = "chatbot_sessions_v1";

const WELCOME = {
  role: "bot",
  text: "Xin chào! Mình tư vấn laptop, thiết bị và dụng cụ học tập. Bạn cứ nhập câu hỏi bên dưới.",
};

function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed)
      ? parsed.filter((s) => s && s.id && Array.isArray(s.messages))
      : [];
  } catch {
    return [];
  }
}

function saveSessions(list) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
  } catch {
    // bộ nhớ trình duyệt đầy hoặc bị chặn: bỏ qua
  }
}

// "Trần Hữu Phú" -> "TP"
function initialsOf(name) {
  const words = (name || "").trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

// Cuộc trò chuyện từ server -> dạng hiển thị trong danh sách lịch sử
function toSummary(c) {
  return { id: c.id, title: c.title, updatedAt: c.updated_at };
}

// Gom lịch sử các cặp (người dùng hỏi, bot trả lời thành công) theo đúng ngữ cảnh
function buildHistory(messages, activeDocId = null) {
  const history = [];
  for (let i = 0; i < messages.length - 1; i++) {
    const a = messages[i];
    const b = messages[i + 1];
    if (
      a.role === "user" &&
      b.role === "bot" &&
      !b.isError &&
      (a.docId || null) === activeDocId &&
      (b.docId || null) === activeDocId
    ) {
      history.push(
        { role: "user", content: a.text },
        { role: "assistant", content: b.text },
      );
      i++;
    }
  }
  return history.slice(-MAX_HISTORY);
}

export default function App() {
  // Nếu đã có token (đã đăng nhập từ trước) thì chờ server trả lịch sử; chưa có thì dùng lịch sử khách
  const [bootSessions] = useState(() => (getToken() ? [] : loadSessions()));
  const [sessions, setSessions] = useState(bootSessions);
  const [activeId, setActiveId] = useState(bootSessions[0]?.id || null);
  const [messages, setMessages] = useState(
    bootSessions[0]?.messages || [WELCOME],
  );
  const [user, setUser] = useState(null); // null = khách
  const [authReady, setAuthReady] = useState(() => !getToken());
  const [menuOpen, setMenuOpen] = useState(false);
  const [authOpen, setAuthOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [doc, setDoc] = useState(null);

  const fileInputRef = useRef(null);
  const bottomRef = useRef(null);
  const openSeq = useRef(0); // chống trả về lộn xộn khi bấm mở nhiều cuộc trò chuyện liên tiếp

  // Khôi phục đăng nhập khi tải lại trang
  useEffect(() => {
    if (!getToken()) return;
    let cancelled = false;
    (async () => {
      try {
        const me = await api.me();
        const list = await api.listConversations();
        if (cancelled) return;
        setUser(me);
        setSessions(list.map(toSummary));
      } catch (err) {
        if (cancelled) return;
        // Token hết hạn/không hợp lệ -> quay về chế độ khách.
        // Lỗi mạng -> giữ nguyên token, lần sau thử lại.
        if (err.status === 401) enterGuestMode();
      } finally {
        if (!cancelled) setAuthReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Tự cuộn xuống tin nhắn mới nhất
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  // KHÁCH: tự gom cuộc trò chuyện hiện tại vào danh sách lịch sử mỗi khi có tin nhắn mới
  useEffect(() => {
    if (user || getToken()) return; // đã đăng nhập thì server lưu
    const firstUserMsg = messages.find((m) => m.role === "user");
    if (!firstUserMsg) return;

    const id = activeId;
    if (!id) return;

    setSessions((prev) => {
      const index = prev.findIndex((s) => s.id === id);
      const rawTitle = firstUserMsg.text.trim();
      const title =
        index >= 0
          ? prev[index].title
          : rawTitle.slice(0, 38) + (rawTitle.length > 38 ? "..." : "");
      const updatedSession = { id, title, updatedAt: Date.now(), messages };
      if (index >= 0) {
        const next = [...prev];
        next[index] = updatedSession;
        return next;
      }
      return [updatedSession, ...prev];
    });
  }, [messages, activeId, user]);

  // KHÁCH: ghi danh sách lịch sử xuống localStorage
  useEffect(() => {
    if (!authReady || user || getToken()) return;
    saveSessions(sessions);
  }, [sessions, user, authReady]);

  // Nhấn Esc để đóng menu bên trái
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e) => {
      if (e.key === "Escape" && !authOpen && !accountOpen) setMenuOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen, authOpen, accountOpen]);

  const addMessage = (msg) => setMessages((prev) => [...prev, msg]);

  // KHÁCH: cuộc trò chuyện mới cần có mã trước khi lưu vào lịch sử trên máy
  // (người đã đăng nhập thì server tự tạo mã khi lưu lượt hỏi - đáp đầu tiên)
  function ensureGuestId() {
    if (!user && !getToken() && !activeId) setActiveId(String(Date.now()));
  }

  // Đưa màn hình về cuộc trò chuyện trống, với danh sách lịch sử cho trước
  function resetChat(list) {
    openSeq.current++;
    setSessions(list);
    setActiveId(null);
    setMessages([WELCOME]);
    setDoc(null);
    setInput("");
  }

  // Về chế độ khách (đăng xuất, hoặc phiên đăng nhập hết hạn)
  function enterGuestMode() {
    clearToken();
    setUser(null);
    resetChat(loadSessions());
  }

  // Server đã lưu 1 lượt hỏi - đáp: ghi nhận cuộc trò chuyện và đưa lên đầu danh sách
  function syncConversation(conv) {
    if (!conv) return;
    setActiveId(conv.id);
    setSessions((prev) => [
      { id: conv.id, title: conv.title, updatedAt: conv.updated_at },
      ...prev.filter((s) => s.id !== conv.id),
    ]);
  }

  // Xử lý lỗi khi gọi server
  function handleRequestError(err) {
    if (err.status === 401 && getToken()) {
      enterGuestMode();
      addMessage({
        role: "bot",
        text: "Phiên đăng nhập đã hết hạn. Bạn hãy đăng nhập lại nhé.",
        isError: true,
      });
      return;
    }
    if (err.data?.doc_expired) setDoc(null); // file đã hết hạn trên server
    addMessage({ role: "bot", text: errorText(err), isError: true });
  }

  // Gửi câu hỏi tới /api/chat
  async function ask(question, { useDoc = true } = {}) {
    const q = question.trim();
    if (!q || loading) return;
    const targetDocId = useDoc && doc ? doc.id : null;
    const history = buildHistory(messages, targetDocId);

    ensureGuestId();
    addMessage({ role: "user", text: q, docId: targetDocId });
    setLoading(true);
    try {
      const data = await api.chat({
        question: q,
        history,
        doc_id: targetDocId,
        conversation_id: user ? activeId : null,
      });
      addMessage({
        role: "bot",
        text: data.reply,
        sources: data.sources,
        docId: targetDocId,
      });
      syncConversation(data.conversation);
    } catch (err) {
      handleRequestError(err);
    } finally {
      setLoading(false);
    }
  }

  function handleSend() {
    const q = input;
    if (!q.trim() || loading) return;
    setInput("");
    ask(q);
  }

  function handleKeyDown(e) {
    // isComposing: đang gõ dấu tiếng Việt chưa chốt chữ thì Enter không được gửi
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      handleSend();
    }
  }

  function handleFunction1() {
    ask(FIXED_QUESTION, { useDoc: false });
  }

  function handleFunction2() {
    if (loading) return;
    fileInputRef.current?.click();
  }

  // Tạo cuộc trò chuyện mới
  function handleNewChat() {
    if (loading) return;
    openSeq.current++;
    setActiveId(null);
    setMessages([WELCOME]);
    setDoc(null);
    setInput("");
    setMenuOpen(false);
  }

  // Mở lại 1 cuộc trò chuyện cũ trong danh sách lịch sử
  async function handleSelectSession(session) {
    if (loading) return;
    const seq = ++openSeq.current;
    if (user) {
      try {
        const conv = await api.getConversation(session.id);
        if (seq !== openSeq.current) return; // đã bấm việc khác trong lúc chờ
        setActiveId(conv.id);
        setMessages([WELCOME, ...conv.messages]);
      } catch (err) {
        if (seq !== openSeq.current) return;
        if (err.status === 404) {
          setSessions((prev) => prev.filter((s) => s.id !== session.id));
        }
        handleRequestError(err);
        return;
      }
    } else {
      setActiveId(session.id);
      setMessages(session.messages);
    }
    setDoc(null);
    setInput("");
    setMenuOpen(false);
  }

  // Xóa 1 cuộc trò chuyện khỏi lịch sử
  async function handleDeleteSession(sessionId) {
    if (loading) return;
    if (user) {
      try {
        await api.deleteConversation(sessionId);
      } catch (err) {
        if (err.status !== 404) {
          handleRequestError(err);
          return;
        }
      }
    }
    setSessions((prev) => prev.filter((s) => s.id !== sessionId));
    if (sessionId === activeId) {
      openSeq.current++;
      setActiveId(null);
      setMessages([WELCOME]);
      setDoc(null);
    }
  }

  // ---- Tài khoản ----
  async function handleAuthSuccess(data) {
    setToken(data.token);
    setUser(data.user);
    resetChat([]);
    setAuthOpen(false);
    try {
      const list = await api.listConversations();
      setSessions(list.map(toSummary));
    } catch {
      // không tải được danh sách: để trống, lần mở menu sau vẫn dùng được
    }
  }

  function handleLogout() {
    setAccountOpen(false);
    enterGuestMode();
  }

  function handleHistoryCleared() {
    resetChat([]);
  }

  async function handleFileChosen(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    if (!file.name.toLowerCase().endsWith(".pdf")) {
      addMessage({
        role: "bot",
        text: "Chỉ đọc được file PDF. Bạn chọn lại giúp mình nhé.",
        isError: true,
      });
      return;
    }
    if (file.size > MAX_PDF_MB * 1024 * 1024) {
      addMessage({
        role: "bot",
        text: `File lớn hơn ${MAX_PDF_MB}MB. Bạn chọn file nhỏ hơn nhé.`,
        isError: true,
      });
      return;
    }

    const question = input.trim();
    setInput("");
    const userPrompt = question
      ? `Đọc file "${file.name}" và trả lời: ${question}`
      : `Đọc file "${file.name}"`;

    ensureGuestId();
    addMessage({ role: "user", text: userPrompt });
    setLoading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("question", question);
      if (user && activeId) form.append("conversation_id", activeId);
      const data = await api.readPdf(form);
      const newDocId = data.doc_id || null;

      // Gắn docId vào cả câu hỏi vừa gửi và câu trả lời để tách biệt ngữ cảnh
      setMessages((prev) => {
        const copy = [...prev];
        if (copy.length > 0 && copy[copy.length - 1].role === "user") {
          copy[copy.length - 1] = { ...copy[copy.length - 1], docId: newDocId };
        }
        return [
          ...copy,
          {
            role: "bot",
            text: data.reply,
            sources: data.sources,
            docId: newDocId,
          },
        ];
      });

      if (newDocId) setDoc({ id: newDocId, name: file.name });
      syncConversation(data.conversation);
    } catch (err) {
      handleRequestError(err);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      {/* Nút 3 gạch mở/đóng menu cố định ở góc trên bên trái */}
      <button
        type="button"
        className="menu-toggle"
        onClick={() => setMenuOpen((prev) => !prev)}
        aria-label={menuOpen ? "Đóng menu lịch sử" : "Mở menu lịch sử"}
        aria-expanded={menuOpen}
      >
        <span />
        <span />
        <span />
      </button>

      {/* Lớp nền mờ khi mở menu trên màn hình nhỏ */}
      {menuOpen && (
        <div
          className="drawer-backdrop"
          onClick={() => setMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Thanh menu lịch sử chat trượt từ bên trái (inert: khi đóng thì không Tab vào được) */}
      <aside
        className={`drawer${menuOpen ? " drawer--open" : ""}`}
        inert={!menuOpen}
      >
        <div className="drawer__top">
          <button
            type="button"
            className="account-chip"
            onClick={() => (user ? setAccountOpen(true) : setAuthOpen(true))}
            title={user ? "Quản lý tài khoản" : "Đăng nhập hoặc đăng ký"}
          >
            <span className="account-chip__name">
              {user ? user.display_name : "Đăng nhập"}
            </span>
            <span className="avatar">
              {user ? initialsOf(user.display_name) : "KH"}
            </span>
          </button>
        </div>

        <button
          type="button"
          className="btn drawer__new"
          onClick={handleNewChat}
          disabled={loading}
        >
          Cuộc trò chuyện mới
        </button>

        <div className="drawer__title">Lịch sử chat</div>
        <div className="drawer__list">
          {sessions.length === 0 ? (
            <p className="drawer__empty">Chưa có cuộc trò chuyện nào.</p>
          ) : (
            sessions.map((s) => (
              <div
                key={s.id}
                className={`drawer__item${s.id === activeId ? " drawer__item--active" : ""}`}
              >
                <button
                  type="button"
                  className="drawer__item-main"
                  onClick={() => handleSelectSession(s)}
                  title={s.title}
                  aria-current={s.id === activeId ? "true" : undefined}
                >
                  <span className="drawer__item-text">{s.title}</span>
                </button>
                <button
                  type="button"
                  className="drawer__item-del"
                  title="Xóa cuộc trò chuyện"
                  aria-label={`Xóa cuộc trò chuyện: ${s.title}`}
                  onClick={() => handleDeleteSession(s.id)}
                >
                  ×
                </button>
              </div>
            ))
          )}
        </div>
      </aside>

      {/* Khu vực khung chat + 2 nút chức năng chính */}
      <main className="stage">
        <section className="chat" aria-label="Khung trò chuyện">
          <div className="chat__log" role="log" aria-live="polite">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`msg msg--${m.role}${m.isError ? " msg--error" : ""}`}
              >
                <p className="msg__text">{m.text}</p>
                {m.sources?.length > 0 && (
                  <ul className="msg__sources">
                    {m.sources.map((s) => (
                      <li key={s}>{shortSource(s)}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
            {loading && (
              <div className="msg msg--bot msg--typing">Đang trả lời...</div>
            )}
            <div ref={bottomRef} />
          </div>

          {doc && (
            <div className="chat__doc">
              <span className="chat__doc-name" title={doc.name}>
                Đang hỏi về file: {doc.name}
              </span>
              <button
                type="button"
                className="chat__doc-close"
                onClick={() => setDoc(null)}
                disabled={loading}
              >
                Bỏ file
              </button>
            </div>
          )}

          <textarea
            className="chat__input"
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Nhập câu hỏi..."
            aria-label="Câu hỏi"
            disabled={loading}
          />
        </section>

        <aside className="side">
          <div className="side__group">
            <button
              className="btn"
              onClick={handleFunction1}
              disabled={loading}
            >
              Chức năng 1
            </button>
            <button
              className="btn"
              onClick={handleFunction2}
              disabled={loading}
            >
              Chức năng 2
            </button>
          </div>

          <button
            className="btn btn--send"
            onClick={handleSend}
            disabled={loading || !input.trim()}
          >
            Gửi
          </button>
        </aside>

        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          onChange={handleFileChosen}
          hidden
        />
      </main>

      {authOpen && (
        <AuthDialog
          onClose={() => setAuthOpen(false)}
          onSuccess={handleAuthSuccess}
        />
      )}

      {accountOpen && user && (
        <AccountDialog
          user={user}
          onClose={() => setAccountOpen(false)}
          onUserUpdated={setUser}
          onPasswordChanged={setToken}
          onHistoryCleared={handleHistoryCleared}
          onLogout={handleLogout}
          onAccountDeleted={handleLogout}
        />
      )}
    </>
  );
}

// Bỏ đường dẫn thư mục ở đầu nguồn tham khảo (chỉ phần đứng trước tên mục hoặc "(trang N)"):
// "D:\data\file.pdf (trang 2)" -> "file.pdf (trang 2)"; "kien_thuc.md › Windows/macOS" giữ nguyên
function shortSource(s) {
  return s.replace(/^[^()›]*[\\/]/, "");
}
