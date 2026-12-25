/**
 * Firebase Client SDK — GrowAds Painel
 * =============================================
 * Lazy-loaded initialization: Firebase modules are imported dynamically
 * to avoid adding ~150KB to the initial JS bundle. The SDK is only
 * loaded when actually needed (first auth call or AuthProvider mount).
 *
 * Guarded: Firebase is only initialized when NEXT_PUBLIC_FIREBASE_API_KEY
 * and NEXT_PUBLIC_FIREBASE_PROJECT_ID are present in the environment.
 */

import type { FirebaseApp } from "firebase/app";
import type {
    Auth,
    User,
    UserCredential,
    GoogleAuthProvider as GoogleAuthProviderType,
} from "firebase/auth";

const firebaseConfig = {
    apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY || "",
    authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN || "",
    projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID || "",
    storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET || "",
    messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID || "",
    appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID || "",
};

// Opcional: sem chave e projeto, o SDK do Firebase nem é baixado pelo navegador.
const FIREBASE_AVAILABLE = firebaseConfig.apiKey.length > 10 && !!firebaseConfig.projectId;

// ─── Lazy singleton ─────────────────────────────────────────────
let _app: FirebaseApp | null = null;
let _auth: Auth | null = null;
let _googleProvider: GoogleAuthProviderType | null = null;
let _initPromise: Promise<void> | null = null;

/**
 * Lazily loads Firebase SDK modules and initializes the app.
 * Subsequent calls return the cached promise (no duplicate work).
 */
async function ensureFirebase(): Promise<void> {
    if (_initPromise) return _initPromise;

    _initPromise = (async () => {
        if (!FIREBASE_AVAILABLE || typeof window === "undefined") return;

        try {
            const [{ initializeApp, getApps }, { getAuth, GoogleAuthProvider }] = await Promise.all([
                import("firebase/app"),
                import("firebase/auth"),
            ]);

            _app = getApps().length === 0 ? initializeApp(firebaseConfig) : getApps()[0];
            _auth = getAuth(_app);
            _googleProvider = new GoogleAuthProvider();
        } catch (err) {
            console.warn("[Firebase] Initialization failed:", err);
        }
    })();

    return _initPromise;
}

// ─── Lazy accessors ─────────────────────────────────────────────

/** Returns the Firebase Auth instance, initializing if needed. */
async function getFirebaseAuth(): Promise<Auth | null> {
    await ensureFirebase();
    return _auth;
}

async function getGoogleProvider(): Promise<GoogleAuthProviderType | null> {
    await ensureFirebase();
    return _googleProvider;
}

// ─── Wrapped auth methods (lazy) ────────────────────────────────

async function signInWithPopup(auth: Auth, provider: GoogleAuthProviderType): Promise<UserCredential> {
    const { signInWithPopup: _signInWithPopup } = await import("firebase/auth");
    return _signInWithPopup(auth, provider);
}

async function signInWithEmailAndPassword(auth: Auth, email: string, password: string): Promise<UserCredential> {
    const { signInWithEmailAndPassword: _signIn } = await import("firebase/auth");
    return _signIn(auth, email, password);
}

async function createUserWithEmailAndPassword(auth: Auth, email: string, password: string): Promise<UserCredential> {
    const { createUserWithEmailAndPassword: _create } = await import("firebase/auth");
    return _create(auth, email, password);
}

async function sendEmailVerification(user: User): Promise<void> {
    const { sendEmailVerification: _send } = await import("firebase/auth");
    return _send(user);
}

async function signOut(auth: Auth): Promise<void> {
    const { signOut: _signOut } = await import("firebase/auth");
    return _signOut(auth);
}

async function onAuthStateChanged(auth: Auth, callback: (user: User | null) => void): Promise<() => void> {
    const { onAuthStateChanged: _onAuth } = await import("firebase/auth");
    return _onAuth(auth, callback);
}

// ─── Synchronous accessors (for backward compat after init) ─────
// These return the cached instances. Callers must await ensureFirebase() first.
function getApp(): FirebaseApp | null { return _app; }
function getAuthSync(): Auth | null { return _auth; }
function getGoogleProviderSync(): GoogleAuthProviderType | null { return _googleProvider; }

export {
    // Lazy init
    ensureFirebase,
    getFirebaseAuth,
    getGoogleProvider,
    // Sync accessors (after init)
    getApp as app,
    getAuthSync as auth,
    getGoogleProviderSync as googleProvider,
    // Auth methods
    signInWithPopup,
    signInWithEmailAndPassword,
    createUserWithEmailAndPassword,
    sendEmailVerification,
    signOut,
    onAuthStateChanged,
    // Flag
    FIREBASE_AVAILABLE,
};

export type { User, UserCredential };
