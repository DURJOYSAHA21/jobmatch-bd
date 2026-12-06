// The AGPL-3.0 asks a network service to offer its source code to its users,
// so every screen links to it.
const SOURCE_URL = import.meta.env.VITE_SOURCE_URL || "";

export default function SourceFooter() {
  if (!SOURCE_URL) return null;
  return (
    <footer className="border-t border-line px-6 py-4 text-center text-xs text-muted print:hidden">
      <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer" className="hover:text-ink underline">
        Source code (AGPL-3.0)
      </a>
    </footer>
  );
}
