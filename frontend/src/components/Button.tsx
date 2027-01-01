import type { LinkProps } from "@tanstack/react-router";
import { Link } from "@tanstack/react-router";
import type { ComponentProps, ReactNode } from "react";
import styles from "./Button.module.css";

type Look = {
  /** `ink` is filled. Keep it for the one step that moves the work forward. */
  look?: "plain" | "ink" | undefined;
  size?: "usual" | "lesser" | undefined;
};

/** For what looks like a button and is none, such as a file to save. */
export function classes({ look = "plain", size = "usual" }: Look, extra?: string): string {
  return [styles.button, look === "ink" && styles.ink, size === "lesser" && styles.lesser, extra].filter(Boolean).join(" ");
}

export type ButtonProps = ComponentProps<"button"> &
  Look & {
    /** Waiting for the server. The button keeps its focus and ignores clicks. */
    busy?: boolean | undefined;
  };

/** Its words name the effect: "Send this email once", not "OK". */
export function Button({ look, size, busy = false, className, onClick, type = "button", ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      // oxlint-disable-next-line react/button-has-type
      type={type}
      className={classes({ look, size }, className)}
      aria-disabled={busy || undefined}
      onClick={busy ? (event) => event.preventDefault() : onClick}
    />
  );
}

/** Looks like a button and goes somewhere. */
export function ButtonLink({ look, size, children, ...link }: LinkProps & Look & { children: ReactNode }) {
  return (
    <Link {...link} className={classes({ look, size })}>
      {children}
    </Link>
  );
}

/** For lesser things to do, in line with text. */
export function TextButton({ className, type = "button", ...rest }: ComponentProps<"button">) {
  // oxlint-disable-next-line react/button-has-type
  return <button {...rest} type={type} className={[styles.text, className].filter(Boolean).join(" ")} />;
}
