import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Session, SignIn } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useSession() {
  return useQuery({ queryKey: keys.session, queryFn: ({ signal }) => api.get<Session>(["session"], { signal }) });
}

export function useSignIn() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (attempt: SignIn) => api.post<Session>(["session"], attempt),
    onSuccess: async (session) => {
      // Whatever the last person could see is not this person's to see.
      client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== keys.session[0] });
      client.setQueryData(keys.session, session);
    },
  });
}

export function useSignOut() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.delete(["session"]),
    onSuccess: async () => {
      client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== keys.session[0] });
      await client.invalidateQueries({ queryKey: keys.session });
    },
  });
}
