import { useEffect, useState } from "react";

import { api } from "../api";
import { activeCount, savedFilters } from "../filters";
import FilterBar from "./FilterBar";
import JobCard from "./JobCard";
import JobRow, { JobList } from "./JobRow";
import ViewToggle, { useJobView } from "./ViewToggle";

export default function JobFeed({ profile, onProfileChange, onTailor }) {
  const profileId = profile.id;
  const [filters, setFilters] = useState(() => savedFilters(profile));
  const [saveState, setSaveState] = useState(null);
  const [matches, setMatches] = useState(null);
  const [shortlistMap, setShortlistMap] = useState({});
  const [error, setError] = useState(null);
  const [seeding, setSeeding] = useState(false);
  const [view, setView] = useJobView();

  const load = async () => {
    setError(null);
    try {
      const [matchData, shortlistData] = await Promise.all([
        api.getMatches(profileId, filters),
        api.getShortlist(profileId),
      ]);
      setMatches(matchData);
      const map = {};
      shortlistData.forEach((entry) => {
        map[entry.job.id] = entry.status;
      });
      setShortlistMap(map);
    } catch (err) {
      setError(err.message);
      setMatches([]);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profileId, filters]);

  const changeFilters = (next) => {
    setFilters(next);
    setSaveState(null);
  };

  const handleSaveFilters = async () => {
    setSaveState("saving");
    try {
      onProfileChange(await api.saveFilters(profileId, filters));
      setSaveState("saved");
    } catch (err) {
      setSaveState(err.message || "Couldn't save the filters.");
    }
  };

  const handleSeed = async () => {
    setSeeding(true);
    try {
      await api.seedJobs();
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setSeeding(false);
    }
  };

  const handleShortlist = async (jobId, status) => {
    setShortlistMap((m) => ({ ...m, [jobId]: status }));
    try {
      await api.shortlistJob(profileId, jobId, status);
    } catch {
      load(); // revert to server truth on failure
    }
  };

  // ── Loading state ──
  if (matches === null) {
    return (
      <div className="flex flex-col items-center py-16 animate-fade-in">
        <div className="w-10 h-10 mb-4 border-2 border-line border-t-amber rounded-full animate-spin-slow"></div>
        <p className="text-sm text-muted">Finding your best matches...</p>
        <p className="text-xs text-muted/50 mt-1 font-mono">
          Analyzing semantic similarity & skill overlap
        </p>
      </div>
    );
  }

  // ── No jobs in database ──
  // Also when every job has closed: the backend says "No open jobs in the database".
  if (/^No (open )?jobs in the database/.test(error || "")) {
    return (
      <div className="border border-line rounded-card p-10 text-center flex flex-col items-center gap-5 animate-scale-in">
        <div className="w-14 h-14 rounded-2xl bg-surface2 flex items-center justify-center text-2xl">
          📋
        </div>
        <div>
          <p className="text-sm font-semibold text-ink mb-1">
            {error.startsWith("No open") ? "Every job's deadline has passed" : "No jobs loaded yet"}
          </p>
          <p className="text-sm text-muted max-w-md">
            New jobs are added automatically every few days. Check back soon, or load sample data to try the matching engine.
          </p>
        </div>

        <div className="flex flex-col sm:flex-row gap-3">
          {/* Samples only load into an empty database, so hide this when jobs exist but have closed. */}
          {!error.startsWith("No open") && (
            <button
              type="button"
              onClick={handleSeed}
              disabled={seeding}
              className="text-sm px-5 py-2.5 rounded-card border border-line
                         text-muted hover:text-ink hover:border-ink
                         transition-colors disabled:opacity-50"
            >
              {seeding ? "Loading..." : "Load sample jobs"}
            </button>
          )}
        </div>
      </div>
    );
  }

  // ── Error state ──
  if (error) {
    return (
      <div className="border border-coral/30 bg-coral/5 rounded-card p-6 text-center animate-fade-in">
        <p className="text-sm text-coral mb-2">{error}</p>
        <button
          type="button"
          onClick={load}
          className="text-xs text-muted hover:text-ink underline underline-offset-4"
        >
          Try again
        </button>
      </div>
    );
  }

  // ── Empty matches (no filters to blame) ──
  if (matches.length === 0 && activeCount(filters) === 0) {
    return (
      <div className="text-center py-16 animate-fade-in">
        <div className="w-14 h-14 mx-auto mb-4 rounded-2xl bg-surface2 flex items-center justify-center text-2xl">
          🔍
        </div>
        <p className="text-sm font-semibold text-ink mb-1">No matches found</p>
        <p className="text-sm text-muted max-w-sm mx-auto">
          Try updating your profile with more skills and experience to improve matching.
        </p>
      </div>
    );
  }

  // ── Matches list ──
  const shortlistedCount = Object.values(shortlistMap).filter(
    (s) => s === "shortlisted"
  ).length;

  return (
    <div className="animate-fade-in">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5">
        <div>
          <h2 className="text-base font-semibold text-ink">Your Top Matches</h2>
          <p className="text-xs text-muted mt-0.5">
            {matches.length} job{matches.length === 1 ? "" : "s"} ranked by
            compatibility
            {shortlistedCount > 0 && (
              <span className="text-amber ml-1">
                · {shortlistedCount} shortlisted
              </span>
            )}
          </p>
        </div>

        <div className="flex items-center gap-2 self-start">
        <ViewToggle view={view} onChange={setView} />
        </div>
      </div>

      <FilterBar value={filters} onChange={changeFilters} withScore onSave={handleSaveFilters} saveState={saveState} />

      {matches.length === 0 ? (
        <div className="text-center py-12 animate-fade-in">
          <p className="text-sm font-semibold text-ink mb-1">No matches for these filters</p>
          <p className="text-sm text-muted">Loosen a filter or clear them to see every match.</p>
        </div>
      ) : view === "list" ? (
        <JobList>
          {matches.map((match) => (
            <JobRow key={match.job.id} job={match.job} score={match.overall_score}>
              <JobCard
                flat
                match={match}
                onShortlist={handleShortlist}
                shortlistStatus={shortlistMap[match.job.id]}
                onTailor={onTailor}
              />
            </JobRow>
          ))}
        </JobList>
      ) : (
        <div className="flex flex-col gap-4 stagger-children">
          {matches.map((match) => (
            <JobCard
              key={match.job.id}
              match={match}
              onShortlist={handleShortlist}
              shortlistStatus={shortlistMap[match.job.id]}
              onTailor={onTailor}
            />
          ))}
        </div>
      )}
    </div>
  );
}


