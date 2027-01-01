// <figure data-chart="across" data-x="rate" data-y="ahead">: what comes out for every value of a
// field, with the place where the answer turns. `data-plain` is for a field of years. Only values
// that the field can have are worked out, and only such are named.
import { make } from './dom.ts';
import { beginsEmpty, inputCalled, nearestIn, stepOf } from './fields.ts';
import { lastStep, number, placesFor, placesOf, stepped } from './numbers.ts';
import { phrase } from './phrases.ts';
import { plot } from './plot.ts';
import type { Page } from './page.ts';
import { type Box, type Place, placeForSide, placesBeside, type Point, ROW } from './sides.ts';

/** Where a line goes through nought, and the two points that this lies between. They are the same
 *  where one of the points is nought. */
export function turns(line: readonly Point[]): { at: number; between: readonly [number, number] }[] {
  return line.slice(1).flatMap(([x, y], index) => {
    const [a, b] = line[index] ?? [x, y];
    if (b > 0 === y > 0) return [];
    if (!b || !y) return [{ at: b ? x : a, between: b ? [x, x] as const : [a, a] as const }];
    return [{ at: a + ((x - a) * b) / (b - y), between: [a, x] as const }];
  });
}

const MOST = 400; // points in a line: more of them would be closer than its pixels
const STEPS = 80; // of a field that names none
const isSmall = (width: number): boolean => width < 480;
const leftOf = (width: number): number => (isSmall(width) ? 58 : 66);
const RIGHT = 10;

export function drawAcross(box: HTMLElement, page: Page): void {
  const { x: name = '', y: result = '', up = '', down = '', title = '' } = box.dataset;
  const { unit = '', xunit = '' } = box.dataset;
  const field = inputCalled(name);
  if (!field) throw new Error(`there is no field called ${name}`);
  if (beginsEmpty(field)) throw new Error(`the field ${name} begins empty, and the line needs a value`);
  const [low, high] = [Number(field.min), Number(field.max)];
  if (!(high > low)) throw new Error(`the field ${name} needs min and max`);
  const step = stepOf(field) || (high - low) / STEPS;
  const count = Math.round((lastStep(low, high, step) - low) / step);
  const { state, set, on } = page;
  const resultAt = (x: number): number => {
    const value = state.withOthers({ [name]: x })[result];
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      throw new Error(`calc gives no figure called ${result}`);
    }
    return value;
  };
  /** What comes out at these steps, counted from the lowest value. The last one is always there. */
  const lineOver = (from: number, to: number, by = 1): Point[] =>
    Array.from({ length: Math.ceil((to - from) / by) + 1 }, (_, index): Point => {
      const x = stepped(low + Math.min(from + index * by, to) * step, step, low);
      return [x, resultAt(x)];
    });
  const firstTurn = (line: readonly Point[]) => {
    const [turn] = turns(line);
    if (!turn) return undefined;
    const [from, to] = turn.between.map((x) => Math.round((x - low) / step)) as [number, number];
    return to - from > 1 ? turns(lineOver(from, to))[0] : turn;
  };
  const amount = (value: number, places: number) =>
    (value < 0 ? '−' : '') + unit + number(Math.abs(value), places);
  const xNumber = (value: number, places: number) =>
    box.dataset.plain === undefined ? number(value, places) : value.toFixed(places);
  const xWords = (value: number, places: number) => xNumber(value, places) + xunit;
  /** Says between which steps it turns: the point where the line does so was never worked out. In
   *  full, and as short as it can be said. */
  const turnWords = ([from, to]: readonly [number, number]): string[] => {
    const places = placesOf([from, to]);
    if (from === to) return [phrase('#: no difference', xWords(to, places)), xWords(to, places)];
    const steps = `${xNumber(from, places)} – ${xWords(to, places)}`;
    return [phrase('#: here it turns', steps), steps];
  };

  /** Nothing comes out while a field is empty that this rests on. Then only the axis stands there. */
  const isKnown = () => state.now[name] !== null && state.values()[result] !== null;
  const over = (svg: SVGSVGElement) => svg.append(make('text', { x: 0, y: 14 }, title));
  let reach = 0; // of the axis up and down. It stays while a person tries values, or nothing compares
  const chart = plot(box, (width) => {
    const frame = {
      label: phrase('#, for every value of the field. The words say the same for the value that is set.', title),
      x: [low, high] as const,
      height: isSmall(width) ? 320 : 460,
      top: 38,
      left: leftOf(width),
      right: RIGHT,
      xWords,
    };
    if (!isKnown()) return { ...frame, y: [-1, 1], yTicks: [], over };
    const line = lineOver(0, count, Math.ceil(count / MOST));
    const most = Math.max(...line.map(([, y]) => Math.abs(y))) || 1;
    if (most > reach || most < reach / 2.5) reach = most * 1.12;
    const here = Number(state.now[name]);
    const turn = firstTurn(line);
    const marks = [
      ...(turn ? [{ x: turn.at, y: 0, radius: 4 }] : []),
      { x: here, y: resultAt(here), radius: 8, colour: state.changed.has(name) ? 'var(--ink)' : 'var(--guess-line)' },
    ];
    return {
      ...frame,
      y: [-reach, reach],
      yWords: (value, places) => (value ? amount(value, places) : '0'),
      lines: [{ points: line }],
      marks,
      under: (svg, x, y) => {
        // With the points at nought: between two steps the colours would else leave the line.
        const whole = [...line, ...turns(line).map(({ at }): Point => [at, 0])].sort(([a], [b]) => a - b);
        for (const [colour, side] of [['--b1', Math.max], ['--a1', Math.min]] as const) {
          const edge = whole.map(([a, b]) => `${x(a)} ${y(side(0, b))}`).join('L');
          const d = `M${x(low)} ${y(0)}L${edge}L${x(line.at(-1)?.[0] ?? low)} ${y(0)}Z`;
          svg.append(make('path', { d, fill: `var(${colour})` }));
        }
      },
      over: (svg, x, y) => {
        const drawn = line.map(([a, b]): Point => [x(a), y(b)]);
        const within: Box = [leftOf(width), 20, width, y(-reach)];
        const taken = marks.map((mark): Box => {
          const [across, up, radius] = [x(mark.x), y(mark.y), mark.radius];
          return [across - radius, up - radius, across + radius, up + radius];
        });
        const write = (place: Place | undefined, style: string, look = '') => {
          if (!place) return; // the words of the page say it as well
          taken.push(place.box);
          place.rows.forEach((row, index) => svg.append(make('text', {
            x: place.x, y: place.box[1] + 14 + ROW * index, 'text-anchor': place.anchor, class: look, style,
          }, row)));
        };
        over(svg);
        const result = resultAt(here);
        const beside = placesBeside([x(here), y(result)], amount(result, placesFor(reach)), drawn, within, taken);
        write(beside.clear[0] ?? beside.all[0], 'font-weight:700;font-size:16px', 'dobby-halo');
        if (turn) {
          const [place] = turnWords(turn.between).flatMap((words) =>
            placesBeside([x(turn.at), y(0)], words, drawn, within, taken).clear);
          write(place, 'font-weight:500;font-size:14px', 'dobby-halo');
        }
        for (const [words, colour, below] of [[up, '--b3', -1], [down, '--a3', 1]] as const) {
          write(placeForSide(drawn, words, below, y(0), [y(reach), y(-reach)], taken),
            `font:600 ${isSmall(width) ? 15 : 16}px var(--sans);fill:var(${colour})`);
        }
      },
    };
  });

  if (box.contains(field)) lineUp(box, field);
  const { svg } = chart;
  svg.classList.add('dobby-chart-pull');
  const pull = (event: PointerEvent) => {
    const { left, width } = svg.getBoundingClientRect();
    const start = left + leftOf(width);
    const x = low + ((event.clientX - start) / (width - leftOf(width) - RIGHT)) * (high - low);
    set({ [name]: nearestIn(field, x) });
  };
  svg.addEventListener('pointerdown', (event) => {
    svg.setPointerCapture(event.pointerId);
    pull(event);
  });
  svg.addEventListener('pointermove', (event) => {
    if (event.buttons) pull(event);
  });
  on(chart.again);
}

/** The field stands below the chart, with its ends below the ends of the axis. */
function lineUp(box: HTMLElement, field: HTMLInputElement): void {
  const handle = 9; // half of its width
  const fit = () => {
    const left = leftOf(box.clientWidth) - handle;
    field.style.marginLeft = `${left}px`;
    field.style.width = `calc(100% - ${left + RIGHT - handle}px)`;
  };
  fit();
  new ResizeObserver(fit).observe(box);
}
