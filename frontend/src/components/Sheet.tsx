import type { ComponentProps } from "react";
import styles from "./Sheet.module.css";

export type SheetProps = ComponentProps<"div"> & {
  /**
   * Crop marks bound exactly what will leave Dobby, and nothing else.
   * `proposed` is blue: nobody has agreed to it. `approved` is thick ink: a person approved these
   * exact bytes. Leave it out when nothing here leaves, or when the sheet shows changes.
   */
  crop?: "proposed" | "approved" | undefined;
  /** Says what the marks mean here, for those who cannot see them. */
  cropWords?: string | undefined;
};

/** The only white thing in the room: the work itself. */
export function Sheet({ crop, cropWords, className, children, ...rest }: SheetProps) {
  return (
    <div {...rest} className={[styles.sheet, className].filter(Boolean).join(" ")} data-crop={crop}>
      {crop && (
        <span className="visually-hidden">
          {cropWords ??
            (crop === "approved" ? "Approved exactly as shown." : "Not approved yet. This is exactly what would be sent.")}
        </span>
      )}
      {children}
    </div>
  );
}
