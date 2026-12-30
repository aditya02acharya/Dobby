import { ago, fullMoment, future, past, pastAfterVerb, pastDay } from "@/lib/time";
import { useNow } from "@/lib/useNow";

export interface WhenProps {
  at: string;
  /**
   * `past` is "10:21" or "yesterday at 17:52", `afterVerb` is "at 10:21" for "listed at 10:21", `ago` is
   * "6 minutes ago", `day` is "yesterday" or "28 December", `future` is "tomorrow at 09:00".
   */
  as?: "past" | "afterVerb" | "ago" | "day" | "future";
}

const formats = { past, afterVerb: pastAfterVerb, ago, day: pastDay, future };

/** A moment in words, with the full date and time as its title. */
export function When({ at, as = "past" }: WhenProps) {
  const now = useNow();
  return (
    <time dateTime={at} title={fullMoment(at)}>
      {formats[as](at, now)}
    </time>
  );
}
