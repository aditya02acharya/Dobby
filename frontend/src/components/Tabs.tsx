import { Tabs as Base } from "@base-ui/react/tabs";
import type { LinkProps } from "@tanstack/react-router";
import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useLayoutEffect, useRef, useState } from "react";
import { useIsPhone } from "@/lib/useMediaQuery";
import { TextButton } from "./Button";
import { Popover } from "./Popover";
import styles from "./Tabs.module.css";

export interface Tab<T extends string> {
  id: T;
  label: string;
  isWrong?: boolean;
  /** Said after the name: "not begun". */
  state?: string | undefined;
}

export interface TabsProps<T extends string> {
  label: string;
  /** `isWrong` underlines the name as the work underlines a statement that failed a check. */
  tabs: readonly Tab<T>[];
  current: T;
  onChange: (id: T) => void;
  /** Places the bar and the panel, which need not be next to each other. */
  children: (bar: ReactNode, panel: (content: ReactNode, className?: string) => ReactNode) => ReactNode;
}

/** On a phone the line is longer than the screen, and the current one may be off its end. The page itself stays where it is. */
const intoView = (part: HTMLElement | null) => {
  if (part?.parentElement) part.parentElement.scrollLeft = part.offsetLeft - (part.parentElement.clientWidth - part.offsetWidth) / 2;
};

/**
 * Tabs for things of one kind, such as the deliverables of a job. Left and right switch between
 * them.
 */
export function Tabs<T extends string>({ label, tabs, current, onChange, children }: TabsProps<T>) {
  const isPhone = useIsPhone();
  const line = useRef<HTMLDivElement>(null);
  const [isCut, setIsCut] = useState(false);
  useLayoutEffect(() => {
    const list = line.current;
    if (!list) return undefined;
    const isCutOff = (part: Element) => part.scrollWidth > part.clientWidth + 1;
    const measure = () => setIsCut(isCutOff(list) || (tabs.length > 1 && [...list.querySelectorAll("[data-name]")].some(isCutOff)));
    const watching = new ResizeObserver(measure);
    watching.observe(list);
    measure();
    return () => watching.disconnect();
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- another name makes the line longer and not the box
  }, [tabs.length]);
  const bar = (
    <>
      <Base.List ref={line} className={styles.line} aria-label={label} activateOnFocus>
        {tabs.map((tab) => (
          <Base.Tab key={tab.id} value={tab.id} ref={tab.id === current ? intoView : undefined} className={styles.tab}>
            <Name tab={tab} />
          </Base.Tab>
        ))}
      </Base.List>
      {/* A finger moves the line. A mouse cannot, and nothing else says that there are more. */}
      {isCut && !isPhone && (
        <Popover trigger={<TextButton className={styles.all}>{`All ${tabs.length} ${label.toLowerCase()}`}</TextButton>} title={label} align="end">
          {(close) => (
            <ul className={styles.names}>
              {tabs.map((tab) => (
                <li key={tab.id}>
                  <TextButton
                    aria-current={tab.id === current || undefined}
                    onClick={() => {
                      onChange(tab.id);
                      close();
                    }}
                  >
                    <Name tab={tab} />
                  </TextButton>
                </li>
              ))}
            </ul>
          )}
        </Popover>
      )}
    </>
  );
  const panel = (content: ReactNode, className?: string) => (
    <Base.Panel value={current} className={className}>
      {content}
    </Base.Panel>
  );
  return (
    <Base.Root value={current} onValueChange={(value) => onChange(value as T)} render={<TabsRoot />}>
      {children(bar, panel)}
    </Base.Root>
  );
}

function Name({ tab: { label, isWrong, state } }: { tab: Tab<string> }) {
  return (
    <>
      <span className={`${styles.name} ${isWrong ? styles.wrong : ""}`} data-name dir="auto">
        {label}
      </span>
      {isWrong && <span className="visually-hidden">, something in it is wrong</span>}
      {state && <span className={styles.state} data-tab-state>{state}</span>}
    </>
  );
}

/** Adds no box of its own, so the bar and the panel can be placed in a grid outside it. */
function TabsRoot({ children, ...rest }: { children?: ReactNode }) {
  return (
    <div {...rest} className={styles.root}>
      {children}
    </div>
  );
}

export interface PartNavProps {
  label: string;
  parts: readonly { label: string; link: LinkProps; current: boolean }[];
}

/** The parts of a page that has several, such as Setup. Each has an address of its own. */
function PartNav({ label, parts }: PartNavProps) {
  return (
    <nav className={styles.line} aria-label={label}>
      {parts.map((part) => (
        <Link
          key={part.label}
          {...part.link}
          ref={part.current ? intoView : undefined}
          className={styles.tab}
          aria-current={part.current ? "page" : undefined}
        >
          {part.label}
        </Link>
      ))}
    </nav>
  );
}

/** The title of a page that has parts, with the parts beside it. */
export function PartsHead({ title, ...nav }: { title: string } & PartNavProps) {
  return (
    <header className={styles.head}>
      <h1>{title}</h1>
      <PartNav {...nav} />
    </header>
  );
}
