import { Popover as Base } from "@base-ui/react/popover";
import type { ReactElement, ReactNode } from "react";
import { useState } from "react";
import styles from "./Overlay.module.css";

export interface PopoverProps {
  /** A button: `<Button>`, `<TextButton>` or `<StampButton>`. */
  trigger: ReactElement;
  /** Names the popover. Printed at its top unless `hideTitle`. */
  title: string;
  hideTitle?: boolean;
  /** Give a function to close it from inside: `(close) => …`. */
  children: ReactNode | ((close: () => void) => ReactNode);
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  align?: "start" | "center" | "end";
}

/** A small sheet beside the control that asked for it. Escape or a click outside closes it. */
export function Popover({ trigger, title, hideTitle, children, open, onOpenChange, align = "start" }: PopoverProps) {
  const [ownOpen, setOwnOpen] = useState(false);
  const change = (next: boolean) => {
    setOwnOpen(next);
    onOpenChange?.(next);
  };
  return (
    <Base.Root open={open ?? ownOpen} onOpenChange={(next) => change(next)}>
      <Base.Trigger render={trigger} />
      <Base.Portal>
        <Base.Positioner className={styles.positioner} sideOffset={8} collisionPadding={12} align={align}>
          <Base.Popup className={`${styles.popup} ${styles.popover}`}>
            <Base.Title className={hideTitle ? "visually-hidden" : styles.title}>{title}</Base.Title>
            {typeof children === "function" ? children(() => change(false)) : children}
          </Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}
