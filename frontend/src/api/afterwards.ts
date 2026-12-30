/**
 * Goes on once a change has succeeded, for use with `mutateAsync`. The callbacks of `mutate` are
 * dropped when the part of the page that sent the change is gone by then, and a decision that was
 * made often disappears from the page before its answer arrives. A failure is left to the mutation.
 */
export function afterwards<Result>(sent: Promise<Result>, goOn: (result: Result) => void): void {
  sent.then(goOn, () => undefined);
}
