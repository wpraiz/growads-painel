"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LogOut } from "lucide-react";
import { Brand } from "@/components/Brand";
import { isSectionActive, isWithin, NAV_ITEMS } from "@/components/navigation";
import { useAuth } from "@/lib/AuthContext";

export function Sidebar({ className = "" }: { className?: string }) {
    const pathname = usePathname();
    const { user, logout } = useAuth();

    return (
        <aside
            className={`flex h-full flex-col ${className}`}
            style={{ background: "var(--bg-surface)", borderRight: "1px solid var(--border-default)" }}
        >
            <Link href="/dashboard" className="ga-touch flex items-center px-4 py-4">
                <Brand />
            </Link>

            <nav aria-label="Áreas do painel" className="flex-1 overflow-y-auto px-2 pb-4">
                <ul className="space-y-0.5">
                    {NAV_ITEMS.map((item) => {
                        const active = isSectionActive(pathname, item);
                        const Icon = item.icon;
                        return (
                            <li key={item.href}>
                                <Link
                                    href={item.href}
                                    aria-current={active && !item.children ? "page" : undefined}
                                    className="ga-touch flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium"
                                    style={{
                                        color: active ? "var(--text-primary)" : "var(--text-secondary)",
                                        background: active ? "var(--brand-primary-light)" : "transparent",
                                    }}
                                >
                                    <Icon
                                        className="h-4 w-4 shrink-0"
                                        style={{ color: active ? "var(--brand-primary)" : "var(--text-muted)" }}
                                    />
                                    {item.name}
                                </Link>
                                {active && item.children && (
                                    <ul className="mt-0.5 space-y-0.5 pl-9">
                                        {item.children.map((child) => {
                                            const current = isWithin(pathname, child.href);
                                            return (
                                                <li key={child.href}>
                                                    <Link
                                                        href={child.href}
                                                        aria-current={current ? "page" : undefined}
                                                        className="ga-touch flex items-center rounded-md px-2 py-1.5 text-[13px]"
                                                        style={{ color: current ? "var(--brand-primary)" : "var(--text-muted)" }}
                                                    >
                                                        {child.name}
                                                    </Link>
                                                </li>
                                            );
                                        })}
                                    </ul>
                                )}
                            </li>
                        );
                    })}
                </ul>
            </nav>

            <div className="px-3 py-3" style={{ borderTop: "1px solid var(--border-default)" }}>
                {user && (
                    <p className="truncate px-1 text-xs" style={{ color: "var(--text-muted)" }} title={user.email}>
                        {user.email}
                    </p>
                )}
                <button
                    type="button"
                    onClick={() => void logout()}
                    className="mt-1 flex w-full items-center gap-2 rounded-md px-1 py-2 text-sm"
                    style={{ color: "var(--text-secondary)" }}
                >
                    <LogOut className="h-4 w-4" />
                    Sair
                </button>
            </div>
        </aside>
    );
}
