import { useState, useRef, useEffect } from "react";
import { sendMessage } from "../services/api";
import { getToken, logout } from "../services/auth";
import BookProgressCard from "./BookProgressCard";

interface Message {
  role: "user" | "assistant";
  content: string;
  ui?: any;
}

interface ChatPageProps {
  onLogout: () => void;
}

function ChatPage({ onLogout }: ChatPageProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, [messages, isLoading]);

  async function handleSend(e: React.FormEvent) {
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
        logout();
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
      <div id="logo"></div>
      <div className="messages">
        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            <div className="message-content">{msg.content}</div>
            {msg.ui && msg.ui.type === "book_progress" && (
              <BookProgressCard data={msg.ui.data} />
            )}
          </div>
        ))}
        {isLoading && (
          <div className="message assistant">
            <div className="message-content">...</div>
          </div>
        )}
      </div>
      <form onSubmit={handleSend} className="input-form">
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a message..."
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
