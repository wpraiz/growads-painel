import { NextRequest, NextResponse } from "next/server";
import { requireUser } from "@/lib/server-auth";

/**
 * POST /api/upload
 * Accepts a multipart/form-data with a "file" field.
 * Uploads to Supabase Storage and returns the public URL.
 */
export async function POST(req: NextRequest) {
    try {
        const auth = await requireUser(req);
        if (auth instanceof Response) return auth;

        const formData = await req.formData();
        const file = formData.get("file") as File | null;

        if (!file) {
            return NextResponse.json({ error: "Nenhum arquivo enviado." }, { status: 400 });
        }

        // A extensão sai do tipo aceito, nunca do nome que o cliente mandou. SVG fica
        // de fora porque pode levar script.
        const extensions: Record<string, string> = {
            "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif",
        };
        if (!Object.hasOwn(extensions, file.type)) {
            return NextResponse.json(
                { error: "Tipo de arquivo não aceito. Use JPEG, PNG, WebP ou GIF." },
                { status: 400 }
            );
        }

        // Max 5MB
        if (file.size > 5 * 1024 * 1024) {
            return NextResponse.json(
                { error: "Arquivo muito grande. Máximo de 5 MB." },
                { status: 400 }
            );
        }

        const supabaseUrl = process.env.SUPABASE_URL;
        const supabaseKey = process.env.SUPABASE_SERVICE_KEY;
        const bucket = process.env.SUPABASE_STORAGE_BUCKET || "growads-images";

        if (!supabaseUrl || !supabaseKey) {
            return NextResponse.json(
                { error: "Envio de imagem não configurado. Defina SUPABASE_URL e SUPABASE_SERVICE_KEY." },
                { status: 503 }
            );
        }

        // Generate unique filename
        const ext = extensions[file.type];
        const timestamp = Date.now();
        const randomId = Math.random().toString(36).substring(2, 8);
        const filename = `articles/${timestamp}-${randomId}.${ext}`;

        // Upload to Supabase Storage
        const arrayBuffer = await file.arrayBuffer();
        const uploadRes = await fetch(
            `${supabaseUrl}/storage/v1/object/${bucket}/${filename}`,
            {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${supabaseKey}`,
                    "Content-Type": file.type,
                },
                body: arrayBuffer,
            }
        );

        if (!uploadRes.ok) {
            const errorText = await uploadRes.text();
            console.error("Supabase upload error:", errorText);
            return NextResponse.json(
                { error: `O armazenamento recusou o envio (HTTP ${uploadRes.status}).` },
                { status: 500 }
            );
        }

        // Build public URL
        const publicUrl = `${supabaseUrl}/storage/v1/object/public/${bucket}/${filename}`;

        return NextResponse.json({ url: publicUrl, filename });
    } catch (err) {
        console.error("Upload error:", err);
        return NextResponse.json({ error: "O envio não foi concluído." }, { status: 500 });
    }
}
