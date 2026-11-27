import React, { useEffect, useRef, useState } from "react";
import { useExplorerStore } from "../../stores/useExplorerStore";
import { linkClick, navigate, pathFor, type PageKey, type Route } from "../../lib/router";
import { AskDrawer } from "../ask/AskDrawer";
import { BrandMark, Icon } from "./icons";
import { StaleApiNotice } from "./StaleApiNotice";

const DESKTOP_TABS: Array<[PageKey, string]> = [
  ["graph", "Graph"],
  ["trends", "Trends"],
  ["topics", "Topics"],
  ["organizations", "Organizations"],
  ["communities", "Communities"],
  ["network", "Network"],
];

const MOBILE_TABS: Array<[PageKey, string]> = [
  ["graph", "Graph"],
  ["trends", "Trends"],
  ["topics", "Topics"],
  ["organizations", "Organizations"],
];

const MOBILE_MORE: Array<{ key: string; label: string; icon: string; action: () => void }> = [];

interface AppShellProps {
  route: Route;
  /** Graph, Release v4 analysis, and full Ask view manage their own viewport scrolling. */
  fullBleed: boolean;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({ route, fullBleed, children }) => {
  const darkMode = useExplorerStore((s) => s.darkMode);
  const toggleDarkMode = useExplorerStore((s) => s.toggleDarkMode);
  const setSearchModalOpen = useExplorerStore((s) => s.setSearchModalOpen);
  const askDrawerOpen = useExplorerStore((s) => s.askDrawerOpen);
  const toggleAskDrawer = useExplorerStore((s) => s.toggleAskDrawer);
  const setAskDrawerOpen = useExplorerStore((s) => s.setAskDrawerOpen);
  const setPathFinderOpen = useExplorerStore((s) => s.setPathFinderOpen);
  const setCompareModalOpen = useExplorerStore((s) => s.setCompareModalOpen);
  const setCaveatsModalOpen = useExplorerStore((s) => s.setCaveatsModalOpen);

  const [overflowOpen, setOverflowOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const overflowRef = useRef<HTMLDivElement>(null);
  const moreRef = useRef<HTMLDivElement>(null);

  const active: PageKey = route.page;

  useEffect(() => {
    setOverflowOpen(false);
    setMoreOpen(false);
  }, [route.path]);

  useEffect(() => {
    if (!overflowOpen) return;
    const onDown = (e: MouseEvent) => {
      if (overflowRef.current && !overflowRef.current.contains(e.target as Node)) {
        setOverflowOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOverflowOpen(false);
        overflowRef.current?.querySelector<HTMLElement>('[data-testid="header-overflow-btn"]')?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [overflowOpen]);

  useEffect(() => {
    if (!moreOpen) return;
    const onDown = (e: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) setMoreOpen(false);
    };
    const items = () => Array.from(moreRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') || []);
    items()[0]?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMoreOpen(false);
        moreRef.current?.querySelector<HTMLElement>('[data-testid="tabbar-more"]')?.focus();
        return;
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      const list = items();
      const at = list.indexOf(document.activeElement as HTMLElement);
      e.preventDefault();
      list[(at + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length]?.focus();
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [moreOpen]);

  const handleAskClick = () => {
    if (route.page === "ask") {
      document.getElementById("main-content")?.focus();
      return;
    }
    toggleAskDrawer();
  };

  void MOBILE_MORE;

  return (
    <div className={route.page === "graph" ? "app-shell app-shell--tool" : "app-shell"}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>

      <header className="topbar">
        <a className="brand" href="/" onClick={(e) => linkClick(e, "/")} data-testid="brand-home">
          <BrandMark size={20} />
          <span className="brand-name">Research Network Explorer</span>
        </a>

        <nav className="topnav" aria-label="Main">
          {DESKTOP_TABS.map(([key, label]) => {
            const href = pathFor(key);
            const isCurrent = active === key;
            return (
              <a
                key={key}
                href={href}
                onClick={(e) => linkClick(e, href)}
                className="topnav-link"
                data-testid={`nav-${key}`}
                aria-current={isCurrent ? "page" : undefined}
              >
                <span>{label}</span>
              </a>
            );
          })}
        </nav>

        <div className="topbar-spacer" />

        <div className="topbar-actions">
          <button
            type="button"
            className="search-trigger"
            onClick={() => setSearchModalOpen(true)}
            data-testid="open-global-search"
            aria-label="Search entities, methods, organizations and papers"
            aria-keyshortcuts="Control+K Meta+K /"
          >
            <Icon name="search" size={16} strokeWidth={1.8} />
            <span className="search-placeholder">Search entities…</span>
            <kbd aria-hidden="true">⌘K</kbd>
          </button>

          <button
            type="button"
            className={`topbar-ask-btn ${askDrawerOpen || route.page === "ask" ? "is-active" : ""}`}
            onClick={handleAskClick}
            aria-expanded={route.page === "ask" ? true : askDrawerOpen}
            data-testid="open-ask-drawer"
          >
            <Icon name="ask" size={16} strokeWidth={1.8} />
            <span>Ask</span>
          </button>

          <button
            type="button"
            className="icon-btn"
            onClick={toggleDarkMode}
            data-testid="theme-toggle"
            aria-label={darkMode ? "Switch to light theme" : "Switch to dark theme"}
            title={darkMode ? "Switch to light theme" : "Switch to dark theme"}
          >
            <Icon name={darkMode ? "sun" : "moon"} size={18} strokeWidth={1.7} />
          </button>

          <div ref={overflowRef} className="topbar-overflow">
            <button
              type="button"
              className="icon-btn"
              onClick={() => setOverflowOpen((v) => !v)}
              aria-expanded={overflowOpen}
              aria-haspopup="menu"
              aria-label="Workspace menu and v4 tools"
              title="About and v4 tools"
              data-testid="header-overflow-btn"
            >
              <Icon name="more" size={18} />
            </button>
            {overflowOpen && (
              <div className="overflow-menu" role="menu" data-testid="header-overflow-menu">
                <button
                  type="button"
                  role="menuitem"
                  data-testid="overflow-about"
                  onClick={() => {
                    setOverflowOpen(false);
                    navigate(pathFor("about"));
                  }}
                >
                  <Icon name="about" size={16} />
                  <span>About &amp; provenance</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  data-testid="overflow-release-v4"
                  onClick={() => {
                    setOverflowOpen(false);
                    navigate(pathFor("network", "release"));
                  }}
                >
                  <Icon name="network" size={16} />
                  <span>Release v4 analysis</span>
                </button>
                <div className="overflow-sep" role="separator" />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setOverflowOpen(false);
                    setPathFinderOpen(true);
                  }}
                >
                  <Icon name="send" size={16} />
                  <span>Find paths</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setOverflowOpen(false);
                    setCompareModalOpen(true);
                  }}
                >
                  <Icon name="sliders" size={16} />
                  <span>Compare entities</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setOverflowOpen(false);
                    setCaveatsModalOpen(true);
                  }}
                >
                  <Icon name="warning" size={16} />
                  <span>Data caveats</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <StaleApiNotice />

      <div className="shell-body">
        <main
          id="main-content"
          tabIndex={-1}
          className={fullBleed ? "main-content main-content--bleed" : "main-content"}
        >
          {children}
        </main>
        <AskDrawer />
      </div>

      <nav className="tabbar" aria-label="Main">
        {MOBILE_TABS.map(([key, label]) => {
          const href = pathFor(key);
          return (
            <a
              key={key}
              href={href}
              onClick={(e) => linkClick(e, href)}
              aria-current={active === key ? "page" : undefined}
              data-testid={`tabbar-${key}`}
            >
              <Icon name={key} size={20} />
              <span>{label}</span>
            </a>
          );
        })}
        <div ref={moreRef} className="tabbar-more">
          <button
            type="button"
            aria-expanded={moreOpen}
            aria-haspopup="menu"
            aria-controls="more-sheet"
            aria-current={
              ["communities", "network", "ask", "about"].includes(active) ? "page" : undefined
            }
            onClick={() => setMoreOpen((v) => !v)}
            data-testid="tabbar-more"
          >
            <Icon name="more" size={20} />
            <span>More</span>
          </button>
          {moreOpen && (
            <div className="more-sheet" id="more-sheet" role="menu">
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMoreOpen(false);
                  navigate(pathFor("communities"));
                }}
                aria-current={active === "communities" ? "page" : undefined}
              >
                <Icon name="communities" />
                <span>Communities</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMoreOpen(false);
                  navigate(pathFor("network"));
                }}
                aria-current={active === "network" ? "page" : undefined}
              >
                <Icon name="network" />
                <span>Network</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMoreOpen(false);
                  setAskDrawerOpen(true);
                }}
                aria-current={askDrawerOpen || active === "ask" ? "page" : undefined}
              >
                <Icon name="ask" />
                <span>Ask graph</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMoreOpen(false);
                  navigate(pathFor("network", "release"));
                }}
              >
                <Icon name="trends" />
                <span>Release v4 analysis</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMoreOpen(false);
                  navigate(pathFor("about"));
                }}
                aria-current={active === "about" ? "page" : undefined}
              >
                <Icon name="about" />
                <span>About</span>
              </button>
            </div>
          )}
        </div>
      </nav>
    </div>
  );
};
