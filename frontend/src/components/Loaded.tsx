import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Problem } from "./Said";
import styles from "./Loaded.module.css";

export interface LoadedProps<T> {
  query: UseQueryResult<T>;
  /** Says what is being read: "Reading the job". Shown only if it takes a moment. */
  reading: string;
  children: (data: T) => ReactNode;
}

/**
 * Shows data, or why there is none. When a refresh fails, the last answer stays on the page: the
 * shell already says that it may be out of date.
 */
export function Loaded<T>({ query, reading, children }: LoadedProps<T>) {
  if (query.data !== undefined) return children(query.data);
  if (query.error) return <Problem error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <p className={styles.reading} role="status">
      {reading}
    </p>
  );
}
