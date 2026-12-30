import { Dialog as Base } from "@base-ui/react/dialog";
import type { ReactNode } from "react";
import { Button, TextButton } from "./Button";
import styles from "./Overlay.module.css";
import { Problem } from "./Said";

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  /** Room for something to read, such as a source. */
  wide?: boolean;
  children: ReactNode;
}

/** For something that has to be settled before anything else on the page. Prefer a popover or a place in the page. */
export function Dialog({ open, onClose, title, wide = false, children }: DialogProps) {
  return (
    <Base.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Base.Portal>
        <Base.Backdrop className={styles.backdrop} />
        <Base.Popup className={`${styles.popup} ${styles.dialog}`} data-wide={wide || undefined}>
          <div className={styles.head}>
            <Base.Title className={styles.title}>{title}</Base.Title>
            <Base.Close render={<TextButton>Close</TextButton>} />
          </div>
          {children}
        </Base.Popup>
      </Base.Portal>
    </Base.Root>
  );
}

export interface ConfirmProps extends DialogProps {
  /** Names the effect: "Delete this job and its files". */
  action: string;
  /** The way back. */
  keep?: string;
  onConfirm: () => void;
  busy?: boolean;
  error?: Error | null;
}

/** Asks once more before something that cannot be undone. Say in `children` what will be lost. */
export function Confirm({ action, keep = "Keep it", onConfirm, busy, error, children, ...dialog }: ConfirmProps) {
  return (
    <Dialog {...dialog}>
      {children}
      {error && <Problem error={error} />}
      <div className={styles.acts}>
        <Button onClick={onConfirm} busy={busy}>
          {action}
        </Button>
        <Button onClick={dialog.onClose}>{keep}</Button>
      </div>
    </Dialog>
  );
}
