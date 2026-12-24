import { useState, type TextareaHTMLAttributes } from "react";
import AutoArea from "./AutoArea";
import { boldSegments } from "../lib/resumeStyle";

/** A text box that shows the resume's own bold phrases when you are not typing in it; click or Tab into it to edit plain text. */
export default function BoldAware({ bold = [], ...p }: TextareaHTMLAttributes<HTMLTextAreaElement> & { bold?: string[] }) {
  const [editing, setEditing] = useState(false);
  const segs = boldSegments(String(p.value ?? ""), bold);
  if (!editing && !p.disabled && segs.some((s) => s.bold)) {
    return (
      <div role="textbox" tabIndex={0} aria-label={p["aria-label"]} aria-multiline="false" className={`block whitespace-pre-wrap break-words ${p.className ?? ""}`} style={p.style}
        onFocus={() => setEditing(true)} onClick={() => setEditing(true)}>
        {segs.map((s, k) => (s.bold ? <strong key={k}>{s.text}</strong> : <span key={k}>{s.text}</span>))}
      </div>
    );
  }
  return <AutoArea {...p} autoFocus={editing} onBlur={(e) => { setEditing(false); p.onBlur?.(e); }} />;
}
