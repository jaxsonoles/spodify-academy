import { type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Brain, CalendarClock, Layers, Shuffle, Target } from "lucide-react";
import { api } from "../api/client";
import { Empty, PlayButton, Skel } from "../components/ui";
import { useStartReview } from "../hooks/play";
import { fmtRelative, plural } from "../lib/format";

export default function Review() {
  const { data, isLoading } = useQuery({ queryKey: ["review", "summary"], queryFn: api.reviewSummary });
  const start = useStartReview();
  const due = data?.due_count ?? 0;
  const mins = Math.max(1, Math.round(Math.min(due, 20) * 0.4));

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
        <div className="action-bar">
          <div className="ab-left">
            {data?.next_due_at && due === 0 && <span className="muted small row"><CalendarClock size={16} /> Next card due {fmtRelative(data.next_due_at)}</span>}
          </div>
          <div className="ab-right">
            <div className="ab-label">
              <div className="ab-l1">{due > 0 ? `Start · ${Math.min(due, 20)} questions` : "Practice anyway"}</div>
              <div className="ab-l2">Interleaved across your subjects</div>
            </div>
            <PlayButton size="lg" label="Start daily review" busy={start.isPending} onClick={() => start.mutate({})} />
          </div>
        </div>
      </div>

      <div className="page">
        {data && due === 0 && data.due_by_subject.length === 0 && (
          <Empty icon={<Brain size={32} />} title="You're all caught up" actions={<Link to="/search" className="btn btn-white">Quiz a new episode</Link>}>
            Cards come back right before you'd forget them. {data.new_cards > 0 && `${plural(data.new_cards, "new card")} will join your next session.`}
          </Empty>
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
                    <div className="r-sub">{plural(n, "card")} due{s.retention !== null && ` · ${s.retention}% retained`}</div>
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
            <div className="how"><Shuffle size={22} /><div><b>Mixed on purpose</b><p className="muted small">Sessions interleave subjects and episodes. It feels harder than blocking, and it sticks better.</p></div></div>
            <div className="how"><Brain size={22} /><div><b>Confident misses first</b><p className="muted small">If you were Certain and wrong, that card jumps the queue. Those corrections are the most memorable.</p></div></div>
          </div>
        </section>
      </div>
    </div>
  );
}
