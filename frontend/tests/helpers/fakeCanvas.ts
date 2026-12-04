/**
 * Minimal recording stand-in for CanvasRenderingContext2D.
 *
 * It lets the renderer run in a plain Node test and makes its draw calls
 * assertable (which colours were filled, which labels were written, how many
 * rectangles were produced).
 */

export interface RecordedRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface RecordedFill {
  style: string;
  rects: RecordedRect[];
}

export interface RecordedText {
  text: string;
  x: number;
  y: number;
  font: string;
  style: string;
}

export class FakePath2D {
  readonly rects: RecordedRect[] = [];

  rect(x: number, y: number, width: number, height: number): void {
    this.rects.push({ x, y, width, height });
  }

  // The renderer only ever uses rect() on paths; the rest are no-ops.
  moveTo(): void {}
  lineTo(): void {}
  arcTo(): void {}
  closePath(): void {}
}

export class FakeCanvasContext {
  fillStyle = "#000000";
  strokeStyle = "#000000";
  lineWidth = 1;
  globalAlpha = 1;
  font = "";
  textAlign = "left";
  textBaseline = "alphabetic";

  readonly fills: RecordedFill[] = [];
  readonly strokes: RecordedFill[] = [];
  readonly texts: RecordedText[] = [];
  lineSegments = 0;

  private readonly stack: string[] = [];

  save(): void {
    this.stack.push(this.fillStyle);
  }

  restore(): void {
    this.stack.pop();
  }

  setTransform(): void {}

  fillRect(x: number, y: number, width: number, height: number): void {
    this.fills.push({ style: this.fillStyle, rects: [{ x, y, width, height }] });
  }

  strokeRect(x: number, y: number, width: number, height: number): void {
    this.strokes.push({ style: this.strokeStyle, rects: [{ x, y, width, height }] });
  }

  fill(path?: FakePath2D): void {
    this.fills.push({ style: this.fillStyle, rects: path ? [...path.rects] : [] });
  }

  stroke(path?: FakePath2D): void {
    this.strokes.push({ style: this.strokeStyle, rects: path ? [...path.rects] : [] });
  }

  beginPath(): void {}
  moveTo(): void {}
  lineTo(): void {
    this.lineSegments += 1;
  }
  arc(): void {}
  arcTo(): void {}
  closePath(): void {}
  setLineDash(): void {}

  measureText(text: string): { width: number } {
    return { width: text.length * 6 };
  }

  fillText(text: string, x: number, y: number): void {
    this.texts.push({ text, x, y, font: this.font, style: this.fillStyle });
  }

  /** All colours used in fill operations. */
  filledStyles(): Set<string> {
    return new Set(this.fills.map((entry) => entry.style));
  }

  strokedStyles(): Set<string> {
    return new Set(this.strokes.map((entry) => entry.style));
  }

  rectCount(): number {
    return this.fills.reduce((total, entry) => total + entry.rects.length, 0);
  }
}

/** Installs the Path2D stub the renderer needs and returns a fresh context. */
export function createFakeContext(): FakeCanvasContext {
  (globalThis as unknown as { Path2D: typeof FakePath2D }).Path2D = FakePath2D;
  return new FakeCanvasContext();
}
