/**
 * Screen-space labels for 3D anchors without creating extra React roots.
 *
 * DOM label elements register a scene-space anchor; a projector inside the
 * Canvas (`LabelProjector`) moves them every frame. This keeps labels crisp
 * (real DOM text) and cheap (one transform write per label per frame).
 */

export interface LabelEntry {
  element: HTMLElement;
  anchor: [number, number, number] | null;
}

export const labelRegistry = new Map<string, LabelEntry>();

export function registerLabel(id: string, element: HTMLElement | null, anchor: [number, number, number] | null): void {
  if (!element) {
    labelRegistry.delete(id);
    return;
  }
  labelRegistry.set(id, { element, anchor });
}
