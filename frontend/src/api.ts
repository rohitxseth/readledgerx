export const API_BASE = "http://localhost:8000";

export async function authenticatedFetch(
  url: string,
  token: string,
  options: RequestInit = {},
) {
  const response = await fetch(url, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...options.headers,
    },
  });

  if (response.status === 401) {
    throw new Error("Unauthorized");
  }

  if (!response.ok) {
    throw new Error("Request failed");
  }

  return await response.json();
}

export async function sendMessage(message: string, token: string) {
  return authenticatedFetch(`${API_BASE}/chat/message`, token, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
}
