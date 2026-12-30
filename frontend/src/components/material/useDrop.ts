import { useEffect, useState } from "react";
import { readDrop } from "@/lib/folder";
import type { Handing } from "./handing";

const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes("Files") ?? false;

/** Takes what is dropped anywhere on the page. Without it the browser would open a file in place of the page. */
export function useDrop(hand: Handing): boolean {
  const [over, setOver] = useState(false);
  useEffect(() => {
    const onOver = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      setOver(true);
    };
    const onLeave = (event: DragEvent) => {
      if (event.relatedTarget === null) setOver(false);
    };
    const onDrop = (event: DragEvent) => {
      if (!hasFiles(event) || event.defaultPrevented) return;
      event.preventDefault();
      setOver(false);
      const { files, folders } = readDrop(event.dataTransfer!);
      if (files.length > 0) hand.add(files);
      for (const folder of folders) void folder.then(hand.addFolder);
    };
    document.addEventListener("dragover", onOver);
    document.addEventListener("dragleave", onLeave);
    document.addEventListener("drop", onDrop);
    return () => {
      document.removeEventListener("dragover", onOver);
      document.removeEventListener("dragleave", onLeave);
      document.removeEventListener("drop", onDrop);
    };
  }, [hand]);
  return over;
}
