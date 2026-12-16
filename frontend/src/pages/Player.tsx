import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Quote, X } from "lucide-react";
import { api } from "../api/client";
import type { AnswerResult, Confidence } from "../api/types";
import { Art, Confirm, Empty, Segmented } from "../components/ui";
import { headerTone } from "../lib/color";
import { CONFIDENCE_LABEL, TIER_LABEL, fmtTimestamp } from "../lib/format";
import { loadSession, updateIndex } from "../lib/session";

const KEYS = ["1", "2", "3", "4"];

export default function Player() {
  const attemptId = Number(useParams().attemptId);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [session] = useState(() => loadSession(attemptId));
  const [idx, setIdx] = useState(session?.index ?? 0);
  const [choice, setChoice] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [confidence, setConfidence] = useState<Confidence>(2);
  const [result, setResult] = useState<AnswerResult | null>(null);
  const [selfScore, setSelfScore] = useState<0 | 0.5 | 1 | null>(null);
  const [exit, setExit] = useState(false);
  const startedAt = useRef(performance.now());
  const sheetRef = useRef<HTMLDivElement>(null);

  const q = session?.questions[idx];
  const total = session?.questions.length ?? 0;
  const isLast = idx + 1 >= total;

  const answer = useMutation({
    mutationFn: () =>
      api.answer(attemptId, {
        question_id: q!.id,
        response: q!.type === "mcq" ? choice! : text.trim(),
        confidence,
        time_ms: Math.round(performance.now() - startedAt.current),
      }),
    onSuccess: (r) => setResult(r),
  });

  const grade = useMutation({
    mutationFn: (score: 0 | 0.5 | 1) => api.selfGrade(attemptId, { question_id: q!.id, score }),
    onMutate: (score) => setSelfScore(score),
    onError: () => setSelfScore(null),
  });

  const finish = useMutation({
    mutationFn: () => api.finish(attemptId),
    onSuccess: (r) => {
      qc.setQueryData(["attempt", attemptId], r);
      qc.invalidateQueries({ predicate: (x) => x.queryKey[0] !== "attempt" && x.queryKey[0] !== "jobs" });
      navigate(`/results/${attemptId}`, { replace: true });
    },
  });

  const canSubmit = !!q && !result && !answer.isPending && (q.type === "mcq" ? choice !== null : text.trim().length > 0);
  const needsSelfGrade = !!result && result.correct === null && selfScore === null;
  const canContinue = !!result && !needsSelfGrade && !grade.isPending && !finish.isPending;

  const submit = useCallback(() => canSubmit && answer.mutate(), [canSubmit, answer]);
  const next = useCallback(() => {
    if (!canContinue) return;
    if (isLast) return finish.mutate();
    const n = idx + 1;
    setIdx(n);
    updateIndex(attemptId, n);
    setChoice(null);
    setText("");
    setResult(null);
    setSelfScore(null);
    setConfidence(2);
    startedAt.current = performance.now();
    window.scrollTo(0, 0);
    document.querySelector(".pl-body")?.scrollTo(0, 0);
  }, [canContinue, isLast, finish, idx, attemptId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (exit) return;
      const inText = (e.target as HTMLElement)?.tagName === "TEXTAREA";
      if (e.key === "Escape") return setExit(true);
      if (!q) return;
      if (!result) {
        if (!inText && q.type === "mcq" && KEYS.includes(e.key) && Number(e.key) <= (q.choices?.length ?? 0)) setChoice(Number(e.key) - 1);
        if (e.key === "Enter" && (!inText || e.metaKey || e.ctrlKey)) {
          e.preventDefault();
          submit();
        }
      } else {
        if (needsSelfGrade && ["1", "2", "3"].includes(e.key)) grade.mutate(([0, 0.5, 1] as const)[Number(e.key) - 1]);
        if (e.key === "Enter") {
          e.preventDefault();
          next();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [q, result, submit, next, needsSelfGrade, grade, exit]);

  useEffect(() => {
    if (result) sheetRef.current?.focus({ preventScroll: true });
  }, [result]);

  if (!session || !q)
    return (
      <div className="player" style={{ "--pl": "#2a2a2a" } as CSSProperties}>
        <Empty icon={<X size={32} />} title="This quiz session has ended" actions={<Link className="btn btn-primary" to="/">Back home</Link>}>
          Quiz sessions live in this tab. Start the quiz again from the episode page.
        </Empty>
      </div>
    );

  const color = headerTone(session.color ?? "#3d3d3d");
  const multiEpisode = session.kind === "review" || new Set(session.questions.map((x) => x.episode.id)).size > 1;
  const choiceState = (i: number) => {
    if (!result) return choice === i ? "selected" : "";
    if (i === result.answer_index) return "correct";
    if (i === choice) return "wrong";
    return "dim";
  };
  const verdict = result ? (result.correct === true ? "right" : result.correct === false ? "wrong" : "self") : null;

  return (
    <div className={`player ${result ? "has-sheet" : ""}`} style={{ "--pl": color } as CSSProperties}>
      <header className="pl-top">
        <button className="icon-btn" onClick={() => setExit(true)} aria-label="Exit quiz"><ChevronDown size={28} /></button>
        <div className="pl-title">
          <div className="pl-kicker">{session.kind === "review" ? "Daily review" : session.kind === "retake" ? "Retaking missed" : "Playing quiz"}</div>
          <div className="pl-name ellipsis">{session.title}</div>
        </div>
        <div className="pl-count" aria-label={`Question ${idx + 1} of ${total}`}>{idx + 1} / {total}</div>
      </header>
      <div className="pl-progress" aria-hidden>
        <div style={{ width: `${((idx + (result ? 1 : 0)) / total) * 100}%` }} />
      </div>

      <main className="pl-body">
        <div className="pl-inner" key={q.id}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <span className={`tier-pill tier-${q.tier}`}>{TIER_LABEL[q.tier]}</span>
            <span className="pl-type">{q.type === "mcq" ? "Multiple choice" : "Short answer"}</span>
          </div>
          {multiEpisode && (
            <div className="pl-origin">
              <Art src={q.episode.image_url} className="" size={32} />
              <div style={{ minWidth: 0 }}>
                <div className="ellipsis" style={{ fontWeight: 700, fontSize: 13 }}>{q.episode.title}</div>
                <div className="ellipsis muted" style={{ fontSize: 12 }}>{q.episode.show_name}</div>
              </div>
            </div>
          )}
          <h1 className="pl-prompt">{q.prompt}</h1>

          {q.type === "mcq" && q.choices ? (
            <div className="choices" role="radiogroup" aria-label="Answer choices">
              {q.choices.map((c, i) => (
                <button
                  key={i}
                  role="radio"
                  aria-checked={choice === i}
                  className={`choice ${choiceState(i)}`}
                  onClick={() => !result && setChoice(i)}
                  disabled={!!result}
                >
                  <span className="choice-key">{result && i === result.answer_index ? <Check size={16} strokeWidth={3} /> : result && i === choice ? <X size={16} strokeWidth={3} /> : i + 1}</span>
                  <span className="choice-text">{c}</span>
                </button>
              ))}
            </div>
          ) : (
            <div>
              <textarea
                className="textarea pl-textarea"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Answer in your own words. A sentence or two is plenty."
                disabled={!!result}
                aria-label="Your answer"
                autoFocus={window.matchMedia("(min-width: 960px)").matches}
              />
              <div className="muted small kbd-hint" style={{ marginTop: 6 }}>⌘/Ctrl + Enter to check</div>
            </div>
          )}
        </div>
      </main>

      {!result && (
        <footer className="pl-foot">
          <div className="pl-inner">
            <div className="conf-row">
              <span className="conf-label">How sure are you?</span>
              <Segmented
                label="Confidence"
                value={confidence}
                onChange={setConfidence}
                options={([1, 2, 3] as Confidence[]).map((c) => ({ value: c, label: CONFIDENCE_LABEL[c] }))}
              />
            </div>
            <button className="btn btn-primary btn-block pl-check" disabled={!canSubmit} onClick={submit}>
              {answer.isPending ? <span className="spinner" /> : "Check"}
            </button>
          </div>
        </footer>
      )}

      {result && (
        <div className={`fb-sheet fb-${verdict}`} ref={sheetRef} tabIndex={-1} role="region" aria-live="assertive" aria-label="Feedback">
          <div className="pl-inner">
            <div className="fb-head">
              <span className="fb-icon">{verdict === "right" ? <Check size={22} strokeWidth={3} /> : verdict === "wrong" ? <X size={22} strokeWidth={3} /> : <Quote size={18} />}</span>
              <div>
                <div className="fb-title">{verdict === "right" ? pickPraise(q.id) : verdict === "wrong" ? "Not quite" : "How did you do?"}</div>
                {verdict === "wrong" && <div className="fb-answer">Answer: <b>{result.answer_text}</b></div>}
                {verdict === "right" && confidence === 1 && <div className="fb-answer">Good guess. This one will come back soon to lock it in.</div>}
                {verdict === "wrong" && confidence === 3 && <div className="fb-answer">You were certain, so this will be first in line for review.</div>}
              </div>
            </div>

            {result.correct === null && text.trim() && (
              <div className="fb-yours">
                <div className="fb-label">Your answer</div>
                <p>{text.trim()}</p>
              </div>
            )}
            {result.correct === null && (
              <div className="fb-model">
                <div className="fb-label">Model answer</div>
                <p>{result.answer_text}</p>
                {result.key_points.length > 0 && (
                  <ul className="fb-points">
                    {result.key_points.map((k) => <li key={k}><Check size={14} /> {k}</li>)}
                  </ul>
                )}
              </div>
            )}

            <p className="fb-expl">{result.explanation}</p>
            {result.quote && (
              <blockquote className="fb-quote">
                <p>“{result.quote}”</p>
                {result.timestamp_s !== null && <span className="ts-chip">at {fmtTimestamp(result.timestamp_s)}</span>}
              </blockquote>
            )}

            {result.correct === null && (
              <div className="self-grade" role="group" aria-label="Grade yourself">
                {([[0, "Missed it", "red"], [0.5, "Partly", "amber"], [1, "Got it", "green"]] as const).map(([s, l, c], i) => (
                  <button key={l} className={`sg-btn sg-${c} ${selfScore === s ? "on" : ""}`} onClick={() => grade.mutate(s)} disabled={grade.isPending}>
                    <span className="kbd-hint">{i + 1}</span> {l}
                  </button>
                ))}
              </div>
            )}

            <button className="btn btn-white btn-block fb-continue" disabled={!canContinue} onClick={next} autoFocus>
              {finish.isPending ? <span className="spinner" /> : needsSelfGrade ? "Grade yourself to continue" : isLast ? "See results" : "Continue"}
            </button>
          </div>
        </div>
      )}

      <Confirm
        open={exit}
        title="Leave this quiz?"
        sub="Answers so far are saved and count toward your reviews, but this attempt won't get a score."
        confirmLabel="Leave"
        onClose={() => setExit(false)}
        onConfirm={() => (session.episode_id ? navigate(`/episodes/${session.episode_id}`, { replace: true }) : navigate("/review", { replace: true }))}
      />
    </div>
  );
}

const PRAISE = ["Correct!", "Nailed it", "That's right", "Exactly", "Correct!"];
const pickPraise = (id: number) => PRAISE[id % PRAISE.length];
