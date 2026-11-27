import { useEffect, useRef, type RefObject } from "react";

/**
 * Close a small popup on an outside click, when focus moves elsewhere, or on Escape,
 * which returns focus to the button that opened it.
 */
export function useDismiss<T extends HTMLElement>(open: boolean, close: () => void): RefObject<T> {
  const ref = useRef<T>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (e: Event) => {
      const target = e.target as Node;
      if (!ref.current || ref.current.contains(target)) return;
      // A click on a label inside the popup hands focus to a container of it; that is not leaving.
      if (e.type === "focusin" && target.contains(ref.current)) return;
      close();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // This Escape belongs to the menu: it must not also fold the docked conversation.
      e.stopPropagation();
      const trigger = ref.current?.querySelector<HTMLElement>("[aria-expanded]");
      close();
      trigger?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", key, true);
    };
  }, [open, close]);
  return ref;
}
