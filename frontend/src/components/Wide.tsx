import type { ComponentProps } from "react";
import { useEffect, useRef, useState } from "react";
import styles from "./Manuscript.module.css";

/** Scrolls sideways when it has to, and only then takes a place in the tab order. */
export function Wide({ label, ...rest }: { label: string } & ComponentProps<"div">) {
  const box = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);
  useEffect(() => {
    const element = box.current;
    if (!element || typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(() => setScrolls(element.scrollWidth > element.clientWidth + 1));
    observer.observe(element);
    // A table that grows, as while it is being written, changes nothing about the box round it.
    if (element.firstElementChild) observer.observe(element.firstElementChild);
    return () => observer.disconnect();
  }, []);
  return <div {...rest} ref={box} className={styles.wide} {...(scrolls && { tabIndex: 0, role: "region", "aria-label": label })} />;
}
