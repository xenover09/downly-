import React, { useCallback, useEffect, useRef, useState } from "react";
import { ClipboardPaste, Copy, Scissors, TextSelect } from "lucide-react";

/**
 * Right-click menu (Paste / Copy / Cut / Select All) for text inputs.
 *
 * The desktop shell (pywebview/WebView2) shows no native context menu, so
 * right-clicking the link search box offered no Paste option. This renders
 * a small custom menu for inputs/textareas in the desktop app only; in a
 * normal browser the native menu is left completely untouched.
 */

type EditableElement = HTMLInputElement | HTMLTextAreaElement;

interface MenuState {
  x: number;
  y: number;
  target: EditableElement;
  hasSelection: boolean;
  readOnly: boolean;
}

function isDesktopApp(): boolean {
  return typeof window !== "undefined" && Boolean((window as { pywebview?: unknown }).pywebview);
}

function isEditable(target: EventTarget | null): target is EditableElement {
  if (target instanceof HTMLTextAreaElement) return true;
  if (target instanceof HTMLInputElement) {
    return ["", "text", "search", "url", "email", "tel", "password"].includes(target.type);
  }
  return false;
}

/** Set value through the native setter so React controlled inputs update. */
function setNativeValue(el: EditableElement, value: string): void {
  const proto =
    el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  if (setter) setter.call(el, value);
  else el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

function insertText(el: EditableElement, text: string): void {
  const start = el.selectionStart ?? el.value.length;
  const end = el.selectionEnd ?? el.value.length;
  const next = el.value.slice(0, start) + text + el.value.slice(end);
  setNativeValue(el, next);
  const cursor = start + text.length;
  el.focus();
  try {
    el.setSelectionRange(cursor, cursor);
  } catch {
    /* some input types do not support selection ranges */
  }
}

async function readClipboard(): Promise<string> {
  try {
    return await navigator.clipboard.readText();
  } catch {
    return "";
  }
}

async function writeClipboard(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    document.execCommand("copy");
  }
}

export const InputContextMenu: React.FC = () => {
  const [menu, setMenu] = useState<MenuState | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const close = useCallback(() => setMenu(null), []);

  useEffect(() => {
    const onContextMenu = (event: MouseEvent) => {
      if (!isDesktopApp() || !isEditable(event.target)) return;
      event.preventDefault();
      const el = event.target;
      el.focus();
      const width = 190;
      const height = 168;
      setMenu({
        x: Math.min(event.clientX, window.innerWidth - width - 8),
        y: Math.min(event.clientY, window.innerHeight - height - 8),
        target: el,
        hasSelection: (el.selectionStart ?? 0) !== (el.selectionEnd ?? 0),
        readOnly: el.readOnly || el.disabled,
      });
    };
    const onPointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) close();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("contextmenu", onContextMenu);
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("contextmenu", onContextMenu);
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [close]);

  if (!menu) return null;

  const { target } = menu;
  const selectedText = () =>
    target.value.slice(target.selectionStart ?? 0, target.selectionEnd ?? 0);

  const actions: Array<{
    label: string;
    icon: React.ReactNode;
    disabled: boolean;
    run: () => void | Promise<void>;
  }> = [
    {
      label: "Paste",
      icon: <ClipboardPaste className="h-3.5 w-3.5" />,
      disabled: menu.readOnly,
      run: async () => {
        const text = await readClipboard();
        if (text) insertText(target, text.trim());
        else target.focus();
      },
    },
    {
      label: "Copy",
      icon: <Copy className="h-3.5 w-3.5" />,
      disabled: !menu.hasSelection,
      run: async () => {
        target.focus();
        await writeClipboard(selectedText());
      },
    },
    {
      label: "Cut",
      icon: <Scissors className="h-3.5 w-3.5" />,
      disabled: !menu.hasSelection || menu.readOnly,
      run: async () => {
        const text = selectedText();
        await writeClipboard(text);
        insertText(target, "");
      },
    },
    {
      label: "Select All",
      icon: <TextSelect className="h-3.5 w-3.5" />,
      disabled: target.value.length === 0,
      run: () => {
        target.focus();
        target.select();
      },
    },
  ];

  return (
    <div
      ref={menuRef}
      role="menu"
      aria-label="Text editing menu"
      className="fixed z-[100] w-[190px] overflow-hidden rounded-xl border border-slate-200 bg-white/95 p-1 shadow-xl backdrop-blur dark:border-white/10 dark:bg-slate-900/95"
      style={{ left: menu.x, top: menu.y }}
      onContextMenu={(event) => event.preventDefault()}
    >
      {actions.map((action) => (
        <button
          key={action.label}
          type="button"
          role="menuitem"
          disabled={action.disabled}
          className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[13px] font-medium text-slate-700 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 dark:text-slate-200 dark:hover:bg-white/10"
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => {
            close();
            void action.run();
          }}
        >
          {action.icon}
          {action.label}
        </button>
      ))}
    </div>
  );
};
