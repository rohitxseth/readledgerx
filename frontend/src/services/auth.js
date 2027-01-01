import { API_BASE } from "../config/constants";

const GENERIC_ERROR = "Something went wrong. Please try again.";

async function post(endpoint, body) {
  let response;
  try {
    response = await fetch(`${API_BASE}${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }

  if (!response.ok) {
    const error = new Error(await errorMessage(response));
    error.limit = response.status === 429;
    throw error;
  }

  return response;
}

async function signIn(endpoint, body) {
  const response = await post(endpoint, body);
  const data = await response.json();
  if (data.token) {
    localStorage.setItem("token", data.token);
    localStorage.setItem("name", data.user_name ?? "");
    localStorage.removeItem("demo");
  }
  return data;
}

async function errorMessage(response) {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    return detail[0].msg.replace(/^Value error, /, "");
  }
  return GENERIC_ERROR;
}

export async function sendCode(email) {
  await post("/auth/code", { email });
}

export async function verifyCode(email, code, name) {
  return signIn("/auth/verify", { email, code, name: name || undefined });
}

export async function startDemo() {
  const browserId = localStorage.getItem("browser_id");
  const data = await signIn("/auth/demo", { browser_id: browserId });
  localStorage.setItem("demo", "true");
  if (data.browser_id) localStorage.setItem("browser_id", data.browser_id);
  return data;
}

export function isDemo() {
  return localStorage.getItem("demo") === "true";
}

export function demoHasEnded() {
  if (!isDemo()) return false;
  try {
    const payload = getToken().split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(payload)).exp * 1000 <= Date.now();
  } catch {
    return false;
  }
}

export function logout() {
  localStorage.removeItem("token");
  localStorage.removeItem("name");
  localStorage.removeItem("demo");
}

export function getToken() {
  return localStorage.getItem("token");
}

export function getName() {
  return localStorage.getItem("name");
}
