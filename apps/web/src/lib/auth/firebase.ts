import { browser } from '$app/environment';
import { env } from '$env/dynamic/public';
import { initializeApp, getApps } from 'firebase/app';
import {
  initializeAuth, indexedDBLocalPersistence, inMemoryPersistence, browserPopupRedirectResolver,
  GoogleAuthProvider, onIdTokenChanged, signInWithPopup, signOut, type Auth
} from 'firebase/auth';
import { auth } from '$stores/auth.svelte';

let instance: Auth | null = null;

export function firebaseAuth(): Auth {
  if (!browser) throw new Error('AUTH_BROWSER_REQUIRED');
  if (instance) return instance;
  const apiKey = env.PUBLIC_FIREBASE_API_KEY;
  const authDomain = env.PUBLIC_FIREBASE_AUTH_DOMAIN;
  const projectId = env.PUBLIC_FIREBASE_PROJECT_ID;
  if (!apiKey || authDomain !== 'your-gcp-project-id.firebaseapp.com' || projectId !== 'your-gcp-project-id') {
    throw new Error('AUTH_NOT_CONFIGURED');
  }
  const app = getApps().find((app) => app.name === 'career-web') ??
    initializeApp({ apiKey, authDomain, projectId }, 'career-web');
  instance = initializeAuth(app, {
    persistence: [indexedDBLocalPersistence, inMemoryPersistence],
    popupRedirectResolver: browserPopupRedirectResolver
  });
  const current = instance;
  auth.registerRefreshProvider(() => current.currentUser?.getIdToken() ?? Promise.resolve(null));
  onIdTokenChanged(current, async (user) => {
    try { auth.setToken(user ? await user.getIdToken() : null, user?.email ?? null); }
    catch { auth.clear(); }
  });
  return current;
}

export async function restoreAuthSession(): Promise<boolean> {
  if (!browser) return false;
  try {
    const current = firebaseAuth();
    await current.authStateReady();
    if (current.currentUser) {
      auth.setToken(await current.currentUser.getIdToken(), current.currentUser.email ?? null);
      return true;
    }
  } catch {
    // Unconfigured in isolated test/preview environments; fail closed cleanly.
  }
  return false;
}

export async function signInGoogle() {
  const result = await signInWithPopup(firebaseAuth(), new GoogleAuthProvider());
  auth.setToken(await result.user.getIdToken(), result.user.email ?? null);
  return result.user;
}

export async function signOutGoogle() {
  try { await signOut(firebaseAuth()); } finally { auth.clear(); }
}
