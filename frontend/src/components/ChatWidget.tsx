import { useEffect, useRef, useState, type FormEvent } from "react";
import { sendChatTurn } from "../api/calldocApi";
import { CloseIcon, MessageSquareIcon, SendIcon, ShieldCheckIcon } from "./Icons";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  pendingConfirmation?: boolean;
  escalated?: boolean;
}

const STARTER_PROMPTS = [
  "What are your clinic hours?",
  "Who is the doctor at CallDoc?",
  "Check availability for 2026-12-10",
  "What is the cancellation policy?",
];

const INITIAL_MESSAGE: ChatMessage = {
  id: "welcome-1",
  role: "assistant",
  text: "Hello! Ask me about clinic hours, Dr. Meera Nair, live slot availability, booking, rescheduling, or cancellation.",
};

export function ChatWidget() {
  const [open, setOpen] = useState(false);
  const [sessionId, setSessionId] = useState(() => `web-chat-${Date.now()}`);
  const [messages, setMessages] = useState<ChatMessage[]>([INITIAL_MESSAGE]);
  const [inputValue, setInputValue] = useState("");
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages, open]);

  const submitMessage = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed || sending) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      text: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInputValue("");
    setSending(true);

    try {
      const res = await sendChatTurn(sessionId, trimmed);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: res.replyText || "How else can I assist you?",
          pendingConfirmation: res.pendingConfirmation,
          escalated: res.escalated,
        },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          role: "assistant",
          text: "Unable to reach CallDoc backend on port 8000. Start FastAPI and voice-bridge to chat live.",
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submitMessage(inputValue);
  };

  const handleReset = () => {
    setSessionId(`web-chat-${Date.now()}`);
    setMessages([INITIAL_MESSAGE]);
  };

  const lastMessage = messages[messages.length - 1];

  return (
    <div className="chat-widget-root">
      {open && (
        <section
          className="chat-drawer"
          role="dialog"
          aria-label="CallDoc AI Assistant"
        >
          <header className="chat-drawer-header">
            <div>
              <strong>CallDoc AI Assistant</strong>
              <span>Clinic Q&amp;A · Live Slots · Booking</span>
            </div>
            <div className="chat-header-actions">
              <button
                type="button"
                className="chat-icon-btn"
                onClick={handleReset}
                aria-label="Reset chat"
                title="New conversation"
              >
                New
              </button>
              <button
                type="button"
                className="chat-icon-btn"
                onClick={() => setOpen(false)}
                aria-label="Close chat"
              >
                <CloseIcon />
              </button>
            </div>
          </header>

          <div className="chat-messages">
            {messages.map((msg) => (
              <div key={msg.id} className={`chat-bubble-row is-${msg.role}`}>
                <div className={`chat-bubble is-${msg.role}`}>
                  <p>{msg.text}</p>
                  {msg.escalated && (
                    <span className="chat-escalated-tag">
                      <ShieldCheckIcon /> Clinic staff handoff
                    </span>
                  )}
                </div>
              </div>
            ))}

            {lastMessage?.pendingConfirmation && !sending && (
              <div className="chat-confirm-bar">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => void submitMessage("yes")}
                >
                  Confirm Yes
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => void submitMessage("no")}
                >
                  Cancel
                </button>
              </div>
            )}

            {messages.length <= 1 && (
              <div className="chat-starters">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="chat-starter-chip"
                    onClick={() => void submitMessage(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            )}

            {sending && (
              <p className="muted-text" style={{ fontSize: "0.82rem", margin: 0 }}>
                CallDoc AI is thinking...
              </p>
            )}
            <div ref={bottomRef} />
          </div>

          <form className="chat-input-form" onSubmit={handleSubmit}>
            <input
              type="text"
              aria-label="Ask CallDoc AI"
              placeholder="Ask about hours, doctor, slots, or booking..."
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
            />
            <button
              type="submit"
              className="btn-primary chat-send-btn"
              disabled={sending || !inputValue.trim()}
              aria-label="Send message"
            >
              <SendIcon />
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        className="chat-launcher"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
      >
        <MessageSquareIcon />
        <span>Ask CallDoc AI</span>
      </button>
    </div>
  );
}
