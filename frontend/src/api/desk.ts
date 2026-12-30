import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Desk } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useDesk() {
  return useQuery({ queryKey: keys.desk, queryFn: ({ signal }) => api.get<Desk>(["desk"], { signal }) });
}

/** Ends the "since you left" window, with these notices read. One after the other, so that the last answer knows both. */
export function useMarkDeskSeen() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (notices: readonly string[]) => {
      await Promise.all(notices.map((id) => api.post<Desk>(["notices", id, "read"])));
      return api.post<Desk>(["desk", "seen"]);
    },
    onSuccess: async (desk) => {
      // A desk that was asked for earlier may still be on its way, and would bring back what was put away.
      await client.cancelQueries({ queryKey: keys.desk });
      client.setQueryData(keys.desk, desk);
    },
  });
}
