import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp, BookOpenCheck, Compass, Copy, Database, Github, Menu, MessageSquarePlus, ShieldCheck, Square, X,
} from "lucide-react";
import { getJSON, streamChat, type CourseRow, type Eligibility, type Meta, type Profile, type Source } from "./api";
import Markdown from "./Markdown";
import ProfilePanel from "./ProfilePanel";
import { EligibilityCard, SourceList, VisaNotice } from "./AnswerExtras";

type Msg = {
  id: number;
  role: "user" | "assistant";
  text: string;
  sources?: Source[];
  cited?: number[];
  eligibility?: Eligibility | null;
  topics?: string[];
  streaming?: boolean;
  error?: boolean;
  notFound?: boolean;
};

const PROFILE_KEY = "compass.profile.v1";
const EMPTY: Profile = { program: "", completed: [], international: false };
const GITHUB = "https://github.com/ayushsahane/adelaide-uni-assistant";

function loadProfile(): Profile {
  try {
    return { ...EMPTY, ...JSON.parse(localStorage.getItem(PROFILE_KEY) || "{}") };
  } catch {
    return EMPTY;
  }
}

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [courses, setCourses] = useState<CourseRow[]>([]);
  const [profile, setProfileState] = useState<Profile>(loadProfile);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState<{ msg: number; src: number } | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const nextId = useRef(1);

  useEffect(() => {
    getJSON<Meta>("/api/meta").then(setMeta).catch(() => setMeta(null));
    getJSON<CourseRow[]>("/api/courses").then(setCourses).catch(() => setCourses([]));
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 180) + "px";
  }, [input]);

  const setProfile = (p: Profile) => {
    setProfileState(p);
    try {
      localStorage.setItem(PROFILE_KEY, JSON.stringify(p));
    } catch {
      /* storage unavailable: keep in memory only */
    }
  };

  const patch = (id: number, f: (m: Msg) => Msg) => setMsgs((all) => all.map((m) => (m.id === id ? f(m) : m)));

  const send = useCallback(async (text: string) => {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setMenuOpen(false);
    const history = msgs
      .filter((m) => !m.error && !m.streaming)
      .slice(-8)
      .map((m) => ({ role: m.role, content: m.text }));
    const userId = nextId.current++;
    const botId = nextId.current++;
    setMsgs((all) => [...all, { id: userId, role: "user", text: message },
      { id: botId, role: "assistant", text: "", streaming: true }]);
    setBusy(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      for await (const ev of streamChat({ message, history, profile }, ctrl.signal)) {
        if (ev.type === "meta") patch(botId, (m) => ({ ...m, sources: ev.sources, eligibility: ev.eligibility, topics: ev.topics }));
        else if (ev.type === "delta") patch(botId, (m) => ({ ...m, text: m.text + ev.text }));
        else if (ev.type === "done") patch(botId, (m) => ({ ...m, text: ev.answer, cited: ev.cited, notFound: ev.not_found, streaming: false }));
        else if (ev.type === "error") patch(botId, (m) => ({ ...m, text: ev.message, error: true, streaming: false }));
      }
    } catch (e) {
      const aborted = (e as Error).name === "AbortError";
      patch(botId, (m) => ({
        ...m, streaming: false, error: !aborted,
        text: aborted ? (m.text || "Stopped.") : "I couldn't reach the server. Check your connection and try again.",
      }));
    } finally {
      patch(botId, (m) => ({ ...m, streaming: false }));
      setBusy(false);
      abortRef.current = null;
      inputRef.current?.focus();
    }
  }, [busy, msgs, profile]);

  const newChat = () => {
    abortRef.current?.abort();
    setMsgs([]);
    setActive(null);
    setMenuOpen(false);
  };

  const showSource = (msgId: number, n: number) => {
    setActive({ msg: msgId, src: n });
    document.getElementById(`m${msgId}`)?.querySelector(`#src-${n}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  const updated = meta?.index.newest_page
    ? new Date(meta.index.newest_page).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" })
    : null;

  return (
    <div className="app">
      <aside className={`sidebar ${menuOpen ? "open" : ""}`}>
        <div className="brand">
          <div className="logo"><Compass size={20} /></div>
          <div>
            <div className="brand-name">Compass</div>
            <div className="brand-sub">Adelaide Uni course &amp; policy guide</div>
          </div>
          <button className="icon-btn only-mobile" onClick={() => setMenuOpen(false)} aria-label="Close menu"><X size={18} /></button>
        </div>

        <button className="new-chat" onClick={newChat}><MessageSquarePlus size={16} /> New chat</button>

        <ProfilePanel profile={profile} setProfile={setProfile} courses={courses} programs={meta?.programs ?? []} />

        <div className="side-foot">
          {meta && (
            <div className="stat">
              <Database size={14} />
              <span>{meta.index.pages} official pages · {meta.index.courses} courses{updated && <> · updated {updated}</>}</span>
            </div>
          )}
          <div className="stat"><ShieldCheck size={14} /><span>Answers cite their sources. Nothing you type is stored.</span></div>
          <p className="disclaimer">
            Unofficial student project, not affiliated with or endorsed by Adelaide University. Page content © Adelaide University. Always confirm
            important decisions with <a href="https://adelaide.edu.au/students/student-services/student-assist/" target="_blank" rel="noreferrer">Student Assist</a>.
          </p>
          <a className="gh" href={GITHUB} target="_blank" rel="noreferrer"><Github size={14} /> Source code</a>
        </div>
      </aside>
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}

      <main className="main">
        <header className="topbar">
          <button className="icon-btn only-mobile" onClick={() => setMenuOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <span className="topbar-title"><Compass size={16} /> Compass</span>
          <span className="pill">Unofficial</span>
        </header>

        <div className="scroll">
          {msgs.length === 0 ? (
            <div className="hero">
              <div className="hero-mark"><Compass size={30} /></div>
              <h1>What do you need to know about your studies?</h1>
              <p className="hero-sub">
                Ask about courses, prerequisites, enrolment, extensions or university policy. Every answer links to the
                official Adelaide University page it came from.
              </p>
              <div className="suggestions">
                {(meta?.suggestions ?? []).map((s) => (
                  <button key={s} className="suggestion" onClick={() => send(s)}>
                    <BookOpenCheck size={16} />
                    <span>{s}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="thread">
              {msgs.map((m) => (
                <div key={m.id} id={`m${m.id}`} className={`msg msg-${m.role}`}>
                  {m.role === "user" ? (
                    <div className="bubble">{m.text}</div>
                  ) : (
                    <div className={`answer ${m.error ? "answer-error" : ""} ${m.notFound ? "answer-nf" : ""}`}>
                      <div className="answer-avatar"><Compass size={16} /></div>
                      <div className="answer-body">
                        {m.eligibility && <EligibilityCard e={m.eligibility} />}
                        {m.text ? (
                          <Markdown
                            text={m.text}
                            streaming={m.streaming}
                            activeCite={active?.msg === m.id ? active.src : null}
                            onCite={(n) => showSource(m.id, n)}
                          />
                        ) : (
                          <div className="thinking"><span /><span /><span /> <em>{m.sources ? "Writing the answer…" : "Searching official pages…"}</em></div>
                        )}
                        {m.topics?.includes("visa") && !m.streaming && !m.error && <VisaNotice />}
                        {!m.streaming && !m.error && m.sources && !m.notFound && (
                          <SourceList
                            sources={m.sources}
                            cited={m.cited ?? []}
                            active={active?.msg === m.id ? active.src : null}
                            onPick={(n) => setActive({ msg: m.id, src: n })}
                          />
                        )}
                        {!m.streaming && !m.error && m.text && (
                          <div className="answer-actions">
                            <button className="ghost" onClick={() => navigator.clipboard?.writeText(m.text)}><Copy size={13} /> Copy</button>
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              ))}
              <div ref={endRef} />
            </div>
          )}
        </div>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <div className="composer-box">
            <textarea
              ref={inputRef}
              rows={1}
              value={input}
              maxLength={800}
              placeholder="Ask about a course, enrolment or a policy…"
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send(input);
                }
              }}
            />
            {busy ? (
              <button type="button" className="send stop" onClick={() => abortRef.current?.abort()} aria-label="Stop"><Square size={14} /></button>
            ) : (
              <button type="submit" className="send" disabled={!input.trim()} aria-label="Send"><ArrowUp size={18} /></button>
            )}
          </div>
          <p className="composer-note">Compass can make mistakes. Check the linked source before acting on an answer.</p>
        </form>
      </main>
    </div>
  );
}
