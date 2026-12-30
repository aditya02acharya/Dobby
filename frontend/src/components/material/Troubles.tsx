import type { Trouble } from "./trouble";

export function Troubles({ of }: { of: readonly Trouble[] }) {
  return of.map(({ strong, rest }) => (
    <span key={strong}>
      <strong>{strong}</strong>
      {rest && ` ${rest}`}{" "}
    </span>
  ));
}
