import { API_BASE } from "./api";

async function authFetch(endpoint: string, email: string, password: string) {
  const response = await fetch(`${API_BASE}${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    throw new Error("Authentication failed");
  }

  const data = await response.json();
  localStorage.setItem("token", data.token);
  return data;
}

export async function register(email: string, password: string) {
  return authFetch("/auth/register", email, password);
}

export async function login(email: string, password: string) {
  return authFetch("/auth/login", email, password);
}

export function logout() {
  localStorage.removeItem("token");
}

export function getToken() {
  return localStorage.getItem("token");
}
