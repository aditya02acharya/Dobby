import { useState } from "react";
import type { FileInfo } from "./contract";
import { useUploadFile } from "./files";

/** A file on its way, or one that did not arrive. */
export interface Upload {
  key: number;
  file: File;
  error: Error | null;
}

/** Sends several files at once and keeps those that are not there yet. `onDone` gets each that is. */
export function useUploads(onDone: (file: FileInfo) => void) {
  const { mutateAsync } = useUploadFile();
  const [uploads, setUploads] = useState<Upload[]>([]);

  const send = async (upload: Upload) => {
    setUploads((now) => [...now.filter((each) => each.key !== upload.key), { ...upload, error: null }]);
    try {
      onDone(await mutateAsync(upload.file));
      setUploads((now) => now.filter((each) => each.key !== upload.key));
    } catch (cause) {
      const error = cause instanceof Error ? cause : new Error(String(cause));
      setUploads((now) => now.map((each) => (each.key === upload.key ? { ...upload, error } : each)));
    }
  };

  return {
    uploads,
    waiting: uploads.filter((each) => each.error === null).length,
    add: (files: readonly File[]) => {
      for (const file of files) void send({ key: nextKey(), file, error: null });
    },
    retry: (upload: Upload) => void send(upload),
    drop: (key: number) => setUploads((now) => now.filter((each) => each.key !== key)),
  };
}

let last = 0;
const nextKey = () => (last += 1);
