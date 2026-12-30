/** Pictures and PDF files, made in the browser from the same marks as the screen. */
import { pictureUrl } from "./boardsApi";
import { fontOf, itemBounds, pageOps, paperOf, roundRect, type Op } from "./draw";
import { union, type Box, type CanvasDoc, type Page } from "./model";

export type Sheet = { ops: Op[]; box: Box; paper: string };

/** What a page shows in a file. A whiteboard has no edge, so its content sets one. */
export function sheetOf(page: Page, doc: CanvasDoc, free: boolean, lang: string): Sheet {
  const ops = pageOps(page, doc.theme, lang);
  const items = new Map(page.items.map((item) => [item.id, item]));
  let box: Box = { x: 0, y: 0, w: doc.w, h: doc.h };
  if (free && page.items.length) {
    const all = union(page.items.map((item) => itemBounds(item, (id) => items.get(id))));
    box = { x: all.x - 48, y: all.y - 48, w: all.w + 96, h: all.h + 96 };
  }
  return { ops, box, paper: paperOf(page, doc.theme) };
}

async function paint({ ops, box, paper }: Sheet, scale: number): Promise<HTMLCanvasElement> {
  // Phones refuse a canvas past about 16 million dots.
  const by = Math.min(scale, Math.sqrt(16e6 / (box.w * box.h)), 8000 / Math.max(box.w, box.h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(box.w * by));
  canvas.height = Math.max(1, Math.round(box.h * by));
  const pen = canvas.getContext("2d")!;
  pen.fillStyle = paper;
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.setTransform(by, 0, 0, by, -box.x * by, -box.y * by);
  pen.lineJoin = "round";
  await Promise.all([fontOf(20), fontOf(20, true)].map((font) => document.fonts.load(font, "Việt").catch(() => [])));
  const pictures = new Map<string, HTMLImageElement>();
  await Promise.all([...new Set(ops.flatMap((op) => (op.k === "image" ? [op.id] : [])))].map(async (id) => {
    const image = new Image();
    image.src = await pictureUrl(id);
    await image.decode();
    pictures.set(id, image);
  }));
  for (const op of ops) {
    pen.globalAlpha = op.k === "path" ? op.opacity ?? 1 : 1;
    if (op.k === "text") {
      pen.font = fontOf(op.size, op.bold, op.italic);
      pen.textAlign = op.anchor === "middle" ? "center" : op.anchor === "end" ? "right" : "left";
      pen.fillStyle = op.fill;
      pen.fillText(op.s, op.x, op.y);
    } else if (op.k === "path") {
      const path = new Path2D(op.d);
      if (op.fill) { pen.fillStyle = op.fill; pen.fill(path); }
      if (op.stroke) {
        pen.strokeStyle = op.stroke;
        pen.lineWidth = op.width || 1;
        pen.lineCap = op.dash ? "butt" : "round";
        pen.setLineDash(op.dash ? [pen.lineWidth * 3, pen.lineWidth * 3] : []);
        pen.stroke(path);
      }
    } else {
      const image = pictures.get(op.id)!;
      const [w, h] = [image.naturalWidth, image.naturalHeight];
      const size = (op.fit === "cover" ? Math.max : Math.min)(op.w / w, op.h / h);
      pen.save();
      pen.clip(new Path2D(roundRect(op.x, op.y, op.w, op.h, op.radius)));
      pen.drawImage(image, op.x + (op.w - w * size) / 2, op.y + (op.h - h * size) / 2, w * size, h * size);
      pen.restore();
    }
  }
  return canvas;
}

const blobOf = (canvas: HTMLCanvasElement, type: string, quality?: number) => new Promise<Blob>((done, fail) => canvas.toBlob((blob) => (blob ? done(blob) : fail(new Error("no picture"))), type, quality));

export const png = async (sheet: Sheet) => blobOf(await paint(sheet, 2), "image/png");

/** A PDF with one picture on each page. */
export async function pdf(sheets: Sheet[]): Promise<Blob> {
  const pages = [];
  for (const sheet of sheets) {
    const canvas = await paint(sheet, 2);
    pages.push({ jpeg: new Uint8Array(await (await blobOf(canvas, "image/jpeg", 0.92)).arrayBuffer()), wide: canvas.width, tall: canvas.height, w: sheet.box.w * 0.75, h: sheet.box.h * 0.75 });
    canvas.width = 0;
  }
  return pdfOf(pages);
}

export function pdfOf(pages: Array<{ jpeg: Uint8Array; wide: number; tall: number; w: number; h: number }>): Blob {
  const parts: Uint8Array[] = [];
  const starts: number[] = [];
  let size = 0;
  const add = (piece: string | Uint8Array) => {
    const bytes = typeof piece === "string" ? new TextEncoder().encode(piece) : piece;
    parts.push(bytes);
    size += bytes.length;
  };
  const object = (n: number, body: string, stream?: Uint8Array) => {
    starts[n] = size;
    add(`${n} 0 obj\n${body}\n`);
    if (stream) { add("stream\n"); add(stream); add("\nendstream\n"); }
    add("endobj\n");
  };
  add("%PDF-1.4\n");
  object(1, "<< /Type /Catalog /Pages 2 0 R >>");
  object(2, `<< /Type /Pages /Count ${pages.length} /Kids [${pages.map((_, n) => `${3 + n * 3} 0 R`).join(" ")}] >>`);
  pages.forEach((page, n) => {
    const id = 3 + n * 3;
    // A PDF page may be at most 14400 points long.
    const fit = Math.min(1, 14000 / Math.max(page.w, page.h));
    const [w, h] = [(page.w * fit).toFixed(2), (page.h * fit).toFixed(2)];
    const draw = new TextEncoder().encode(`q ${w} 0 0 ${h} 0 0 cm /P Do Q`);
    object(id, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] /Resources << /XObject << /P ${id + 2} 0 R >> >> /Contents ${id + 1} 0 R >>`);
    object(id + 1, `<< /Length ${draw.length} >>`, draw);
    object(id + 2, `<< /Type /XObject /Subtype /Image /Width ${page.wide} /Height ${page.tall} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${page.jpeg.length} >>`, page.jpeg);
  });
  const table = size;
  const count = 3 + pages.length * 3;
  add(`xref\n0 ${count}\n0000000000 65535 f \n${Array.from({ length: count - 1 }, (_, n) => `${String(starts[n + 1]).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${count} /Root 1 0 R >>\nstartxref\n${table}\n%%EOF\n`);
  return new Blob(parts as BlobPart[], { type: "application/pdf" });
}

export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name.replace(/[\\/:*?"<>|]+/g, " ").trim() || "NARNA";
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Safari reads the address after the click returns.
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
