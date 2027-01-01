import type { MouseEvent, ReactNode } from "react";
import { useDownload } from "@/api/deliverables";
import { saveFile } from "@/lib/download";
import { classes } from "./Button";
import { Problem, Said } from "./Said";

/**
 * A file to save. A plain link would save an error message, or nothing at all, when the file is still
 * being made. This one waits for it, and says what went wrong.
 */
export function DownloadLink({ href, button, children }: { href: string; button?: "usual" | "lesser" | undefined; children: ReactNode }) {
  const download = useDownload();

  const start = (event: MouseEvent) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return; // to another tab, as with any link
    event.preventDefault();
    if (!download.isPending) download.mutate(href, { onSuccess: saveFile });
  };

  return (
    <>
      <a href={href} download onClick={start} className={button && classes({ size: button })}>
        {children}
      </a>
      {download.isPending && <Said>{download.failureCount > 0 ? "It is being made. It is saved as soon as it is ready." : "Fetching it"}</Said>}
      {download.error && <Problem error={download.error} />}
    </>
  );
}
