import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import { useRef, useState } from "react";
import { askDoc, canEdit, downloadDoc, type OpenDoc, saveDoc } from "./docsApi";
import { applyMarkdown, chosenRange, extensions, mergeMarkdown, putMarkdown, type Range, rangeMarkdown } from "./markdown";
import { AskPanel, NotesPanel, PeoplePanel, VersionsPanel } from "./Panels";
import { DocHead, Item, Menu, type PanelName } from "./Shell";
import { useDocText } from "./text";
import { useLiveDoc } from "./useLiveDoc";

type Mode = "part" | "insert" | "all";

/** The document as it will look, without editing. */
export function DocView({ markdown }: { markdown: string }) {
  const editor = useEditor({ extensions: extensions(), editable: false, onCreate: ({ editor: made }) => applyMarkdown(made as Editor, markdown) }, [markdown]);
  return <EditorContent editor={editor} className="docs-page is-small" />;
}

function Tools({ editor }: { editor: Editor }) {
  const { x } = useDocText();
  const [link, setLink] = useState<string | null>(null);
  const on = useEditorState({
    editor,
    selector: ({ editor: now }) => ({
      bold: now.isActive("bold"), italic: now.isActive("italic"), underline: now.isActive("underline"), strike: now.isActive("strike"),
      bullets: now.isActive("bulletList"), numbers: now.isActive("orderedList"), tasks: now.isActive("taskList"), quote: now.isActive("blockquote"),
      link: now.isActive("link"), table: now.isActive("table"), level: [1, 2, 3].find((level) => now.isActive("heading", { level })) || 0,
      undo: now.can().undo(), redo: now.can().redo(),
    }),
  });
  const run = () => editor.chain().focus();
  const button = (label: string, text: React.ReactNode, act: () => void, active = false, disabled = false) => (
    <button type="button" key={label} title={label} aria-label={label} aria-pressed={active} disabled={disabled} onMouseDown={(event) => event.preventDefault()} onClick={act}>{text}</button>
  );
  const styles = [x.text, x.h1, x.h2, x.h3];
  const setHref = () => {
    const href = (link || "").trim();
    if (href) run().extendMarkRange("link").setLink({ href: /^[a-z]+:/i.test(href) ? href : `https://${href}` }).run();
    setLink(null);
  };
  return (
    <div className="docs-tools" role="toolbar" aria-label={x.toolbar}>
      {button(x.undo, "↶", () => run().undo().run(), false, !on.undo)}
      {button(x.redo, "↷", () => run().redo().run(), false, !on.redo)}
      <Menu label={<>{styles[on.level]} ▾</>} title={x.style} className="docs-style">
        {styles.map((name, level) => <Item key={name} on={on.level === level} onClick={() => (level ? run().setHeading({ level: level as 1 | 2 | 3 }).run() : run().setParagraph().run())}>{name}</Item>)}
      </Menu>
      {button(x.bold, <b>B</b>, () => run().toggleBold().run(), on.bold)}
      {button(x.italic, <i>I</i>, () => run().toggleItalic().run(), on.italic)}
      {button(x.underline, <u>U</u>, () => run().toggleUnderline().run(), on.underline)}
      {button(x.strike, <s>S</s>, () => run().toggleStrike().run(), on.strike)}
      {button(x.bullets, "•≡", () => run().toggleBulletList().run(), on.bullets)}
      {button(x.numbers, "1≡", () => run().toggleOrderedList().run(), on.numbers)}
      {button(x.tasks, "☑", () => run().toggleTaskList().run(), on.tasks)}
      {button(x.quote, "❝", () => run().toggleBlockquote().run(), on.quote)}
      {button(x.rule, "—", () => run().setHorizontalRule().run())}
      {button(x.link, "🔗", () => setLink(link === null ? String(editor.getAttributes("link").href || "") : null), on.link)}
      {on.table ? (
        <Menu label={<>{x.table} ▾</>} title={x.table}>
          <Item onClick={() => run().addRowAfter().run()}>{x.addRow}</Item>
          <Item onClick={() => run().addColumnAfter().run()}>{x.addCol}</Item>
          <Item onClick={() => run().deleteRow().run()}>{x.dropRow}</Item>
          <Item onClick={() => run().deleteColumn().run()}>{x.dropCol}</Item>
          <Item onClick={() => run().deleteTable().run()}>{x.dropTable}</Item>
        </Menu>
      ) : button(x.table, x.table, () => run().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run())}
      {link !== null && (
        <form className="docs-link" onSubmit={(event) => { event.preventDefault(); setHref(); }}>
          <input autoFocus value={link} placeholder={x.linkHint} aria-label={x.link} onChange={(event) => setLink(event.target.value)} onKeyDown={(event) => { if (event.key === "Escape") setLink(null); }} />
          <button type="submit">{x.linkSet}</button>
          {on.link && <button type="button" onClick={() => { run().extendMarkRange("link").unsetLink().run(); setLink(null); }}>{x.linkDrop}</button>}
        </form>
      )}
    </div>
  );
}

export default function DocEditor({ doc, apiKey, first }: { doc: OpenDoc; apiKey: string; first?: string }) {
  const { x } = useDocText();
  const [title, setTitle] = useState(doc.title);
  const [panel, setPanel] = useState<PanelName>(first ? "ask" : "");
  const [mode, setMode] = useState<Mode | null>(null);
  // Where the proposal goes. It moves along when the text around it changes.
  const place = useRef<{ mode: Mode; range: Range } | null>(null);
  const changed = useRef<() => void>(() => undefined);

  const editor = useEditor({
    extensions: extensions(x.start),
    editable: canEdit(doc),
    editorProps: { attributes: { class: "docs-text", "aria-label": x.doc, spellcheck: "false" } },
    onCreate: ({ editor: made }) => applyMarkdown(made as Editor, doc.content),
    onTransaction: ({ transaction }) => {
      if (!transaction.docChanged) return;
      if (place.current) {
        const { range } = place.current;
        place.current.range = { from: transaction.mapping.map(range.from, 1), to: Math.max(transaction.mapping.map(range.from, 1), transaction.mapping.map(range.to, -1)) };
      }
      if (!transaction.getMeta("remote")) changed.current();
    },
  });
  const live = useLiveDoc(doc, apiKey, {
    read: () => editor.getMarkdown(),
    apply: (content) => applyMarkdown(editor, content),
    merge: (base, mine, theirs) => mergeMarkdown(editor, base, mine, theirs),
  }, setTitle);
  changed.current = live.touch;

  const picked = useEditorState({ editor, selector: ({ editor: now }) => ({ text: chosenRange(now) ? rangeMarkdown(now, chosenRange(now)!) : "", empty: now.isEmpty }) });
  const chosen: Mode = picked.empty ? "all" : mode ?? (picked.text ? "part" : "all");
  const ask = async (instruction: string) => {
    await live.save();
    const { from } = editor.state.selection;
    const range = chosen === "part" ? chosenRange(editor) : chosen === "insert" ? { from, to: from } : { from: 0, to: editor.state.doc.content.size };
    if (!range) throw new Error("nothing is selected");
    place.current = { mode: chosen, range };
    const out = await askDoc(apiKey, doc.id, {
      instruction, mode: chosen,
      selection: chosen === "part" ? rangeMarkdown(editor, range) : undefined,
      before: chosen === "insert" ? rangeMarkdown(editor, { from: 0, to: from }) : undefined,
    });
    return out.text || "";
  };
  const use = (markdown: string) =>
    live.changeByNarna(() => {
      const target = place.current;
      if (!target) return;
      if (target.mode === "all") {
        const heading = /^#\s+(.+)$/m.exec(markdown)?.[1].replace(/[*_\\]/g, "").trim();
        putMarkdown(editor, { from: 0, to: editor.state.doc.content.size }, markdown);
        if (!title && heading) nameIt(heading.slice(0, 160));
      } else putMarkdown(editor, target.range, markdown);
      place.current = null;
      setMode(null);
      if (window.innerWidth < 900) setPanel("");
    });
  const nameIt = (name: string) => {
    setTitle(name);
    saveDoc(apiKey, doc.id, { title: name }).catch(() => undefined);
  };
  const file = (label: string, format: string) => ({ label, get: () => downloadDoc(apiKey, { id: doc.id, title: title || x.untitledDoc }, format) });
  const modes: Array<[Mode, string]> = [["part", x.askPart], ["insert", x.askInsert], ["all", x.askAll]];

  return (
    <div className="docs-editor">
      <DocHead doc={doc} title={title} onTitle={setTitle} apiKey={apiKey} live={live} panel={panel} onPanel={setPanel} files={[file(x.fileWord, "docx"), file(x.filePdf, "pdf"), file(x.fileMd, "md")]} />
      {canEdit(doc) && <Tools editor={editor} />}
      <div className="docs-body">
        <div className="docs-scroll" onClick={(event) => { if (event.target === event.currentTarget) editor.commands.focus("end"); }}>
          <EditorContent editor={editor} className="docs-page" />
        </div>
        {panel === "ask" && (
          <AskPanel<string> first={first} hint={picked.empty ? x.askNewHint : x.askHint} onClose={() => setPanel("")} ask={ask} use={use}
            blocked={chosen === "part" && !picked.text ? x.nothing : undefined}
            show={(markdown) => <DocView markdown={markdown} />}
            about={picked.empty ? null : (
              <>
                <div className="docs-modes" role="radiogroup" aria-label={x.ask}>
                  {modes.map(([id, label]) => <button key={id} type="button" role="radio" aria-checked={chosen === id} onMouseDown={(event) => event.preventDefault()} onClick={() => setMode(id)}>{label}</button>)}
                </div>
                {chosen === "part" && picked.text && <p className="docs-hint">{x.selected}: “{picked.text.slice(0, 120)}{picked.text.length > 120 ? "…" : ""}”</p>}
              </>
            )} />
        )}
        {panel === "people" && <PeoplePanel doc={doc} apiKey={apiKey} onClose={() => setPanel("")} />}
        {panel === "notes" && <NotesPanel doc={doc} apiKey={apiKey} spot={picked.text.slice(0, 300)} onClose={() => setPanel("")} />}
        {panel === "versions" && <VersionsPanel doc={doc} apiKey={apiKey} live={live} show={(content) => <DocView markdown={content} />} onClose={() => setPanel("")} />}
      </div>
    </div>
  );
}
