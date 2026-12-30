// The production build is served by the API itself, so it calls its own origin.
export const API_BASE = import.meta.env.PROD
  ? window.location.origin
  : "http://localhost:8000";
export const WS_BASE = API_BASE.replace(/^http/, "ws");
export const WS_URL = `${WS_BASE}/chat/ws`;

// Matches MAX_MESSAGE_CHARS in backend/app/schemas/chat.py.
export const MAX_MESSAGE_CHARS = 1000;

export const RECONNECT_BASE_DELAY = 1000;
export const RECONNECT_MAX_DELAY = 30000;
export const PING_INTERVAL = 25000;

export const DEFAULT_SUGGESTIONS = [
  "Search for a book",
  "Show my progress",
  "Help",
];
