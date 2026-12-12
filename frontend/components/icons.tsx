export function Mark() {
  return (
    <svg viewBox="4 3 63 68" aria-hidden="true">
      <path d="M32.2 6 63.5 23.2V57.5L46 68V34L14.9 16.5ZM26.5 29.7V45.6L40.3 53.4 21.7 64.7 7.5 56.8V41.2Z" />
    </svg>
  );
}

/** Chevron in a round badge, used by links */
export function Dot() {
  return (
    <span className="dot">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="m9 18 6-6-6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

export function Layers() {
  return (
    <svg className="layers" viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 33 60 46 32 60 4 46Z" />
      <path d="M32 26 60 39 32 53 4 39Z" />
      <path className="hot" d="M32 17 60 30 32 44 4 30Z" />
      <path d="M32 5 60 19 32 33 4 19Z" />
      <path className="tick" d="m23 16 9 8 9-8" />
    </svg>
  );
}
