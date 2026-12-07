"""Sequential public-page batch collector. No authentication or internal API."""
import argparse
import datetime as dt
import json
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ORIGIN = "https://boosty.to"
UA = "CreatorCatalogResearch/1.0"
MIN_DELAY = 3.0
MAX_BYTES = 8_000_000
SLUG = re.compile(r"[A-Za-z0-9_.-]{1,128}")
COUNTS = re.compile(r"(?i)(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f,]\d{3})+|\d+)\s*(?:subscribers?|подписчик(?:ов|а)?)\b")
APPROX_COUNTS = re.compile(r"(?i)(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(k|тыс\.?|m|млн\.?)\s*(?:subscribers?|подписчик(?:ов|а)?)\b")
PRICES = re.compile(r"(?i)(?:[$€₽]\s*[\d.,]+|[\d.,]+\s*(?:руб\.?|RUB|USD|EUR))\s*(?:per month|/\s*мес\.?|в месяц)")
EMAIL = re.compile(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b")
PHONE = re.compile(r"(?<!\w)\+\d[\d ()-]{8,}\d")

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def clean(s, n=500):
    return PHONE.sub("[contact omitted]", EMAIL.sub("[contact omitted]", " ".join(s.split())))[:n]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.title = False
        self.title_parts = []
        self.parts = []
        self.meta = {}

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self.skip += 1
        if tag == "title":
            self.title = True
        if tag == "meta":
            a = dict(attrs)
            k = a.get("property") or a.get("name")
            if k in ("description", "og:title", "og:description"):
                self.meta[k] = clean(a.get("content") or "")
        if tag in ("p", "h1", "h2", "h3", "div", "li", "br", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template") and self.skip:
            self.skip -= 1
        if tag == "title":
            self.title = False

    def handle_data(self, data):
        if self.skip:
            return
        if self.title:
            self.title_parts.append(data)
        self.parts.append(data)

def parse_profile(body):
    p = Page()
    p.feed(body)
    visible = "\n".join(s.strip() for s in "".join(p.parts).splitlines() if s.strip())
    title = clean("".join(p.title_parts), 200)
    counts = sorted(set(int(re.sub(r"[,\s]", "", s)) for s in COUNTS.findall(visible)))
    approximate = sorted(set(round(float(n.replace(",", ".")) * (1000000 if unit.lower().startswith(("m","млн")) else 1000)) for n,unit in APPROX_COUNTS.findall(visible)))
    rates = list(dict.fromkeys(" ".join(s.split()) for s in PRICES.findall(visible)))[:50]
    identity = bool(p.meta.get("og:title") and title and (
        "exclusive content on boosty" in title.lower() or rates or counts or approximate))
    return {
        "status": "public_metadata_observed" if identity and (rates or counts or approximate) else
                  "metadata_only" if identity else "unverified_html",
        "title": title,
        "public_description": p.meta.get("og:description"),
        "public_display_name": p.meta.get("og:title"),
        "subscriber_counts_observed": counts[:10],
        "subscriber_counts_approximate": approximate[:10],
        "subscribers_approximate": approximate[0] if identity and not counts and len(approximate)==1 else None,
        "subscribers_total": counts[0] if identity and len(counts) == 1 else None,
        "subscription_price_text": rates if identity else [],
        "paid_subscribers": None,
        "revenue": None,
        "review_required": True,
    }

def load_queue(path):
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if not SLUG.fullmatch(s) or s in (".", ".."):
            raise ValueError("Invalid public blog identifier")
        if s not in out:
            out.append(s)
    return out

class Client:
    def __init__(self, opener=None, clock=time.monotonic, sleep=time.sleep):
        self.opener = opener or urllib.request.build_opener(NoRedirect())
        self.clock, self.sleep = clock, sleep
        self.delay = MIN_DELAY
        self.last = None

    def get(self, path):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Invalid request path")
        url = ORIGIN + path
        if self.last is not None:
            self.sleep(max(0, self.delay - (self.clock() - self.last)))
        self.last = self.clock()
        rec = {"url": url, "observed_at": now()}
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept":"text/html,text/plain"})
            with self.opener.open(request, timeout=20) as r:
                body = r.read(MAX_BYTES + 1)
                rec.update(http_status=r.status, content_type=r.headers.get("Content-Type",""),
                           bytes_read=min(len(body),MAX_BYTES), truncated=len(body)>MAX_BYTES)
                return rec, body[:MAX_BYTES].decode("utf-8","replace")
        except urllib.error.HTTPError as e:
            rec.update(http_status=e.code, retry_after=e.headers.get("Retry-After"))
        except (OSError, ValueError) as e:
            rec["error_type"] = type(e).__name__
        return rec, ""

def batch(queue, out, client, limit):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    records = out/"observations.jsonl"
    seen = set()
    if records.exists():
        for line in records.read_text(encoding="utf-8").splitlines():
            if line:
                r = json.loads(line)
                if r.get("status") in ("public_metadata_observed","metadata_only","not_found"):
                    seen.add(r["slug"])
    else:
        records.touch()
    report = {"started_at":now(), "queue_size":len(queue), "previously_completed":len(seen),
              "requests":0, "observations":0, "stop_reason":None,
              "permission_basis":"operator states public collection allowed up to 30 pages/minute",
              "independent_terms_verification":False}
    def finish():
        report["finished_at"] = now()
        report["delay_seconds"] = client.delay
        report["remaining_in_queue"] = sum(s not in seen for s in queue)
        (out/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n", encoding="utf-8")
        (out/"remaining.txt").write_text("".join(s+"\n" for s in queue if s not in seen),encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False),flush=True)

    try:
        rec, body = client.get("/robots.txt")
        report["requests"] += 1
        report["robots_http_status"] = rec.get("http_status")
        if rec.get("http_status") != 200 or rec.get("truncated") or not re.search(r"(?im)^\s*User-agent\s*:",body):
            report["stop_reason"] = "robots_unavailable"
            return
        policy = urllib.robotparser.RobotFileParser()
        policy.parse(body.splitlines())
        rate = policy.request_rate(UA) or policy.request_rate("*")
        client.delay = max(MIN_DELAY, policy.crawl_delay(UA) or 0, policy.crawl_delay("*") or 0,
                           rate.seconds/rate.requests if rate and rate.requests else 0)
        if client.delay > 60:
            report["stop_reason"] = "crawl_delay_exceeds_batch_budget"
            return
        for slug in queue:
            if slug in seen:
                continue
            if report["observations"] >= limit:
                report["stop_reason"] = "batch_limit"
                break
            if not policy.can_fetch(UA,ORIGIN+"/"+slug):
                report["stop_reason"] = "robots_disallowed"
                break
            rec, body = client.get("/"+slug)
            report["requests"] += 1
            rec["slug"] = slug
            code = rec.get("http_status")
            if code == 200 and not rec.get("truncated") and rec.get("content_type","").lower().startswith("text/html"):
                rec.update(parse_profile(body))
            elif code in (404,410):
                rec["status"] = "not_found"
            else:
                rec["status"] = "retry_required"
                report["stop_reason"] = "access_restriction" if code in (401,403,429) else "unexpected_response"
            with records.open("a",encoding="utf-8") as f:
                f.write(json.dumps(rec,ensure_ascii=False)+"\n")
                f.flush()
            report["observations"] += 1
            if rec["status"] in ("public_metadata_observed","metadata_only","not_found"):
                seen.add(slug)
            print(json.dumps({"slug":slug,"http_status":code,"status":rec["status"]}),flush=True)
            if report["stop_reason"]:
                break
        if not report["stop_reason"]:
            report["stop_reason"] = "queue_complete"
    finally:
        finish()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue",default="public_seed.txt")
    parser.add_argument("--out",default="batch_out")
    parser.add_argument("--limit",type=int,default=100)
    args = parser.parse_args()
    if not 1 <= args.limit <= 2400:
        parser.error("limit must be 1..2400")
    batch(load_queue(args.queue),args.out,Client(),args.limit)

if __name__ == "__main__":
    main()
