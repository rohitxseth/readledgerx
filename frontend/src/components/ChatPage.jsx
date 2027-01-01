import { useState, useRef, useEffect } from "react";
import {
  DEFAULT_SUGGESTIONS,
  DEMO_SUGGESTIONS,
  MAX_MESSAGE_CHARS,
} from "../config/constants";
import { getName, getToken, isDemo } from "../services/auth";
import { useChatWebSocket } from "../hooks/useChatWebSocket";
import BduiRenderer from "./BduiRenderer";
import Icon from "./Icon";

const touchScreen = () =>
  window.matchMedia?.("(pointer: coarse)").matches ?? false;

function ChatPage({ onLogout, onSignUp }) {
  const token = getToken();
  const demo = isDemo();
  const name = getName();

  const {
    messages,
    connected,
    isLoading,
    suggestions,
    sendMessage,
    sendAction,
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
    if (!isLoading && !touchScreen()) inputRef.current?.focus();
  }, [messages, isLoading]);

  function handleSend(text) {
    if (sendMessage(text)) setInput("");
  }

  const onSubmit = (e) => {
    e.preventDefault();
    handleSend(input);
  };

  const chips = suggestions.map((suggestion) => {
    const { label, action, payload } = suggestion;
    return (
      <button
        key={label || suggestion}
        className={`suggestion-chip ${action === "sign_up" ? "suggestion-chip--primary" : ""}`}
        onClick={() => {
          if (action === "sign_up") onSignUp();
          else if (action) sendAction(action, payload, label);
          else handleSend(suggestion);
        }}
        disabled={!connected}
      >
        {label || suggestion}
      </button>
    );
  });

  return (
    <div className="chat-container">
      <div className="logo-header">
        <Icon name="book-open" className="book-icon" />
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
          15-minute demo with sample books. It isn't saved, so an account starts
          fresh.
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
