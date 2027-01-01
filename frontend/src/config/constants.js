// The production build is served by the API itself, so it calls its own origin.
export const API_BASE = import.meta.env.PROD
  ? window.location.origin
  : "http://localhost:8000";
export const WS_URL = `${API_BASE.replace(/^http/, "ws")}/chat/ws`;

// Matches MAX_MESSAGE_CHARS in backend/app/schemas/chat.py.
export const MAX_MESSAGE_CHARS = 1000;

export const CONNECT_TIMEOUT = 5000;
export const RECONNECT_BASE_DELAY = 1000;
export const RECONNECT_MAX_DELAY = 30000;
export const PING_INTERVAL = 25000;

export const REPO_URL = "https://github.com/rohitxseth/readledgerx";

export const DEMO_SUGGESTIONS = [
  "I read 20 pages of Dune",
  "How many pages did I read this week?",
  "What should I read next?",
  "Which book am I closest to finishing?",
];

export const DEFAULT_SUGGESTIONS = [
  "Show my progress",
  "What should I read next?",
  "Help",
];
