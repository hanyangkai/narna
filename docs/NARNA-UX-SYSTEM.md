# NARNA UX system

**Updated:** 2026-12-20

## Direction

Keep the existing NARNA surfaces. Improve the work the user actually does: continue a conversation, start from a role, and read a structured answer.

This slice does not replace the marketing site, shop, or desktop visual system.

## Ask web

- Conversation list with search, rename, delete, and resume.
- Last open conversation restores from `localStorage`.
- Empty state offers role templates. Choosing one installs a skill and fills the composer.
- Assistant answers render headings, lists, code, and safe links.
- Copy, retry, and stop sit next to the existing ADQA score, tools, and helpful/not helpful actions.
- Status text uses the real stream phases `start` and `reason`. It does not invent later phases.
- Enter sends. Shift+Enter keeps a newline. IME composition does not send.
- On narrow screens the history panel stays closed until History is opened.

## Desktop

- Ask keeps the redesigned light/dark shell.
- A conversation rail lists, searches, renames, deletes, and reopens local sessions.
- Welcome chips can install a role template.
- The last desktop session restores after reload.

## Accessibility notes

- History search and the composer have labels.
- Status uses `aria-live`.
- Reduced-motion preference disables smooth Ask scrolling.
- Focus styles continue to come from the existing button and input styles.

## Not yet redesigned

Home dashboard, projects, tasks, workflow editor, artifact workspace, approval center, and mobile-specific navigation for those areas are still future work.
