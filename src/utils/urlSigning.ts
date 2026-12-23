/*
 * Firma HMAC dei parametri degli URL che l'addon genera per sé stesso
 * (es. /vixsynthetic), così l'endpoint accetta solo URL prodotti dall'addon.
 * Segreto: STREAMVIX_URL_SIGNING_KEY se impostata, altrimenti uno casuale per
 * processo (gli URL firmati valgono fino al riavvio). Con più repliche dietro
 * un bilanciatore la variabile è necessaria e deve essere uguale per tutte.
 */
import { createHmac, randomBytes, timingSafeEqual } from 'crypto';

const SECRET: Buffer = (() => {
    const fromEnv = (process.env.STREAMVIX_URL_SIGNING_KEY || '').trim();
    return fromEnv ? Buffer.from(fromEnv, 'utf8') : randomBytes(32);
})();

export function signParts(...parts: string[]): string {
    return createHmac('sha256', SECRET).update(parts.join('\n')).digest('base64url').slice(0, 32);
}

export function verifyParts(signature: string, ...parts: string[]): boolean {
    const expected = Buffer.from(signParts(...parts));
    const provided = Buffer.from(String(signature || ''));
    return provided.length === expected.length && timingSafeEqual(provided, expected);
}
