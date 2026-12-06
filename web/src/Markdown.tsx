import { Fragment, type ReactNode } from "react";

/**
 * A deliberately small, safe markdown renderer for answers:
 * paragraphs, bullet / numbered lists, **bold**, *italic*, links, and [n] citation chips.
 * No raw HTML is ever injected.
 */
type Props = { text: string; onCite: (n: number) => void; activeCite: number | null; streaming?: boolean };

const INLINE = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[\d+\]|https?:\/\/[^\s)]+|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;

function inline(text: string, onCite: Props["onCite"], activeCite: number | null): ReactNode[] {
  return text.split(INLINE).map((part, i) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    const cite = part.match(/^\[(\d+)\]$/);
    if (cite) {
      const n = Number(cite[1]);
      return (
        <button
          key={i}
          className={`cite ${activeCite === n ? "cite-active" : ""}`}
          onClick={() => onCite(n)}
          aria-label={`Show source ${n}`}
        >
          {n}
        </button>
      );
    }
    const md = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
    if (md) return <a key={i} href={md[2]} target="_blank" rel="noreferrer">{md[1]}</a>;
    if (/^https?:\/\//.test(part)) {
      const clean = part.replace(/[.,;]+$/, "");
      const label = clean.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
      return <a key={i} href={clean} target="_blank" rel="noreferrer">{label}</a>;
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** Put a blank line wherever a block switches between paragraph / bullet list / numbered list. */
function normalizeBlocks(text: string): string {
  const kind = (l: string) => (/^\s*[-*•]\s+/.test(l) ? "ul" : /^\s*\d+[.)]\s+/.test(l) ? "ol" : l.trim() ? "p" : "");
  const out: string[] = [];
  let prev = "";
  for (const line of text.replace(/\r/g, "").split("\n")) {
    const k = kind(line);
    if (k && prev && k !== prev) out.push("");
    out.push(line);
    prev = k;
  }
  return out.join("\n");
}

export default function Markdown({ text, onCite, activeCite, streaming }: Props) {
  const blocks = normalizeBlocks(text).split(/\n{2,}/);
  return (
    <div className="md">
      {blocks.map((block, bi) => {
        const lines = block.split("\n").filter((l) => l.trim());
        const last = bi === blocks.length - 1;
        const caret = streaming && last ? <span className="caret" /> : null;
        if (lines.length && lines.every((l) => /^\s*[-*•]\s+/.test(l))) {
          return (
            <ul key={bi}>
              {lines.map((l, li) => (
                <li key={li}>
                  {inline(l.replace(/^\s*[-*•]\s+/, ""), onCite, activeCite)}
                  {li === lines.length - 1 && caret}
                </li>
              ))}
            </ul>
          );
        }
        if (lines.length && lines.every((l) => /^\s*\d+[.)]\s+/.test(l))) {
          return (
            <ol key={bi}>
              {lines.map((l, li) => (
                <li key={li}>
                  {inline(l.replace(/^\s*\d+[.)]\s+/, ""), onCite, activeCite)}
                  {li === lines.length - 1 && caret}
                </li>
              ))}
            </ol>
          );
        }
        return (
          <p key={bi}>
            {lines.map((l, li) => (
              <Fragment key={li}>
                {li > 0 && <br />}
                {inline(l.replace(/^#+\s*/, ""), onCite, activeCite)}
              </Fragment>
            ))}
            {caret}
          </p>
        );
      })}
    </div>
  );
}
