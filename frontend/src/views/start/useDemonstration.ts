import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Gateway, GatewayPreset, GatewayWrite, ModelInfo, Settings } from "@/api/contract";
import { api } from "@/api/http";
import { keys } from "@/api/keys";

/** Connects the demonstration gateway and makes its model the usual one. The desk then opens by itself. */
export function useDemonstration() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ preset, id }: { preset: GatewayPreset; id: string | undefined }) => {
      const wanted: GatewayWrite = { name: preset.name, preset: preset.key, base_url: preset.base_url };
      const gateway = id === undefined ? await api.post<Gateway>(["gateways"], wanted) : await api.put<Gateway>(["gateways", id], wanted);
      if (gateway.status !== "ok") throw new Error(gateway.status_detail || "The demonstration does not answer.");
      const models = await api.get<ModelInfo[]>(["models"], { query: { gateway: gateway.id } });
      // Most of its models fail on purpose, each in a way of its own, so the gateway names the one to start with.
      const model =
        models.find((each) => each.model_id === preset.suggested_model) ?? models.find((each) => each.tools.value === true) ?? models[0];
      if (!model) throw new Error("The demonstration answers, but offers no model.");
      const settings = await api.get<Settings>(["settings"]);
      await api.put<Settings>(["settings"], { ...settings, default_model: model.ref });
    },
    onSettled: () => Promise.all([keys.gateways, keys.models, keys.settings, keys.desk].map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}
