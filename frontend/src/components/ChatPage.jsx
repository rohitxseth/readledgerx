import { useState, useRef, useEffect } from "react";
import { sendMessage } from "../services/api";
import { getToken } from "../services/auth";
import BookProgressCard from "./BookProgressCard";

function ChatPage({ onLogout }) {
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content: "Hi There, How can I help you?",
    },
  ]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isDark, setIsDark] = useState(
    localStorage.getItem("theme") === "dark",
  );
  const inputRef = useRef(null);
  const messagesEndRef = useRef(null);

  useEffect(() => {
    document.body.className = isDark ? "dark" : "";
    localStorage.setItem("theme", isDark ? "dark" : "light");
  }, [isDark]);

  useEffect(() => {
    inputRef.current?.focus();
  }, [messages, isLoading]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleSend(e) {
    e.preventDefault();
    if (!input.trim() || isLoading) return;

    const userMessage = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: userMessage }]);
    setIsLoading(true);

    try {
      const token = getToken();
      if (!token) {
        onLogout();
        return;
      }

      const response = await sendMessage(userMessage, token);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: response.reply,
          ui: response.ui,
        },
      ]);
    } catch (err) {
      if (err instanceof Error && err.message === "Unauthorized") {
        onLogout();
      } else {
        setMessages((prev) => [
          ...prev,
          {
            role: "assistant",
            content: "Failed to send message. Please try again.",
          },
        ]);
      }
    } finally {
      setIsLoading(false);
    }
  }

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
        <h1 className="logo-text">Readledger</h1>
        <button
          onClick={() => setIsDark(!isDark)}
          className="theme-btn"
          title="Toggle theme"
        >
          {isDark ? "Light" : "Dark"}
        </button>
        <button onClick={onLogout} className="logout-btn">
          Logout
        </button>
      </div>
      <div className="messages">
        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            <div className="message-content">{msg.content}</div>
            {msg.ui && msg.ui.type === "book_progress" && msg.ui.data && (
              <BookProgressCard data={msg.ui.data} />
            )}
            {msg.ui && msg.ui.type === "reading_list" && msg.ui.data && (
              <div className="reading-list">
                {msg.ui.data.map((book, bookIdx) => (
                  <BookProgressCard key={bookIdx} data={book} />
                ))}
              </div>
            )}
          </div>
        ))}
        {messages.length === 1 && messages[0].role === "assistant" && (
          <div className="sample-questions">
            <div className="sample-questions-header">Sample requests include...</div>
            <div className="sample-question">
              "I just finished reading 50 pages of The Fountainhead"
            </div>
            <div className="sample-question">
              "Add System Design by Alex Xu to my reading list"
            </div>
            <div className="sample-question">"Show me my reading progress"</div>
            <div className="sample-question">
              "What books am I currently reading?"
            </div>
          </div>
        )}
        {isLoading && (
          <div className="message assistant">
            <div className="message-content">...</div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>
      <form onSubmit={handleSend} className="input-form">
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Message Ria..."
          disabled={isLoading}
        />
        <button type="submit" disabled={isLoading || !input.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}

export default ChatPage;
