"use client";

import { ArticleProvider } from "@/lib/ArticleContext";
import { AuthProvider } from "@/lib/AuthContext";

export function Providers({ children }: { children: React.ReactNode }) {
    return (
        <AuthProvider>
            <ArticleProvider>{children}</ArticleProvider>
        </AuthProvider>
    );
}
