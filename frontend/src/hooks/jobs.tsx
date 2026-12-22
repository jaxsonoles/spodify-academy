import { createContext, useCallback, useContext, useEffect, useMemo, useRef, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { EpisodeDetail, Job } from "../api/types";
import { toast } from "../lib/toast";

interface JobsCtx {
  jobs: Job[];
  track: (job: Job) => void;
}
const Ctx = createContext<JobsCtx>({ jobs: [], track: () => {} });

const isActive = (j: Job) => j.status === "queued" || j.status === "running";

/** Polls active jobs app-wide; when one finishes, refreshes data and tells the user. */
export function JobsProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const known = useRef(new Map<number, Job>());

  const { data } = useQuery({
    queryKey: ["jobs", "active"],
    queryFn: api.activeJobs,
    refetchInterval: (q) => ((q.state.data?.length ?? 0) > 0 || known.current.size > 0 ? 2000 : 30000),
    refetchIntervalInBackground: false,
  });

  const settle = useCallback(
    async (id: number) => {
      let job: Job;
      try {
        job = await api.job(id);
      } catch {
        return;
      }
      if (isActive(job)) {
        known.current.set(id, job);
        return;
      }
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "jobs" });
      qc.setQueryData(["job", id], job);
      if (job.status === "failed") {
        toast.error(job.error || "Quiz generation failed. Try again from the episode page.");
        return;
      }
      if (job.kind === "sync") {
        toast.success("Spotify history synced");
        return;
      }
      const ep = job.episode_id ? qc.getQueryData<EpisodeDetail>(["episode", job.episode_id]) : undefined;
      toast.success(ep ? `Quiz ready: ${ep.title}` : "Your quiz is ready", job.episode_id ? { label: "Open", onClick: () => navigate(`/episodes/${job.episode_id}`) } : undefined);
    },
    [qc, navigate],
  );

  useEffect(() => {
    if (!data) return;
    const live = new Set(data.map((j) => j.id));
    data.forEach((j) => known.current.set(j.id, j));
    for (const id of [...known.current.keys()]) {
      if (!live.has(id)) {
        known.current.delete(id);
        void settle(id);
      }
    }
  }, [data, settle]);

  const track = useCallback(
    (job: Job) => {
      if (!isActive(job)) {
        void settle(job.id);
        return;
      }
      known.current.set(job.id, job);
      qc.setQueryData<Job[]>(["jobs", "active"], (old = []) => [...old.filter((j) => j.id !== job.id), job]);
    },
    [qc, settle],
  );

  const value = useMemo(() => ({ jobs: (data ?? []).filter(isActive), track }), [data, track]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useJobs = () => useContext(Ctx);

/** POST /api/episodes/{id}/quiz and start tracking the job. */
export function useMakeQuiz() {
  const { track } = useJobs();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { episodeId: number; question_count?: number }) =>
      api.makeQuiz(v.episodeId, v.question_count ? { question_count: v.question_count } : {}),
    onSuccess: (job, v) => {
      track(job);
      qc.invalidateQueries({ queryKey: ["episode", v.episodeId] });
      qc.invalidateQueries({ queryKey: ["home"] });
      qc.invalidateQueries({ queryKey: ["episodes"] });
      toast("Making your quiz. You can leave this page; we'll let you know.");
    },
  });
}
