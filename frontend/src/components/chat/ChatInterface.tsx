import { useCallback, useEffect, useRef, useState } from 'react';
import { api, isApiError } from '@/api/client';
import { useApp } from '@/store/AppStore';
import { CitationList } from '@/components/evidence/CitationChip';
import { Spinner } from '@/components/common/Common';
import type { ChatMessage } from '@/types';
import type { WireChatMessage } from '@/types/wire';
import './chat.css';

const SUGGESTIONS = [
  'What are the biggest investment risks?',
  'Summarize the customer feedback.',
  'Is revenue growth consistent with hiring?',
  'Which assumptions are unsupported by evidence?',
  'What additional diligence do you recommend?',
];

let msgSeq = 0;
const newId = () => `m-${Date.now()}-${msgSeq++}`;

/** Conversational interface over the data room. Every answer carries citations. */
export function ChatInterface() {
  const { documents, sessionId } = useApp();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages]);

  const send = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || sending) return;

      const history: WireChatMessage[] = messages
        .filter((m) => !m.error && !m.pending)
        .map((m) => ({ role: m.role, content: m.content }));

      const userMsg: ChatMessage = { id: newId(), role: 'user', content: trimmed, createdAt: Date.now() };
      const pendingMsg: ChatMessage = {
        id: newId(),
        role: 'assistant',
        content: '',
        pending: true,
        createdAt: Date.now(),
      };
      setMessages((prev) => [...prev, userMsg, pendingMsg]);
      setInput('');
      setSending(true);

      try {
        const res = await api.chat({ message: trimmed, history, sessionId });
        setMessages((prev) =>
          prev.map((m) =>
            m.id === pendingMsg.id
              ? { ...m, pending: false, content: res.answer, citations: res.citations }
              : m,
          ),
        );
      } catch (err) {
        const message = isApiError(err) ? err.message : 'Failed to get a response.';
        setMessages((prev) =>
          prev.map((m) => (m.id === pendingMsg.id ? { ...m, pending: false, error: true, content: message } : m)),
        );
      } finally {
        setSending(false);
        taRef.current?.focus();
      }
    },
    [messages, sending],
  );

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void send(input);
    }
  };

  const noDocs = documents.length === 0;

  return (
    <div className="chat">
      <div className="chat-scroll scroll-y" ref={scrollRef}>
        {messages.length === 0 ? (
          <div className="chat-welcome fade-in">
            <div className="chat-welcome-badge">DD</div>
            <h2>Ask anything about your data room</h2>
            <p className="muted">
              Answers are grounded in your uploaded documents, with citations you can open to inspect the source.
            </p>
            <div className="chat-suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="chat-suggestion" onClick={() => void send(s)} disabled={noDocs}>
                  {s}
                </button>
              ))}
            </div>
            {noDocs && <p className="faint" style={{ marginTop: 12 }}>Upload documents first to enable chat.</p>}
          </div>
        ) : (
          <ul className="chat-messages">
            {messages.map((m) => (
              <li key={m.id} className={`chat-msg ${m.role} ${m.error ? 'error' : ''}`}>
                <div className="chat-avatar" aria-hidden="true">{m.role === 'user' ? 'You' : 'AI'}</div>
                <div className="chat-bubble">
                  {m.pending ? (
                    <Spinner size={15} label="Analyzing sources…" />
                  ) : (
                    <>
                      <div className="chat-text">{m.content}</div>
                      {m.role === 'assistant' && !m.error && m.citations && m.citations.length > 0 && (
                        <div className="chat-citations">
                          <span className="chat-citations-label muted">
                            {m.citations.length} source{m.citations.length > 1 ? 's' : ''}
                          </span>
                          <CitationList citations={m.citations} />
                        </div>
                      )}
                      {m.role === 'assistant' && !m.error && (!m.citations || m.citations.length === 0) && (
                        <span className="chat-nocite faint">No sources cited</span>
                      )}
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <form
        className="chat-input-bar"
        onSubmit={(e) => {
          e.preventDefault();
          void send(input);
        }}
      >
        <textarea
          ref={taRef}
          className="chat-input"
          placeholder={noDocs ? 'Upload documents to start…' : 'Ask about risks, financials, customers…'}
          value={input}
          rows={1}
          disabled={noDocs}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button className="btn btn-primary chat-send" type="submit" disabled={sending || noDocs || !input.trim()}>
          {sending ? <Spinner size={14} /> : 'Send'}
        </button>
      </form>
      <p className="chat-hint faint">Press Enter to send · Shift+Enter for a new line · click a citation to view its source</p>
    </div>
  );
}
