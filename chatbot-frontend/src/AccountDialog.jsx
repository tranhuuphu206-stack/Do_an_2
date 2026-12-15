import { useEffect, useState } from "react";
import { api, errorText } from "./api";

function initialsOf(name) {
  const words = (name || "").trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

function Msg({ msg }) {
  if (!msg) return null;
  return (
    <p
      className={`form__msg form__msg--${msg.type}`}
      role={msg.type === "error" ? "alert" : "status"}
    >
      {msg.text}
    </p>
  );
}

// Hộp thoại quản lý tài khoản: đổi tên, đổi mật khẩu, xóa lịch sử, xóa tài khoản, đăng xuất
export default function AccountDialog({
  user,
  onClose,
  onUserUpdated,
  onPasswordChanged,
  onHistoryCleared,
  onLogout,
  onAccountDeleted,
}) {
  const [name, setName] = useState(user.display_name);
  const [nameMsg, setNameMsg] = useState(null);

  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [newPw2, setNewPw2] = useState("");
  const [pwMsg, setPwMsg] = useState(null);

  const [confirmClear, setConfirmClear] = useState(false);
  const [dataMsg, setDataMsg] = useState(null);

  const [delPw, setDelPw] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [delMsg, setDelMsg] = useState(null);

  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Chạy 1 thao tác gọi server, chặn bấm liên tục
  async function run(action, setMsg) {
    if (busy) return;
    setBusy(true);
    setMsg(null);
    try {
      await action();
    } catch (err) {
      setMsg({ type: "error", text: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  function saveName(e) {
    e.preventDefault();
    const value = name.trim();
    if (!value || value.length > 40) {
      setNameMsg({ type: "error", text: "Tên hiển thị phải từ 1 đến 40 ký tự." });
      return;
    }
    run(async () => {
      const updated = await api.updateProfile(value);
      onUserUpdated(updated);
      setName(updated.display_name);
      setNameMsg({ type: "ok", text: "Đã lưu tên hiển thị." });
    }, setNameMsg);
  }

  function changePassword(e) {
    e.preventDefault();
    if (!curPw) return setPwMsg({ type: "error", text: "Bạn chưa nhập mật khẩu hiện tại." });
    if (newPw.length < 8)
      return setPwMsg({ type: "error", text: "Mật khẩu mới phải có ít nhất 8 ký tự." });
    if (newPw !== newPw2)
      return setPwMsg({ type: "error", text: "Mật khẩu nhập lại không khớp." });
    if (newPw === curPw)
      return setPwMsg({ type: "error", text: "Mật khẩu mới phải khác mật khẩu hiện tại." });
    run(async () => {
      const data = await api.changePassword(curPw, newPw);
      onPasswordChanged(data.token); // token cũ hết hiệu lực, dùng token mới
      setCurPw("");
      setNewPw("");
      setNewPw2("");
      setPwMsg({
        type: "ok",
        text: "Đã đổi mật khẩu. Các thiết bị khác sẽ phải đăng nhập lại.",
      });
    }, setPwMsg);
  }

  function clearHistory() {
    if (!confirmClear) {
      setConfirmClear(true);
      setDataMsg(null);
      return;
    }
    run(async () => {
      const res = await api.deleteAllConversations();
      onHistoryCleared();
      setConfirmClear(false);
      setDataMsg({ type: "ok", text: `Đã xóa ${res.deleted} cuộc trò chuyện.` });
    }, setDataMsg);
  }

  function deleteAccount(e) {
    e.preventDefault();
    if (!delPw) {
      setDelMsg({ type: "error", text: "Nhập mật khẩu để xác nhận xóa tài khoản." });
      return;
    }
    if (!confirmDelete) {
      setConfirmDelete(true);
      setDelMsg(null);
      return;
    }
    run(async () => {
      await api.deleteAccount(delPw);
      onAccountDeleted();
    }, setDelMsg);
  }

  const created = user.created_at ? new Date(user.created_at).toLocaleDateString("vi-VN") : "";

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="account-title"
      >
        <div className="modal__head">
          <h2 className="modal__title" id="account-title">
            Tài khoản
          </h2>
          <button type="button" className="modal__close" onClick={onClose} aria-label="Đóng">
            ×
          </button>
        </div>

        <div className="profile">
          <div className="avatar">{initialsOf(user.display_name)}</div>
          <div className="profile__info">
            <div className="profile__name">{user.display_name}</div>
            <div className="profile__sub">
              @{user.username}
              {created && ` · tham gia ${created}`}
            </div>
          </div>
        </div>

        <form className="modal__section form" onSubmit={saveName}>
          <h3 className="section__title">Tên hiển thị</h3>
          <input
            className="field__input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={40}
            aria-label="Tên hiển thị"
          />
          <Msg msg={nameMsg} />
          <button type="submit" className="btn btn--small" disabled={busy}>
            Lưu tên
          </button>
        </form>

        <form className="modal__section form" onSubmit={changePassword}>
          <h3 className="section__title">Đổi mật khẩu</h3>
          <input
            className="field__input"
            type="password"
            placeholder="Mật khẩu hiện tại"
            aria-label="Mật khẩu hiện tại"
            value={curPw}
            onChange={(e) => setCurPw(e.target.value)}
            autoComplete="current-password"
            maxLength={128}
          />
          <input
            className="field__input"
            type="password"
            placeholder="Mật khẩu mới (ít nhất 8 ký tự)"
            aria-label="Mật khẩu mới"
            value={newPw}
            onChange={(e) => setNewPw(e.target.value)}
            autoComplete="new-password"
            maxLength={128}
          />
          <input
            className="field__input"
            type="password"
            placeholder="Nhập lại mật khẩu mới"
            aria-label="Nhập lại mật khẩu mới"
            value={newPw2}
            onChange={(e) => setNewPw2(e.target.value)}
            autoComplete="new-password"
            maxLength={128}
          />
          <Msg msg={pwMsg} />
          <button type="submit" className="btn btn--small" disabled={busy}>
            Đổi mật khẩu
          </button>
        </form>

        <div className="modal__section form">
          <h3 className="section__title">Lịch sử chat</h3>
          <Msg msg={dataMsg} />
          <div className="modal__actions">
            <button
              type="button"
              className={`btn btn--small${confirmClear ? " btn--danger" : ""}`}
              onClick={clearHistory}
              disabled={busy}
            >
              {confirmClear ? "Bấm lần nữa để xác nhận xóa" : "Xóa toàn bộ lịch sử"}
            </button>
            {confirmClear && (
              <button
                type="button"
                className="btn btn--small btn--ghost"
                onClick={() => setConfirmClear(false)}
                disabled={busy}
              >
                Hủy
              </button>
            )}
          </div>
        </div>

        <form className="modal__section form" onSubmit={deleteAccount}>
          <h3 className="section__title">Xóa tài khoản</h3>
          <p className="field__hint">
            Xóa vĩnh viễn tài khoản cùng toàn bộ lịch sử chat. Không thể khôi phục.
          </p>
          <input
            className="field__input"
            type="password"
            placeholder="Nhập mật khẩu để xác nhận"
            aria-label="Mật khẩu xác nhận xóa tài khoản"
            value={delPw}
            onChange={(e) => {
              setDelPw(e.target.value);
              setConfirmDelete(false);
            }}
            autoComplete="current-password"
            maxLength={128}
          />
          <Msg msg={delMsg} />
          <button
            type="submit"
            className={`btn btn--small btn--danger`}
            disabled={busy}
          >
            {confirmDelete ? "Bấm lần nữa để xóa vĩnh viễn" : "Xóa tài khoản"}
          </button>
        </form>

        <div className="modal__section">
          <button type="button" className="btn btn--small" onClick={onLogout} disabled={busy}>
            Đăng xuất
          </button>
        </div>
      </div>
    </div>
  );
}
