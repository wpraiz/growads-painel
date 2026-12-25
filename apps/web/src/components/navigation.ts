/** As cinco áreas do painel, na ordem do menu. */

import { Activity, FileText, Globe, Home, Settings, type LucideIcon } from "lucide-react";

export interface NavItem {
    name: string;
    href: string;
    icon: LucideIcon;
    children?: { name: string; href: string }[];
}

export const NAV_ITEMS: NavItem[] = [
    { name: "Início", href: "/dashboard", icon: Home },
    {
        name: "Conteúdo",
        href: "/planner",
        icon: FileText,
        children: [
            { name: "Artigos", href: "/planner" },
            { name: "Marca e site", href: "/knowledge" },
            { name: "Predefinições", href: "/presets" },
            { name: "Palavras-chave", href: "/keywords" },
        ],
    },
    { name: "Diagnóstico", href: "/diagnostico", icon: Activity },
    { name: "Sites", href: "/sites", icon: Globe },
    { name: "Ajustes", href: "/settings", icon: Settings },
];

export function isWithin(pathname: string, href: string): boolean {
    return pathname === href || pathname.startsWith(`${href}/`);
}

export function isSectionActive(pathname: string, item: NavItem): boolean {
    return [item.href, ...(item.children?.map((c) => c.href) ?? [])].some((href) => isWithin(pathname, href));
}
