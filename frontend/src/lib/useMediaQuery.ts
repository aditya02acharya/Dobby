import { useCallback, useSyncExternalStore } from "react";

function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (listener: () => void) => {
      const media = matchMedia(query);
      media.addEventListener("change", listener);
      return () => media.removeEventListener("change", listener);
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => matchMedia(query).matches);
}

/** Below this width the margins of a sheet become panels. The style sheets use the same number. */
export function useIsPhone(): boolean {
  return useMediaQuery("(max-width: 960px)");
}

/** Below this width there is no room beside the work, and *Why* opens over it or in place of some of it. */
export function useIsNarrow(): boolean {
  return useMediaQuery("(max-width: 1240px)");
}
