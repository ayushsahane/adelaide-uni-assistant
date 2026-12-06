import { AlertTriangle, BookOpen, CheckCircle2, CircleHelp, ExternalLink, FileText, Landmark, ScrollText, XCircle } from "lucide-react";
import type { Eligibility, Source } from "./api";

const STATUS = {
  eligible: { label: "You meet the prerequisites", icon: CheckCircle2, tone: "ok" },
  not_eligible: { label: "Not yet eligible", icon: XCircle, tone: "bad" },
  check: { label: "Needs a manual check", icon: CircleHelp, tone: "warn" },
  need_info: { label: "Tell me what you've completed", icon: CircleHelp, tone: "info" },
  already_completed: { label: "You've already completed this", icon: CheckCircle2, tone: "info" },
} as const;

export function EligibilityCard({ e }: { e: Eligibility }) {
  const s = STATUS[e.status];
  const Icon = s.icon;
  return (
    <div className={`elig elig-${s.tone}`}>
      <div className="elig-top">
        <Icon size={18} />
        <div>
          <div className="elig-label">{s.label}</div>
          <a className="elig-course" href={e.url} target="_blank" rel="noreferrer">
            <span className="mono">{e.catalogue}</span> {e.title} <ExternalLink size={12} />
          </a>
        </div>
        <span className="elig-badge">Checked by code</span>
      </div>
      <dl className="elig-rows">
        <dt>Prerequisites</dt>
        <dd>{e.prereq_text || "None listed"}</dd>
        {e.antireq_text && (<><dt>Can't combine with</dt><dd>{e.antireq_text}</dd></>)}
        {e.missing.length > 0 && (
          <><dt>Missing</dt><dd className="chips">{e.missing.map((m) => <span key={m} className="chip chip-bad mono">{m}</span>)}</dd></>
        )}
        {e.blocked_by.length > 0 && (
          <><dt>Blocked by</dt><dd className="chips">{e.blocked_by.map((m) => <span key={m} className="chip chip-bad mono">{m}</span>)}</dd></>
        )}
      </dl>
      <p className="elig-foot">Always confirm in myEnrolment or with your program advisor before enrolling.</p>
    </div>
  );
}

export function VisaNotice() {
  return (
    <div className="notice">
      <AlertTriangle size={16} />
      <p>
        Visa outcomes depend on your individual situation. Talk to the university's international student
        support team before changing your study load.
      </p>
    </div>
  );
}

const KIND_ICON = { course: BookOpen, policy: ScrollText, degree: Landmark, page: FileText };

export function SourceList({ sources, cited, active, onPick }: {
  sources: Source[]; cited: number[]; active: number | null; onPick: (n: number) => void;
}) {
  if (!sources.length) return null;
  const shown = cited.length ? sources.filter((s) => cited.includes(s.id)) : [];
  const others = sources.filter((s) => !cited.includes(s.id));
  return (
    <div className="sources">
      {shown.length > 0 && <div className="sources-h">Sources</div>}
      <div className="source-grid">
        {shown.map((s) => <SourceCard key={s.id} s={s} active={active === s.id} onPick={onPick} />)}
      </div>
      {others.length > 0 && (
        <details className="more-sources">
          <summary>{shown.length ? `${others.length} more pages searched` : `${others.length} pages searched`}</summary>
          <div className="source-grid">
            {others.map((s) => <SourceCard key={s.id} s={s} active={active === s.id} onPick={onPick} muted />)}
          </div>
        </details>
      )}
    </div>
  );
}

function SourceCard({ s, active, onPick, muted }: { s: Source; active: boolean; onPick: (n: number) => void; muted?: boolean }) {
  const Icon = KIND_ICON[s.kind] ?? FileText;
  const path = s.url.replace("https://adelaide.edu.au", "").replace(/\/$/, "");
  return (
    <a
      id={`src-${s.id}`}
      className={`source ${active ? "source-active" : ""} ${muted ? "source-muted" : ""}`}
      href={s.url}
      target="_blank"
      rel="noreferrer"
      onMouseEnter={() => onPick(s.id)}
    >
      <span className="source-n">{s.id}</span>
      <span className="source-body">
        <span className="source-title"><Icon size={13} /> {s.title}</span>
        {s.section && <span className="source-section">{s.section}</span>}
        <span className="source-path">{path}</span>
      </span>
      <ExternalLink size={13} className="source-ext" />
    </a>
  );
}
