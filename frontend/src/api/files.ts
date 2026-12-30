import { useMutation, useQuery } from "@tanstack/react-query";
import type { FileInfo } from "./contract";
import { api, apiPath } from "./http";
import { keys } from "./keys";

export function useUploadFile() {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.post<FileInfo>(["files"], form);
    },
  });
}

export function useDeleteFile() {
  return useMutation({ mutationFn: (id: string) => api.delete(["files", id]) });
}

export function useFile(id: string | undefined) {
  return useQuery({
    queryKey: keys.file(id ?? ""),
    queryFn: ({ signal }) => api.get<FileInfo>(["files", id ?? ""], { signal }),
    enabled: id !== undefined,
  });
}

export function fileUrl(id: string): string {
  return apiPath(["files", id, "content"]);
}
