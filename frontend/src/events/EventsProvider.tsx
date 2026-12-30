import { useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { createContext, use, useEffect, useState } from "react";
import { keys } from "@/api/keys";
import { createInvalidator, endsLive } from "./invalidate";
import { forgetAllLive, forgetLive, receiveLive } from "./live";
import { shareStream } from "./share";
import type { StreamMessage, StreamState } from "./stream";

/** A tab hidden for longer than this may have slept through a lost connection. */
const SLEPT = 60_000;

const Connection = createContext<StreamState>("connecting");

/** `lost` means that what is on the page may be out of date. */
export function useConnection(): StreamState {
  return use(Connection);
}

/** Keeps the page up to date. Mount it once, and only for someone who is signed in. */
export function EventsProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [state, setState] = useState<StreamState>("connecting");

  useEffect(() => {
    const invalidator = createInvalidator(client);
    let seen: number | null = null;
    let wasLost = false;

    const receive = (message: StreamMessage) => {
      switch (message.kind) {
        case "state":
          setState(message.state);
          // The session may be what ended. If it did, this leads to the sign-in page.
          if (message.state === "lost") {
            wasLost = true;
            void client.invalidateQueries({ queryKey: keys.session });
          }
          break;
        case "ready":
          setState("open");
          // An older number than before means that the database was replaced. Answers read before the
          // stream began may have missed something, and those asked for while it was lost have failed.
          if (seen !== null && message.seq < seen) invalidator.startOver();
          else if (seen === null || wasLost) invalidator.everything();
          wasLost = false;
          seen = message.seq;
          break;
        case "event":
          seen = message.event.seq;
          if (message.event.job_id !== null && endsLive(message.event)) forgetLive(message.event.job_id);
          invalidator.note(message.event);
          break;
        case "live":
          receiveLive(message.live);
          break;
      }
    };

    const stream = shareStream(receive);
    let hiddenAt = 0;
    const onVisibility = () => {
      if (document.hidden) hiddenAt = Date.now();
      else if (hiddenAt > 0 && Date.now() - hiddenAt > SLEPT) stream.restart();
    };
    const onOnline = () => stream.restart();
    document.addEventListener("visibilitychange", onVisibility);
    addEventListener("online", onOnline);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      removeEventListener("online", onOnline);
      stream.close();
      invalidator.close();
      forgetAllLive();
    };
  }, [client]);

  return <Connection value={state}>{children}</Connection>;
}
