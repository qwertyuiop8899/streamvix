/*
 * Millisecondi fino al prossimo hour:minute, dato l'orario attuale.
 * L'orario di Roma ricavato con toLocaleString non ha i millesimi: per tutto il
 * secondo dello scatto la differenza vale 0 e il lavoro si ripeterebbe in ciclo.
 * Il timer può anche scattare un attimo prima. Entro un secondo dall'orario si
 * passa quindi al giorno dopo.
 */
const DAY_MS = 24 * 60 * 60 * 1000;

export function msUntilDaily(now: Date, hour: number, minute: number): number {
    const target = new Date(now.getTime());
    target.setHours(hour, minute, 0, 0);
    const diff = target.getTime() - now.getTime();
    return diff <= 1000 ? diff + DAY_MS : diff;
}
