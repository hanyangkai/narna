import type { ReactNode } from "react";
import { DragDropProvider, useDraggable, useDroppable } from "@dnd-kit/react";
import { Num } from "../fx/Num";

type Column = { id: string; label: string };

function Card({ id, children }: { id: string; children: ReactNode }) {
  const { ref, isDragging } = useDraggable({ id });
  return <article ref={ref} className={`app-kanban-card is-draggable${isDragging ? " is-dragging" : ""}`}>{children}</article>;
}

function Lane({ column, count, children }: { column: Column; count: number; children: ReactNode }) {
  const { ref, isDropTarget } = useDroppable({ id: column.id });
  return (
    <section ref={ref} className={`is-${column.id}${isDropTarget ? " is-over" : ""}`}>
      <h4>{column.label}<span className="app-kanban-count"><Num value={count} /></span></h4>
      {children}
    </section>
  );
}

/** A board whose cards move between columns by dragging. The buttons on each card stay for touch and keyboard. */
export default function Kanban<T>({ columns, items, idOf, columnOf, render, onMove }: {
  columns: Column[];
  items: T[];
  idOf: (item: T) => string;
  columnOf: (item: T) => string;
  render: (item: T) => ReactNode;
  onMove: (id: string, column: string) => void;
}) {
  return (
    <DragDropProvider
      onDragEnd={(event) => {
        const { source, target } = event.operation;
        if (event.canceled || !source || !target) return;
        const id = String(source.id);
        const item = items.find((row) => idOf(row) === id);
        const next = String(target.id);
        if (item && columnOf(item) !== next && columns.some((column) => column.id === next)) onMove(id, next);
      }}
    >
      <div className="app-kanban">
        {columns.map((column) => {
          const rows = items.filter((item) => columnOf(item) === column.id);
          return (
            <Lane key={column.id} column={column} count={rows.length}>
              {rows.map((item) => <Card key={idOf(item)} id={idOf(item)}>{render(item)}</Card>)}
            </Lane>
          );
        })}
      </div>
    </DragDropProvider>
  );
}
