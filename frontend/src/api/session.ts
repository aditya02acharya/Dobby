import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { forgetDrafts } from "@/lib/useDraft";
import type { Session, SignIn } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

const CHANNEL = "dobby-session";

/** Every tab of this browser shares the session, so none may go on showing what the last person could see. */
function tellOtherTabs(): void {
  if (typeof BroadcastChannel === "undefined") return;
  const channel = new BroadcastChannel(CHANNEL);
  channel.postMessage("changed");
  channel.close();
}

/** Starts this tab afresh when somebody signs in or out in another one. */
export function useSessionOfOtherTabs(): void {
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return undefined;
    const channel = new BroadcastChannel(CHANNEL);
    channel.addEventListener("message", () => location.reload());
    return () => channel.close();
  }, []);
}

export function useSession() {
  return useQuery({ queryKey: keys.session, queryFn: ({ signal }) => api.get<Session>(["session"], { signal }) });
}

export function useSignIn() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (attempt: SignIn) => api.post<Session>(["session"], attempt),
    onSuccess: (session) => {
      // Whatever the last person could see is not this person's to see.
      client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== keys.session[0] });
      client.setQueryData(keys.session, session);
      tellOtherTabs();
    },
  });
}

export function useSignOut() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.delete(["session"]),
    onSuccess: async () => {
      forgetDrafts();
      tellOtherTabs();
      client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== keys.session[0] });
      await client.invalidateQueries({ queryKey: keys.session });
    },
  });
}
