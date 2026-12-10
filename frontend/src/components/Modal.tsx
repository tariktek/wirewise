import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
export function Modal({ children, onClose, className = '', label, restoreFocus }: { children: ReactNode; onClose: () => void; className?: string; label: string; restoreFocus?: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const dialog = ref.current!;
    dialog.showModal();
    return () => { dialog.close(); const target = restoreFocus ? document.querySelector<HTMLElement>(restoreFocus) : previous; if (target?.isConnected) target.focus(); };
  }, []);
  return <dialog ref={ref} className={className} aria-label={label} onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}><div className="dialog-content">{children}</div></dialog>;
}
