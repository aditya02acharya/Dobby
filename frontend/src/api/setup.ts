import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  Connection,
  ConnectionToolEdit,
  ConnectionWrite,
  Gateway,
  GatewayPreset,
  GatewayWrite,
  ModelEdit,
  ModelInfo,
  Person,
  PersonWrite,
  SecretGuess,
  Settings,
  SettingsInput,
  SystemStatus,
} from "./contract";
import { api } from "./http";
import { keys } from "./keys";

/** Runs a change, then reads again whatever it may have touched. */
function useChange<Input, Result>(send: (input: Input) => Promise<Result>, touched: readonly (readonly unknown[])[], more: { gcTime?: number } = {}) {
  const client = useQueryClient();
  return useMutation({
    ...more,
    mutationFn: send,
    onSuccess: () => Promise.all(touched.map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}

// --- Gateways and models ---------------------------------------------------------------------

export function usePresets() {
  return useQuery({
    queryKey: keys.presets,
    queryFn: ({ signal }) => api.get<GatewayPreset[]>(["gateways", "presets"], { signal }),
  });
}

export function useGateways() {
  return useQuery({
    queryKey: keys.gateways,
    queryFn: ({ signal }) => api.get<Gateway[]>(["gateways"], { signal }),
  });
}

/** A change that carries a secret is forgotten as soon as nothing on the page shows it any more. */
const forgotten = { gcTime: 0 };

/** Says what a pasted secret seems to be. Only Dobby's own server sees it, and it keeps nothing. */
export function useRecognise() {
  return useMutation({ ...forgotten, mutationFn: (text: string) => api.post<SecretGuess>(["gateways", "recognise"], { text }) });
}

const afterGateway = [keys.gateways, keys.models, keys.settings, keys.desk];

/** Leave out `id` to add one. The key is never sent back, so `api_key: null` keeps the stored one. */
export function useSaveGateway() {
  return useChange(
    ({ id, gateway }: { id?: string; gateway: GatewayWrite }) =>
      id === undefined ? api.post<Gateway>(["gateways"], gateway) : api.put<Gateway>(["gateways", id], gateway),
    afterGateway,
    forgotten,
  );
}

export function useDeleteGateway() {
  return useChange((id: string) => api.delete(["gateways", id]), afterGateway);
}

/** Tests the gateway and reads its list of models again. */
export function useRefreshGateway() {
  return useChange((id: string) => api.post<Gateway>(["gateways", id, "refresh"]), afterGateway);
}

export function useModels(q = "", gateway = "") {
  return useQuery({
    queryKey: keys.modelList(q, gateway),
    queryFn: ({ signal }) => api.get<ModelInfo[]>(["models"], { query: { q, gateway }, signal }),
  });
}

export function useEditModel() {
  return useChange(
    ({ ref, edit }: { ref: string; edit: ModelEdit }) => api.patch<ModelInfo>(["models"], edit, { query: { ref } }),
    [keys.models],
  );
}

/** Adds a model that its gateway does not list. The gateway is read again, so that the model gets its price. */
export function useAddModel() {
  return useChange(async ({ gateway, name }: { gateway: string; name: string }) => {
    const added = await api.patch<ModelInfo>(["models"], {} satisfies ModelEdit, { query: { ref: `${gateway}/${name}` } });
    await api.post<Gateway>(["gateways", gateway, "refresh"]);
    return added;
  }, afterGateway);
}

/** Asks the model to do small tasks, to learn what it can do. Costs a little. */
export function useProbeModel() {
  return useChange(
    (ref: string) => api.post<ModelInfo>(["models", "probe"], undefined, { query: { ref } }),
    [keys.models],
  );
}

// --- Policy, people, connections, system -------------------------------------------------------

export function useSettings() {
  return useQuery({
    queryKey: keys.settings,
    queryFn: ({ signal }) => api.get<Settings>(["settings"], { signal }),
  });
}

/**
 * Settings are saved whole, one blank at a time. What was just chosen counts at once, so that a
 * second blank filled in quickly does not put the first one back.
 */
export function useSaveSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationKey: ["save-settings"],
    scope: { id: "settings" },
    mutationFn: (settings: SettingsInput) => api.put<Settings>(["settings"], settings),
    onMutate: async (settings) => {
      await client.cancelQueries({ queryKey: keys.settings });
      client.setQueryData<Settings>(keys.settings, (old) => old && ({ ...old, ...settings } as Settings));
    },
    onSettled: () => {
      // Each change is made to what the page shows. Reading the answer to this one while another waits
      // would show the settings without that one, and the change after it would take it back.
      if (client.isMutating({ mutationKey: ["save-settings"] }) > 1) return undefined;
      return Promise.all([keys.settings, keys.desk].map((queryKey) => client.invalidateQueries({ queryKey })));
    },
  });
}

export function usePeople() {
  return useQuery({ queryKey: keys.people, queryFn: ({ signal }) => api.get<Person[]>(["people"], { signal }) });
}

const afterPeople = [keys.people, keys.session];

export function useSavePerson() {
  return useChange(
    ({ id, person }: { id?: string; person: PersonWrite }) =>
      id === undefined ? api.post<Person>(["people"], person) : api.put<Person>(["people", id], person),
    afterPeople,
  );
}

/** Without a `successor`, the person's unfinished jobs stop and their standing work is paused. */
export function useDeletePerson() {
  return useChange(
    ({ id, successor }: { id: string; successor: string | undefined }) => api.delete(["people", id], { query: { successor } }),
    afterPeople,
  );
}

export function useConnections() {
  return useQuery({
    queryKey: keys.connections,
    queryFn: ({ signal }) => api.get<Connection[]>(["connections"], { signal }),
  });
}

export function useAddConnection() {
  return useChange((connection: ConnectionWrite) => api.post<Connection>(["connections"], connection), [keys.connections]);
}

export function useDeleteConnection() {
  return useChange((id: string) => api.delete(["connections", id]), [keys.connections]);
}

export function useRefreshConnection() {
  return useChange((id: string) => api.post<Connection>(["connections", id, "refresh"]), [keys.connections]);
}

/** Accepting a tool accepts its exact definition. If that changes, Dobby stops using it and asks again. */
export function useEditConnectionTool() {
  return useChange(
    ({ connection, tool, edit }: { connection: string; tool: string; edit: ConnectionToolEdit }) =>
      api.patch<Connection>(["connections", connection, "tools", tool], edit),
    [keys.connections, keys.desk],
  );
}

export function useSystem() {
  return useQuery({
    queryKey: keys.system,
    queryFn: ({ signal }) => api.get<SystemStatus>(["system"], { signal }),
    staleTime: 0, // health is not announced by events
  });
}
