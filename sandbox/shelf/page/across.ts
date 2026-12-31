// <figure data-chart="across" data-x="rate" data-y="ahead">: what comes out for every value of a
// field, with the points where the answer turns. `data-plain` is for a field of years.
import { make } from './dom.ts';
import { inputCalled } from './fields.ts';
import { clamp, number, placesFor, stepped } from './numbers.ts';
import { phrase } from './phrases.ts';
import { plot } from './plot.ts';
import type { Page } from './page.ts';

type Point = readonly [x: number, y: number];

/** Where a line goes through nought. */
export function turns(line: readonly Point[]): number[] {
  return line.slice(1).flatMap(([x, y], index) => {
    const [a, b] = line[index] ?? [x, y];
    return b > 0 === y > 0 ? [] : [a + ((x - a) * b) / (b - y)];
  });
}

const POINTS = 80;
const isSmall = (width: number): boolean => width < 480;
const leftOf = (width: number): number => (isSmall(width) ? 58 : 66);
const RIGHT = 10;

export function drawAcross(box: HTMLElement, page: Page): void {
  const { x: name = '', y: result = '', up = '', down = '', title = '' } = box.dataset;
  const { unit = '', xunit = '' } = box.dataset;
  const field = inputCalled(name);
  if (!field) throw new Error(`there is no field called ${name}`);
  const [low, high] = [Number(field.min), Number(field.max)];
  if (!(high > low)) throw new Error(`the field ${name} needs min and max`);
  const { state, set, on } = page;
  const resultAt = (x: number): number => {
    const value = state.withOthers({ [name]: x })[result];
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      throw new Error(`calc gives no figure called ${result}`);
    }
    return value;
  };
  const amount = (value: number, places: number) =>
    (value < 0 ? '−' : '') + unit + number(Math.abs(value), places);
  const xWords = (value: number, places: number) =>
    (box.dataset.plain === undefined ? number(value, places) : value.toFixed(places)) + xunit;

  let reach = 0; // of the axis up and down. It stays while a person tries values, or nothing compares
  const chart = plot(box, (width) => {
    const line = Array.from({ length: POINTS + 1 }, (_, index): Point => {
      const x = low + ((high - low) * index) / POINTS;
      return [x, resultAt(x)];
    });
    const most = Math.max(...line.map(([, y]) => Math.abs(y))) || 1;
    if (most > reach || most < reach / 2.5) reach = most * 1.12;
    const here = Number(state.now[name]);
    const turn = turns(line)[0];
    const near = turn !== undefined && Math.abs(turn - here) < (high - low) * 0.12;
    return {
      label: phrase('#, for every value of the field. The words say the same for the value that is set.', title),
      x: [low, high],
      y: [-reach, reach],
      height: isSmall(width) ? 320 : 460,
      top: 38,
      left: leftOf(width),
      right: RIGHT,
      yWords: (value, places) => (value ? amount(value, places) : '0'),
      xWords,
      lines: [{ points: line }],
      marks: [
        ...(turn === undefined ? [] : [{
          x: turn, y: 0, radius: 4, left: turn > high - (high - low) * 0.35,
          words: near ? '' : phrase('#: no difference', xWords(turn, Math.max(1, placesFor(high - low)))),
        }]),
        {
          x: here, y: resultAt(here), radius: 10, bold: true, words: amount(resultAt(here), placesFor(reach)),
          colour: state.changed.has(name) ? 'var(--ink)' : 'var(--guess-line)',
        },
      ],
      under: (svg, x, y) => {
        for (const [colour, side] of [['--b1', Math.max], ['--a1', Math.min]] as const) {
          const edge = line.map(([a, b]) => `${x(a)} ${y(side(0, b))}`).join('L');
          const d = `M${x(low)} ${y(0)}L${edge}L${x(high)} ${y(0)}Z`;
          svg.append(make('path', { d, fill: `var(${colour})` }));
        }
      },
      over: (svg, x, y) => {
        svg.append(make('text', { x: 0, y: 14 }, title));
        const mark: Point = [x(here), y(resultAt(here))];
        nameSide(svg, up, '--b3', -1, line.filter(([, b]) => b > 0));
        nameSide(svg, down, '--a3', 1, line.filter(([, b]) => b < 0));

        /** What it means to be on this side of nought, at the end of the chart where it is so. */
        function nameSide(
          into: SVGSVGElement, words: string, colour: string, below: 1 | -1, side: Point[],
        ): void {
          const [first, last] = [side[0], side.at(-1)];
          if (!first || !last || side.length < POINTS * 0.15) return;
          const atStart = first[0] === low;
          const edge = x(atStart ? low : high);
          const middle: Point = [edge + (atStart ? 60 : -60), y(0) + below * 20];
          if (Math.abs(mark[0] - middle[0]) < 130 && Math.abs(mark[1] - middle[1]) < 44) return;
          const cut = words.lastIndexOf(' ');
          const long = words.length * 8 > (x(last[0]) - x(first[0])) * 0.7 && cut > 0;
          const rows = long ? [words.slice(0, cut), words.slice(cut + 1)] : [words];
          rows.forEach((row, index) => into.append(make('text', {
            x: edge + (atStart ? 8 : -8),
            y: y(0) + (below > 0 ? 24 + 18 * index : -12 - 18 * (rows.length - 1 - index)),
            'text-anchor': atStart ? 'start' : 'end',
            style: `font:600 ${isSmall(into.clientWidth) ? 15 : 16}px var(--sans);fill:var(${colour})`,
          }, row)));
        }
      },
    };
  });

  if (box.contains(field)) lineUp(box, field);
  const { svg } = chart;
  svg.classList.add('chart-pull');
  const pull = (event: PointerEvent) => {
    const { left, width } = svg.getBoundingClientRect();
    const start = left + leftOf(width);
    const x = low + ((event.clientX - start) / (width - leftOf(width) - RIGHT)) * (high - low);
    const step = Number(field.step) || 1;
    const last = high - ((high - low) % step); // the highest value that a step leads to
    set({ [name]: clamp(stepped(x, step, low), low, last) });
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
