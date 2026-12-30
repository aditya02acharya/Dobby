import { Link, useMatches, useNavigate, useRouterState } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEffect, useRef } from "react";
import type { Person } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { TextButton } from "@/components/Button";
import { Popover } from "@/components/Popover";
import { useConnection } from "@/events/EventsProvider";
import { PersonMenu } from "./PersonMenu";
import styles from "./Shell.module.css";
import { useNewJobKeyChoice } from "./shortcut";
import { usePageTitle, useWaitingCount } from "./title";

const PLACES = [
  { to: "/", label: "Desk" },
  { to: "/archive", label: "Past jobs" },
  { to: "/standing", label: "Standing work" },
  { to: "/learning", label: "Learning" },
  { to: "/setup", label: "Setup" },
] as const;

/** What stays round every page: the top line, notices about the whole of Dobby, and the main region. */
export function Shell({ person, children }: { person: Person | null; children: ReactNode }) {
  const desk = useDesk();
  const fillsWindow = useMatches({ select: (matches) => matches.some((match) => match.staticData.fillsWindow) });
  const main = useRef<HTMLElement>(null);
  useWaitingCount(desk.data?.attention.length ?? 0);
  useFocusOnArrival(main);
  const mayStart = person?.role !== "viewer";
  useNewJobKey(useNewJobKeyChoice() && mayStart);

  return (
    <div className={styles.shell} data-fills-window={fillsWindow || undefined}>
      <a className={styles.skip} href="#main">
        Skip to the main content
      </a>
      <header className={styles.top}>
        <Link to="/" className={styles.name}>
          Dobby
        </Link>
        <nav className={`${styles.places} wide-only`} aria-label="Main">
          <Places />
        </nav>
        <div className={styles.side}>
          {mayStart && (
            <Link to="/new" className={styles.new}>
              New job
            </Link>
          )}
          <span className="wide-only">
            <PersonMenu person={person} />
          </span>
          <span className="phone-only">
            <Popover trigger={<TextButton className={styles.menu}>Menu</TextButton>} title="Go to" hideTitle align="end">
              {(close) => (
                <>
                  <nav className={styles.phonePlaces} aria-label="Main">
                    <Places onGo={close} />
                  </nav>
                  <PersonMenu person={person} inline />
                </>
              )}
            </Popover>
          </span>
        </div>
      </header>
      <Notices demo={desk.data?.demo ?? false} />
      <main id="main" ref={main} tabIndex={-1} className={styles.main}>
        {children}
      </main>
    </div>
  );
}

function Places({ onGo }: { onGo?: () => void }) {
  return PLACES.map(({ to, label }) => (
    <Link key={to} to={to} {...(onGo && { onClick: onGo })} activeOptions={{ exact: to === "/", includeSearch: false }}>
      {label}
    </Link>
  ));
}

/** True of every page, so it is said once, under the top line. */
function Notices({ demo }: { demo: boolean }) {
  const connection = useConnection();
  return (
    <div role="status" className={styles.notices}>
      {connection === "lost" && (
        <p className={styles.notice}>
          <strong>Connection lost.</strong> What you see may be out of date. Work goes on without this page, and it will
          catch up by itself.
        </p>
      )}
      {demo && (
        <p className={styles.demo}>
          <strong>Demonstration.</strong> The answers come from a script, not from a model.{" "}
          <Link to="/setup" search={{ part: "gateways" }}>
            Connect a model
          </Link>
        </p>
      )}
    </div>
  );
}

/** Moves the keyboard to the new page and lets a screen reader say its name. */
function useFocusOnArrival(main: React.RefObject<HTMLElement | null>): void {
  const path = useRouterState({ select: (state) => state.location.pathname });
  const title = usePageTitle();
  const arrivedAt = useRef(path);
  useEffect(() => {
    main.current?.setAttribute("aria-label", title);
  }, [main, title]);
  useEffect(() => {
    if (arrivedAt.current === path) return;
    arrivedAt.current = path;
    main.current?.focus({ preventScroll: true });
  }, [main, path]);
}

/** `N` starts a new job from anywhere, unless the person is typing. */
function useNewJobKey(works: boolean): void {
  const navigate = useNavigate();
  useEffect(() => {
    if (!works) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "n" || event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
      if (event.target instanceof Element && event.target.closest("input, select, textarea, [contenteditable], [role='dialog']")) return;
      event.preventDefault();
      // A page with a blank brief on it marks its first line, which is nearer than another page.
      const line = document.querySelector<HTMLElement>("[data-new-job-line]");
      if (line) line.focus();
      else void navigate({ to: "/new" });
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [navigate, works]);
}
