"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { type ReactNode, type RefObject, useRef } from "react";
import { t } from "@/lib/strings";
import { IconButton } from "./Button";
import { Icon } from "./Icon";

interface Props {
  open: boolean;
  onClose: () => void;
  title: string;
  hint?: ReactNode;
  children: ReactNode;
}

/**
 * Gives the focus back to whatever had it before. Radix does so only for its own trigger button.
 *
 * `fallback` is for when that is gone by then, such as the button in a row that was deleted.
 */
function useReturnFocus(fallback?: RefObject<HTMLElement | null>) {
  const opener = useRef<Element | null>(null);
  return {
    onOpenAutoFocus: () => {
      opener.current = document.activeElement;
    },
    onCloseAutoFocus: (event: Event) => {
      event.preventDefault();
      const target = opener.current?.isConnected ? opener.current : fallback?.current;
      if (target instanceof HTMLElement) target.focus();
    },
  };
}

const Backdrop = () => (
  <Dialog.Overlay className="enter-fade fixed inset-0 z-(--z-sheet) bg-backdrop" />
);

/**
 * Radix keeps the focus inside and closes it on Escape.
 *
 * `sticky` is for content that is gone once closed: only its own buttons close it.
 */
export function Modal({
  open,
  onClose,
  title,
  hint,
  children,
  sticky = false,
  focusFallback,
}: Props & { sticky?: boolean; focusFallback?: RefObject<HTMLElement | null> }) {
  const returnFocus = useReturnFocus(focusFallback);
  const hold = (event: Event) => {
    if (sticky) event.preventDefault();
  };
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Backdrop />
        <Dialog.Content
          {...(!hint && { "aria-describedby": undefined })}
          onInteractOutside={hold}
          onEscapeKeyDown={hold}
          {...returnFocus}
          className="enter-fade fixed top-1/2 left-1/2 z-(--z-modal) grid max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-[480px] -translate-1/2 gap-5 overflow-y-auto rounded-lg border border-subtle bg-bg p-6 shadow-2"
        >
          <div className="grid gap-1 pr-10">
            <Dialog.Title className="text-h2 text-strong">{title}</Dialog.Title>
            {hint && <Dialog.Description className="text-muted">{hint}</Dialog.Description>}
          </div>
          {children}
          {!sticky && (
            <Dialog.Close asChild>
              <IconButton label={t.close} className="absolute top-4 right-4">
                <Icon name="close" />
              </IconButton>
            </Dialog.Close>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

const SIDES = {
  left: "enter-left inset-y-0 left-0 w-64 rounded-r-lg",
  // Full height on phones, a bottom sheet on tablets.
  bottom: "enter-up inset-x-0 bottom-0 h-dvh sm:h-[70dvh] sm:rounded-t-lg",
};

/** A panel that slides in where the desktop layout has a column. */
export function Sheet({
  open,
  onClose,
  title,
  side,
  children,
}: Omit<Props, "hint"> & { side: keyof typeof SIDES }) {
  const returnFocus = useReturnFocus();
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Backdrop />
        <Dialog.Content
          aria-describedby={undefined}
          {...returnFocus}
          className={`fixed z-(--z-modal) flex flex-col bg-surface-1 shadow-2 ${SIDES[side]}`}
        >
          {/* Not a heading, because what is inside brings its own. */}
          <Dialog.Title asChild>
            <p className="sr-only">{title}</p>
          </Dialog.Title>
          <Dialog.Close asChild>
            <IconButton label={t.close} className="absolute top-2 right-2">
              <Icon name="close" />
            </IconButton>
          </Dialog.Close>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
