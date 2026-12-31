import { Tabs as Base } from "@base-ui/react/tabs";
import type { LinkProps } from "@tanstack/react-router";
import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import styles from "./Tabs.module.css";

export interface TabsProps<T extends string> {
  label: string;
  /** `mark` goes after the words, such as a `<PatchFor status="failed" />`. */
  tabs: readonly { id: T; label: string; mark?: ReactNode }[];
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
  const bar = (
    <Base.List className={styles.line} aria-label={label} activateOnFocus>
      {tabs.map((tab) => (
        <Base.Tab key={tab.id} value={tab.id} ref={tab.id === current ? intoView : undefined} className={styles.tab}>
          {tab.label}
          {tab.mark}
        </Base.Tab>
      ))}
    </Base.List>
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
