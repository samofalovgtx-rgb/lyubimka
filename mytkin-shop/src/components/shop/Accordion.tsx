"use client";

import { useId, useState } from "react";
import { motion } from "motion/react";
import { EASE } from "@/lib/motion";

export function AccordionItem({ title, children, defaultOpen = false }: { title: string; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div className="border-b border-line">
      <h2>
        <button type="button" className="caps flex w-full items-center justify-between py-4 text-left" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
          {title}
          <span aria-hidden className="tabular-nums">
            {open ? "−" : "+"}
          </span>
        </button>
      </h2>
      <div id={id} role="region" hidden={!open}>
        {open && (
          <motion.div className="pb-5 text-small text-mute" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease: EASE }}>
            {children}
          </motion.div>
        )}
      </div>
    </div>
  );
}
