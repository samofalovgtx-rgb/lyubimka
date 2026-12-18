"use client";

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import { EASE } from "@/lib/motion";
import { lockScroll } from "./SmoothScroll";

type Props = {
  open: boolean;
  onClose: () => void;
  side?: "right" | "left" | "top";
  label: string;
  children: React.ReactNode;
  className?: string;
};

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])';

export function Drawer({ open, onClose, side = "right", label, children, className = "" }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    returnFocus.current = document.activeElement as HTMLElement;
    lockScroll(true);
    const t = setTimeout(() => panel.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus(), 50);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab" && panel.current) {
        const els = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
        if (els.length === 0) return;
        const first = els[0];
        const last = els[els.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(t);
      document.removeEventListener("keydown", onKey);
      lockScroll(false);
      returnFocus.current?.focus?.();
    };
  }, [open, onClose]);

  const from = side === "right" ? { x: "100%" } : side === "left" ? { x: "-100%" } : { y: "-100%" };
  const pos =
    side === "right"
      ? "right-0 top-0 h-dvh w-full sm:w-[28rem] border-l"
      : side === "left"
        ? "left-0 top-0 h-dvh w-full sm:w-[26rem] border-r"
        : "left-0 top-0 w-full border-b";

  if (typeof document === "undefined") return null;
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50" role="presentation">
          <motion.div
            className="absolute inset-0 bg-ink/25"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.5, ease: EASE }}
            onClick={onClose}
            aria-hidden
          />
          <motion.div
            ref={panel}
            role="dialog"
            aria-modal="true"
            aria-label={label}
            data-lenis-prevent
            className={`absolute flex flex-col overflow-y-auto border-line bg-paper ${pos} ${className}`}
            initial={from}
            animate={{ x: 0, y: 0 }}
            exit={from}
            transition={{ duration: 0.7, ease: EASE }}
          >
            {children}
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

export function DrawerHeader({ title, onClose, closeLabel }: { title: string; onClose: () => void; closeLabel: string }) {
  return (
    <div className="flex h-header shrink-0 items-center justify-between border-b border-line px-5 sm:px-8">
      <h2 className="caps">{title}</h2>
      <button type="button" onClick={onClose} className="caps link-line py-2">
        {closeLabel}
      </button>
    </div>
  );
}
