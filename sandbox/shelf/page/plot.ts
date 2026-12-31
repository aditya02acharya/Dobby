import { make } from './dom.ts';
import { type Drawing, drawing } from './drawing.ts';
import { number, placesOf } from './numbers.ts';
import { type Range, scale, ticks } from './scales.ts';

type Point = readonly [x: number, y: number];
type Scale = (value: number) => number;

export interface PlotOptions {
  /** Says in words what the chart shows. */
  label: string;
  x: Range;
  y: Range;
  height?: number;
  left?: number;
  right?: number;
  top?: number;
  xTicks?: number[];
  yTicks?: number[];
  /** How a value on an axis is written: with `places`, no two of them are rounded to the same. */
  xWords?: (value: number, places: number) => string;
  yWords?: (value: number, places: number) => string;
  /** `width` in units of x. */
  bars?: { x: number; y: number; from?: number; width: number; colour: string }[];
  lines?: { points: Point[]; colour?: string; width?: number }[];
  marks?: { x: number; y: number; words?: string; colour?: string; radius?: number; bold?: boolean;
    /** The words stand on the left of the mark. */ left?: boolean }[];
  /** Whatever else belongs into the drawing, below and above the rest. */
  under?: (svg: SVGSVGElement, x: Scale, y: Scale) => void;
  over?: (svg: SVGSVGElement, x: Scale, y: Scale) => void;
}

/** Lines, bars and points on common axes, named on the spot. `get(width)` gives what to draw. */
export function plot(box: HTMLElement, get: (width: number) => PlotOptions): Drawing {
  const height = (width: number) =>
    get(width).height ?? Math.max(220, Math.min(380, width * 0.55));
  return drawing(box, height, (svg, width, tall) => {
    const options = get(width);
    const { left = 44, right = 12, top = 16 } = options;
    const x = scale(options.x, left, width - right);
    const y = scale(options.y, tall - 26, top);
    options.under?.(svg, x, y);
    drawAxes(svg, options, x, y, width, tall);
    for (const bar of options.bars ?? []) {
      const [start, end] = [y(bar.from ?? 0), y(bar.y)];
      svg.append(make('rect', {
        x: x(bar.x - bar.width / 2), width: x(bar.width) - x(0),
        y: Math.min(start, end), height: Math.max(1, Math.abs(start - end)), fill: bar.colour,
      }));
    }
    for (const line of options.lines ?? []) {
      const d = line.points.map(([a, b]) => `${x(a).toFixed(1)} ${y(b).toFixed(1)}`).join('L');
      svg.append(make('path', {
        d: `M${d}`, fill: 'none', stroke: line.colour ?? 'var(--text)',
        'stroke-width': line.width ?? 2.5, 'stroke-linejoin': 'round',
      }));
    }
    for (const mark of options.marks ?? []) {
      const at = x(mark.x);
      const before = mark.left ?? at > width * 0.62;
      svg.append(
        make('circle', {
          cx: at, cy: y(mark.y), r: mark.radius ?? 5, fill: mark.colour ?? 'var(--text)',
          stroke: 'var(--sheet)', 'stroke-width': 2,
        }),
        make('text', {
          x: at + (before ? -13 : 13), y: y(mark.y) - 12, class: 'halo',
          'text-anchor': before ? 'end' : 'start',
          style: `font-weight:${mark.bold ? 700 : 500};font-size:${mark.bold ? 16 : 14}px`,
        }, mark.words),
      );
    }
    options.over?.(svg, x, y);
  }, get(600).label);
}

function drawAxes(
  svg: SVGSVGElement, options: PlotOptions, x: Scale, y: Scale, width: number, height: number,
): void {
  const { left = 44, right = 12, xWords = String, yWords = number } = options;
  const yTicks = options.yTicks ?? ticks(options.y, height < 200 ? 3 : 5);
  for (const value of yTicks) {
    svg.append(
      make('line', {
        x1: left, x2: width - right, y1: y(value), y2: y(value),
        stroke: 'var(--rule)', 'stroke-width': value ? 0.6 : 1.6,
      }),
      make('text', { x: left - 8, y: y(value) + 5, 'text-anchor': 'end', class: 'chart-axis' }, yWords(value, placesOf(yTicks))),
    );
  }
  const xTicks = options.xTicks ?? ticks(options.x, width / 90);
  for (const value of xTicks) {
    svg.append(
      make('text', { x: x(value), y: height - 6, 'text-anchor': 'middle', class: 'chart-axis' }, xWords(value, placesOf(xTicks))));
  }
}
