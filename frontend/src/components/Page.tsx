import type { ReactNode } from "react";
import styles from "./Page.module.css";

/** An ordinary page that scrolls. A view that fills the window, such as the proof, does without it. */
export function Page({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className={styles.page} data-wide={wide || undefined}>
      {children}
    </div>
  );
}

/** The page's one `h1`. */
export function PageHead({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className={styles.head}>
      <h1>{title}</h1>
      {children && <div className="quiet">{children}</div>}
    </header>
  );
}

export interface SectionProps {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
  className?: string | undefined;
}

/** A subject on a page: its title over a heavy rule. */
export function Section({ title, aside, children, className }: SectionProps) {
  return (
    <section className={[styles.section, className].filter(Boolean).join(" ")} aria-label={title}>
      <div className={styles.title}>
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}
