import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-[70vh] flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Página não encontrada</h1>
      <p className="max-w-sm text-sm" style={{ color: "var(--text-muted)" }}>
        Este endereço não existe no painel.
      </p>
      <Link href="/dashboard" className="ga-touch b2b-button-primary mt-2">
        Ir para o Início
      </Link>
    </div>
  );
}
