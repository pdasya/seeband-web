/**
 * The theme menu's opening and closing, for both wrappers, on the markup they share. The button
 * opens and closes it, and so does the pointer; Escape, a choice, a click elsewhere or focus
 * leaving close it (WCAG 1.4.13: content on hover can be dismissed).
 */
export const bindThemeMenu = (menu: HTMLElement): (() => void) => {
  const trigger = menu.querySelector<HTMLButtonElement>(
    ".sb-header__theme-trigger",
  );
  const doc = menu.ownerDocument;
  const setOpen = (open: boolean) => {
    menu.toggleAttribute("data-open", open);
    trigger?.setAttribute("aria-expanded", String(open));
  };
  // Hides the menu the pointer holds open too, until the pointer leaves.
  const dismiss = () => {
    setOpen(false);
    menu.toggleAttribute("data-dismissed", menu.matches(":hover"));
  };
  const onTrigger = () => {
    const open = !menu.hasAttribute("data-open");
    setOpen(open);
    menu.toggleAttribute("data-dismissed", !open && menu.matches(":hover"));
  };
  const onClick = (event: MouseEvent) => {
    if ((event.target as Element | null)?.closest("[data-theme-choice]")) {
      dismiss();
    }
  };
  const onKey = (event: KeyboardEvent) => {
    if (
      event.key !== "Escape" ||
      !(menu.hasAttribute("data-open") || menu.matches(":hover"))
    ) {
      return;
    }
    const focused = menu.contains(doc.activeElement);
    dismiss();

    if (focused) {
      trigger?.focus();
    }
  };
  const onLeave = () => {
    menu.removeAttribute("data-dismissed");
  };
  const onOutside = (event: Event) => {
    if (!menu.contains(event.target as Node)) {
      setOpen(false);
    }
  };
  trigger?.addEventListener("click", onTrigger);
  menu.addEventListener("click", onClick);
  doc.addEventListener("keydown", onKey);
  menu.addEventListener("pointerleave", onLeave);
  doc.addEventListener("pointerdown", onOutside);
  doc.addEventListener("focusin", onOutside);

  return () => {
    trigger?.removeEventListener("click", onTrigger);
    menu.removeEventListener("click", onClick);
    doc.removeEventListener("keydown", onKey);
    menu.removeEventListener("pointerleave", onLeave);
    doc.removeEventListener("pointerdown", onOutside);
    doc.removeEventListener("focusin", onOutside);
  };
};
