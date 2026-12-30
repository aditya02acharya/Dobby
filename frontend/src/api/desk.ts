import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Desk } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useDesk() {
  return useQuery({ queryKey: keys.desk, queryFn: ({ signal }) => api.get<Desk>(["desk"], { signal }) });
}

interface Seen {
  /** When the desk was read that the person looked at. What came later stays new. */
  at: string;
  /** Ids of the notices on it. */
  notices: readonly string[];
}

/** Ends the "since you left" window, with these notices read. One after the other, so that the last answer knows both. */
export function useMarkDeskSeen() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ at, notices }: Seen) => {
      await Promise.all(notices.map((id) => api.post<Desk>(["notices", id, "read"])));
      return api.post<Desk>(["desk", "seen"], undefined, { query: { at } });
    },
    onSuccess: async (desk) => {
      // A desk that was asked for earlier may still be on its way, and would bring back what was put away.
      await client.cancelQueries({ queryKey: keys.desk });
      client.setQueryData(keys.desk, desk);
    },
  });
}
