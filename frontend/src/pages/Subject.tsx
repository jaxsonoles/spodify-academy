import { useState, type CSSProperties } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Merge, MoreHorizontal, Pencil, Repeat2, X } from "lucide-react";
import { api } from "../api/client";
import { EpisodeRow } from "../components/cards";
import { MobileBack, useChrome } from "../components/Shell";
import { Empty, Grade, ListSkeleton, Modal, PlayButton, Skel, Sparkline } from "../components/ui";
import { useStartReview } from "../hooks/play";
import { headerTone } from "../lib/color";
import { fmtDate, fmtRelative, pct, plural } from "../lib/format";
import { toast } from "../lib/toast";

const COLORS = ["#8d67ab", "#e8115b", "#ba5d07", "#27856a", "#1e3264", "#509bf5", "#dc148c", "#477d95", "#148a08", "#e13300"];

export default function Subject() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: s, isLoading, error } = useQuery({ queryKey: ["subject", id], queryFn: () => api.subject(id) });
  const all = useQuery({ queryKey: ["subjects"], queryFn: api.subjects });
  useChrome(s?.name, s?.color);
  const review = useStartReview();
  const [menu, setMenu] = useState(false);
  const [rename, setRename] = useState(false);
  const [merge, setMerge] = useState(false);
  const [name, setName] = useState("");
  const [color, setColor] = useState<string | null>(null);

  const patch = useMutation({
    mutationFn: (b: { name?: string; color?: string }) => api.patchSubject(id, b),
    onSuccess: () => {
      qc.invalidateQueries();
      setRename(false);
      toast.success("Subject updated");
    },
  });
  const doMerge = useMutation({
    mutationFn: (into: number) => api.mergeSubject(id, into),
    onSuccess: (_d, into) => {
      qc.invalidateQueries();
      toast.success("Subjects merged");
      navigate(`/subjects/${into}`, { replace: true });
    },
  });

  if (error) return <div className="page top-pad"><MobileBack /><Empty icon={<X size={32} />} title="Subject not found">{(error as Error).message}</Empty></div>;

  const tone = headerTone(s?.color ?? "#535353");
  const history = s?.score_history ?? [];
  return (
    <div className="detail">
      <MobileBack />
      <div className="hero subject-hero" style={{ "--hero": tone } as CSSProperties}>
        <div className="hero-inner">
          {s ? (
            <div className="hero-art subject-art" style={{ background: s.color }}>
              <span>{s.grade ?? s.name[0]}</span>
            </div>
          ) : (
            <Skel className="hero-art" />
          )}
          <div className="hero-text">
            <div className="hero-kicker">Subject</div>
            <h1 className="hero-title">{s?.name ?? <Skel h={40} w="60%" />}</h1>
            {s && (
              <div className="hero-meta">
                <span>{plural(s.episode_count, "episode")}</span>
                <span className="dot-sep">{plural(s.quiz_count, "quiz", "quizzes")}</span>
                {s.last_studied_at && <span className="dot-sep">studied {fmtRelative(s.last_studied_at)}</span>}
              </div>
            )}
          </div>
        </div>
        {s && (
          <div className="action-bar">
            <div className="ab-left">
              <button className="icon-btn" onClick={() => { setName(s.name); setColor(s.color); setRename(true); }} aria-label="Rename subject"><Pencil size={22} /></button>
              <button className="icon-btn" onClick={() => setMenu(true)} aria-label="More options"><MoreHorizontal size={26} /></button>
            </div>
            <div className="ab-right">
              <div className="ab-label">
                <div className="ab-l1">{s.due_count ? `Review ${s.due_count} due` : "All caught up"}</div>
                <div className="ab-l2">{s.due_count ? "Mixed questions from all its episodes" : "Nothing due right now"}</div>
              </div>
              <PlayButton size="lg" label={`Review ${s.name}`} busy={review.isPending} disabled={!s.due_count} icon={<Repeat2 size={26} strokeWidth={2.5} />} onClick={() => review.mutate({ subject_id: s.id, subject_color: s.color, title: s.name })} />
            </div>
          </div>
        )}
      </div>

      <div className="page">
        {isLoading && <ListSkeleton />}
        {s && (
          <>
            <div className="stat-grid">
              <div className="stat">
                <div className="row" style={{ gap: 10 }}>
                  <Grade grade={s.grade} size="lg" />
                  {!s.grade && <div className="v">–</div>}
                </div>
                <div className="l" style={{ marginTop: 8 }}>Grade</div>
              </div>
              <div className="stat"><div className="v">{pct(s.avg_score)}</div><div className="l">Average score</div></div>
              <div className="stat"><div className="v">{pct(s.retention)}</div><div className="l">Retention right now</div></div>
              <div className="stat"><div className="v" style={{ color: s.due_count ? "var(--green)" : undefined }}>{s.due_count}</div><div className="l">Cards due</div></div>
            </div>

            <section className="section">
              <div className="panel">
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
                  <div className="panel-title" style={{ margin: 0 }}>Score history</div>
                  {history.length > 0 && (
                    <span className="muted small">
                      {fmtDate(history[0].date) === fmtDate(history[history.length - 1].date) ? fmtDate(history[0].date) : `${fmtDate(history[0].date)} – ${fmtDate(history[history.length - 1].date)}`}
                    </span>
                  )}
                </div>
                <Sparkline points={history.map((h) => h.score_pct)} height={80} color={s.color === "#1e3264" ? "var(--blue)" : "var(--green)"} />
              </div>
            </section>

            <section className="section">
              <div className="section-head"><h2>Episodes</h2></div>
              {s.episodes.length === 0 ? (
                <p className="muted">No episodes in this subject.</p>
              ) : (
                <div className="list">{s.episodes.map((e, i) => <EpisodeRow key={e.id} ep={e} index={i + 1} />)}</div>
              )}
            </section>
          </>
        )}
      </div>

      <Modal open={menu} onClose={() => setMenu(false)} title={s?.name}>
        <button className="menu-item" onClick={() => { setMenu(false); setName(s!.name); setColor(s!.color); setRename(true); }}><Pencil size={20} /> Rename or recolor</button>
        <button className="menu-item" onClick={() => { setMenu(false); setMerge(true); }}><Merge size={20} /> Merge into another subject</button>
      </Modal>

      <Modal
        open={rename}
        onClose={() => setRename(false)}
        title="Edit subject"
        actions={
          <>
            <button className="btn btn-ghost" onClick={() => setRename(false)}>Cancel</button>
            <button className="btn btn-primary" disabled={!name.trim() || patch.isPending} onClick={() => patch.mutate({ name: name.trim(), color: color ?? undefined })}>Save</button>
          </>
        }
      >
        <div className="field">
          <label htmlFor="subj-name">Name</label>
          <input id="subj-name" className="input" value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </div>
        <div className="field" style={{ marginTop: 16 }}>
          <span className="label">Color</span>
          <div className="swatches">
            {COLORS.map((c) => (
              <button key={c} className={`swatch-btn ${color === c ? "on" : ""}`} style={{ background: c }} onClick={() => setColor(c)} aria-label={`Color ${c}`} />
            ))}
          </div>
        </div>
      </Modal>

      <Modal open={merge} onClose={() => setMerge(false)} title={`Merge ${s?.name ?? ""} into…`} sub="All its episodes, quizzes and cards move to the subject you pick. This subject is then removed.">
        {(all.data ?? []).filter((x) => x.id !== id).map((x) => (
          <button key={x.id} className="menu-item" disabled={doMerge.isPending} onClick={() => doMerge.mutate(x.id)}>
            <span style={{ width: 28, height: 28, borderRadius: 4, background: x.color, flexShrink: 0 }} />
            <span style={{ flex: 1 }} className="ellipsis">{x.name}</span>
            <span className="muted small">{plural(x.episode_count, "episode")}</span>
          </button>
        ))}
      </Modal>
    </div>
  );
}
