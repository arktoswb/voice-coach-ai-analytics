"use client";

import { Menu as MenuIcon, X } from "lucide-react";
import { useRef, useState } from "react";

import { Menu } from "./Menu";
import { Section } from "./Panel";
import { Freshness, RefreshButton } from "./RefreshStatus";

const PANEL_WIDTH = { initial: 272, min: 220, max: 480 };

// Every page: the control panel on the left, with the menu and the view's
// controls, and the page with its title bar, where the data's freshness and
// the refresh button sit at the right.
export function Frame({
  heading,
  title,
  description,
  actions,
  panel,
  children,
}: {
  heading?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
  panel?: React.ReactNode;
  children: React.ReactNode;
}) {
  const [width, setWidth] = useState(PANEL_WIDTH.initial);
  const [open, setOpen] = useState(false);
  const panelRef = useRef<HTMLElement>(null);

  const startResize = (event: React.MouseEvent) => {
    event.preventDefault();
    const left = panelRef.current?.getBoundingClientRect().left ?? 0;
    const move = (e: MouseEvent) =>
      setWidth(Math.max(PANEL_WIDTH.min, Math.min(PANEL_WIDTH.max, e.clientX - left)));
    const up = () => {
      document.removeEventListener("mousemove", move);
      document.removeEventListener("mouseup", up);
    };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  };

  return (
    <div className="flex h-screen bg-gray-100 text-gray-900">
      {open && (
        <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={() => setOpen(false)} />
      )}
      <aside
        ref={panelRef}
        style={{ "--panel-width": `${width}px` } as React.CSSProperties}
        className={`dark-scrollbar fixed inset-y-0 left-0 z-50 w-[85vw] max-w-sm shrink-0 overflow-y-auto bg-[#273141] p-3 text-white shadow-lg transition-[translate,visibility] duration-200 lg:visible lg:static lg:w-[var(--panel-width)] lg:max-w-none lg:translate-x-0 ${
          // Closed, it is hidden too, not only moved off screen: out of the
          // Tab order and the accessibility tree. Visibility changes at the
          // end of the slide, so the panel still slides out.
          open ? "visible translate-x-0" : "invisible -translate-x-full"
        }`}
      >
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-bold">Controls</h2>
          <button className="lg:hidden" onClick={() => setOpen(false)} aria-label="Close">
            <X size={18} />
          </button>
        </div>
        <Section title="Menu" defaultOpen>
          <Menu />
        </Section>
        {panel}
        <div
          className="absolute top-0 right-0 hidden h-full w-1 cursor-ew-resize items-center justify-center bg-gray-700 hover:bg-gray-600 lg:flex"
          onMouseDown={startResize}
        >
          <div className="h-8 w-0.5 bg-gray-500" />
        </div>
      </aside>
      <main className="flex min-w-0 flex-1 flex-col">
        {/* Narrow: the menu button and the title, then a row of the data's
            freshness on the left and the buttons on the right. Wide: one row,
            the buttons and freshness at the right of the title. */}
        <header className="flex flex-wrap items-start gap-x-3 gap-y-2 border-b border-gray-200 bg-white px-4 py-3 shadow-sm">
          <button
            className="shrink-0 rounded-md bg-gray-800 p-2 text-white lg:hidden"
            onClick={() => setOpen(true)}
            aria-label="Menu"
            title="Menu"
          >
            <MenuIcon size={16} />
          </button>
          <div className="min-w-0 flex-1">
            {heading && (
              <p className="text-xs font-medium tracking-wide text-gray-500 uppercase">{heading}</p>
            )}
            <h1 className="text-lg leading-snug font-semibold break-words">{title}</h1>
            {description && <p className="text-sm text-gray-600">{description}</p>}
          </div>
          <div className="flex w-full min-w-0 items-center gap-2 lg:w-auto lg:gap-3">
            <Freshness className="flex-1 lg:order-2 lg:flex-none lg:text-right" />
            {actions && <div className="shrink-0 lg:order-1">{actions}</div>}
            <RefreshButton className="lg:order-3" />
          </div>
        </header>
        <div className="custom-scrollbar relative flex-1 overflow-auto">{children}</div>
      </main>
    </div>
  );
}
