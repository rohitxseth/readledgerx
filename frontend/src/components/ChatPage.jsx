import { useState, useRef, useEffect, useCallback } from "react";
import {
  DEFAULT_SUGGESTIONS,
  DEMO_SUGGESTIONS,
  MAX_MESSAGE_CHARS,
} from "../config/constants";
import { getName, getToken, isDemo } from "../services/auth";
import { useChatWebSocket } from "../hooks/useChatWebSocket";
import BduiRenderer from "./BduiRenderer";

function ChatPage({ onLogout }) {
  const token = getToken();
  const demo = isDemo();
  const name = getName();

  const {
    messages,
    connected,
    isLoading,
    suggestions,
    sendMessage,
    sendAction
  } = useChatWebSocket(
    token,
    onLogout,
    demo ? DEMO_SUGGESTIONS : DEFAULT_SUGGESTIONS,
  );

  const [input, setInput] = useState("");

  const inputRef = useRef(null);
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    if (!isLoading) inputRef.current?.focus();
  }, [messages, isLoading]);

  const handleSend = useCallback(
    (text) => {
      if (sendMessage(typeof text === "string" ? text : input)) setInput("");
    },
    [input, sendMessage],
  );

  const onSubmit = (e) => {
    e.preventDefault();
    handleSend();
  };

  const chips = suggestions.map((suggestion) => {
    const { label, action, payload } = suggestion;
    return (
      <button
        key={label || suggestion}
        className="suggestion-chip"
        onClick={() =>
          action ? sendAction(action, payload, label) : handleSend(suggestion)
        }
        disabled={!connected}
      >
        {label || suggestion}
      </button>
    );
  });

  return (
    <div className="chat-container">
      <div className="logo-header">
        <svg
          className="book-icon"
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"></path>
          <path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"></path>
        </svg>
        <h1 className="logo-text">ReadLedger</h1>
        <div
          className={`connection-dot ${connected ? "connected" : "disconnected"}`}
          title={connected ? "Connected" : "Reconnecting…"}
        />
        <button onClick={onLogout} className="logout-btn">
          {demo ? "Exit demo" : "Logout"}
        </button>
      </div>

      {demo && (
        <p className="demo-note">
          You're in a private demo with sample books. It lasts 15 minutes.
        </p>
      )}

      <div className="messages">
        {messages.length === 0 && (
          <div className="empty-state">
            <p className="empty-state__title">
              {name
                ? `Hi ${name}, what would you like to do?`
                : "What would you like to do?"}
            </p>
            <div className="empty-state__suggestions">{chips}</div>
          </div>
        )}

        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            {msg.role === "user" && (
              <div className="message-content">{msg.content}</div>
            )}

            {msg.role === "assistant" && (
              <div className="assistant-bubble">
                {msg.elements.length > 0 && (
                  <BduiRenderer
                    element={{ type: "composite", elements: msg.elements }}
                    onSend={handleSend}
                    typing={msg._streaming}
                  />
                )}

                {msg.progressMsg && (
                  <BduiRenderer
                    element={{ type: "progress", message: msg.progressMsg }}
                  />
                )}

                {msg._streaming &&
                  !msg.progressMsg &&
                  msg.elements[msg.elements.length - 1]?.type !== "text" && (
                  <div className="typing-indicator">
                    <span></span>
                    <span></span>
                    <span></span>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>

      {suggestions.length > 0 && messages.length > 0 && !isLoading && (
        <div className="suggestion-bar">{chips}</div>
      )}

      <form onSubmit={onSubmit} className="input-form">
        <input
          ref={inputRef}
          type="text"
          value={input}
          maxLength={MAX_MESSAGE_CHARS}
          onChange={(e) => setInput(e.target.value)}
          placeholder={connected ? "Message ReadLedger..." : "Connecting..."}
          disabled={isLoading || !connected}
        />
        <button
          type="submit"
          disabled={isLoading || !input.trim() || !connected}
        >
          Send
        </button>
      </form>
    </div>
  );
}

export default ChatPage;
