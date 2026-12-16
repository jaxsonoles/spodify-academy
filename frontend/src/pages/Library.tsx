import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Library as LibraryIcon, Plus, Search } from "lucide-react";
import { api } from "../api/client";
import { EpisodeRow, SubjectRow } from "../components/cards";
import { Empty, ListSkeleton } from "../components/ui";

type Tab = "subjects" | "episodes";
type EpFilter = "all" | "quizzed" | "unquizzed";
type Sort = "recent" | "grade" | "due" | "name";

export default function Library() {
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "episodes" ? "episodes" : "subjects";
  const [epFilter, setEpFilter] = useState<EpFilter>("all");
  const [sort, setSort] = useState<Sort>("recent");
  const [q, setQ] = useState("");
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: api.subjects });
  const episodes = useQuery({ queryKey: ["episodes", epFilter], queryFn: () => api.episodes({ filter: epFilter }), enabled: tab === "episodes" });

  const sortedSubjects = useMemo(() => {
    const list = [...(subjects.data ?? [])].filter((s) => !q || s.name.toLowerCase().includes(q.toLowerCase()));
    if (sort === "grade") list.sort((a, b) => (b.avg_score ?? -1) - (a.avg_score ?? -1));
    else if (sort === "due") list.sort((a, b) => b.due_count - a.due_count);
    else if (sort === "name") list.sort((a, b) => a.name.localeCompare(b.name));
    else list.sort((a, b) => (b.last_studied_at ?? "").localeCompare(a.last_studied_at ?? ""));
    return list;
  }, [subjects.data, sort, q]);
  const filteredEps = (episodes.data ?? []).filter((e) => !q || `${e.title} ${e.show_name}`.toLowerCase().includes(q.toLowerCase()));

  const setTab = (t: Tab) => setParams(t === "episodes" ? { tab: t } : {}, { replace: true });

  return (
    <div className="page top-pad">
      <header className="lib-head">
        <h1>Your Library</h1>
        <Link to="/search" className="icon-btn" aria-label="Add a podcast"><Plus size={26} /></Link>
      </header>
      <div className="chips bleed" style={{ marginTop: 12 }}>
        <button className={`chip ${tab === "subjects" ? "active" : ""}`} onClick={() => setTab("subjects")}>Subjects</button>
        <button className={`chip ${tab === "episodes" ? "active" : ""}`} onClick={() => setTab("episodes")}>Episodes</button>
        {tab === "episodes" &&
          (["all", "quizzed", "unquizzed"] as EpFilter[]).map((f) => (
            <button key={f} className={`chip ${epFilter === f ? "active" : ""}`} onClick={() => setEpFilter(f)} style={{ opacity: epFilter === f ? 1 : 0.85 }}>
              {f === "all" ? "All" : f === "quizzed" ? "Quizzed" : "Not quizzed"}
            </button>
          ))}
      </div>
      <div className="lib-tools">
        <div className="lib-search">
          <Search size={16} />
          <input placeholder={`Search ${tab}`} value={q} onChange={(e) => setQ(e.target.value)} aria-label={`Search ${tab}`} />
        </div>
        {tab === "subjects" && (
          <select className="lib-sort" value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort subjects">
            <option value="recent">Recents</option>
            <option value="grade">Grade</option>
            <option value="due">Most due</option>
            <option value="name">Alphabetical</option>
          </select>
        )}
      </div>

      {tab === "subjects" && (
        <>
          {subjects.isLoading && <ListSkeleton />}
          {subjects.data?.length === 0 && (
            <Empty icon={<LibraryIcon size={32} />} title="No subjects yet" actions={<Link to="/search" className="btn btn-white">Add a podcast</Link>}>
              Make your first quiz and Claude will file the episode under a subject like "Neuroscience" or "History".
            </Empty>
          )}
          <div className="list">{sortedSubjects.map((s) => <SubjectRow key={s.id} s={s} />)}</div>
        </>
      )}

      {tab === "episodes" && (
        <>
          {episodes.isLoading && <ListSkeleton />}
          {episodes.data?.length === 0 && (
            <Empty icon={<LibraryIcon size={32} />} title="Nothing here yet" actions={<Link to="/search" className="btn btn-white">Add a podcast</Link>}>
              Episodes you sync from Spotify or import by link show up here.
            </Empty>
          )}
          <div className="list">{filteredEps.map((e) => <EpisodeRow key={e.id} ep={e} showSubject />)}</div>
        </>
      )}
    </div>
  );
}
