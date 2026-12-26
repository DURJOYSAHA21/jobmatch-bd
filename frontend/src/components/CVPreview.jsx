import { linkTarget } from "../cvlinks";

// An email or address ("github.com/asha") as a link showing the same words, like the PDF.
function Linked({ text }) {
  const href = linkTarget(text);
  return href ? <a href={href} target="_blank" rel="noreferrer noopener">{text}</a> : text;
}

// One line of an entry's text; "Live Demo: app.example.com" keeps its label and links the address.
function TextLine({ line }) {
  const m = line.match(/^([^:]{1,40}):\s+(\S+)$/);
  if (m && linkTarget(m[2])) return <>{m[1]}: <Linked text={m[2]} /></>;
  return <Linked text={line} />;
}

// The CV as it prints: one column, real headings, plain text (ATS-friendly).
// Only `.cv-print` is printed (index.css), so "Save as PDF" gives just the CV.
export default function CVPreview({ data, template = "classic" }) {
  const { header = {}, sections = [] } = data || {};
  const contact = [header.email, header.phone, header.location, ...(header.links || [])].filter(Boolean);

  return (
    <article className={`cv-print cv-sheet cv-${template}`} aria-label="CV preview">
      <header className="cv-head">
        <h1>{header.name || "Your name"}</h1>
        {header.headline && <p className="cv-headline">{header.headline}</p>}
        {contact.length > 0 && (
          <p className="cv-contact">
            {contact.map((c, i) => (
              <span key={i}>
                {i > 0 && "  ·  "}
                <Linked text={c} />
              </span>
            ))}
          </p>
        )}
      </header>

      {sections
        .filter((s) => s.visible)
        .map((section) => (
          <section key={section.id} className="cv-section">
            <h2>{section.heading}</h2>
            {section.items.map((item, i) => (
              <Entry key={i} type={section.type} item={item} />
            ))}
          </section>
        ))}
    </article>
  );
}

function Entry({ type, item }) {
  if (type === "summary") return item.text ? <p className="cv-text">{item.text}</p> : null;
  if (type === "skills" || type === "languages") {
    if (!item.title && !item.text) return null;
    return (
      <p className="cv-text">
        {item.title && <strong>{item.title}: </strong>}
        {item.text}
      </p>
    );
  }
  const dates = [item.start, item.end].filter(Boolean).join(" – ");
  const where = [item.org, item.location].filter(Boolean).join(", ");
  if (!item.title && !where && !item.text && !(item.bullets || []).some(Boolean)) return null;
  return (
    <div className="cv-entry">
      <div className="cv-entry-head">
        <span>
          {item.title && <strong>{item.title}</strong>}
          {item.title && where && " — "}
          {where}
        </span>
        {dates && <span className="cv-dates">{dates}</span>}
      </div>
      {item.text && (
        <p className="cv-text">
          {item.text.split("\n").map((line, i) => (
            <span key={i}>
              {i > 0 && <br />}
              <TextLine line={line} />
            </span>
          ))}
        </p>
      )}
      {(item.bullets || []).some(Boolean) && (
        <ul>
          {item.bullets.filter(Boolean).map((b, i) => (
            <li key={i}>{b}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
