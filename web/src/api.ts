export type Source = {
  id: number;
  title: string;
  section: string;
  url: string;
  kind: "page" | "course" | "policy" | "degree";
  snippet: string;
};

export type Eligibility = {
  course: string;
  catalogue: string;
  title: string;
  url: string;
  status: "eligible" | "not_eligible" | "check" | "need_info" | "already_completed";
  prereq_text: string;
  antireq_text: string;
  coreq_text: string;
  missing: string[];
  blocked_by: string[];
  unchecked: string[];
  note: string;
};

export type Profile = { program: string; completed: string[]; international: boolean };

export type Turn = { role: "user" | "assistant"; content: string };

export type Meta = {
  version: string;
  model: string;
  suggestions: string[];
  programs: string[];
  index: { built_at: string; pages: number; chunks: number; courses: number; newest_page: string };
};

export type CourseRow = { code: string; catalogue: string; title: string; level: string };

export type StreamEvent =
  | { type: "meta"; sources: Source[]; eligibility: Eligibility | null; topics: string[] }
  | { type: "delta"; text: string }
  | { type: "done"; answer: string; cited: number[]; not_found: boolean; latency_ms: number }
  | { type: "error"; message: string };

export async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

/** POST /api/chat and yield newline-delimited JSON events as they arrive. */
export async function* streamChat(
  body: { message: string; history: Turn[]; profile: Profile },
  signal: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const r = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok || !r.body) {
    let msg = "Something went wrong. Please try again.";
    try {
      msg = (await r.json()).detail ?? msg;
    } catch {
      /* not JSON */
    }
    yield { type: "error", message: typeof msg === "string" ? msg : "Please check your question and try again." };
    return;
  }
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) yield JSON.parse(line) as StreamEvent;
    }
  }
}
