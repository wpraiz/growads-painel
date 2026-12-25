"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Loading } from "@/components/states";
import { useAuth } from "@/lib/AuthContext";

/** A raiz leva ao Início de quem já entrou; os demais vão para a entrada. */
export default function RootPage() {
    const router = useRouter();
    const { isAuthenticated, loading } = useAuth();

    useEffect(() => {
        if (!loading) router.replace(isAuthenticated ? "/dashboard" : "/login");
    }, [loading, isAuthenticated, router]);

    return (
        <main className="flex min-h-screen items-center justify-center">
            <Loading label="Abrindo o painel" />
        </main>
    );
}
