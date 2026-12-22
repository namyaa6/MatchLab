import { useLayoutEffect, useRef, type TextareaHTMLAttributes } from "react";

/** A one-line-looking text box that grows to fit its text, so long lines wrap instead of being cut off. Enter does not add a line. */
export default function AutoArea({ className = "", onKeyDown, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const fit = () => { const el = ref.current; if (el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`; } };
  useLayoutEffect(fit, [p.value]);
  useLayoutEffect(() => { window.addEventListener("resize", fit); return () => window.removeEventListener("resize", fit); }, []);
  return <textarea {...p} ref={ref} rows={1} className={`block resize-none overflow-hidden whitespace-pre-wrap break-words ${className}`}
    onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); onKeyDown?.(e); }} />;
}
