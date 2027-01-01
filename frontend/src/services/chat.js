import { API_BASE, CONNECT_TIMEOUT } from "../config/constants";

export async function openingSuggestions(token) {
  const response = await fetch(`${API_BASE}/chat/suggestions`, {
    headers: { Authorization: `Bearer ${token}` },
    signal: AbortSignal.timeout(CONNECT_TIMEOUT),
  });
  if (!response.ok) throw new Error(response.statusText);
  return response.json();
}

export async function* streamReply(token, request) {
  const response = await fetch(`${API_BASE}/chat/message`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(request),
  });

  if (response.status === 401) {
    const { detail } = await response.json();
    yield { type: "error", message: detail };
    return;
  }
  if (!response.ok) throw new Error(response.statusText);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    const lines = (pending + decoder.decode(value, { stream: true })).split("\n");
    pending = lines.pop();
    for (const line of lines) {
      if (line.startsWith("data: ")) yield JSON.parse(line.slice(6));
    }
  }
}
