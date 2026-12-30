import { useMutation } from "@tanstack/react-query";
import type { FileInfo } from "./contract";
import { api, apiPath } from "./http";

export function useUploadFile() {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.post<FileInfo>(["files"], form);
    },
  });
}

/** For a file no job has yet. If it fails, nothing is lost: the server drops files nobody used by itself. */
export function useDeleteFile() {
  return useMutation({ mutationFn: (id: string) => api.delete(["files", id]) });
}

export function fileUrl(id: string): string {
  return apiPath(["files", id, "content"]);
}
