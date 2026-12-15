// Gom toàn bộ lời gọi tới backend FastAPI vào một chỗ.

// Địa chỉ backend FastAPI (đổi khi triển khai thật)
export const API_URL = "http://127.0.0.1:8000";

const TOKEN_KEY = "chatbot_token";

// Token đăng nhập (JWT) lưu trên trình duyệt để tải lại trang vẫn còn đăng nhập
export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}
export function setToken(token) {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // trình duyệt chặn lưu trữ: bỏ qua
  }
}
export function clearToken() {
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    // bỏ qua
  }
}

async function request(path, { method = "GET", json, form } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form; // FormData: trình duyệt tự đặt Content-Type
  }

  const res = await fetch(`${API_URL}${path}`, { method, headers, body });
  let data = null;
  try {
    data = await res.json();
  } catch {
    // body không phải JSON
  }
  if (!res.ok) {
    const err = new Error(data?.reply || `Server trả về lỗi ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export function errorText(err) {
  if (err instanceof TypeError) {
    return "Không kết nối được tới server. Hãy kiểm tra backend đã chạy chưa (uvicorn main:app --reload).";
  }
  return err.message || "Có lỗi xảy ra, bạn thử lại nhé.";
}

export const api = {
  // tài khoản
  register: (body) =>
    request("/api/auth/register", { method: "POST", json: body }),
  login: (username, password) =>
    request("/api/auth/login", {
      method: "POST",
      json: { username, password },
    }),
  me: () => request("/api/auth/me").then((d) => d.user),
  updateProfile: (display_name) =>
    request("/api/auth/me", { method: "PATCH", json: { display_name } }).then(
      (d) => d.user,
    ),
  changePassword: (current_password, new_password) =>
    request("/api/auth/change-password", {
      method: "POST",
      json: { current_password, new_password },
    }),
  deleteAccount: (password) =>
    request("/api/auth/delete-account", { method: "POST", json: { password } }),

  // lịch sử chat theo tài khoản
  listConversations: () =>
    request("/api/conversations").then((d) => d.conversations),
  getConversation: (id) =>
    request(`/api/conversations/${encodeURIComponent(id)}`),
  deleteConversation: (id) =>
    request(`/api/conversations/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  deleteAllConversations: () =>
    request("/api/conversations", { method: "DELETE" }),

  // chat
  chat: (body) => request("/api/chat", { method: "POST", json: body }),
  readPdf: (form) => request("/api/read-pdf", { method: "POST", form }),
};
