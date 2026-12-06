import { useMemo, useState } from "react";
import { Check, GraduationCap, Plane, Plus, Search, X } from "lucide-react";
import type { CourseRow, Profile } from "./api";

type Props = {
  profile: Profile;
  setProfile: (p: Profile) => void;
  courses: CourseRow[];
  programs: string[];
};

export default function ProfilePanel({ profile, setProfile, courses, programs }: Props) {
  const [q, setQ] = useState("");
  const byCode = useMemo(() => new Map(courses.map((c) => [c.code, c])), [courses]);

  const matches = useMemo(() => {
    const s = q.trim().toLowerCase().replace(/\s+/g, "");
    if (s.length < 2) return [];
    return courses
      .filter((c) => !profile.completed.includes(c.code))
      .filter((c) => c.code.toLowerCase().includes(s) || c.title.toLowerCase().replace(/\s+/g, "").includes(s))
      .slice(0, 6);
  }, [q, courses, profile.completed]);

  const add = (code: string) => {
    const c = code.toUpperCase().replace(/\s+/g, "");
    if (c && !profile.completed.includes(c)) setProfile({ ...profile, completed: [...profile.completed, c] });
    setQ("");
  };
  const remove = (code: string) => setProfile({ ...profile, completed: profile.completed.filter((c) => c !== code) });
  const typedCode = /^[a-z]{4}\s?\d{4}$/i.test(q.trim()) ? q.trim().toUpperCase().replace(/\s+/g, "") : "";

  return (
    <section className="panel" aria-labelledby="profile-h">
      <div className="panel-head">
        <h2 id="profile-h">Your details</h2>
        <span className="hint">Optional · stays in your browser</span>
      </div>

      <label className="field">
        <span className="field-label"><GraduationCap size={14} /> Program</span>
        <input
          list="programs"
          value={profile.program}
          placeholder="e.g. Master of Computer Science"
          onChange={(e) => setProfile({ ...profile, program: e.target.value })}
        />
        <datalist id="programs">{programs.map((p) => <option key={p} value={p} />)}</datalist>
      </label>

      <div className="field">
        <span className="field-label"><Check size={14} /> Courses you've completed</span>
        <div className="search">
          <Search size={14} className="search-icon" />
          <input
            value={q}
            placeholder="Search code or name, e.g. COMP 5041"
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                if (matches[0]) add(matches[0].code);
                else if (typedCode) add(typedCode);
              }
            }}
          />
        </div>
        {(matches.length > 0 || typedCode) && (
          <ul className="suggest" role="listbox">
            {matches.map((c) => (
              <li key={c.code}>
                <button onClick={() => add(c.code)}>
                  <span className="mono">{c.catalogue}</span> {c.title}
                  <Plus size={14} />
                </button>
              </li>
            ))}
            {typedCode && !matches.some((m) => m.code === typedCode) && (
              <li>
                <button onClick={() => add(typedCode)}>
                  Add <span className="mono">{typedCode}</span> <Plus size={14} />
                </button>
              </li>
            )}
          </ul>
        )}
        {profile.completed.length > 0 ? (
          <div className="chips">
            {profile.completed.map((code) => (
              <span className="chip" key={code} title={byCode.get(code)?.title ?? code}>
                <span className="mono">{byCode.get(code)?.catalogue ?? code}</span>
                <button onClick={() => remove(code)} aria-label={`Remove ${code}`}><X size={12} /></button>
              </span>
            ))}
          </div>
        ) : (
          <p className="empty-hint">Add courses so Compass can check prerequisites for you.</p>
        )}
      </div>

      <label className="toggle">
        <input
          type="checkbox"
          checked={profile.international}
          onChange={(e) => setProfile({ ...profile, international: e.target.checked })}
        />
        <span className="switch" aria-hidden />
        <span><Plane size={14} /> I'm an international student</span>
      </label>
    </section>
  );
}
