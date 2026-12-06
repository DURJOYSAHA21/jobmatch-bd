import { useEffect, useState } from "react";

import { api } from "../api";
import { activeCount, savedFilters } from "../filters";
import { attribution, sourceName } from "../jobmeta";
import FilterBar from "./FilterBar";
import { CompanyAvatar, JobFacts } from "./JobBits";
import { APPLIED_STAGES } from "./JobCard";
import JobRow, { JobList } from "./JobRow";
import ViewToggle, { useJobView } from "./ViewToggle";

export default function BrowseJobs({ profile, onTailor }) {
  const profileId = profile?.id;
  // Starts from the saved filters, minus the free-text search.
  const [filters, setFilters] = useState(() => ({ ...savedFilters(profile), q: "" }));
  const [jobs, setJobs] = useState(null);
  const [error, setError] = useState(null);
  const [shortlistMap, setShortlistMap] = useState({});
  const [view, setView] = useJobView();

  useEffect(() => {
    profileId &&
      api
        .getShortlist(profileId)
        .then((entries) => setShortlistMap(Object.fromEntries(entries.map((e) => [e.job.id, e.status]))))
        .catch(() => {});
  }, [profileId]);

  useEffect(() => {
    let current = true;
    setError(null);
    api
      .getAllJobs(filters)
      .then((data) => current && setJobs(data))
      .catch((err) => current && setError(err.message));
    return () => {
      current = false; // a slower, older request must not overwrite a newer one
    };
  }, [filters]);

  const setStatus = async (jobId, next) => {
    if (!profileId) return;
    const before = shortlistMap[jobId];
    setShortlistMap((m) => ({ ...m, [jobId]: next }));
    try {
      await api.shortlistJob(profileId, jobId, next);
    } catch {
      setShortlistMap((m) => ({ ...m, [jobId]: before }));
    }
  };
  const toggleShortlist = (jobId) =>
    setStatus(jobId, shortlistMap[jobId] === "shortlisted" ? "not_interested" : "shortlisted");

  if (error) {
    return (
      <div className="border border-coral/30 bg-coral/5 rounded-card p-6 text-center animate-fade-in">
        <p className="text-sm text-coral">{error}</p>
      </div>
    );
  }

  if (jobs === null) {
    return (
      <div className="flex flex-col items-center py-16 animate-fade-in">
        <div className="w-10 h-10 mb-4 border-2 border-line border-t-amber rounded-full animate-spin-slow"></div>
        <p className="text-sm text-muted">Loading all jobs...</p>
      </div>
    );
  }

  const filtering = activeCount({ ...filters, min_score: "" }) > 0;
  const details = (job) => (
    <JobDetails
      job={job}
      status={shortlistMap[job.id]}
      onShortlist={profileId ? () => toggleShortlist(job.id) : null}
      onApplied={profileId ? () => setStatus(job.id, "applied") : null}
      onTailor={onTailor}
    />
  );

  return (
    <div className="animate-fade-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <h2 className="text-base font-semibold text-ink">All Jobs</h2>
          <p className="text-xs text-muted mt-0.5">
            {jobs.length} open job{jobs.length === 1 ? "" : "s"}
            {filtering && <span className="text-amber"> · filtered</span>}
          </p>
        </div>
        <div className="self-start">
          <ViewToggle view={view} onChange={setView} />
        </div>
      </div>

      <FilterBar value={filters} onChange={setFilters} withSearch />

      {jobs.length === 0 && (
        <div className="text-center py-12 animate-fade-in">
          <div className="w-14 h-14 mx-auto mb-4 rounded-2xl bg-surface2 flex items-center justify-center text-2xl">
            🔍
          </div>
          <p className="text-sm font-semibold text-ink mb-1">
            {filtering ? "No jobs match your search" : "No open jobs right now"}
          </p>
          <p className="text-sm text-muted">
            {filtering
              ? "Try different keywords or loosen a filter."
              : 'Click "Fetch more jobs" on the Matches tab to load real jobs.'}
          </p>
        </div>
      )}

      {jobs.length > 0 &&
        (view === "list" ? (
          <JobList>
            {jobs.map((job) => (
              <JobRow key={job.id} job={job}>
                {details(job)}
              </JobRow>
            ))}
          </JobList>
        ) : (
          <div className="flex flex-col gap-3 stagger-children">
            {jobs.map((job) => (
              <div
                key={job.id}
                className="bg-surface border border-line rounded-[14px] p-4 sm:p-5 flex flex-col gap-3 shadow-sm shadow-ink/5 hover:border-muted/40 transition-colors animate-slide-up"
              >
                <div className="flex items-start gap-3">
                  <CompanyAvatar company={job.company} />
                  <div className="min-w-0 flex-1">
                    <h3 className="text-[15px] font-semibold text-ink leading-snug">{job.title}</h3>
                    <p className="text-sm text-muted mt-0.5 truncate">{job.company}</p>
                  </div>
                </div>
                {details(job)}
              </div>
            ))}
          </div>
        ))}
    </div>
  );
}

// Facts, a short description and the actions; shared by the card and the list row.
function JobDetails({ job, status, onShortlist, onApplied, onTailor }) {
  const applyUrl = job.apply_url || job.source_url;
  const site = sourceName(applyUrl);
  const via = attribution(job);
  return (
    <div className="flex flex-col gap-3">
      <JobFacts job={job} />
      {job.description && <p className="text-xs text-muted leading-relaxed line-clamp-2">{job.description}</p>}
      <div className="flex flex-wrap items-center gap-2">
        {applyUrl && (
          <a
            href={applyUrl}
            target="_blank"
            rel="noreferrer"
            className="text-xs font-semibold px-3.5 py-1.5 rounded-card bg-amber text-base hover:bg-amber-dim transition-colors"
          >
            Apply{site ? ` on ${site}` : ""} ↗
          </a>
        )}
        {via && (
          // A followed link that sends the referrer: Remote OK's terms ask for both.
          <a href={via.url} target="_blank" rel="noopener" className="text-xs text-muted underline underline-offset-4 hover:text-ink">
            via {via.name}
          </a>
        )}
        {APPLIED_STAGES[status] ? (
          <span className="text-xs font-medium px-3 py-1.5 rounded-card bg-teal/10 text-teal">
            ✓ {APPLIED_STAGES[status]} · see Applications
          </span>
        ) : (
          <>
            {onApplied && (
              <button
                type="button"
                onClick={onApplied}
                className="text-xs font-medium px-3 py-1.5 rounded-card border border-line text-muted hover:text-ink hover:border-ink transition-colors"
              >
                ✓ Mark as applied
              </button>
            )}
            {onShortlist && (
              <button
                type="button"
                onClick={onShortlist}
                aria-pressed={status === "shortlisted"}
                className={`text-xs font-medium px-3 py-1.5 rounded-card border transition-colors ${
                  status === "shortlisted"
                    ? "border-amber/50 text-amber bg-amber/10"
                    : "border-line text-muted hover:text-ink hover:border-ink"
                }`}
              >
                {status === "shortlisted" ? "⭐ Shortlisted" : "☆ Shortlist"}
              </button>
            )}
          </>
        )}
        {onTailor && job.description && (
          <button
            type="button"
            onClick={() => onTailor(job)}
            className="text-xs font-medium px-3 py-1.5 rounded-card border border-line text-muted hover:text-ink hover:border-ink transition-colors"
          >
            ✎ Tailor my CV
          </button>
        )}
      </div>
    </div>
  );
}
