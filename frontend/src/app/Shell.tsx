import { Link, useMatches, useNavigate, useRouterState } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEffect, useRef } from "react";
import type { Desk, Person } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { TextButton } from "@/components/Button";
import { Popover } from "@/components/Popover";
import { When } from "@/components/When";
import { useConnection } from "@/events/EventsProvider";
import { PersonMenu } from "./PersonMenu";
import styles from "./Shell.module.css";
import type { SetupSearch } from "./search";
import { useNewJobKeyChoice } from "./shortcut";
import { usePageTitle, useWaitingCount } from "./title";

const PLACES = [
  { to: "/", label: "Desk" },
  { to: "/archive", label: "Past jobs" },
  { to: "/standing", label: "Standing work" },
  { to: "/setup", label: "Setup" },
] as const;

/** Where the blank sheet is in view already. */
const HAS_SHEET = new Set(["/", "/new"]);

/** What stays round every page: the top line, notices about the whole of Dobby, and the main region. */
export function Shell({ person, children }: { person: Person | null; children: ReactNode }) {
  const desk = useDesk();
  const fillsWindow = useMatches({ select: (matches) => matches.some((match) => match.staticData.fillsWindow) });
  const path = useRouterState({ select: (state) => state.location.pathname });
  const main = useRef<HTMLElement>(null);
  useWaitingCount(desk.data?.attention.length ?? 0);
  useFocusOnArrival(main, path);
  const mayStart = person?.role !== "viewer";
  // Before the first model there is nothing anywhere else, and every other place leads back.
  const ready = desk.data?.ready ?? true;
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
          <Places ready={ready} />
        </nav>
        <div className={styles.side}>
          {mayStart && ready && !HAS_SHEET.has(path) && (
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
                    <Places ready={ready} onGo={close} />
                  </nav>
                  <PersonMenu person={person} inline />
                </>
              )}
            </Popover>
          </span>
        </div>
      </header>
      <Notices desk={desk.data} mayAnswer={mayStart} />
      <main id="main" ref={main} tabIndex={-1} className={styles.main}>
        {children}
      </main>
    </div>
  );
}

function Places({ ready, onGo }: { ready: boolean; onGo?: () => void }) {
  return PLACES.filter(({ to }) => ready || to === "/setup").map(({ to, label }) => (
    <Link key={to} to={to} {...(onGo && { onClick: onGo })} activeOptions={{ exact: to === "/", includeSearch: false }}>
      {label}
    </Link>
  ));
}

/** True of every page, so it is said once, under the top line. */
function Notices({ desk, mayAnswer }: { desk: Desk | undefined; mayAnswer: boolean }) {
  const connection = useConnection();
  const onHealth = useRouterState({ select: ({ location }) => location.pathname === "/setup" && (location.search as SetupSearch).part === "system" });
  return (
    <div role="status" className={styles.notices}>
      {connection === "lost" && (
        <p className={styles.notice}>
          <strong>Connection lost.</strong> What you see may be out of date. Work goes on without this page, and it will
          catch up by itself.
        </p>
      )}
      {desk?.stopped_since && (
        <p className={styles.stopped}>
          <strong>
            Dobby stopped working <When at={desk.stopped_since} as="afterVerb" />.
          </strong>{" "}
          Nothing is lost. {mayAnswer ? "You can still answer, but no job goes on until it is back." : "No job goes on until it is back."}{" "}
          {!onHealth && (
            <Link to="/setup" search={{ part: "system" }}>
              See what is wrong
            </Link>
          )}
        </p>
      )}
      {desk?.demo && (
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
function useFocusOnArrival(main: React.RefObject<HTMLElement | null>, path: string): void {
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
