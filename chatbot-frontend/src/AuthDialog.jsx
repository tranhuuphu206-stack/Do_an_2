import { useEffect, useRef, useState } from "react";
import { api, errorText } from "./api";

const USERNAME_RE = /^[A-Za-z0-9_.-]{3,30}$/;

// Hộp thoại Đăng nhập / Đăng ký
export default function AuthDialog({ onClose, onSuccess }) {
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const firstRef = useRef(null);

  useEffect(() => {
    firstRef.current?.focus();
  }, [mode]);

  // Nhấn Esc để đóng
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function switchMode(next) {
    setMode(next);
    setError("");
    setPassword("");
    setConfirm("");
  }

  function validate() {
    if (!username.trim()) return "Bạn chưa nhập tên đăng nhập.";
    if (!password) return "Bạn chưa nhập mật khẩu.";
    if (mode === "register") {
      if (!USERNAME_RE.test(username.trim()))
        return "Tên đăng nhập gồm 3–30 ký tự: chữ không dấu, số và dấu . _ -";
      if (password.length < 8) return "Mật khẩu phải có ít nhất 8 ký tự.";
      if (password !== confirm) return "Mật khẩu nhập lại không khớp.";
      if (displayName.trim().length > 40) return "Tên hiển thị tối đa 40 ký tự.";
    }
    return "";
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (busy) return;
    const problem = validate();
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const data =
        mode === "login"
          ? await api.login(username.trim(), password)
          : await api.register({
              username: username.trim(),
              password,
              display_name: displayName.trim() || null,
            });
      await onSuccess(data); // component cha lưu token và đóng hộp thoại
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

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
        aria-labelledby="auth-title"
      >
        <div className="modal__head">
          <h2 className="modal__title" id="auth-title">
            {mode === "login" ? "Đăng nhập" : "Tạo tài khoản"}
          </h2>
          <button
            type="button"
            className="modal__close"
            onClick={onClose}
            aria-label="Đóng"
          >
            ×
          </button>
        </div>

        <div className="tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            className={`tab${mode === "login" ? " tab--active" : ""}`}
            onClick={() => switchMode("login")}
          >
            Đăng nhập
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            className={`tab${mode === "register" ? " tab--active" : ""}`}
            onClick={() => switchMode("register")}
          >
            Đăng ký
          </button>
        </div>

        <form className="form" onSubmit={handleSubmit} noValidate>
          <label className="field">
            Tên đăng nhập
            <input
              ref={firstRef}
              className="field__input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              maxLength={100}
            />
          </label>

          {mode === "register" && (
            <label className="field">
              Tên hiển thị (không bắt buộc)
              <input
                className="field__input"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                autoComplete="name"
                maxLength={40}
              />
            </label>
          )}

          <label className="field">
            Mật khẩu
            {mode === "register" && (
              <span className="field__hint">Ít nhất 8 ký tự</span>
            )}
            <input
              className="field__input"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              maxLength={128}
            />
          </label>

          {mode === "register" && (
            <label className="field">
              Nhập lại mật khẩu
              <input
                className="field__input"
                type="password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                autoComplete="new-password"
                maxLength={128}
              />
            </label>
          )}

          {error && (
            <p className="form__msg form__msg--error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="btn btn--send" disabled={busy}>
            {busy
              ? "Đang xử lý..."
              : mode === "login"
                ? "Đăng nhập"
                : "Tạo tài khoản"}
          </button>
        </form>
      </div>
    </div>
  );
}
