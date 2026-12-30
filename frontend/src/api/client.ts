import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./http";
import { keys } from "./keys";

/** A 401 anywhere means that the session has ended. Asking again leads to the sign-in page. */
function noticeSignOut(client: QueryClient, error: Error, key?: readonly unknown[]): void {
  if (error instanceof ApiError && error.status === 401 && key?.[0] !== keys.session[0]) {
    void client.invalidateQueries({ queryKey: keys.session });
  }
}

export function createQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: (error, query) => noticeSignOut(client, error, query.queryKey) }),
    mutationCache: new MutationCache({ onError: (error) => noticeSignOut(client, error) }),
    defaultOptions: {
      // Dobby often runs on this computer, or beside it. It can be reached while the browser thinks it is offline.
      mutations: { networkMode: "always" },
      queries: {
        networkMode: "always",
        // Events say when something changed, so data does not go stale by itself.
        staleTime: Number.POSITIVE_INFINITY,
        refetchOnWindowFocus: false,
        retry: (failures, error) => failures < 2 && error instanceof ApiError && (error.status === 0 || error.status >= 502),
      },
    },
  });
  return client;
}
