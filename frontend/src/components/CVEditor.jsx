import { useEffect, useRef, useState } from "react";

import { aiFailedReason } from "../aierrors";
import { api } from "../api";
import {
  addSkill,
  FIELD_LABELS,
  isRawCV,
  moveAt,
  newItem,
  newSection,
  removeAt,
  replaceAt,
  saveBase,
  SECTION_TYPES,
  SPECIAL_LABELS,
} from "../cvedit";
import { linksWithoutAddress } from "../cvlinks";
import { decideChange } from "../cvreview";
import CVPreview from "./CVPreview";
import ReviewPanel from "./ReviewPanel";
import TailorPanel, { TailorResult } from "./TailorPanel";

const input =
  "w-full bg-surface2 border border-line rounded-card px-2.5 py-1.5 text-sm text-ink " +
  "placeholder:text-muted/60 focus:outline-none focus:border-amber";
const smallBtn =
  "text-xs px-2 py-1 rounded-card border border-line text-muted hover:text-ink hover:border-ink " +
  "disabled:opacity-30 disabled:hover:border-line";
const primary =
  "bg-amber text-base font-semibold text-sm px-4 py-2 rounded-card hover:bg-amber-dim transition-colors disabled:opacity-60";

const IMPORT_NOTES = {
  rules: "We sorted your CV into sections. Check each part against your file, then save.",
  no_ai: "We put the text of your file in one section. Split it into the sections you want, then save.",
  no_consent: "AI wasn't used, so the text of your file is in one section. Split it up, then save.",
  quota: "You've used today's AI imports, so the text is in one section. Split it up, then save.",
  ai_failed: "The AI couldn't read this file just now, so the text is in one section. Split it up, then save.",
  "": "AI sorted your CV into sections. Check every part against your file before saving: AI can make mistakes.",
};

/** The CV tab: create (import or blank), then edit with a live preview and autosave; tailor copies for jobs. */
export default function CVEditor({ profile, onProfileChange, tailorJob = null, onClearTailorJob = () => {} }) {
  const [loading, setLoading] = useState(true);
  const [doc, setDoc] = useState(null); // the saved base CV
  const [docs, setDocs] = useState([]); // summaries: the base and the tailored copies
  const [current, setCurrent] = useState(null); // the document in the editor (full)
  const [result, setResult] = useState(null); // the last tailoring, shown above its document
  const [draft, setDraft] = useState(null); // { data, note } before the first save
  const [askConsent, setAskConsent] = useState(null); // the file waiting for an answer
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [generation, setGeneration] = useState(0); // remounts the editor when the base CV is replaced
  const fileRef = useRef(null);

  useEffect(() => {
    api
      .listCVs(profile.id)
      .then(async (docs) => {
        setDocs(docs);
        const base = docs.find((d) => d.kind === "base");
        if (base) {
          const full = await api.getCV(profile.id, base.id);
          setDoc(full);
          setCurrent(full);
        }
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [profile.id]);

  const refreshProfile = async () => onProfileChange(await api.getProfile(profile.id));

  // Always load from the server: the editor kept its own copy while it was open.
  const pick = async (id) => {
    setError(null);
    try {
      const full = await api.getCV(profile.id, id);
      if (full.kind === "base") setDoc(full);
      setCurrent(full);
    } catch (err) {
      setError(err.message);
    }
  };

  // A job picked on another tab ("Tailor my CV") is tailored from the base CV.
  useEffect(() => {
    if (tailorJob && doc && current?.kind !== "base") pick(doc.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tailorJob]);

  const tailored = async (res) => {
    setResult(res);
    onClearTailorJob();
    setDocs(await api.listCVs(profile.id));
    setDoc(await api.getCV(profile.id, doc.id));
    setCurrent(res.document);
  };

  const removeCurrent = async () => {
    if (!window.confirm(`Delete "${current.title}"? This can't be undone.`)) return;
    try {
      await api.deleteCVDocument(profile.id, current.id);
      setDocs(docs.filter((d) => d.id !== current.id));
      setCurrent(doc);
      setResult(null);
    } catch (err) {
      setError(err.message);
    }
  };

  // `declined`: the user just said no to AI, so don't ask again for this file.
  const runImport = async (file, declined = false) => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.importCV(profile.id, file);
      // The page's profile can be older than the server's AI key: ask now instead of silently skipping AI.
      if (result.reason === "no_consent" && !declined) {
        setAskConsent(file);
        return;
      }
      const note =
        result.reason === "ai_failed"
          ? `${aiFailedReason(result.ai_error)} The text of your file is in one section. Split it up, then save.`
          : (IMPORT_NOTES[result.reason] ?? IMPORT_NOTES.no_ai);
      setDraft({ data: result.data, note: doc ? `${note} Saving replaces your current CV.` : note });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const splitSaved = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.splitCV(profile.id);
      setDraft({
        data: result.data,
        note: "We sorted your CV's text into sections. Check each part, then save: saving replaces your current CV.",
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const pickFile = (e) => {
    const file = e.target.files?.[0];
    if (fileRef.current) fileRef.current.value = "";
    if (!file) return;
    runImport(file); // asks for AI consent only if the rules couldn't sort the file (reason "no_consent")
  };

  const answerConsent = async (agree) => {
    const file = askConsent;
    setAskConsent(null);
    if (agree) {
      try {
        await api.giveAIConsent(profile.id);
        await refreshProfile();
      } catch (err) {
        setError(err.message);
        return;
      }
    }
    runImport(file, !agree);
  };

  const startBlank = async () => {
    setBusy(true);
    try {
      setDraft({ data: await api.blankCV(profile.id), note: "Fill in each section, then save." });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const saveDraft = async () => {
    setBusy(true);
    setError(null);
    try {
      const saved = await saveBase(doc, draft.data, {
        create: (body) => api.createCV(profile.id, body),
        update: (id, body) => api.updateCV(profile.id, id, body),
      });
      const full = await api.getCV(profile.id, saved.id ?? doc.id);
      setDoc(full);
      setCurrent(full);
      setDocs(await api.listCVs(profile.id)); // keeps the tailored copies
      setGeneration((g) => g + 1);
      setDraft(null);
      await refreshProfile();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <p className="text-sm text-muted">Loading your CV…</p>;

  if (askConsent) {
    return (
      <div className="max-w-lg bg-surface border border-line rounded-card p-5 flex flex-col gap-3">
        <h2 className="text-base font-semibold text-ink">Use AI to sort your CV into sections?</h2>
        <p className="text-sm text-muted leading-relaxed">
          If you agree, the text of your CV is sent to our AI provider (Groq) to turn it into sections. Groq doesn't
          keep it or train on it. We ask only once. Without AI, you get the text in one section to split by hand.
        </p>
        <div className="flex flex-wrap gap-3">
          <button type="button" className={primary} onClick={() => answerConsent(true)}>
            I agree, use AI
          </button>
          <button type="button" className={smallBtn} onClick={() => answerConsent(false)}>
            No AI, just the text
          </button>
        </div>
      </div>
    );
  }

  if (!doc && !draft) {
    return (
      <div className="max-w-lg flex flex-col gap-4">
        <div>
          <h2 className="text-lg font-semibold text-ink">Build your CV</h2>
          <p className="text-sm text-muted mt-1">
            Your CV is used for your job matches, and you can print it or save it as a PDF.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <button type="button" className={primary} disabled={busy} onClick={() => fileRef.current?.click()}>
            {busy ? "Reading your file…" : "Import from PDF or Word"}
          </button>
          <button type="button" className={smallBtn} disabled={busy} onClick={startBlank}>
            Start from a blank template
          </button>
        </div>
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          className="hidden"
          onChange={pickFile}
        />
        {error && <p className="text-sm text-coral">{error}</p>}
      </div>
    );
  }

  if (draft) {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="max-w-2xl flex flex-col gap-1">
            <p className="text-sm text-ink">{draft.note}</p>
            {linksWithoutAddress(draft.data.header).length > 0 && (
              <p className="text-xs text-muted">
                No web address came with {linksWithoutAddress(draft.data.header).join(", ")}: type each one under
                Links, or replace from your PDF, which keeps them.
              </p>
            )}
          </div>
          <div className="flex gap-3">
            <button type="button" className={smallBtn} onClick={() => setDraft(null)}>
              Cancel
            </button>
            <button type="button" className={primary} disabled={busy} onClick={saveDraft}>
              Save CV
            </button>
          </div>
        </div>
        {error && <p className="text-sm text-coral">{error}</p>}
        <EditorLayout data={draft.data} template="classic" onChange={(data) => setDraft({ ...draft, data })} />
      </div>
    );
  }

  const showResult = result && current && result.document.id === current.id;
  return (
    <div className="flex flex-col gap-4">
      {docs.length > 1 && (
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <label className="text-xs text-muted" htmlFor="cv-pick">
            CV
          </label>
          <select
            id="cv-pick"
            value={current.id}
            onChange={(e) => pick(Number(e.target.value))}
            className="bg-surface2 border border-line rounded-card px-2 py-1 text-sm text-ink max-w-xs"
          >
            {docs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.kind === "base" ? "My CV (used for matching)" : d.title}
              </option>
            ))}
          </select>
          {current.kind === "tailored" && (
            <button type="button" className={smallBtn} onClick={removeCurrent}>
              Delete this tailored CV
            </button>
          )}
        </div>
      )}
      {current.kind === "base" && (
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <button type="button" className={smallBtn} disabled={busy} onClick={() => fileRef.current?.click()}>
            {busy ? "Reading your file…" : "Replace from a PDF or Word file"}
          </button>
          <span className="text-xs text-muted">You check the result before it replaces this CV.</span>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="hidden"
            onChange={pickFile}
          />
        </div>
      )}
      {current.kind === "base" && isRawCV(current.data) && (
        <div
          className="flex flex-wrap items-center gap-3 bg-surface border border-amber rounded-card p-3 print:hidden"
          role="status"
        >
          <p className="text-sm text-ink max-w-2xl">
            Your saved CV is still one block of text from an older import. Split it into sections to edit each part
            on its own.
          </p>
          <button type="button" className={primary} disabled={busy} onClick={splitSaved}>
            Split into sections
          </button>
        </div>
      )}
      {error && <p className="text-sm text-coral">{error}</p>}
      {current.kind === "base" && (
        <TailorPanel
          profile={profile}
          job={tailorJob}
          onClearJob={onClearTailorJob}
          onTailored={tailored}
          onProfileChange={onProfileChange}
        />
      )}
      <SavedEditor
        key={`${current.id}:${generation}`}
        profileId={profile.id}
        doc={current}
        onSaved={current.kind === "base" ? refreshProfile : () => {}}
        top={
          showResult
            ? (data, setData) => (
                <TailorResult result={result} base={doc.data} data={data} onAdd={(w) => setData(addSkill(data, w))} />
              )
            : null
        }
      />
    </div>
  );
}

/** Edits the saved CV; saves 1 s after the last change. */
function SavedEditor({ profileId, doc, onSaved, top = null }) {
  const [data, setData] = useState(doc.data);
  const [template, setTemplate] = useState(doc.template);
  const [status, setStatus] = useState("Saved");
  const [review, setReview] = useState(doc.review || []);
  const [note, setNote] = useState("");
  const [deciding, setDeciding] = useState(false); // one decision at a time: each answer is the whole list
  const first = useRef(true);

  useEffect(() => {
    if (first.current) {
      first.current = false;
      return undefined;
    }
    setStatus("Saving…");
    const timer = setTimeout(async () => {
      try {
        await api.updateCV(profileId, doc.id, { data, template });
        setStatus("Saved");
        onSaved();
      } catch (err) {
        setStatus(`Couldn't save: ${err.message}`);
      }
    }, 1000);
    return () => clearTimeout(timer);
    // onSaved is a fresh function each render; saving depends on the CV only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, template, profileId, doc.id]);

  const download = async (format) => {
    setNote("");
    try {
      await api.downloadCVFile(profileId, doc.id, format, `${doc.title || "cv"}.${format}`);
    } catch (err) {
      setNote(`Couldn't make the file: ${err.message}`);
    }
  };

  // Reject puts the original back in the CV here, saves it, and only then records the decision.
  const decideOne = async (change, decision) => {
    const out = await decideChange(data, change, decision, {
      save: (undone) => api.updateCV(profileId, doc.id, { data: undone, template }),
      record: async (d) => (await api.reviewChange(profileId, doc.id, change.id, d)).review,
    });
    if (out.edited) {
      setNote("You edited that line after tailoring, so it wasn't changed back.");
      return false;
    }
    if (out.data) setData(out.data);
    setReview(out.review);
    return true;
  };

  const run = async (work) => {
    if (deciding) return;
    setNote("");
    setDeciding(true);
    try {
      await work();
    } catch (err) {
      setNote(`Couldn't save your choice: ${err.message}`);
    } finally {
      setDeciding(false);
    }
  };

  const decide = (change, decision) => run(() => decideOne(change, decision));
  const acceptAll = () =>
    run(async () => {
      for (const change of review.filter((c) => c.status === "pending")) {
        await decideOne(change, "accepted");
      }
    });

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <div className="flex items-center gap-3">
          <label className="text-xs text-muted" htmlFor="cv-template">
            Template
          </label>
          <select
            id="cv-template"
            value={template}
            onChange={(e) => setTemplate(e.target.value)}
            className="bg-surface2 border border-line rounded-card px-2 py-1 text-sm text-ink"
          >
            <option value="classic">Classic (serif)</option>
            <option value="modern">Modern (sans)</option>
            <option value="compact">Compact (one page)</option>
          </select>
          <span className="text-xs text-muted" role="status" aria-live="polite">
            {status}
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          {/* Downloads use the saved CV, so wait for the autosave. */}
          <button type="button" className={primary} disabled={status !== "Saved"} onClick={() => download("pdf")}>
            Download PDF
          </button>
          <button type="button" className={smallBtn} disabled={status !== "Saved"} onClick={() => download("docx")}>
            Download Word
          </button>
          <button type="button" className={smallBtn} onClick={() => window.print()}>
            Print
          </button>
        </div>
      </div>
      {note && (
        <p className="text-sm text-coral print:hidden" role="alert">
          {note}
        </p>
      )}
      <ReviewPanel review={review} busy={deciding} onDecide={decide} onAcceptAll={acceptAll} />
      {top && top(data, setData)}
      <EditorLayout data={data} template={template} onChange={setData} />
    </div>
  );
}

function EditorLayout({ data, template, onChange }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start print:block">
      <div className="print:hidden">
        <CVForm data={data} onChange={onChange} />
      </div>
      <div className="lg:sticky lg:top-4 overflow-auto border border-line rounded-card bg-white print:border-0 print:overflow-visible">
        <CVPreview data={data} template={template} />
      </div>
    </div>
  );
}

// Same limits as backend/app/cvdoc.py, so a save can't fail on length.
const SHORT = 300;
const LONG = 5000;

function Field({ label, value, onChange, multiline = false, placeholder = "", maxLength = SHORT }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[11px] text-muted">{label}</span>
      {multiline ? (
        <textarea rows={3} value={value} maxLength={maxLength} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} className={input} />
      ) : (
        <input value={value} maxLength={maxLength} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} className={input} />
      )}
    </label>
  );
}

function MoveButtons({ index, count, onMove, onRemove, what }) {
  return (
    <div className="flex gap-1">
      <button type="button" className={smallBtn} disabled={index === 0} onClick={() => onMove(-1)} aria-label={`Move ${what} up`}>
        ↑
      </button>
      <button type="button" className={smallBtn} disabled={index === count - 1} onClick={() => onMove(1)} aria-label={`Move ${what} down`}>
        ↓
      </button>
      <button type="button" className={smallBtn} onClick={onRemove} aria-label={`Delete ${what}`}>
        ✕
      </button>
    </div>
  );
}

function CVForm({ data, onChange }) {
  const [addType, setAddType] = useState("custom");
  const header = data.header;
  const setHeader = (key, value) => onChange({ ...data, header: { ...header, [key]: value } });
  const setSections = (sections) => onChange({ ...data, sections });
  const setSection = (i, section) => setSections(replaceAt(data.sections, i, section));

  return (
    <div className="flex flex-col gap-4">
      <fieldset className="bg-surface border border-line rounded-card p-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
        <legend className="text-sm font-semibold text-ink px-1">About you</legend>
        <Field label="Full name" value={header.name} onChange={(v) => setHeader("name", v)} />
        <Field label="Headline" value={header.headline} placeholder="Junior backend developer" onChange={(v) => setHeader("headline", v)} />
        <Field label="Email" value={header.email} onChange={(v) => setHeader("email", v)} />
        <Field label="Phone" value={header.phone} onChange={(v) => setHeader("phone", v)} />
        <Field label="Location" value={header.location} onChange={(v) => setHeader("location", v)} />
        <Field
          label="Links (one per line)"
          multiline
          value={(header.links || []).join("\n")}
          maxLength={20 * (SHORT + 1)}
          onChange={(v) => setHeader("links", v.split("\n").slice(0, 20).map((l) => l.slice(0, SHORT)))}
        />
      </fieldset>

      {data.sections.map((section, si) => (
        <fieldset key={section.id} className="bg-surface border border-line rounded-card p-4 flex flex-col gap-3">
          <legend className="sr-only">{section.heading}</legend>
          <div className="flex flex-wrap items-end gap-2">
            <div className="flex-1 min-w-[10rem]">
              <Field label={`${SECTION_TYPES[section.type].label} section heading`} value={section.heading} onChange={(v) => setSection(si, { ...section, heading: v })} />
            </div>
            <label className="flex items-center gap-1.5 text-xs text-muted pb-2">
              <input type="checkbox" checked={section.visible} onChange={(e) => setSection(si, { ...section, visible: e.target.checked })} />
              Show
            </label>
            <MoveButtons
              index={si}
              count={data.sections.length}
              what={`section ${section.heading}`}
              onMove={(d) => setSections(moveAt(data.sections, si, d))}
              onRemove={() => setSections(removeAt(data.sections, si))}
            />
          </div>

          {section.items.map((item, ii) => (
            <ItemForm
              key={ii}
              type={section.type}
              item={item}
              index={ii}
              count={section.items.length}
              onChange={(next) => setSection(si, { ...section, items: replaceAt(section.items, ii, next) })}
              onMove={(d) => setSection(si, { ...section, items: moveAt(section.items, ii, d) })}
              onRemove={() => setSection(si, { ...section, items: removeAt(section.items, ii) })}
            />
          ))}
          <button
            type="button"
            className={smallBtn + " self-start"}
            disabled={section.items.length >= 50}
            onClick={() => setSection(si, { ...section, items: [...section.items, newItem()] })}
          >
            + Add entry
          </button>
        </fieldset>
      ))}

      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs text-muted" htmlFor="cv-add-section">
          Add a section
        </label>
        <select
          id="cv-add-section"
          value={addType}
          onChange={(e) => setAddType(e.target.value)}
          className="bg-surface2 border border-line rounded-card px-2 py-1 text-sm text-ink"
        >
          {Object.entries(SECTION_TYPES).map(([type, spec]) => (
            <option key={type} value={type}>
              {spec.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          className={smallBtn}
          disabled={data.sections.length >= 30}
          onClick={() => setSections([...data.sections, newSection(addType)])}
        >
          + Add
        </button>
      </div>
    </div>
  );
}

function ItemForm({ type, item, index, count, onChange, onMove, onRemove }) {
  // The type's fields, plus any other field that has a value (an import may
  // fill one), so everything the preview prints can also be edited.
  const fields = [
    ...SECTION_TYPES[type].fields,
    ...Object.keys(FIELD_LABELS).filter(
      (f) => !SECTION_TYPES[type].fields.includes(f) && (f === "bullets" ? item.bullets?.length : item[f]),
    ),
  ];
  const label = (field) => SPECIAL_LABELS[type]?.[field] ?? FIELD_LABELS[field];
  const set = (key, value) => onChange({ ...item, [key]: value });
  const bullets = item.bullets || [];

  return (
    <div className="border border-line rounded-card p-3 flex flex-col gap-2">
      <div className="flex justify-end">
        <MoveButtons index={index} count={count} what={`entry ${index + 1}`} onMove={onMove} onRemove={onRemove} />
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {fields
          .filter((f) => f !== "bullets" && f !== "text")
          .map((f) => (
            <Field key={f} label={label(f)} value={item[f] || ""} onChange={(v) => set(f, v)} />
          ))}
      </div>
      {fields.includes("text") && (
        <Field label={label("text")} multiline maxLength={LONG} value={item.text || ""} onChange={(v) => set("text", v)} />
      )}
      {fields.includes("bullets") && (
        <div className="flex flex-col gap-2">
          <span className="text-[11px] text-muted">{FIELD_LABELS.bullets}</span>
          {bullets.map((b, bi) => (
            <div key={bi} className="flex gap-2 items-start">
              <input
                value={b}
                maxLength={SHORT}
                aria-label={`Bullet ${bi + 1}`}
                onChange={(e) => set("bullets", replaceAt(bullets, bi, e.target.value))}
                className={input}
              />
              <MoveButtons
                index={bi}
                count={bullets.length}
                what={`bullet ${bi + 1}`}
                onMove={(d) => set("bullets", moveAt(bullets, bi, d))}
                onRemove={() => set("bullets", removeAt(bullets, bi))}
              />
            </div>
          ))}
          <button
            type="button"
            className={smallBtn + " self-start"}
            disabled={bullets.length >= 20}
            onClick={() => set("bullets", [...bullets, ""])}
          >
            + Add bullet
          </button>
        </div>
      )}
    </div>
  );
}
