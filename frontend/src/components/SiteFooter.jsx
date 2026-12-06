// The AGPL-3.0 asks a network service to offer its source code to its users,
// so every screen links to it, next to the privacy policy and terms.
const SOURCE_URL = import.meta.env.VITE_SOURCE_URL || "";

export default function SiteFooter() {
  const link = "hover:text-ink underline underline-offset-4";
  return (
    <footer className="border-t border-line px-6 py-4 text-xs text-muted print:hidden">
      <nav className="flex flex-wrap justify-center gap-x-5 gap-y-2" aria-label="Site">
        <a href="#/privacy" className={link}>
          Privacy
        </a>
        <a href="#/terms" className={link}>
          Terms
        </a>
        {SOURCE_URL && (
          <>
            <a href={`${SOURCE_URL}/blob/main/LICENSE`} target="_blank" rel="noopener noreferrer" className={link}>
              License (AGPL-3.0)
            </a>
            <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer" className={link}>
              Source code
            </a>
          </>
        )}
      </nav>
    </footer>
  );
}
