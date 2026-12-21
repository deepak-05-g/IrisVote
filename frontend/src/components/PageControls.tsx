import { Button } from "./ui/button";

export default function PageControls({ label, cursors, next, onChange }: {
  label: string; cursors: number[]; next?: number; onChange: (cursors: number[]) => void;
}) {
  return (
    <nav className="form-actions" aria-label={label}>
      <Button type="button" disabled={!cursors.length} onClick={() => onChange(cursors.slice(0, -1))}>Previous page</Button>
      <span role="status">Page {cursors.length + 1}</span>
      <Button type="button" disabled={next === undefined} onClick={() => { if (next !== undefined) onChange([...cursors, next]); }}>Next page</Button>
    </nav>
  );
}
