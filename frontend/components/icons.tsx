/** The Security Valley mark: a padlock whose body is two V's, graphite and ember, around a keyhole. */
export function Mark({ className = "mark" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 560 470" aria-hidden="true">
      <defs>
        <linearGradient id="sv-steel" x1="0" y1="0" x2=".35" y2="1">
          <stop offset="0" stopColor="#a7a9b0" /><stop offset=".45" stopColor="#6b6d74" /><stop offset="1" stopColor="#2f3035" />
        </linearGradient>
        <linearGradient id="sv-arc" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#8e9097" /><stop offset="1" stopColor="#36373c" />
        </linearGradient>
        <linearGradient id="sv-ember" x1="1" y1="0" x2=".1" y2="1">
          <stop offset="0" stopColor="#ffb21a" /><stop offset=".5" stopColor="#ff7a0a" /><stop offset="1" stopColor="#ff4a00" />
        </linearGradient>
      </defs>
      <g stroke="#101012" strokeWidth="10" strokeLinejoin="round">
        <path fill="url(#sv-arc)" d="M120 187V167A155 155 0 0 1 430 167V187H373V167A98 98 0 0 0 177 167V187Z" />
        <path fill="url(#sv-steel)" d="M10 203H85L186 357 113 203H205L272 335 178 462Z" />
        <path fill="url(#sv-ember)" d="M540 203H465L364 357 437 203H345L278 335 372 462Z" />
        <path fill="url(#sv-ember)" d="M275 196a22 22 0 0 1 11 41l7 53h-36l7-53a22 22 0 0 1 11-41Z" />
      </g>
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
