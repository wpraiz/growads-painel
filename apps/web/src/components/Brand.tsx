/** Marca do produto: GrowAds Painel, por WPRaiz. */
export function Brand({ size = "sm" }: { size?: "sm" | "lg" }) {
    const large = size === "lg";
    return (
        <span className="inline-flex items-center gap-2.5">
            {/* o mesmo símbolo do site: três raízes que viram um bloco */}
            <svg width={large ? 36 : 28} height={large ? 36 : 28} viewBox="0 0 32 32" aria-hidden="true" style={{ color: "var(--text-primary)" }}>
                <path d="M2 6h6c7 0 6 10 13 10M2 16h19M2 26h6c7 0 6-10 13-10" fill="none" stroke="currentColor" strokeWidth="2.5" />
                <rect x="20" y="10" width="12" height="12" rx="2" fill="var(--brand-primary)" />
            </svg>
            <span className="flex flex-col leading-tight">
                <span className={large ? "text-lg font-semibold" : "text-sm font-semibold"} style={{ color: "var(--text-primary)", fontFamily: "var(--font-title)" }}>
                    GrowAds Painel
                </span>
                <span className="text-xs" style={{ color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>
                    por WPRaiz
                </span>
            </span>
        </span>
    );
}
