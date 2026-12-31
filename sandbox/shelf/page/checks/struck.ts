// Lines of a drawing that run through the letters of a word. The lines near a word are drawn once
// more, on a canvas as large as the word, and then its letters are looked at.
import { all } from '../dom.ts';
import { listed } from './words.ts';

const UNDRAWN = 'defs, clipPath, mask, marker, pattern, symbol';
const SHAPES = 'path, line, polyline, polygon, rect, circle, ellipse';
const MOST = 2000; // pixels of a word that are looked at, in each direction

interface Shape {
  shape: SVGGeometryElement;
  /** How many parts of the drawing were painted before it. */
  order: number;
  box: DOMRect;
  look: CSSStyleDeclaration;
}

export function struckWords(): string[] {
  const pen = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  if (!pen) return [];
  const struck: string[] = [];
  for (const svg of all<SVGSVGElement>('main svg')) {
    if (svg.parentElement?.closest('svg')) continue;
    const parts = all<SVGGraphicsElement>(`text, ${SHAPES}`, svg).filter(isSeen);
    const shapes = parts.flatMap((shape, order) => shape instanceof SVGGeometryElement
      ? [{ shape, order, box: shape.getBoundingClientRect(), look: getComputedStyle(shape) }] : []);
    const lines = shapes.filter(isLine);
    parts.forEach((text, order) => {
      if (!(text instanceof SVGTextElement) || !text.textContent?.trim() || hasHalo(text)) return;
      const words = text.getBoundingClientRect();
      const cover = shapes.findLast((each) => each.order < order && covers(each, words))?.order ?? 0;
      const near = lines.filter((line) => line.order >= cover && touches(line.box, words) && !isGround(line, words));
      if (near.length && isStruck(text, near.map(({ shape }) => shape), pen)) struck.push(text.textContent);
    });
  }
  if (!struck.length) return [];
  return [`drawing: a line runs through ${listed(struck)}. Lead it around the word, or move the word`];
}

const isSeen = (element: SVGGraphicsElement): boolean =>
  !element.closest(UNDRAWN) && element.checkVisibility({ opacityProperty: true, visibilityProperty: true });

const isPainted = (colour: string): boolean =>
  colour !== 'none' && !/^rgba\(.*, 0\)$/.test(colour);

const isLine = ({ look: { stroke, strokeOpacity, strokeWidth } }: Shape): boolean =>
  isPainted(stroke) && parseFloat(strokeOpacity) > 0 && parseFloat(strokeWidth) > 0;

const touches = (one: DOMRect, other: DOMRect): boolean =>
  one.left <= other.right && one.right >= other.left && one.top <= other.bottom && one.bottom >= other.top;

/** Letters with an edge in the colour of the ground stand free of what runs below them. */
function hasHalo(text: SVGTextElement): boolean {
  const { paintOrder, stroke, strokeWidth } = getComputedStyle(text);
  return paintOrder.startsWith('stroke') && isPainted(stroke) && parseFloat(strokeWidth) >= 2;
}

const scaleOf = ({ a, b, c, d }: DOMMatrix): number => Math.sqrt(Math.abs(a * d - b * c));

/** As wide as the letters are high it is a ground for them, such as a bar. */
const isGround = ({ shape, look }: Shape, words: DOMRect): boolean =>
  parseFloat(look.strokeWidth) * scaleOf(shape.getScreenCTM() ?? new DOMMatrix()) > words.height * 0.6;

/** Something that is painted below a word hides the lines that were there before. */
function covers({ shape, box, look: { fill, fillOpacity } }: Shape, words: DOMRect): boolean {
  const holds = box.left <= words.left + 1 && box.right >= words.right - 1 &&
    box.top <= words.top + words.height * 0.3 && box.bottom >= words.bottom - words.height * 0.26;
  if (!holds || !isPainted(fill) || Number(fillOpacity) < 0.9) return false;
  const middle = new DOMPoint((words.left + words.right) / 2, (words.top + words.bottom) / 2);
  return shape.isPointInFill(middle.matrixTransform(shape.getScreenCTM()?.inverse()));
}

function isStruck(text: SVGTextElement, lines: SVGGeometryElement[], pen: CanvasRenderingContext2D): boolean {
  const own = text.getScreenCTM();
  const { x, y, width, height } = text.getBBox();
  const size = own ? scaleOf(own) : 0; // pixels for one unit of the text
  if (!own || !size || !width || !height) return false;
  const { canvas } = pen;
  [canvas.width, canvas.height] = [Math.min(MOST, Math.ceil(width * size)), Math.min(MOST, Math.ceil(height * size))];
  const toCanvas = new DOMMatrix().scale(size).translate(-x, -y).multiply(own.inverse());
  for (const line of lines) {
    pen.save();
    clip(pen, line, toCanvas);
    const to = toCanvas.multiply(line.getScreenCTM() ?? undefined);
    pen.setTransform(to);
    pen.lineWidth = 1.5 / (scaleOf(to) || 1);
    pen.stroke(outlineOf(line));
    pen.restore();
  }
  const { data } = pen.getImageData(0, 0, canvas.width, canvas.height);
  const isInk = (across: number, down: number): boolean =>
    across < canvas.width && down < canvas.height && (data[(down * canvas.width + across) * 4 + 3] ?? 0) > 100;
  const signs = text.textContent ?? '';
  for (let index = 0; index < text.getNumberOfChars(); index += 1) {
    if (!signs[index]?.trim()) continue;
    const letter = text.getExtentOfChar(index);
    const [left, right] = [(letter.x - x) * size + 1, (letter.x + letter.width - x) * size - 1];
    // Between the top of a letter and its foot, so that a line under a word is none.
    const [top, foot] = [0.3, 0.74].map((part) => (letter.y + letter.height * part - y) * size) as [number, number];
    for (let down = Math.ceil(top); down < foot; down += 1) {
      for (let across = Math.ceil(left); across < right; across += 1) if (isInk(across, down)) return true;
    }
  }
  return false;
}

/** Leaves out what the drawing cuts off, such as a curve beyond the axes of a chart. */
function clip(pen: CanvasRenderingContext2D, line: SVGGeometryElement, toCanvas: DOMMatrix): void {
  for (let around: Element | null = line; around instanceof SVGGraphicsElement; around = around.parentElement) {
    const id = /^url\("#(.+)"\)$/.exec(getComputedStyle(around).clipPath)?.[1];
    const clipPath = id ? document.getElementById(id) : null;
    if (!(clipPath instanceof SVGClipPathElement) || clipPath.clipPathUnits.baseVal !== 1) continue;
    const area = new Path2D();
    for (const shape of all<SVGGeometryElement>(SHAPES, clipPath)) {
      area.addPath(outlineOf(shape), shape.transform.baseVal.consolidate()?.matrix);
    }
    pen.setTransform(toCanvas.multiply(around.getScreenCTM() ?? undefined));
    pen.clip(area);
  }
}

function outlineOf(shape: SVGGeometryElement): Path2D {
  if (shape instanceof SVGPathElement) return new Path2D(shape.getAttribute('d') ?? '');
  if (shape instanceof SVGPolylineElement || shape instanceof SVGPolygonElement) {
    const end = shape instanceof SVGPolygonElement ? 'Z' : '';
    return new Path2D(`M${shape.getAttribute('points') ?? ''}${end}`);
  }
  // The others are short to walk along, and may be written in per cent.
  const outline = new Path2D();
  const long = shape.getTotalLength();
  const steps = shape instanceof SVGLineElement ? 1 : 200;
  for (let step = 0; step <= steps; step += 1) {
    const { x, y } = shape.getPointAtLength((long * step) / steps);
    outline.lineTo(x, y);
  }
  return outline;
}
