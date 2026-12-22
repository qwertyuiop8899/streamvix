/*
 * Protezione degli endpoint di manutenzione (aggiornamenti, ricaricamenti,
 * pulizie e tutta l'area /admin/). Richiedono ADMIN_TOKEN, passato come
 * ?token=... o header x-admin-token. Se ADMIN_TOKEN non è impostata sono
 * disattivati.
 */
import { createHash, timingSafeEqual } from 'crypto';
import type { Request, Response, NextFunction } from 'express';

// Restano pubblici, come prima, /static/reload e /live/reload: rileggono solo
// file già sul disco e /static/reload è chiamato senza token dagli updater
// interni (amstaff, mpdp, mpdx, mpdz, rm) via localhost.
const PROTECTED_PATHS = new Set<string>([
    '/live/update', '/live/purge',
    '/tn/reload', '/ppv/reload',
    '/static/fupdate', '/tv/update',
    '/rm/update', '/mpdz/update', '/mpdp/update',
    '/zeventi/update', '/akeventi/update', '/xeventi/update',
]);

// Endpoint che hanno già un token proprio: se è impostato lo verifica l'handler.
const OWN_TOKEN_ENV: Record<string, string> = {
    '/live/update': 'LIVE_UPDATE_TOKEN',
    '/ppv/reload': 'PPV_RELOAD_TOKEN',
    '/rm/update': 'STATIC_RELOAD_TOKEN',
};

function tokenMatches(provided: string, expected: string): boolean {
    const digest = (v: string) => createHash('sha256').update(v).digest();
    return timingSafeEqual(digest(provided), digest(expected));
}

function isProtected(path: string): boolean {
    // Express confronta i percorsi senza distinguere maiuscole/minuscole e ignora la barra finale
    let p = path;
    try { p = decodeURIComponent(p); } catch { /* percorso non decodificabile: si usa com'è */ }
    p = p.toLowerCase().replace(/\/{2,}/g, '/').replace(/\/+$/, '') || '/';
    if (p === '/admin' || p.startsWith('/admin/')) return true;
    if (!PROTECTED_PATHS.has(p)) return false;
    const ownEnv = OWN_TOKEN_ENV[p];
    return !(ownEnv && process.env[ownEnv]);
}

export function adminGuard(req: Request, res: Response, next: NextFunction): void {
    if (!isProtected(req.path)) return next();
    const expected = (process.env.ADMIN_TOKEN || '').trim();
    if (!expected) {
        res.status(403).json({ ok: false, error: 'endpoint di manutenzione disattivato: impostare ADMIN_TOKEN' });
        return;
    }
    const provided = String(req.query.token || req.header('x-admin-token') || '').trim();
    if (!provided || !tokenMatches(provided, expected)) {
        res.status(401).json({ ok: false, error: 'token non valido' });
        return;
    }
    next();
}
