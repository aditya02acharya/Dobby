import type { ReactNode } from "react";
import { useState } from "react";
import { TextButton } from "@/components/Button";
import { few } from "./fold";

/** What is in view of a long list, and the button that brings the rest. `what` says what the rest are, where the place does not: " that failed". */
export function useFew<T>(all: readonly T[], matters?: (one: T) => boolean, what = ""): [readonly T[], ReactNode] {
  const [isOpen, setOpen] = useState(false);
  const shown = isOpen ? all : few(all, matters);
  return [shown, shown.length < all.length && <TextButton onClick={() => setOpen(true)}>{`Show ${all.length - shown.length} more${what}`}</TextButton>];
}
