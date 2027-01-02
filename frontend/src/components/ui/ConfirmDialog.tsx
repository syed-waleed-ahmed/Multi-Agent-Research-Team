import { useState, type ReactNode } from "react";
import { toApiError, type ApiError } from "../../lib/api";
import { ErrorNotice } from "../research/ErrorNotice";
import { Button } from "./Button";
import { Dialog } from "./Dialog";
import { Spinner } from "./Spinner";

interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  /** What happens, and what cannot be undone. */
  children: ReactNode;
  /** The action in words, e.g. "Delete 3 runs". */
  action: string;
  onConfirm: () => Promise<void>;
}

/** Asks before something that cannot be undone. It stays open, with the reason, if that fails. */
export function ConfirmDialog({ open, onClose, title, children, action, onConfirm }: ConfirmDialogProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const close = () => {
    setError(null);
    onClose();
  };
  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      close();
    } catch (caught) {
      setError(toApiError(caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onClose={close} title={title}>
      <div className="space-y-4">
        <div className="text-sm leading-6 text-fg-muted">{children}</div>
        {error && <ErrorNotice error={error} />}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={close} disabled={busy}>
            Keep
          </Button>
          <Button variant="danger" onClick={() => void confirm()} disabled={busy}>
            {busy && <Spinner />}
            {action}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
