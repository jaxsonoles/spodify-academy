import { useEffect, useRef, type CSSProperties } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, Flame, RotateCcw, X } from "lucide-react";
import { api } from "../api/client";
import type { Tier } from "../api/types";
import { CountUp, Empty, Grade, Ring, Skel } from "../components/ui";
import { useStartQuiz } from "../hooks/play";
import { gradeColor, headerTone, scoreColor } from "../lib/color";
import { TIER_LABEL, fmtDue, fmtNum, fmtTimestamp, plural } from "../lib/format";
import { loadSession } from "../lib/session";

function Confetti() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const ctx = c.getContext("2d")!;
    const dpr = window.devicePixelRatio || 1;
    const W = (c.width = window.innerWidth * dpr);
    const H = (c.height = window.innerHeight * dpr);
    const colors = ["#1ed760", "#ffffff", "#3d91f4", "#ffa42b", "#f573a0", "#8d67ab"];
    const parts = Array.from({ length: 140 }, () => ({
      x: W / 2 + (Math.random() - 0.5) * W * 0.3, y: H * 0.35,
      vx: (Math.random() - 0.5) * 16 * dpr, vy: (-Math.random() * 16 - 6) * dpr,
      w: (6 + Math.random() * 6) * dpr, h: (3 + Math.random() * 4) * dpr,
      r: Math.random() * Math.PI, vr: (Math.random() - 0.5) * 0.3, c: colors[(Math.random() * colors.length) | 0],
    }));
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      ctx.clearRect(0, 0, W, H);
      for (const p of parts) {
        p.vy += 0.45 * dpr; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.r += p.vr;
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.fillStyle = p.c;
        ctx.globalAlpha = Math.max(0, 1 - (t - t0) / 3200);
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h); ctx.restore();
      }
      if (t - t0 < 3200) raf = requestAnimationFrame(tick);
    };
    const start = setTimeout(() => (raf = requestAnimationFrame(tick)), 900);
    return () => { clearTimeout(start); cancelAnimationFrame(raf); };
  }, []);
  return <canvas ref={ref} className="confetti" aria-hidden />;
}

const VERDICT = (p: number) => (p >= 90 ? "Outstanding" : p >= 80 ? "Great work" : p >= 70 ? "Solid effort" : p >= 50 ? "Getting there" : "Good start");

export default function Results() {
  const attemptId = Number(useParams().attemptId);
  const navigate = useNavigate();
  const session = loadSession(attemptId);
  const { data: r, error } = useQuery({ queryKey: ["attempt", attemptId], queryFn: () => api.attempt(attemptId) });
  const retake = useStartQuiz();
  const ep = r?.episode ?? null;
  const episodeId = session?.episode_id ?? ep?.id ?? null;
  const title = session?.title ?? ep?.title ?? r?.subject?.name ?? "";

  if (error) return <div className="player"><Empty icon={<X size={32} />} title="Results not found" actions={<Link to="/" className="btn btn-primary">Home</Link>}>{(error as Error).message}</Empty></div>;

  const color = headerTone(r?.subject?.color ?? session?.color ?? "#1db954");
  const done = () => (episodeId ? navigate(`/episodes/${episodeId}`) : navigate("/"));
  const tiers: Tier[] = ["core", "detail", "deep"];
  const second = session?.repeat_scores ?? {};
  const sessionSecondIds = Object.keys(second);
  const apiReaskedCount = (r?.missed ?? []).filter((m) => m.repeat_score !== null).length;
  const secondCount = sessionSecondIds.length > 0 ? sessionSecondIds.length : apiReaskedCount;
  const fixed =
    sessionSecondIds.length > 0
      ? sessionSecondIds.filter((id) => second[Number(id)] >= 1).length
      : r?.repeat_fixed ?? 0;

  return (
    <div className="results" style={{ "--pl": color } as CSSProperties}>
      {r && r.score_pct >= 80 && <Confetti />}
      <header className="pl-top">
        <button className="icon-btn" onClick={done} aria-label="Close results"><X size={26} /></button>
        <div className="pl-title">
          <div className="pl-kicker">{session?.kind === "review" ? "Daily review" : session?.kind === "retake" ? "Retake results" : "Quiz results"}</div>
          <div className="pl-name ellipsis">{title}</div>
        </div>
        <div style={{ width: 44 }} />
      </header>

      <div className="res-inner">
        {!r ? (
          <div className="stack" style={{ alignItems: "center", gap: 16, paddingTop: 40 }}>
            <Skel round w={200} h={200} />
            <Skel className="text" w={160} />
          </div>
        ) : (
          <>
            <section className="res-hero">
              <Ring value={r.score_pct} size={208} stroke={14} color={scoreColor(r.score_pct)}>
                <div className="res-score"><CountUp to={Math.round(r.score_pct)} suffix="%" /></div>
                <div className="muted" style={{ marginTop: 6, fontWeight: 500 }}>{fmtNum(r.correct)} of {r.total} correct</div>
              </Ring>
              <div className="res-grade" style={{ animationDelay: "1.1s" }}>
                <Grade grade={r.grade} size="xl" />
              </div>
              <h1 className="res-verdict">{VERDICT(r.score_pct)}</h1>
              <div className="res-chips">
                <span className="pill-badge"><Flame size={12} color="var(--amber)" /> {r.streak_days}-day streak</span>
                {r.next_review_at && <span className="pill-badge"><CalendarClock size={12} /> Next review {fmtDue(r.next_review_at)}</span>}
                {r.subject?.grade && (
                  <Link to={`/subjects/${r.subject.id}`} className="pill-badge" style={{ color: gradeColor(r.subject.grade) }}>
                    {r.subject.name}: {r.subject.grade}
                  </Link>
                )}
              </div>
            </section>

            <section className="panel res-panel">
              <div className="panel-title">By level</div>
              {tiers.filter((t) => r.by_tier[t]?.total).map((t) => {
                const v = r.by_tier[t];
                const p = (v.correct / v.total) * 100;
                return (
                  <div className="bar-row" key={t}>
                    <span>{TIER_LABEL[t]}</span>
                    <div className="bar lg"><div style={{ width: `${p}%`, background: scoreColor(p) }} /></div>
                    <span className="v">{fmtNum(v.correct)}/{v.total}</span>
                  </div>
                );
              })}
            </section>

            {r.overconfident > 0 && (
              <section className="panel res-panel over">
                <AlertTriangle size={20} color="var(--amber)" style={{ flexShrink: 0 }} />
                <div>
                  <div style={{ fontWeight: 700 }}>{plural(r.overconfident, "confident miss", "confident misses")}</div>
                  <div className="muted small">You were Certain and got {r.overconfident === 1 ? "it" : "them"} wrong. That's actually good for learning: surprising corrections are the ones that stick. They'll come back soon in review.</div>
                </div>
              </section>
            )}

            {secondCount > 0 && (
              <section className="panel res-panel second-go">
                <RotateCcw size={20} color="var(--green)" style={{ flexShrink: 0 }} />
                <div>
                  <div style={{ fontWeight: 700 }}>Second go: {fixed} of {plural(secondCount, "miss", "misses")} fixed</div>
                  <div className="muted small">Re-asks don't change your score. They make the right answer easier to find next time.</div>
                </div>
              </section>
            )}

            {r.missed.length > 0 && (
              <section className="res-missed">
                <h2>Review what you missed</h2>
                {r.missed.map((m) => {
                  const rs = second[m.question_id] !== undefined ? second[m.question_id] : m.repeat_score;
                  const tag = rs !== null && rs !== undefined ? SECOND_GO[String(rs)] : undefined;
                  return (
                    <div className="missed" key={m.question_id}>
                      {tag && <span className={`second-tag ${tag[1]}`}>{tag[0]}</span>}
                      <div className="m-q">{m.prompt}</div>
                      <div className="m-a"><b>Answer:</b> {m.answer_text}</div>
                      <div className="muted small">{m.explanation}{m.timestamp_s !== null && <span className="ts-chip" style={{ marginLeft: 8 }}>at {fmtTimestamp(m.timestamp_s)}</span>}</div>
                    </div>
                  );
                })}
              </section>
            )}
          </>
        )}
      </div>

      {r && (
        <footer className="res-foot">
          {r.missed.length > 0 && (
            <button
              className="btn btn-outline"
              disabled={retake.isPending}
              onClick={() =>
                retake.mutate({
                  quizId: r.quiz_id, onlyMissedFrom: r.attempt_id, title: title || "Retake",
                  episode: session?.episode_id
                    ? { id: session.episode_id, title: session.title, image_url: session.image_url, subject: r.subject }
                    : ep ? { id: ep.id, title: ep.title, image_url: ep.image_url, subject: r.subject } : null,
                })
              }
            >
              <RotateCcw size={18} /> Retake missed ({r.missed.length})
            </button>
          )}
          <button className="btn btn-primary" onClick={done}>Done</button>
        </footer>
      )}
    </div>
  );
}

const SECOND_GO: Record<string, [string, string]> = {
  "1": ["Got it on the second go", "green"],
  "0.5": ["Partly on the second go", "amber"],
  "0": ["Missed again", "red"],
};
