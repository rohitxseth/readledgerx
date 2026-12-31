import { API_BASE } from "../config/constants";

const GENERIC_ERROR = "Something went wrong. Please try again.";

async function authFetch(endpoint, body) {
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
    throw new Error(await errorMessage(response));
  }

  const data = await response.json();
  localStorage.setItem("token", data.token);
  localStorage.removeItem("demo");
  return data;
}

export async function errorMessage(response) {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    return detail[0].msg.replace(/^Value error, /, "");
  }
  return GENERIC_ERROR;
}

export async function register(email, password) {
  return authFetch("/auth/register", { email, password });
}

export async function login(email, password) {
  return authFetch("/auth/login", { email, password });
}

export async function startDemo() {
  const data = await authFetch("/auth/demo", {});
  localStorage.setItem("demo", "true");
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
  localStorage.removeItem("demo");
}

export function getToken() {
  return localStorage.getItem("token");
}
