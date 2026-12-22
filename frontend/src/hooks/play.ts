import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { EpisodeSummary } from "../api/types";
import { saveSession } from "../lib/session";
import { toast } from "../lib/toast";

/** Start (or retake) an episode quiz and open the player. */
export function useStartQuiz() {
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async (v: { quizId: number; episode: Pick<EpisodeSummary, "id" | "title" | "image_url" | "subject"> | null; onlyMissedFrom?: number; title?: string }) => {
      const r = await api.startAttempt(v.quizId, v.onlyMissedFrom);
      if (!r.questions.length) throw new Error("Nothing to retake: you got everything right.");
      saveSession({
        attempt_id: r.attempt_id, quiz_id: v.quizId, kind: v.onlyMissedFrom ? "retake" : "episode",
        title: v.title ?? v.episode?.title ?? "Quiz", episode_id: v.episode?.id ?? null, image_url: v.episode?.image_url ?? null,
        color: v.episode?.subject?.color ?? null, questions: r.questions, index: 0,
      });
      return r.attempt_id;
    },
    onSuccess: (id) => navigate(`/play/${id}`),
  });
}

/** Build a daily review session (optionally for one subject) and open the player.
 *  The server answers 404 when nothing is due; that's good news, not an error. */
export function useStartReview() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { subject_id?: number; subject_color?: string; title?: string } = {}) => {
      const r = await api.reviewSession(v.subject_id ? { subject_id: v.subject_id } : {});
      if (!r.questions.length) throw new Error("Nothing to review right now. Check back later.");
      saveSession({
        attempt_id: r.attempt_id, quiz_id: r.quiz_id, kind: "review", title: v.title ?? "Daily review", episode_id: null,
        image_url: null, color: v.subject_color ?? "#1db954", questions: r.questions, index: 0,
      });
      return r.attempt_id;
    },
    onSuccess: (id) => navigate(`/play/${id}`),
    onError: (err) => {
      if (err instanceof ApiError && err.status === 404) {
        toast("You're all caught up. Nothing is due right now.");
        qc.invalidateQueries({ queryKey: ["review"] });
        qc.invalidateQueries({ queryKey: ["home"] });
        qc.invalidateQueries({ queryKey: ["subject"] });
      } else toast.error(err.message);
    },
  });
}
