import type { ElementType, ReactNode } from "react";
import { arrayMove } from "@dnd-kit/helpers";
import { DragDropProvider, type DragEndEvent } from "@dnd-kit/react";
import { isSortable, useSortable } from "@dnd-kit/react/sortable";

function Row({ id, index, handleLabel, as: Tag, children }: { id: string; index: number; handleLabel: string; as: ElementType; children: ReactNode }) {
  const { ref, handleRef, isDragging } = useSortable({ id, index });
  return (
    <Tag ref={ref} className={`dnd-row${isDragging ? " is-dragging" : ""}`}>
      <button type="button" ref={handleRef} className="dnd-handle" aria-label={handleLabel} title={handleLabel}>
        <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden="true"><circle cx="5" cy="3" r="1.4" /><circle cx="11" cy="3" r="1.4" /><circle cx="5" cy="8" r="1.4" /><circle cx="11" cy="8" r="1.4" /><circle cx="5" cy="13" r="1.4" /><circle cx="11" cy="13" r="1.4" /></svg>
      </button>
      {children}
    </Tag>
  );
}

/** Rows the person drags by the handle. The keyboard works too: Space picks a row up, arrows move it, Space drops it. */
export default function SortableList<T>({ items, idOf, render, onReorder, handleLabel, className, as = "ol", rowAs = "li" }: {
  items: T[];
  idOf: (item: T) => string;
  render: (item: T, index: number) => ReactNode;
  onReorder: (items: T[]) => void;
  handleLabel: string;
  className?: string;
  as?: ElementType;
  rowAs?: ElementType;
}) {
  const List = as;
  const drop = (event: DragEndEvent) => {
    const { source } = event.operation;
    if (event.canceled || !isSortable(source)) return;
    const { initialIndex, index } = source;
    if (initialIndex !== index) onReorder(arrayMove(items, initialIndex, index));
  };
  return (
    <DragDropProvider onDragEnd={drop}>
      <List className={className}>
        {items.map((item, index) => (
          <Row key={idOf(item)} id={idOf(item)} index={index} handleLabel={handleLabel} as={rowAs}>{render(item, index)}</Row>
        ))}
      </List>
    </DragDropProvider>
  );
}
