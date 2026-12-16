// Series colors: the validated categorical palette of the dataviz method, in
// its fixed order, which keeps neighbors apart for color-blind readers. A
// graph gives each series the next free slot the first time it sees it, and
// keeps it, so a series keeps its color when filters change the others.
// Other and none are context, not series: they are gray.

export const SERIES_COLORS = [
  "#257de0",
  "#f47230",
  "#00b894",
  "#f2a600",
  "#ee7fac",
  "#008a17",
  "#6a4ce2",
  "#ec4647",
];
export const CONTEXT_COLOR = "#9a9a9a";

export class ColorSlots {
  private slots = new Map<string, number>();

  color(key: string, context: boolean): string {
    if (context) {
      return CONTEXT_COLOR;
    }
    let slot = this.slots.get(key);
    if (slot === undefined) {
      slot = this.slots.size;
      this.slots.set(key, slot);
    }
    // Past the palette, series repeat; max_slices keeps a line's slices
    // within it.
    return SERIES_COLORS[slot % SERIES_COLORS.length];
  }
}
