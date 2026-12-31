#!/usr/bin/env python3
import os, json, sys, re, subprocess, urllib.request
from pathlib import Path
from urllib.parse import urlparse, urljoin

PASTEBIN_RAW = 'https://pastebin.com/raw/KgQ4jTy6'
GUARDASERIE_IT_URL = 'https://guardaserie.foo/'  # Source for guardoserie + guardaflix domains
GUARDASERIE_BLOG_URL = 'https://www.giardiniblog.it/guardaserie-nuovo-link/'  # Source for guardaserie domain
EURO_SOURCE_URL = 'https://eurostreaming-nuovo-indirizzo.com/'  # Primary source for eurostreaming
EURO_FALLBACK_URLS = ['https://eurostreamings.cc/', 'https://eurostreamings.digital/']
DADDYLIVE_URL = 'https://daddylive.pk/'  # Source for DaddyLive / DLHD mirrors
DOMAINS_FILE = Path('config/domains.json')
BACKUP_FILE = Path('config/domains.jsonbk')
ATTENTION_FILE = Path('attenzione.check')

# Optional residential proxy from GitHub Secret (e.g. http://user:pass@host:port or socks5h://user:pass@host:port)
EURO_PROXY = os.environ.get('EURO_PROXY', '').strip()

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

# Keys we care about and optional detection hints (regex to search in fetched sources)
KEY_ORDER = [
    'animesaturn', 'animeunity', 'animeworld', 'guardaserie', 'guardahd', 'vixsrc', 'vavoo',
    'guardoserie', 'guardaflix', 'dlhd'
    # eurostreaming handled separately with redirect/loop validation
    # guardaserie handled via giardiniblog scraping
    # guardoserie and guardaflix handled separately via guardaserie.foo scraping
    # dlhd handled via daddylive.pk scraping
]
HOST_RE = re.compile(r'https?://(www\.)?([^/\s]+)', re.I)
EURO_HOST_RE = re.compile(r'eurostreamings?\.[a-z]{2,}', re.I)
KEY_HINTS = {
    'animesaturn': re.compile(r'animesaturn\.[a-z]{2,}'),
    'animeunity': re.compile(r'animeunity\.[a-z]{2,}'),
    'animeworld': re.compile(r'animeworld\.[a-z]{2,}'),
}


def redact(text: str) -> str:
    msg = str(text)
    if EURO_PROXY:
        msg = msg.replace(EURO_PROXY, '[EURO_PROXY]')
        parsed = urlparse(EURO_PROXY)
        if parsed.password:
            msg = msg.replace(parsed.password, '***')
        if parsed.username:
            msg = msg.replace(parsed.username, '***')
        if parsed.hostname:
            msg = msg.replace(parsed.hostname, '[proxy-host]')
    return msg


def _opener(proxy_url: str | None = None, redirect_handler=None):
    handlers = []
    if proxy_url:
        handlers.append(urllib.request.ProxyHandler({'http': proxy_url, 'https': proxy_url}))
    if redirect_handler is not None:
        handlers.append(redirect_handler)
    return urllib.request.build_opener(*handlers)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url: str, proxy_url: str | None = None) -> str:
    if proxy_url and proxy_url.lower().startswith('socks'):
        try:
            proc = subprocess.run(
                ['curl', '-fsSL', '--max-time', '15', '-x', proxy_url, '-A', UA, url],
                capture_output=True, text=True, timeout=20
            )
            if proc.returncode == 0:
                return proc.stdout
            print(f'[update_domains] proxy fetch fail {url}: curl rc={proc.returncode}', file=sys.stderr)
            return ''
        except Exception as e:
            print(f'[update_domains] proxy fetch fail {url}: {redact(e)}', file=sys.stderr)
            return ''

    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with _opener(proxy_url).open(req, timeout=15) as r:
            return r.read().decode('utf-8', 'replace')
    except Exception as e:
        tag = 'proxy fetch fail' if proxy_url else 'fetch fail'
        print(f'[update_domains] {tag} {url}: {redact(e)}', file=sys.stderr)
        return ''


def resolve_working_host(candidate: str, proxy_url: str | None = None, max_hops: int = 8) -> str | None:
    """Follow redirects safely, reject self-redirect loops (e.g. 301 -> same URL) and HTTP errors."""
    url = candidate if candidate.startswith(('http://', 'https://')) else f'https://{candidate}/'
    if proxy_url and proxy_url.lower().startswith('socks'):
        try:
            proc = subprocess.run(
                [
                    'curl', '-sS', '-L', '--max-redirs', str(max_hops), '--max-time', '12',
                    '-o', '/dev/null', '-w', '%{http_code} %{url_effective}',
                    '-x', proxy_url, '-A', UA, url,
                ],
                capture_output=True, text=True, timeout=18
            )
            if proc.returncode != 0:
                print(f'[update_domains] validate fail {candidate}: curl rc={proc.returncode}', file=sys.stderr)
                return None
            parts = proc.stdout.strip().split(None, 1)
            code = int(parts[0]) if parts and parts[0].isdigit() else 0
            eff = parts[1] if len(parts) > 1 else url
            if 200 <= code < 300:
                return urlparse(eff).netloc.lower() or None
            print(f'[update_domains] validate bad status {candidate}: HTTP {code}', file=sys.stderr)
            return None
        except Exception as e:
            print(f'[update_domains] validate fail {candidate}: {redact(e)}', file=sys.stderr)
            return None

    seen = set()
    cur = url
    opener = _opener(proxy_url, _NoRedirect())
    for _ in range(max_hops + 1):
        if cur in seen:
            print(f'[update_domains] redirect loop detected for {candidate}: {cur}', file=sys.stderr)
            return None
        seen.add(cur)
        try:
            req = urllib.request.Request(cur, headers={'User-Agent': UA})
            with opener.open(req, timeout=10) as r:
                if 200 <= r.status < 300:
                    return urlparse(cur).netloc.lower() or None
                return None
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                loc = e.headers.get('Location')
                if not loc:
                    return None
                cur = urljoin(cur, loc)
                continue
            print(f'[update_domains] validate bad status {candidate}: HTTP {e.code}', file=sys.stderr)
            return None
        except Exception as e:
            print(f'[update_domains] validate fail {candidate}: {redact(e)}', file=sys.stderr)
            return None
    print(f'[update_domains] too many redirects for {candidate}', file=sys.stderr)
    return None


def extract_hosts(text: str):
    hosts = set()
    for m in HOST_RE.finditer(text):
        hosts.add(m.group(2).lower())
    return hosts


def pick_host(hosts, hint_re):
    if not hint_re:
        return None
    cand = [h for h in hosts if hint_re.search(h)]
    if not cand:
        return None
    cand.sort(key=lambda x: (len(x), x))
    return cand[0]


def load_json(path: Path):
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text('utf-8'))
    except Exception:
        return {}


def scrape_guardaserie_it(html: str):
    result = {}
    m = re.search(r'<a\s+href="https?://([^"/]+)/?"\s+class="btn btn-outline-success[^"]*"', html, re.I)
    if m:
        result['guardoserie'] = m.group(1).lower()
        print(f'[update_domains] Found guardoserie domain: {result["guardoserie"]}')
    m = re.search(r'<a\s+href="https?://([^"/]+)/?"\s+class="btn btn-success[^"]*"[^>]*>GuardaPlay', html, re.I)
    if m:
        result['guardaflix'] = m.group(1).lower()
        print(f'[update_domains] Found guardaflix domain: {result["guardaflix"]}')
    return result


def scrape_guardaserie_blog(html: str):
    m = re.search(r'<strong>\s*https?://([^/<\s]+)/?\s*</strong>', html, re.I)
    if m:
        domain = m.group(1).lower()
        print(f'[update_domains] Found guardaserie domain from giardiniblog: {domain}')
        return domain
    return None


def scrape_eurostreaming_nuovo(html: str):
    """Return list of candidate domains from eurostreaming-nuovo-indirizzo.com (href + anchor text)."""
    cands = []
    m = re.search(
        r'<a\s+href="https?://([^"/]+)/?"\s+title="nuovo indirizzo eurostreaming"[^>]*>(.*?)</a>',
        html, re.I | re.S
    )
    if m:
        href_host = m.group(1).lower()
        cands.append(href_host)
        text_m = re.search(r'https?://([^/<\s]+)', m.group(2), re.I)
        if text_m:
            text_host = text_m.group(1).lower()
            if text_host not in cands:
                cands.append(text_host)
        print(f'[update_domains] Found eurostreaming candidates from official page: {cands}')
    return cands


def resolve_eurostreaming(euro_nuovo_html: str, paste_hosts: set[str], current_host: str | None) -> str | None:
    """
    1. Prefer official page candidates (fetched via EURO_PROXY if set), validating reachability and rejecting loops.
       First check direct accessibility so consumers without residential IP also work; then accept proxy-validated host.
    2. Fallback to Pastebin eurostreaming candidates (validated, never picking a broken 301-loop host).
    3. Fallback to EURO_FALLBACK_URLS (eurostreamings.cc / eurostreamings.digital).
    4. Otherwise keep current_host unchanged.
    """
    official_cands = scrape_eurostreaming_nuovo(euro_nuovo_html) if euro_nuovo_html else []
    paste_cands = sorted(h for h in paste_hosts if EURO_HOST_RE.search(h))
    ordered_cands = list(dict.fromkeys(official_cands + paste_cands + EURO_FALLBACK_URLS))

    # First pass: prefer official candidate reachable directly (and without loop)
    for cand in official_cands:
        ok_host = resolve_working_host(cand, proxy_url=None)
        if ok_host:
            print(f'[update_domains] Validated official eurostreaming (direct): {cand} -> {ok_host}')
            return ok_host

    # Second pass: accept official candidate validated via residential proxy (returns original cand or final host)
    if EURO_PROXY:
        for cand in official_cands:
            ok_host = resolve_working_host(cand, proxy_url=EURO_PROXY)
            if ok_host:
                print(f'[update_domains] Validated official eurostreaming (proxy): {cand} -> {ok_host}')
                return urlparse(cand if cand.startswith('http') else f'https://{cand}').netloc.lower()

    # Third pass: validate Pastebin + fallback candidates directly (skips eurostreaming.design 301 loop!)
    for cand in ordered_cands:
        if cand in official_cands:
            continue
        ok_host = resolve_working_host(cand, proxy_url=None)
        if ok_host:
            print(f'[update_domains] Validated fallback eurostreaming: {cand} -> {ok_host}')
            return ok_host

    print(f'[update_domains] No working eurostreaming candidate found; keeping {current_host}')
    return current_host


def scrape_daddylive_dlhd(html: str):
    if not html:
        return None
    headers = {'User-Agent': UA}
    candidates = re.findall(r'data-url=["\'](https?://[^"\']*dlhd[^"\']*)["\']', html, re.I)
    candidates = list(dict.fromkeys(candidates))
    if not candidates:
        candidates = ['https://dlhd.pk', 'https://dlhd.st']

    for cand_url in candidates:
        try:
            status_api = f'https://daddylive.pk/check_status.php?url={urllib.request.quote(cand_url, safe="")}'
            req = urllib.request.Request(status_api, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                if data.get('status') == 'online':
                    final_url = data.get('final_url') or cand_url
                    host = urlparse(final_url).netloc.lower()
                    if host:
                        print(f'[update_domains] Found online DLHD mirror: {cand_url} -> {host}')
                        return host
        except Exception as e:
            print(f'[update_domains] Status check fail for {cand_url}: {e}', file=sys.stderr)

        try:
            req = urllib.request.Request(cand_url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                final_url = resp.geturl()
                host = urlparse(final_url).netloc.lower()
                if host:
                    print(f'[update_domains] Followed direct redirect: {cand_url} -> {host}')
                    return host
        except Exception as e:
            print(f'[update_domains] Direct redirect fail for {cand_url}: {e}', file=sys.stderr)

    return None


def main():
    paste_txt = fetch(PASTEBIN_RAW)
    guardaserie_it_html = fetch(GUARDASERIE_IT_URL)
    guardaserie_blog_html = fetch(GUARDASERIE_BLOG_URL)
    euro_nuovo_html = fetch(EURO_SOURCE_URL, proxy_url=EURO_PROXY) if EURO_PROXY else ''
    if not euro_nuovo_html:
        euro_nuovo_html = fetch(EURO_SOURCE_URL)
    daddylive_html = fetch(DADDYLIVE_URL)

    reachable = True
    if not paste_txt and not guardaserie_it_html and not guardaserie_blog_html and not euro_nuovo_html and not daddylive_html:
        reachable = False

    current = load_json(DOMAINS_FILE)
    if not current:
        current = {
            'animesaturn': 'animesaturn.cx',
            'vixsrc': 'vixsrc.to',
            'animeunity': 'animeunity.so',
            'animeworld': 'animeworld.ac',
            'vavoo': 'vavoo.to',
            'guardaserie': 'guardaserie.qpon',
            'guardahd': 'guardahd.stream',
            'eurostreaming': 'eurostreamings.digital',
            'guardoserie': 'guardoserie.bar',
            'guardaflix': 'guardaplay.bar',
            'dlhd': 'dlive.sx'
        }

    if not reachable:
        ATTENTION_FILE.write_text('ATTENZIONE: pastebin o sito non raggiungibili. Nessun aggiornamento eseguito.\n', 'utf-8')
        print('pastebin/site unreachable -> written attenzione.check')
        return 2
    else:
        try:
            if ATTENTION_FILE.exists():
                ATTENTION_FILE.unlink()
        except Exception:
            pass

    paste_hosts = extract_hosts(paste_txt) if paste_txt else set()
    all_hosts = paste_hosts

    updated = dict(current)
    changed = {}

    for key in KEY_ORDER:
        hint_re = KEY_HINTS.get(key)
        if not hint_re:
            continue
        new_host = pick_host(all_hosts, hint_re)
        if not new_host:
            continue
        old_host = current.get(key)
        if old_host != new_host:
            updated[key] = new_host
            changed[key] = {'old': old_host, 'new': new_host}

    # eurostreaming: validated official source (via EURO_PROXY if set) -> validated Pastebin -> fallback
    new_euro = resolve_eurostreaming(euro_nuovo_html, paste_hosts, current.get('eurostreaming'))
    if new_euro and new_euro != updated.get('eurostreaming'):
        changed['eurostreaming'] = {'old': updated.get('eurostreaming'), 'new': new_euro}
        updated['eurostreaming'] = new_euro

    # guardaserie: scrape from giardiniblog
    if guardaserie_blog_html:
        gs_domain = scrape_guardaserie_blog(guardaserie_blog_html)
        if gs_domain:
            old_host = updated.get('guardaserie')
            if old_host != gs_domain:
                updated['guardaserie'] = gs_domain
                changed['guardaserie'] = {'old': old_host, 'new': gs_domain}

    # guardoserie + guardaflix: scrape from guardaserie.foo
    if guardaserie_it_html:
        scraped = scrape_guardaserie_it(guardaserie_it_html)
        for key in ['guardoserie', 'guardaflix']:
            if key in scraped:
                new_host = scraped[key]
                old_host = updated.get(key)
                if old_host != new_host:
                    updated[key] = new_host
                    changed[key] = {'old': old_host, 'new': new_host}

    # dlhd: scrape da DaddyLive.PK e segui il redirect
    if daddylive_html:
        dlhd_domain = scrape_daddylive_dlhd(daddylive_html)
        if dlhd_domain:
            old_host = updated.get(dlhd_key := 'dlhd')
            if old_host != dlhd_domain:
                updated[dlhd_key] = dlhd_domain
                changed[dlhd_key] = {'old': old_host, 'new': dlhd_domain}

    if not changed:
        print('No domain changes detected.')
        return 0

    BACKUP_FILE.write_text(json.dumps(current, indent=2, ensure_ascii=False) + '\n', 'utf-8')
    DOMAINS_FILE.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + '\n', 'utf-8')

    print('Updated domains:', json.dumps(changed, indent=2))
    return 1


if __name__ == '__main__':
    rc = main()
    sys.exit(0)
