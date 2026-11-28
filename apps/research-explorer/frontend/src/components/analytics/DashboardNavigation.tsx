import React, { useContext, useEffect, useRef } from "react";
import { useExplorerStore } from "../../stores/useExplorerStore";
const sections = [
  ["overview", "Overview"],
  ["quality", "Quality"],
  ["robustness", "Evidence sensitivity"],
  ["topics", "Topic evolution"],
  ["communities", "Communities"],
  ["sectors", "Sectors"],
  ["trajectories", "Citations"],
];
/**
 * When set, the v4 dashboard is embedded in another page and shows only these sections, without
 * its own heading, section navigation or provenance footer. Unset, it renders in full.
 */
export const DashboardOnly = React.createContext<string[] | null>(null);
export const DashboardSection: React.FC<{
  id: string;
  title: string;
  description: string;
  children: React.ReactNode;
}> = ({ id, title, description, children }) => {
  const only = useContext(DashboardOnly);
  if (only && !only.includes(id)) return null;
  return (
  <section
    id={`analytics-${id}`}
    data-analytics-section={id}
    className="analytics-section"
    aria-labelledby={`heading-${id}`}
  >
    <header className="analytics-section-heading">
      <h2
        id={`heading-${id}`}
        tabIndex={-1}
        className="text-xl font-bold tracking-tight"
        style={{ fontFamily: "var(--sans)" }}
      >
        {title}
      </h2>
      <p className="text-sm text-muted mt-1">{description}</p>
    </header>
    {children}
  </section>
  );
};
export const DashboardNav: React.FC<{ section: string }> = ({ section }) => {
  const nav = useRef<HTMLElement>(null);
  const observedSection = useRef(section);
  const scrollTo = (id: string, focus = false) => {
    const target = document.getElementById(`analytics-${id}`);
    if (id === "overview") {
      nav.current
        ?.closest("[data-testid=analytics-view]")
        ?.scrollTo({ top: 0 });
      return;
    }
    target?.scrollIntoView({ block: "start", behavior: "instant" });
    if (focus)
      target?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
  };
  useEffect(() => {
    const frame = requestAnimationFrame(() => scrollTo(section));
    return () => cancelAnimationFrame(frame);
  }, []);
  useEffect(() => {
    if (observedSection.current !== section) {
      observedSection.current = section;
      scrollTo(section);
    }
  }, [section]);
  useEffect(() => {
    const container = nav.current;
    const active = container?.querySelector<HTMLElement>(
      '[aria-pressed="true"]',
    );
    if (!container || !active) return;
    if (active.offsetLeft < container.scrollLeft)
      container.scrollLeft = active.offsetLeft - 8;
    else if (
      active.offsetLeft + active.offsetWidth >
      container.scrollLeft + container.clientWidth
    )
      container.scrollLeft =
        active.offsetLeft + active.offsetWidth - container.clientWidth + 8;
  }, [section]);
  useEffect(() => {
    const root = nav.current?.closest('[data-testid="analytics-view"]');
    if (!root) return;
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        // While the next page loads, Suspense hides this view and every section measures as zero;
        // leaving the view must not overwrite the section the reader was on.
        if (!root.getClientRects().length || useExplorerStore.getState().workspaceTab !== "analytics") return;
        const top =
          root.getBoundingClientRect().top +
          (nav.current?.offsetHeight || 0) +
          50;
        const current = [
          ...root.querySelectorAll<HTMLElement>("[data-analytics-section]"),
        ]
          .filter((el) => el.getBoundingClientRect().top <= top)
          .at(-1);
        if (
          current &&
          useExplorerStore.getState().analyticsSection !==
            current.dataset.analyticsSection
        ) {
          observedSection.current = current.dataset.analyticsSection!;
          useExplorerStore.setState({
            analyticsSection: current.dataset.analyticsSection!,
          });
        }
      });
    };
    root.addEventListener("scroll", update, { passive: true });
    return () => {
      root.removeEventListener("scroll", update);
      cancelAnimationFrame(frame);
    };
  }, []);
  return (
    <nav ref={nav} aria-label="Analytical sections" className="analytics-nav">
      <div className="seg">
      {sections.map(([id, label]) => (
        <button
          key={id}
          type="button"
          aria-pressed={section === id}
          onClick={() => {
            observedSection.current = id;
            useExplorerStore.setState({ analyticsSection: id });
            scrollTo(id, true);
          }}
        >
          {label}
        </button>
      ))}
      </div>
    </nav>
  );
};
