"""Bounded public HTML pilot. No login, internal API, or private input."""
import datetime as dt
import hashlib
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
MAX_BYTES = 8_000_000
SLUGS = ["vevs", "sekretsir", "leukoformula"]
OUT = Path("pilot")
OUT.mkdir(exist_ok=True)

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
                self.meta[k] = (a.get("content") or "")[:500]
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

    def visible(self):
        return "\n".join(s.strip() for s in "".join(self.parts).splitlines() if s.strip())

def retrieve(path, opener):
    assert path.startswith("/") and not path.startswith("//")
    url = ORIGIN + path
    record = {"url": url, "observed_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,text/plain"})
        with opener.open(req, timeout=20) as r:
            raw = r.read(MAX_BYTES + 1)
            record.update(http_status=r.status, content_type=r.headers.get("Content-Type",""),
                          bytes_read=min(len(raw), MAX_BYTES), truncated=len(raw)>MAX_BYTES)
            return record, raw[:MAX_BYTES].decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        record.update(http_status=e.code, retry_after=e.headers.get("Retry-After"))
    except (OSError, ValueError) as e:
        record["error_type"] = type(e).__name__
    return record, ""

def parse_html(body):
    p = Page()
    p.feed(body)
    return p

def extract_profile(body):
    p = parse_html(body)
    visible = p.visible()
    pattern = r"(?i)([\d\s\u00a0,\.]+)\s*(?:subscribers|подписчик(?:ов|а)?)\b"
    counts = re.findall(pattern, visible)
    # Store only clearly marked audience counts, not inferred paid subscribers.
    counts = [re.sub(r"\s+", "", s).strip() for s in counts if s.strip()]
    rates = re.findall(r"(?i)(?:[$€₽]\s*[\d.,]+|[\d.,]+\s*(?:руб\.?|RUB|USD|EUR))\s*(?:per month|/\s*мес\.?|в месяц)", visible)
    title = "".join(p.title_parts).strip()
    if not visible or len(visible)<80:
        status = "render_required"
    elif not counts and not rates:
        status = "metadata_only"
    else:
        status = "public_metadata_observed"
    return {"title":title[:200], "meta":p.meta, "subscriber_counts_text":counts[:5],
            "subscription_price_text":list(dict.fromkeys(rates))[:30],
            "status":status, "paid_subscribers":None, "revenue":None}

def main():
    opener = urllib.request.build_opener(NoRedirect())
    report = {"scope":"public_HTML_pilot", "bulk_collection":False, "requests":[],
              "terms_review":"unresolved", "profiles":[]}
    def finish():
        (OUT/"html-pilot.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    record, body = retrieve("/robots.txt", opener)
    report["requests"].append(record)
    if record.get("http_status")!=200 or record.get("truncated") or not re.search(r"(?im)^\s*User-agent\s*:",body):
        report["stop_reason"]="robots policy unavailable"; finish(); return
    policy = urllib.robotparser.RobotFileParser()
    policy.parse(body.splitlines())
    delay=max(5.0, policy.crawl_delay(UA) or 0, policy.crawl_delay("*") or 0)
    rate=policy.request_rate(UA) or policy.request_rate("*")
    if rate and rate.requests:
        delay=max(delay,rate.seconds/rate.requests)
    report["delay_seconds"]=delay
    if delay>60:
        report["stop_reason"]="delay exceeds pilot budget"; finish(); return
    paths=["/app/offer/user"]+["/"+s for s in SLUGS]
    for path in paths:
        if not policy.can_fetch(UA,ORIGIN+path):
            report["requests"].append({"url":ORIGIN+path,"status":"robots_disallowed"})
            continue
        time.sleep(delay)
        record, body=retrieve(path,opener)
        report["requests"].append(record)
        if record.get("http_status")!=200:
            if record.get("http_status") not in (404,410):
                report["stop_reason"]="unexpected HTTP response or network restriction"; break
            continue
        if not record.get("content_type","").lower().startswith("text/html"):
            report["stop_reason"]="unexpected content type"; break
        if record.get("truncated"):
            report["stop_reason"]="HTML exceeded pilot cap"; break
        if path=="/app/offer/user":
            p=parse_html(body)
            visible=p.visible()
            report["terms_visible_characters"]=len(visible)
            report["terms_body_sha256"]=hashlib.sha256(body.encode()).hexdigest()
            # Surface only short relevant excerpts for human review, never imply approval.
            matches=[]
            for m in re.finditer(r"(?i)\b(?:scrap(?:e|ing|er)|crawler|automated|robot|парсинг|автоматизированн\w*|скрейпинг)\b",visible):
                matches.append(visible[max(0,m.start()-120):m.end()+120])
            report["terms_relevant_excerpts"]=matches[:5]
            if matches:
                report["stop_reason"]="terms language requires human review"; break
        else:
            report["profiles"].append({"url":record["url"],"observed_at":record["observed_at"],**extract_profile(body)})
    finish()

if __name__=="__main__":
    main()
