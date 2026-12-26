// One set, drawn on a 24px grid with the same line, so icons look alike everywhere.
const PATHS = {
  alert: "M12 8v5m0 3.5v.01M12 3 2.8 19.5h18.4L12 3Z",
  cart: "M3 4h2.2l2.3 11h10.2L20 7.5H6M9 19.5v.01m7-.01v.01",
  chat: "M4 5h16v11H10l-4.5 3.5V16H4V5Z",
  check: "m5 12.5 4.5 4.5L19 7.5",
  chili: "M7 8c-.5 6 3 11 13 11-6-2-8-5.5-8-11a2.5 2.5 0 0 0-5 0Zm2.5-2.5C9.5 4 10.5 3 12 3",
  clock: "M12 7.5V12l3 2m6-2a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z",
  chevron: "m9 6 6 6-6 6",
  group:
    "M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Zm-6 8c.5-3.5 2.8-5.5 6-5.5s5.5 2 6 5.5M16 5a3.5 3.5 0 0 1 0 6.5m2 3c1.7.8 2.7 2.5 3 5",
  close: "m6 6 12 12M18 6 6 18",
  copy: "M9 9h11v11H9V9Zm-3 6H4V4h11v2",
  list: "M8 7h12M8 12h12M8 17h12M4 7v.01M4 12v.01M4 17v.01",
  menu: "M4 7h16M4 12h16M4 17h16",
  keyboard: "M3 6h18v12H3V6Zm4 4v.01M10.5 10v.01M14 10v.01M17.5 10v.01M8 14h8",
  mic: "M12 14.5a3 3 0 0 0 3-3v-5a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3Zm-6-3a6 6 0 0 0 12 0M12 17.5V21",
  micOff:
    "M9 9v2.5a3 3 0 0 0 4.5 2.6M15 11V6.5a3 3 0 0 0-5.7-1.3M6 11.5a6 6 0 0 0 9.3 5M18 11.5c0 .8-.2 1.6-.5 2.3M12 17.5V21M4 4l16 16",
  minus: "M6 12h12",
  plus: "M12 6v12M6 12h12",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13Zm5-2 4.5 4.5",
  settings: "M4 7h9m4 0h3M4 17h3m4 0h9M15 5v4M9 15v4",
  shield: "M12 3.5 5 6v5.5c0 4.3 2.8 7.3 7 9 4.2-1.7 7-4.7 7-9V6l-7-2.5Z",
  signOut: "M10 4H5v16h5m4-12 4 4-4 4m4-4H9",
  stop: "M7 7h10v10H7V7Z",
  star: "m12 4 2.4 5.2 5.6.7-4.2 3.9 1.1 5.6L12 16.6l-4.9 2.8 1.1-5.6L4 9.9l5.6-.7L12 4Z",
  trash: "M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10.5 11v5m3-5v5",
} as const;

export type IconName = keyof typeof PATHS;

/** Always decorative: the text next to it, or the button's label, says what it means. */
export function Icon({ name, className = "size-4" }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`shrink-0 ${className}`}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
