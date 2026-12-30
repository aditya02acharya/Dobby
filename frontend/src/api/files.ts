import { useQuery } from "@tanstack/react-query";
import type { FileInfo, Look, Peek } from "./contract";
import { ApiError, api, apiPath, noAnswer, readError } from "./http";

export type HowHanded = "uploaded" | "pasted" | "folder";

/** The most that Dobby takes in one file. A server with less memory may say less. */
export const MOST_BYTES = 250_000_000;

export interface Sending {
  name: string;
  how: HowHanded;
  signal: AbortSignal;
  onSent: (bytes: number) => void;
}

/** Sends a file as it is. Not with `fetch`, which cannot say how much of a large file has arrived. */
export function sendFile(file: Blob, { name, how, signal, onSent }: Sending): Promise<FileInfo> {
  return new Promise((resolve, reject) => {
    const stopped = () => reject(new DOMException("It was taken away.", "AbortError"));
    if (signal.aborted) return stopped();
    const request = new XMLHttpRequest();
    request.open("PUT", apiPath(["files"], { name, how }));
    request.setRequestHeader("accept", "application/json");
    request.setRequestHeader("content-type", "application/octet-stream");
    request.upload.addEventListener("progress", ({ loaded }) => onSent(loaded));
    request.addEventListener("load", () => {
      const response = new Response(request.responseText, { status: request.status });
      if (response.ok) resolve(JSON.parse(request.responseText) as FileInfo);
      else readError(response).then(reject, reject);
    });
    // The page may still talk to Dobby: a file that was moved or changed on the disk fails like this too.
    request.addEventListener("error", () => canBeRead(file).then((can) => reject(can ? noAnswer() : unreadable())));
    request.addEventListener("abort", stopped);
    signal.addEventListener("abort", () => request.abort());
    request.send(file);
  });
}

const canBeRead = (file: Blob) => file.slice(0, 1).arrayBuffer().then(() => true, () => false);
const unreadable = () => new ApiError(0, "unreadable", "The browser can no longer read this file. Add it again.");

/** For a file no job has yet. If it fails, nothing is lost: the server drops files nobody used by itself. */
export function forgetFile(id: string): void {
  api.delete(["files", id]).catch(() => undefined);
}

/** The first of what is in a file, as Dobby reads it. */
export function usePeek(id: string) {
  return useQuery({ queryKey: ["peek", id], queryFn: ({ signal }) => api.get<Peek>(["files", id, "peek"], { signal }) });
}

/** The colours, letters and layouts of a deck or a document. */
export function useLook(id: string) {
  return useQuery({ queryKey: ["look", id], queryFn: ({ signal }) => api.get<Look>(["files", id, "look"], { signal }) });
}

export function fileUrl(id: string): string {
  return apiPath(["files", id, "content"]);
}
