import type { ReactNode } from "react";
import { useEffect, useId, useRef } from "react";
import { useIsPhone } from "@/lib/useMediaQuery";
import { TextButton } from "./Button";
import styles from "./Panel.module.css";

export interface PanelProps {
  /** Its name, which may open something. */
  title: ReactNode;
  /** Beside the title: a count, or a link such as "1 to confirm". */
  aside?: ReactNode;
  /** On a phone only: whether it covers the lower part of the sheet. */
  open: boolean;
  onClose: () => void;
  className?: string | undefined;
  /** For a margin that needs no printed title on a wide screen, such as a strip along the foot. */
  quietTitle?: boolean;
  children: ReactNode;
}

/**
 * A margin of the sheet. On a wide screen it is a column that is always there. On a phone it
 * slides over the lower part of the sheet, whose passage stays visible above it.
 */
export function Panel({ title, aside, open, onClose, className, quietTitle, children }: PanelProps) {
  const id = useId();
  const isPhone = useIsPhone();
  const panel = useRef<HTMLElement>(null);
  const covering = isPhone && open;

  useEffect(() => {
    if (!covering) return undefined;
    const opener = document.activeElement;
    panel.current?.focus({ preventScroll: true });
    return () => {
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [covering]);

  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Escape closes it from anywhere inside
    <section
      ref={panel}
      className={[styles.panel, className].filter(Boolean).join(" ")}
      data-open={open || undefined}
      aria-labelledby={id}
      tabIndex={-1}
      onKeyDown={(event) => {
        if (covering && event.key === "Escape" && !event.defaultPrevented) onClose();
      }}
    >
      <div className={styles.head} data-quiet={quietTitle || undefined}>
        <h2 id={id}>{title}</h2>
        {aside}
        <TextButton className={styles.close} onClick={onClose}>
          Close
        </TextButton>
      </div>
      {children}
    </section>
  );
}

export interface PanelBarItem<T extends string> {
  id: T;
  label: string;
  /** A second line: "1 to confirm". */
  note?: string | undefined;
  /** The step that moves the work forward. */
  ink?: boolean;
}

export interface PanelBarProps<T extends string> {
  label: string;
  items: readonly PanelBarItem<T>[];
  open: T | null;
  /** Called with null when the open panel is chosen again. */
  onOpen: (id: T | null) => void;
}

/** The bar at the thumb that opens the panels on a phone. Not drawn on a wide screen. */
export function PanelBar<T extends string>({ label, items, open, onOpen }: PanelBarProps<T>) {
  return (
    <nav className={styles.bar} aria-label={label}>
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          aria-expanded={open === item.id}
          data-ink={item.ink || undefined}
          onClick={() => onOpen(open === item.id ? null : item.id)}
        >
          {item.label}
          {item.note && <span>{item.note}</span>}
        </button>
      ))}
    </nav>
  );
}
