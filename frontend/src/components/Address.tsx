import { Fragment } from "react";

/** A web or email address, which may go on to a new line after a slash, a dot or an at sign, and not within a name. */
export function Address({ children }: { children: string }) {
  return children.split(/(?<=[/.@])(?=[^/])/).map((part, index) => (
    // oxlint-disable-next-line react/no-array-index-key -- a part is only its place in the address
    <Fragment key={index}>
      {index > 0 && <wbr />}
      {part}
    </Fragment>
  ));
}
