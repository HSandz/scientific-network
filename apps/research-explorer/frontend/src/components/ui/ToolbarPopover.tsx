/**
 * A toolbar button that opens a small panel of controls. It is a disclosure, not an ARIA menu:
 * the panel holds selects and a text field, so people move through it with Tab. Escape closes
 * it and returns focus to the button; a press outside closes it.
 */
import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";

export const ToolbarPopover: React.FC<{
  button: React.ReactNode;
  buttonProps?: React.ButtonHTMLAttributes<HTMLButtonElement> & { "data-testid"?: string };
  panelLabel: string;
  align?: "start" | "end";
  children: (close: () => void) => React.ReactNode;
}> = ({ button, buttonProps, panelLabel, align = "start", children }) => {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const close = useCallback(() => {
    // Focus must not be left inside content that is about to go.
    if (panel.current?.contains(document.activeElement)) trigger.current?.focus();
    setOpen(false);
  }, []);

  const place = useCallback(() => {
    const from = trigger.current?.getBoundingClientRect();
    const box = panel.current;
    if (!from || !box) return;
    const left = align === "end" ? from.right - box.offsetWidth : from.left;
    box.style.left = `${Math.max(8, Math.min(left, window.innerWidth - box.offsetWidth - 8))}px`;
    box.style.top = `${from.bottom + 6}px`;
    box.style.maxHeight = `${Math.max(160, window.innerHeight - from.bottom - 14)}px`;
  }, [align]);

  useLayoutEffect(() => {
    if (!open) return;
    // The top layer: no ancestor's overflow, containment or stacking can clip or move the panel.
    const box = panel.current;
    if (box?.showPopover && !box.matches(":popover-open")) box.showPopover();
    place();
  });
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      const target = e.target as Node;
      if (!panel.current?.contains(target) && !trigger.current?.contains(target)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // Only this panel closes: not the inspector or the filters behind it.
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener("pointerdown", outside);
    window.addEventListener("keydown", key, true);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("keydown", key, true);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place]);

  return (
    <div
      className="toolbar-popover"
      onBlur={(e) => {
        // Tabbing past the last control leaves the panel.
        if (open && e.relatedTarget && !e.currentTarget.contains(e.relatedTarget as Node)) setOpen(false);
      }}
    >
      <button
        {...buttonProps}
        ref={trigger}
        type="button"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((v) => !v)}
      >
        {button}
      </button>
      {open && (
        <div ref={panel} id={id} {...({ popover: "manual" } as object)} role="group" aria-label={panelLabel} className="toolbar-popover-panel">
          {children(close)}
        </div>
      )}
    </div>
  );
};
