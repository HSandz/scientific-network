import { useEffect, useRef, type RefObject } from "react";

/** Close a small menu on an outside click or Escape, returning focus to the button that opened it. */
export function useDismiss<T extends HTMLElement>(open: boolean, close: () => void): RefObject<T> {
  const ref = useRef<T>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: PointerEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) close();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // This Escape belongs to the menu: it must not also fold the docked conversation.
      e.stopPropagation();
      const trigger = ref.current?.querySelector<HTMLElement>("[aria-expanded]");
      close();
      trigger?.focus();
    };
    document.addEventListener("pointerdown", down);
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("pointerdown", down);
      document.removeEventListener("keydown", key, true);
    };
  }, [open, close]);
  return ref;
}
