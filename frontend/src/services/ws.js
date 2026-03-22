import { API_BASE } from "./api";

// Derive WebSocket URL from API_BASE
const WS_BASE = API_BASE.replace(/^http/, "ws");
const WS_URL = `${WS_BASE}/chat/ws`;

const RECONNECT_BASE_DELAY = 1000;
const RECONNECT_MAX_DELAY = 30000;
const PING_INTERVAL = 25000;

/**
 * WebSocket client for the ReadLedger chat backend.
 *
 * Usage:
 *   const ws = new ChatWebSocket(token);
 *   ws.onConnected = () => { ... };
 *   ws.onTextChunk = (data) => { ... };
 *   ws.onElement   = (data) => { ... };
 *   ws.onDone      = (data) => { ... };
 *   ws.onError     = (data) => { ... };
 *   ws.onDisconnected = () => { ... };
 *   ws.connect();
 */
export class ChatWebSocket {
  constructor(token) {
    this._token = token;
    this._ws = null;
    this._reconnectAttempt = 0;
    this._reconnectTimer = null;
    this._pingTimer = null;
    this._intentionalClose = false;

    // Event callbacks
    this.onConnected = null;
    this.onDisconnected = null;
    this.onTextChunk = null;
    this.onElement = null;
    this.onDone = null;
    this.onError = null;
  }

  /** Open the WebSocket connection. */
  connect() {
    this._intentionalClose = false;
    this._createSocket();
  }

  /** Gracefully close the connection (no reconnect). */
  disconnect() {
    this._intentionalClose = true;
    this._clearTimers();
    if (this._ws) {
      this._ws.close(1000, "Client disconnect");
      this._ws = null;
    }
  }

  /** Send a text chat message. */
  sendMessage(message, sessionId = null) {
    this._send({
      type: "message",
      session_id: sessionId,
      message,
      message_type: "text",
    });
  }

  /** Send an action_click message (e.g. button press). */
  sendAction(action, payload = {}, sessionId = null) {
    this._send({
      type: "message",
      session_id: sessionId,
      message: "",
      message_type: "action_click",
      action_data: { action, payload },
    });
  }

  /** True when the socket is open and authenticated. */
  get connected() {
    return this._ws?.readyState === WebSocket.OPEN;
  }

  // ---- internal --------------------------------------------------------

  _createSocket() {
    this._ws = new WebSocket(WS_URL);

    this._ws.onopen = () => {
      // Send auth message immediately
      this._ws.send(JSON.stringify({ type: "auth", token: this._token }));
    };

    this._ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch {
        return;
      }
      this._handleFrame(data);
    };

    this._ws.onclose = (event) => {
      this._clearTimers();
      this.onDisconnected?.();
      if (!this._intentionalClose) {
        this._scheduleReconnect();
      }
    };

    this._ws.onerror = () => {
      // onclose will fire after onerror
    };
  }

  _handleFrame(data) {
    switch (data.type) {
      case "auth_ok":
        this._reconnectAttempt = 0;
        this._startPing();
        this.onConnected?.();
        break;
      case "text_chunk":
        this.onTextChunk?.(data);
        break;
      case "element":
        this.onElement?.(data);
        break;
      case "done":
        this.onDone?.(data);
        break;
      case "error":
        this.onError?.(data);
        break;
      case "pong":
        // keep-alive acknowledged
        break;
      default:
        break;
    }
  }

  _send(payload) {
    if (this._ws?.readyState === WebSocket.OPEN) {
      this._ws.send(JSON.stringify(payload));
    }
  }

  _startPing() {
    this._clearTimers();
    this._pingTimer = setInterval(() => {
      this._send({ type: "ping" });
    }, PING_INTERVAL);
  }

  _scheduleReconnect() {
    const delay = Math.min(
      RECONNECT_BASE_DELAY * 2 ** this._reconnectAttempt,
      RECONNECT_MAX_DELAY,
    );
    this._reconnectAttempt++;
    this._reconnectTimer = setTimeout(() => this._createSocket(), delay);
  }

  _clearTimers() {
    clearInterval(this._pingTimer);
    clearTimeout(this._reconnectTimer);
    this._pingTimer = null;
    this._reconnectTimer = null;
  }
}
