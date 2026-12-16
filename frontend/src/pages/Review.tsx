import { type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Eye, Layers, Shuffle, Target } from "lucide-react";
import { api } from "../api/client";
import { Empty, PlayButton, Skel } from "../components/ui";
import { useStartReview } from "../hooks/play";
import { fmtRelative, pct, plural } from "../lib/format";

export default function Review() {
  const { data, isLoading } = useQuery({ queryKey: ["review", "summary"], queryFn: api.reviewSummary });
  const start = useStartReview();
  const due = data?.due_count ?? 0;
  const mins = Math.max(1, Math.round(Math.min(due, 20) * 0.4));
  const caughtUp = !!data && due === 0;
  const nextAt = data?.next_due_at ? new Date(data.next_due_at) : null;

  return (
    <div className="detail">
      <div className="hero review-hero" style={{ "--hero": "#11753a" } as CSSProperties}>
        <div className="hero-inner">
          <div className="hero-art review-art"><Layers size={72} strokeWidth={1.6} /></div>
          <div className="hero-text">
            <div className="hero-kicker">Spaced review</div>
            <h1 className="hero-title">Daily review</h1>
            <div className="hero-meta">
              {isLoading ? <Skel className="text" w={160} /> : due > 0 ? <span>{plural(due, "card")} due · about {mins} min</span> : <span>Nothing due right now</span>}
            </div>
          </div>
        </div>
        {due > 0 && (
          <div className="action-bar">
            <div className="ab-left" />
            <div className="ab-right">
              <div className="ab-label">
                <div className="ab-l1">Start · {Math.min(due, 20)} questions</div>
                <div className="ab-l2">Most-forgotten first, mixed across subjects</div>
              </div>
              <PlayButton size="lg" label="Start daily review" busy={start.isPending} onClick={() => start.mutate({})} />
            </div>
          </div>
        )}
      </div>

      <div className="page">
        {caughtUp && data && (
          <div className="caught-up">
            <Empty icon={<CalendarClock size={32} />} title="All caught up" actions={<Link to="/search" className="btn btn-white">Quiz a new episode</Link>}>
              {nextAt
                ? <>Your next card is due <b className="next-due">{fmtRelative(data.next_due_at)}</b> ({nextAt.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}). Cards come back right before you'd forget them.</>
                : "Nothing is scheduled yet. Take a quiz and its questions start coming back here."}
              {data.new_cards > 0 && <> {plural(data.new_cards, "question")} from quizzes you haven't taken yet will join after your first try.</>}
            </Empty>
          </div>
        )}

        {data && data.due_by_subject.length > 0 && (
          <section className="section" style={{ marginTop: 8 }}>
            <div className="section-head"><h2>Due by subject</h2></div>
            <div className="list">
              {data.due_by_subject.map(({ subject: s, due: n }) => (
                <div className="list-row" key={s.id}>
                  <Link to={`/subjects/${s.id}`} className="swatch-thumb" style={{ background: s.color }}>{s.name[0]}</Link>
                  <Link to={`/subjects/${s.id}`} className="body">
                    <div className="r-title ellipsis">{s.name}</div>
                    <div className="r-sub">{plural(n, "card")} due{s.retention !== null && ` · ${pct(s.retention)} retained`}</div>
                  </Link>
                  <button className="btn btn-tinted btn-sm" onClick={() => start.mutate({ subject_id: s.id, subject_color: s.color, title: s.name })}>Review</button>
                </div>
              ))}
            </div>
          </section>
        )}

        <section className="section">
          <div className="section-head"><h2>How review works</h2></div>
          <div className="how-grid">
            <div className="how"><Target size={22} /><div><b>Right before you forget</b><p className="muted small">Every question becomes a card on an FSRS schedule. Easy ones come back in weeks, shaky ones tomorrow.</p></div></div>
            <div className="how"><Eye size={22} /><div><b>Recall before you pick</b><p className="muted small">Choices stay hidden until you've tried to remember. Pulling it out of memory is what makes it last.</p></div></div>
            <div className="how"><Shuffle size={22} /><div><b>Most-forgotten first</b><p className="muted small">Sessions start with the cards you're likeliest to have lost, mixed across subjects. Misses get one more go at the end.</p></div></div>
          </div>
        </section>
      </div>
    </div>
  );
}
