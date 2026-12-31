import { useState, useRef, useEffect, useCallback } from "react";
import {
  WS_URL,
  RECONNECT_BASE_DELAY,
  RECONNECT_MAX_DELAY,
  PING_INTERVAL,
  DEFAULT_SUGGESTIONS,
} from "../config/constants";

const NEW_REPLY = {
  role: "assistant",
  elements: [],
  progressMsg: null,
  _streaming: true,
};

const DROPPED = {
  type: "text",
  style: "error",
  content: "The connection dropped before I could finish. Please try again.",
};

function addText(elements, content) {
  const last = elements[elements.length - 1];
  return last?.type === "text"
    ? [...elements.slice(0, -1), { ...last, content: last.content + content }]
    : [...elements, { type: "text", content }];
}

export function useChatWebSocket(
  token,
  onLogout,
  initialSuggestions = DEFAULT_SUGGESTIONS,
) {
  const [messages, setMessages] = useState([]);
  const [connected, setConnected] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [suggestions, setSuggestions] = useState(initialSuggestions);
  const [sessionId, setSessionId] = useState(null);

  const wsRef = useRef(null);
  const reconnectAttemptRef = useRef(0);
  const timersRef = useRef({ ping: null, reconnect: null });
  const intentionalCloseRef = useRef(false);

  const clearTimers = useCallback(() => {
    clearInterval(timersRef.current.ping);
    clearTimeout(timersRef.current.reconnect);
    timersRef.current.ping = null;
    timersRef.current.reconnect = null;
  }, []);

  const sendPayload = useCallback((payload) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(payload));
    }
  }, []);

  const updateReply = useCallback((change) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      return last?._streaming
        ? [...prev.slice(0, -1), { ...last, ...change(last) }]
        : prev;
    });
  }, []);

  const createSocket = useCallback(() => {
    if (!token) return;

    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;

    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "auth", token }));
    };

    ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch {
        return;
      }

      switch (data.type) {
        case "auth_ok":
          reconnectAttemptRef.current = 0;
          setConnected(true);
          clearTimers();
          timersRef.current.ping = setInterval(() => {
            sendPayload({ type: "ping" });
          }, PING_INTERVAL);
          break;

        case "text_chunk":
          updateReply(({ elements }) => ({
            elements: addText(elements, data.content || ""),
            progressMsg: null,
          }));
          break;

        case "text_restart":
          updateReply(({ elements }) => ({
            elements: elements.filter(({ type }) => type !== "text"),
          }));
          break;

        case "element":
          if (!data.element) break;
          updateReply(({ elements }) =>
            data.element.type === "progress"
              ? { progressMsg: data.element.message }
              : { elements: [...elements, data.element], progressMsg: null },
          );
          break;

        case "done":
          if (data.session_id) setSessionId(data.session_id);
          if (data.suggestions?.length) setSuggestions(data.suggestions);

          updateReply(() => ({
            elements: data.response.elements,
            progressMsg: null,
            _streaming: false,
          }));
          setIsLoading(false);
          break;

        case "error":
          if (data.message?.includes("expired") || data.message?.includes("Auth")) {
            onLogout();
            return;
          }

          setMessages((prev) => [
            ...prev.filter(({ _streaming }) => !_streaming),
            { role: "assistant", elements: data.element.elements },
          ]);
          setIsLoading(false);
          break;
      }
    };

    ws.onclose = () => {
      clearTimers();
      setConnected(false);
      setIsLoading(false);
      updateReply(({ elements }) => ({
        elements: [...elements, DROPPED],
        progressMsg: null,
        _streaming: false,
      }));

      if (!intentionalCloseRef.current) {
        const delay = Math.min(
          RECONNECT_BASE_DELAY * 2 ** reconnectAttemptRef.current,
          RECONNECT_MAX_DELAY
        );
        reconnectAttemptRef.current++;
        timersRef.current.reconnect = setTimeout(() => createSocket(), delay);
      }
    };
  }, [token, onLogout, clearTimers, sendPayload, updateReply]);

  useEffect(() => {
    if (!token) return;

    intentionalCloseRef.current = false;
    createSocket();

    return () => {
      intentionalCloseRef.current = true;
      clearTimers();
      if (wsRef.current) {
        wsRef.current.close(1000, "Client disconnect");
        wsRef.current = null;
      }
    };
  }, [token, createSocket, clearTimers]);

  const sendMessage = useCallback((msg) => {
    if (!msg.trim() || isLoading || !connected) return false;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: msg.trim() },
      NEW_REPLY,
    ]);
    setIsLoading(true);

    sendPayload({
      type: "message",
      session_id: sessionId,
      message: msg.trim(),
      message_type: "text",
    });
    return true;
  }, [isLoading, connected, sessionId, sendPayload]);

  const sendAction = useCallback((action, payload, label) => {
    if (isLoading || !connected) return false;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: label },
      NEW_REPLY,
    ]);
    setIsLoading(true);

    sendPayload({
      type: "message",
      session_id: sessionId,
      message: "",
      message_type: "action_click",
      action_data: { action, payload },
    });
    return true;
  }, [isLoading, connected, sessionId, sendPayload]);

  return {
    messages,
    connected,
    isLoading,
    suggestions,
    sendMessage,
    sendAction
  };
}
