// Client de l'API. Le jeton est gardé dans localStorage (si disponible) pour rester connecté.

const KEY = "wemby_token";

function readToken() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

let token = readToken();

export function getToken() {
  return token;
}

export function setToken(t) {
  token = t;
  try {
    if (t) localStorage.setItem(KEY, t);
    else localStorage.removeItem(KEY);
  } catch {
    /* stockage indisponible : la session ne dure que le temps de l'onglet */
  }
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(method, path, body, { raw = false } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload = body;
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(path, { method, headers, body: payload });
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("wemby:logout"));
  }
  if (!res.ok) {
    let msg = `Erreur ${res.status}`;
    try {
      const j = await res.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((d) => d.msg).join(", ");
    } catch {
      /* réponse non JSON */
    }
    throw new ApiError(res.status, msg);
  }
  if (raw) return res;
  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b) => request("POST", p, b),
  del: (p) => request("DELETE", p),
  raw: (p) => request("GET", p, undefined, { raw: true }),
};

// Import avec suivi de progression (fetch ne le permet pas)
export function uploadVideos(files, onProgress) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    const many = files.length > 1;
    files.forEach((f) => form.append(many ? "files" : "file", f));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", many ? "/api/videos/batch" : "/api/videos");
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* vide */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(many ? data : [data]);
      else reject(new ApiError(xhr.status, data?.detail || `Erreur ${xhr.status}`));
    };
    xhr.onerror = () => reject(new ApiError(0, "Connexion au serveur impossible"));
    xhr.send(form);
  });
}

export async function download(path, filename) {
  const res = await api.raw(path);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const videoFileUrl = (id) => `/api/videos/${id}/file?token=${encodeURIComponent(token || "")}`;
