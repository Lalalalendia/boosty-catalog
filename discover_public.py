"""Discover creator links from public official catalog pages, then collect metadata."""
import argparse
import json
import re
import urllib.robotparser
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from collect_public import Client, ORIGIN, UA, SLUG, MIN_DELAY, batch, load_queue, now

CATALOG = "/creator-catalog"
RESERVED = {"app","about","login","signup","register","creator-catalog","search","help","faq","support","privacy","terms","robots.txt","favicon.ico","index.html","blog","home","settings","feed"}
SUBSCRIBER_LABEL = re.compile(r"(?i)subscribers?|подписчик")
class CatalogLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.links = []
    def handle_starttag(self, tag, attrs):
        if tag=="a":
            if self.active:
                self.links.append(self.active)
            self.active = [dict(attrs).get("href",""), []]
    def handle_data(self, data):
        if self.active:
            self.active[1].append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.active:
            self.links.append(self.active)
            self.active=None

def extract_links(body):
    p=CatalogLinks()
    p.feed(body)
    p.close()
    if p.active:
        p.links.append(p.active)
    categories=set()
    creators=set()
    for href,parts in p.links:
        u=urlsplit(urljoin(ORIGIN+CATALOG,href))
        if u.scheme!="https" or u.netloc!="boosty.to":
            continue
        path=u.path.rstrip("/")
        if path.startswith(CATALOG+"/"):
            name=path[len(CATALOG)+1:]
            if SLUG.fullmatch(name) and name not in (".",".."):
                categories.add(path)
        elif path.count("/")==1:
            slug=path[1:]
            label=" ".join(parts)
            if SLUG.fullmatch(slug) and slug not in RESERVED and slug not in (".","..") and (SUBSCRIBER_LABEL.search(label) or label.strip()==slug):
                creators.add(slug)
    return categories,creators

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--limit",type=int,default=400)
    parser.add_argument("--out",default="discovery_out")
    args=parser.parse_args()
    if not 1<=args.limit<=400:
        parser.error("limit must be 1..400")
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    client=Client()
    exclude=set(load_queue("public_seed.txt"))|set(load_queue("public_catalog_batch_002.txt"))
    sources=defaultdict(set)
    report={"started_at":now(),"requests":[],"stop_reason":None,"excluded_previously_attempted":len(exclude)}
    def save():
        selected=sorted(set(sources)-exclude)
        (out/"discovered_public_links.json").write_text(json.dumps({s:sorted(sources[s]) for s in selected},indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        (out/"queue.txt").write_text("".join(s+"\n" for s in selected),encoding="utf-8")
        report["new_public_links"]=len(selected)
        report["finished_at"]=now()
        (out/"discovery_summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="requests"},ensure_ascii=False),flush=True)
        return selected
    rec,body=client.get("/robots.txt"); report["requests"].append(rec)
    if rec.get("http_status")!=200 or rec.get("truncated") or not re.search(r"(?im)^\s*User-agent\s*:",body):
        report["stop_reason"]="robots_unavailable";save();return
    policy=urllib.robotparser.RobotFileParser();policy.parse(body.splitlines())
    rate=policy.request_rate(UA) or policy.request_rate("*")
    client.delay=max(MIN_DELAY,policy.crawl_delay(UA) or 0,policy.crawl_delay("*") or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
    if client.delay>60:
        report["stop_reason"]="crawl_delay_exceeds_budget";save();return
    def read_catalog(path):
        if not policy.can_fetch(UA,ORIGIN+path):
            report["requests"].append({"url":ORIGIN+path,"status":"robots_disallowed"})
            return set()
        r,html=client.get(path);report["requests"].append(r)
        if r.get("http_status")!=200 or r.get("truncated") or not r.get("content_type","").lower().startswith("text/html"):
            if r.get("http_status") not in (404,410):
                report["stop_reason"]="unexpected_catalog_response"
            return set()
        cats,creators=extract_links(html)
        r["creator_links"]=len(creators);r["category_links"]=len(cats)
        for slug in creators: sources[slug].add(ORIGIN+path)
        print(json.dumps({"catalog_path":path,"creator_links":len(creators),"category_links":len(cats)}),flush=True)
        return cats
    cats=read_catalog(CATALOG)
    # Literature is an independently verified official category URL.
    cats.add(CATALOG+"/literature")
    for path in sorted(cats)[:12]:
        if report["stop_reason"]:break
        read_catalog(path)
    # Independently observed public homepage entries, not derived from private archive.
    if not report["stop_reason"] and policy.can_fetch(UA,ORIGIN+CATALOG):
        for slug in load_queue("public_catalog_extra.txt"):
            sources[slug].add(ORIGIN+CATALOG)
    selected=save()
    if not report["stop_reason"] and selected:
        # Same client, shared pacing across catalog and profile requests.
        batch(selected,out/"profiles",client,args.limit)

if __name__=="__main__":
    main()
