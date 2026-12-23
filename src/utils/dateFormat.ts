/*
 * Formattatori di date riutilizzabili. Ogni Intl.DateTimeFormat occupa circa
 * 27 KB di memoria nativa, che il garbage collector non vede: crearne uno per
 * evento o per programma fa crescere il processo di centinaia di MB.
 * Le combinazioni locale/opzioni sono poche e fisse, quindi la cache non cresce.
 */
const cache = new Map<string, Intl.DateTimeFormat>();

export function getDateTimeFormat(locale: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
    const key = locale + JSON.stringify(options);
    let fmt = cache.get(key);
    if (!fmt) {
        fmt = new Intl.DateTimeFormat(locale, options);
        cache.set(key, fmt);
    }
    return fmt;
}
