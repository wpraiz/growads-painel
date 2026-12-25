"use client";

/** Busca rápida (Cmd+K ou Ctrl+K): telas do painel, artigos e criação direta. */

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { FileText, Plus, Search, type LucideIcon } from "lucide-react";
import { NAV_ITEMS } from "@/components/navigation";
import { useArticles } from "@/lib/ArticleContext";

interface Result {
  key: string;
  group: "Telas" | "Artigos" | "Criar";
  name: string;
  href: string;
  icon: LucideIcon;
}

const SCREENS: Result[] = NAV_ITEMS.flatMap((item) =>
  (item.children ?? [{ name: item.name, href: item.href }]).map((entry) => ({
    key: entry.href,
    group: "Telas" as const,
    name: entry.name,
    href: entry.href,
    icon: item.icon,
  })),
);

export function CommandPalette() {
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState(0);
  const router = useRouter();
  const { articles } = useArticles();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setIsOpen((open) => !open);
      } else if (e.key === "Escape") {
        setIsOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const term = query.trim().toLowerCase();
  const results: Result[] = [
    ...SCREENS.filter((item) => item.name.toLowerCase().includes(term)),
    ...articles
      .filter((a) => term && (a.title.toLowerCase().includes(term) || a.keyword.toLowerCase().includes(term)))
      .slice(0, 5)
      .map((a) => ({ key: a.id, group: "Artigos" as const, name: a.title, href: `/editor/${a.id}`, icon: FileText })),
    ...(term.length > 2
      ? [{
          key: "new",
          group: "Criar" as const,
          name: `Criar artigo sobre "${query.trim()}"`,
          href: `/planner/new?keyword=${encodeURIComponent(query.trim())}`,
          icon: Plus,
        }]
      : []),
  ];

  const close = useCallback(() => {
    setIsOpen(false);
    setQuery("");
    setSelected(0);
  }, []);

  const open = (item: Result) => {
    router.push(item.href);
    close();
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const total = results.length || 1;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setSelected((i) => (i + 1) % total);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setSelected((i) => (i - 1 + total) % total);
    } else if (e.key === "Enter" && results[selected]) {
      e.preventDefault();
      open(results[selected]);
    }
  };

  if (!isOpen) return null;

  return (
    <>
      <div className="fixed inset-0 z-[100] bg-black/60" onClick={close} aria-hidden="true" />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Busca no painel"
        className="fixed left-1/2 top-[12%] z-[101] w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-xl"
        style={{ background: "var(--bg-elevated)", border: "1px solid var(--border-strong)", boxShadow: "var(--shadow-xl)" }}
      >
        <div className="flex items-center gap-3 px-4 py-3" style={{ borderBottom: "1px solid var(--border-default)" }}>
          <Search className="h-4 w-4 shrink-0" style={{ color: "var(--text-muted)" }} />
          <input
            autoFocus
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelected(0);
            }}
            onKeyDown={onKeyDown}
            aria-label="Buscar telas e artigos"
            placeholder="Buscar telas e artigos"
            className="min-w-0 flex-1 text-base outline-none"
            style={{ background: "transparent", border: "none", color: "var(--text-primary)" }}
          />
        </div>

        <div className="max-h-[60vh] overflow-y-auto p-2">
          {results.length === 0 && (
            <p className="px-3 py-8 text-center text-sm" style={{ color: "var(--text-muted)" }}>Nada encontrado.</p>
          )}
          {results.map((item, index) => (
            <div key={item.key}>
              {(index === 0 || results[index - 1].group !== item.group) && (
                <p className="px-3 py-1.5 text-xs" style={{ color: "var(--text-muted)" }}>{item.group}</p>
              )}
              <button
                type="button"
                onClick={() => open(item)}
                onMouseEnter={() => setSelected(index)}
                className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm"
                style={{
                  background: index === selected ? "var(--brand-primary-light)" : "transparent",
                  color: "var(--text-primary)",
                }}
              >
                <item.icon className="h-4 w-4 shrink-0" style={{ color: "var(--brand-primary)" }} />
                <span className="truncate">{item.name}</span>
              </button>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
