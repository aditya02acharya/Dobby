export type Values = Record<string, unknown>;

/**
 * The one state of a page. `now` is what its fields say and what the person picked. `calc` of the
 * page gives everything that follows from it, and what a person chose wins over what `calc` says.
 */
export class State {
  readonly now: Values = {};
  /** What a person set, and what therefore is no guess any more. */
  readonly changed = new Set<string>();
  /** Values that only say what is looked at, such as the chosen place of a list. */
  readonly picks = new Set<string>();
  readonly #first: Values = {};
  readonly #calc: (now: Values) => Values;
  #made: Values = {};

  constructor(calc: (now: Values) => Values) {
    this.#calc = calc;
  }

  /** What the fields say when the page opens, and what the person had set the last time. */
  begin(fields: Values, kept: Values): void {
    Object.assign(this.#first, fields);
    Object.assign(this.now, fields, kept);
    for (const name of Object.keys(kept)) if (kept[name] !== null) this.changed.add(name);
  }

  /** What would follow if some values were others. */
  withOthers(others: Values): Values {
    return this.#calc({ ...this.#first, ...this.now, ...others });
  }

  work(): void {
    this.#made = this.withOthers({});
  }

  /** Without what every object has, or a rule about `constructor` would hold on every page. */
  values(): Values {
    return Object.assign(Object.create(null), this.#made, this.now) as Values;
  }

  /** A person changes values; null goes back to what the page says. NaN is a field without a figure:
   *  its value is null, and the person has not said anything yet. Another value than a pick forgets what was picked, because
   *  the answer to it may be another one. */
  set(to: Values): void {
    const names = Object.keys(to);
    if (!names.some((name) => this.picks.has(name))) {
      for (const name of this.picks) delete this.now[name];
    }
    for (const name of names) {
      if (to[name] !== null && to[name] !== undefined && !Number.isNaN(to[name])) {
        this.now[name] = to[name];
        this.changed.add(name);
        continue;
      }
      if (Number.isNaN(to[name])) this.now[name] = null;
      else if (Object.hasOwn(this.#first, name)) this.now[name] = this.#first[name];
      else delete this.now[name];
      this.changed.delete(name);
    }
  }

  /** What the person set or took out, for the next time. */
  kept(): Values {
    const emptied = Object.keys(this.#first).filter((name) =>
      this.now[name] === null && this.#first[name] !== null);
    return Object.fromEntries([...this.changed, ...emptied].map((name) => [name, this.now[name]]));
  }
}
