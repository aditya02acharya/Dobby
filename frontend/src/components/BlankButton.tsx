import type { ComponentProps } from "react";
import styles from "./Blank.module.css";

export type BlankButtonProps = ComponentProps<"button"> & {
  /** Ink: the person set this. */
  set?: boolean | undefined;
  /** Blue: Dobby guessed it. */
  guessed?: boolean | undefined;
};

/** A blank that opens something. Pass it to `Popover` as the trigger. */
export function BlankButton({ set, guessed, type = "button", ...rest }: BlankButtonProps) {
  // oxlint-disable-next-line react/button-has-type
  return <button {...rest} type={type} className={`${styles.blank} ${styles.opens}`} data-set={set || undefined} data-guessed={guessed || undefined} />;
}
