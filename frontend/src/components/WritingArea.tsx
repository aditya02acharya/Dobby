import type { ComponentProps, Ref } from "react";
import { useImperativeHandle, useLayoutEffect, useRef } from "react";

export type WritingAreaProps = Omit<ComponentProps<"textarea">, "value" | "defaultValue" | "ref"> & { value: string; ref?: Ref<HTMLTextAreaElement> };

/**
 * A textarea whose words the page keeps. Given a `value`, React writes the words into the element a second
 * time after each key, and Chrome then takes back one letter for each Ctrl+Z.
 */
export function WritingArea({ value, ref, ...rest }: WritingAreaProps) {
  const area = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => area.current!, []);
  useLayoutEffect(() => {
    if (area.current && area.current.value !== value) area.current.value = value;
  });
  return <textarea ref={area} {...rest} />;
}
