const LASTS = 5_000; // milliseconds after a press in which browsers let a page act, at the longest

/**
 * Whether somebody has just pressed something in the frame. The browser says that there was a press, and
 * no page can forge that, but not where: it may have been here. So either our script in the frame told
 * of it, with the key that it sent before the page began, or nobody pressed anything here meanwhile. The
 * second is for a page that led its frame to another one, since the first key is the only one to trust.
 */
export class Presses {
  #version = 0;
  #key = "";
  #inFrame = -Infinity;
  #here = -Infinity;
  #used = -Infinity;

  /** Each version runs in a frame of its own. The first message out of it is from our script. */
  opened(version: number, key: string): void {
    if (version === this.#version) return;
    this.#version = version;
    this.#key = key;
    this.#inFrame = -Infinity;
  }

  inFrame(key: string, now: number): void {
    if (key === this.#key) this.#inFrame = now;
  }

  here(now: number): void {
    this.#here = now;
    this.#inFrame = -Infinity; // it was only a finger that moved the page, or it has had its time
  }

  isTold(now: number): boolean {
    return now - this.#inFrame < LASTS;
  }

  /** One press is good for one thing. */
  use(isActive: boolean, now: number): boolean {
    const isAlone = now - Math.max(this.#here, this.#used) >= LASTS;
    if (!isActive || !(this.isTold(now) || isAlone)) return false;
    this.#inFrame = -Infinity;
    this.#used = now;
    return true;
  }
}
