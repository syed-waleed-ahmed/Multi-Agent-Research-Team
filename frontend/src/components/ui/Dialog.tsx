import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { cn } from "../../lib/cn";
import { buttonClasses } from "./styles";

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  /** Where it appears: in the middle, or as a sheet at an edge of the screen. */
  place?: "center" | "left" | "bottom";
}

const PLACES = {
  center: "m-auto w-[min(34rem,calc(100vw-2rem))] max-h-[calc(100dvh-2rem)] rounded-md border",
  left: "my-0 mr-auto ml-0 h-dvh max-h-none w-72 max-w-[85vw] border-r",
  bottom: "mx-auto mt-auto mb-0 max-h-[75dvh] w-full max-w-2xl rounded-t-md border-x border-t",
};

/** A native modal dialog: the browser keeps the focus inside, and Escape closes it. */
export function Dialog({ open, onClose, title, children, place = "center" }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  // A press on the backdrop arrives as one on the dialog itself.
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const onPress = (event: MouseEvent) => {
      if (event.target === dialog) dialog.close();
    };
    dialog.addEventListener("mousedown", onPress);
    return () => dialog.removeEventListener("mousedown", onPress);
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
      className={cn("border-line-strong bg-surface p-0 text-fg backdrop:bg-black/45 print:hidden", PLACES[place])}
    >
      {open && (
        <div className="flex max-h-[inherit] min-h-0 flex-col">
          <div className="flex items-center justify-between gap-3 border-b border-line py-2.5 pr-2.5 pl-5">
            <h2 id={titleId} className="text-base font-bold">
              {title}
            </h2>
            <button
              type="button"
              aria-label="Close"
              onClick={() => ref.current?.close()}
              className={buttonClasses("ghost", "icon")}
            >
              <X aria-hidden="true" className="size-5" />
            </button>
          </div>
          <div className="min-h-0 overflow-y-auto px-5 py-4">{children}</div>
        </div>
      )}
    </dialog>
  );
}
