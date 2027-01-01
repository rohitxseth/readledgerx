import { useState, useRef, useEffect, useCallback } from "react";
import {
  WS_URL,
  CONNECT_TIMEOUT,
  DEFAULT_SUGGESTIONS,
  RECONNECT_BASE_DELAY,
  RECONNECT_MAX_DELAY,
  PING_INTERVAL,
} from "../config/constants";
import { openingSuggestions, streamReply } from "../services/chat";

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
    : [...elements, { type: "text", style: "default", content }];
}

export function useChatWebSocket(token, onLogout) {
  const [messages, setMessages] = useState([]);
  const [connected, setConnected] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [sessionId, setSessionId] = useState(null);

  const wsRef = useRef(null);
  const reconnectAttemptRef = useRef(0);
  const timersRef = useRef({ connect: null, ping: null, reconnect: null });
  const intentionalCloseRef = useRef(false);
  const webSocketWorksRef = useRef(false);

  const clearTimers = useCallback(() => {
    clearTimeout(timersRef.current.connect);
    clearInterval(timersRef.current.ping);
    clearTimeout(timersRef.current.reconnect);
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

  const dropReply = useCallback(() => {
    setIsLoading(false);
    updateReply(({ elements }) => ({
      elements: [...elements, DROPPED],
      progressMsg: null,
      _streaming: false,
    }));
  }, [updateReply]);

  const receive = useCallback(
    (data) => {
      switch (data.type) {
        case "text_chunk":
          updateReply(({ elements }) => ({
            elements: addText(elements, data.content),
            progressMsg: null,
          }));
          break;

        case "text_restart":
          updateReply(({ elements }) => ({
            elements: elements.filter(({ type }) => type !== "text"),
          }));
          break;

        case "element":
          updateReply(({ elements }) =>
            data.element.type === "progress"
              ? { progressMsg: data.element.message }
              : { elements: [...elements, data.element], progressMsg: null },
          );
          break;

        case "done":
          setSessionId(data.session_id);
          setSuggestions(data.suggestions);
          updateReply(() => ({
            elements: data.response.elements,
            progressMsg: null,
            _streaming: false,
          }));
          setIsLoading(false);
          break;

        case "error":
          if (data.message.includes("expired") || data.message.includes("Auth")) {
            onLogout();
            return;
          }

          setMessages((prev) => [
            ...prev.filter(({ _streaming }) => !_streaming),
            { role: "assistant", elements: data.element.elements },
          ]);
          if (data.suggestions) setSuggestions(data.suggestions);
          setIsLoading(false);
          break;
      }
    },
    [onLogout, updateReply],
  );

  const createSocket = useCallback(() => {
    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;
    if (!webSocketWorksRef.current) {
      timersRef.current.connect = setTimeout(() => {
        ws.close();
        setConnected(true);
      }, CONNECT_TIMEOUT);
    }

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

      if (data.type !== "auth_ok") {
        receive(data);
        return;
      }

      webSocketWorksRef.current = true;
      reconnectAttemptRef.current = 0;
      setConnected(true);
      clearTimers();
      timersRef.current.ping = setInterval(() => {
        sendPayload({ type: "ping" });
      }, PING_INTERVAL);
    };

    ws.onclose = () => {
      clearTimers();
      if (intentionalCloseRef.current) return;

      if (!webSocketWorksRef.current) {
        setConnected(true);
        return;
      }

      setConnected(false);
      dropReply();
      const delay = Math.min(
        RECONNECT_BASE_DELAY * 2 ** reconnectAttemptRef.current,
        RECONNECT_MAX_DELAY,
      );
      reconnectAttemptRef.current++;
      timersRef.current.reconnect = setTimeout(createSocket, delay);
    };
  }, [token, clearTimers, dropReply, receive, sendPayload]);

  useEffect(() => {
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
  }, [createSocket, clearTimers]);

  useEffect(() => {
    openingSuggestions(token)
      .catch(() => DEFAULT_SUGGESTIONS)
      .then((opening) => setSuggestions((now) => (now.length ? now : opening)));
  }, [token]);

  async function post(request) {
    let finished = false;
    try {
      for await (const frame of streamReply(token, request)) {
        receive(frame);
        finished = frame.type === "done" || frame.type === "error";
      }
    } catch {
      finished = false;
    }
    if (!finished) dropReply();
  }

  function send(label, request) {
    if (isLoading || !connected) return false;

    setMessages((prev) => [...prev, { role: "user", content: label }, NEW_REPLY]);
    setIsLoading(true);
    const message = { session_id: sessionId, ...request };
    if (webSocketWorksRef.current) sendPayload({ type: "message", ...message });
    else post(message);
    return true;
  }

  function sendMessage(text) {
    const message = text.trim();
    return message !== "" && send(message, { message });
  }

  function sendAction(action, payload, label) {
    return send(label, { message: label, action_data: { action, payload } });
  }

  return {
    messages,
    connected,
    isLoading,
    suggestions,
    sendMessage,
    sendAction,
  };
}
