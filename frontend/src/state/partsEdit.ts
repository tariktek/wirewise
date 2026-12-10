import type { Bom, CatalogPart } from '../api/types';

export type PartEdits = { removed: Set<string>; swaps: Record<string, string> };
export const noEdits = (): PartEdits => ({ removed: new Set(), swaps: {} });
export const isEdited = (edits: PartEdits) => edits.removed.size > 0 || Object.keys(edits.swaps).length > 0;
export const isBoard = (part: { instance_id: string; category?: string | null }) => part.instance_id === 'board' || part.category === 'board';

/** The parts list with the user's removals and swaps. A swapped part gets an instance id that matches
 * its new type (the board keeps "board"); name and category are filled in again by the server. */
export function editedBom(bom: Bom, edits: PartEdits, catalog: CatalogPart[]): Bom {
  const copy: Bom = JSON.parse(JSON.stringify(bom));
  const known = new Set(catalog.map(part => part.id));
  const taken = new Set(copy.components.map(part => part.instance_id));
  const freshId = (to: string) => {
    const base = to.split('_')[0];
    let k = 1;
    while (taken.has(base + k)) k++;
    taken.add(base + k);
    return base + k;
  };
  copy.components = copy.components.filter(part => !edits.removed.has(part.instance_id)).map(part => {
    const to = edits.swaps[part.instance_id];
    if (!to || !known.has(to)) return part;
    const instance_id = isBoard(part) ? part.instance_id : freshId(to);
    return { ...part, instance_id, id: to, name: null, category: null, learned: false, verified: false, source_url: null };
  });
  const swappedFrom = new Set(Object.keys(edits.swaps).map(iid => bom.components.find(part => part.instance_id === iid)?.id));
  copy.alternatives = (copy.alternatives ?? []).filter(alt => !swappedFrom.has(alt.replace_id));
  return copy;
}
