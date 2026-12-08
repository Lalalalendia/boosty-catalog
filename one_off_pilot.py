"""Inspect visible one-time purchase metadata. Never fetch posts, assets or hidden content."""
import collections
import json
import re
import urllib.robotparser
from pathlib import Path
from collect_public import Client, ORIGIN, UA, MIN_DELAY, clean, now
from offer_layout_pilot import Tree, Node
from offer_enrich import CARD_ROOT

SEEDS=["favoriteplushtoys","aleniya2","58gramm","knitstory","language_planner","balco","insaro","mobiledev","vevs","sekretsir","leukoformula","andreyart","holvekk","vot_eto","air_shape"]
PRICE=re.compile(r"(?i)(?:[$€₽]\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*(?:USD|EUR|RUB|руб\.?))")
MONTHLY=re.compile(r"(?i)(?:per\s+month|/\s*mo(?:nth)?\b|/\s*мес\.?|в\s+месяц|ежемесячно)")
BUY=re.compile(r"(?i)\b(?:buy|purchase|unlock|купить|приобрести|разблокировать)\b")
ONEOFF=re.compile(r"(?i)\b(?:one.time|one.off|single purchase|разов\w*\s+(?:покупк\w*|плат[её]ж\w*)|покупк\w*\s+поста)\b")
CARD=re.compile(r"(?i)(?:post|product|shop|purchase|paywall|paidcontent|offer)")
DONATION=re.compile(r"(?i)(?:donat|goal|tip|fundrais|пожертвован|сбор\s+средств|донат)")
TIER=re.compile(r"(?i)(?:subscriptionlevelsitem|subscriptioncard|membershiptier|tariff)")
GENERIC=re.compile(r"(?i)^(?:buy|purchase|unlock|купить|приобрести|разблокировать|shop|магазин|posts|посты)$")
SAFE_CLASS=re.compile(r"[A-Za-z0-9_:.-]{1,100}")

def within(node,pattern):
    while node is not None:
        if pattern.search(node.hint()):
            return True
        node=node.parent
    return False

def summarize_html(body):
    tree=Tree();tree.feed(body);tree.close()
    for n in reversed(tree.nodes):
        parts=[];size=0
        for c in n.children:
            s=c.text if isinstance(c,Node) else c
            if s and size<1500:
                parts.append(s[:1500-size]);size+=len(parts[-1])+1
        n.text=" ".join(" ".join(parts).split())[:1500]
    candidates=[];seen=set();scopes=collections.Counter()
    for n in tree.nodes:
        label=n.text
        if not label or len(label)>150 or not (BUY.search(label) or ONEOFF.search(label)):
            continue
        if any(isinstance(c,Node) and (BUY.search(c.text) or ONEOFF.search(c.text)) for c in n.children):
            continue
        if within(n,TIER) or within(n,CARD_ROOT) or within(n,DONATION):
            continue
        parent=n;chosen=None
        for _ in range(7):
            if parent is None or parent.tag in ("body","html","root"):break
            if TIER.search(parent.hint()) or DONATION.search(parent.hint()) or MONTHLY.search(parent.text):
                break
            prices=list(dict.fromkeys(" ".join(x.split()) for x in PRICE.findall(parent.text)))
            if len(prices)==1 and len(parent.text)<=800:
                score=2 if CARD.search(parent.hint()) else 1
                if chosen is None or score>chosen[0]:chosen=(score,parent,prices[0])
            parent=parent.parent
        if not chosen:continue
        score,scope,price=chosen
        # The nearest explicit card provides scope; a title remains a candidate only.
        heads=[];children=[scope]
        for x in children:
            children.extend(c for c in x.children if isinstance(c,Node))
            if x is scope or not x.text or len(x.text)>160 or PRICE.search(x.text) or GENERIC.fullmatch(x.text):continue
            if x.tag in ("h2","h3","h4","h5") or re.search(r"(?i)(?:title|heading|productname|postname)",x.hint()):
                heads.append(x.text)
        hint=scope.short_hint()
        key=(hint,price,heads[0] if heads else None)
        if key in seen:continue
        seen.add(key);scopes[hint]+=1
        candidates.append({"price_text":price,"public_title_candidate":clean(heads[0],120) if heads else None,"cta":clean(label,80),"scope_hint":hint,"explicit_card_hint":score==2,"status":"candidate_requires_review"})
        if len(candidates)>=30:break
    return {"one_off_candidates":candidates,"candidate_count":len(candidates),"scope_hints":dict(scopes)}

def main():
    out=Path("one_off_pilot_out");out.mkdir(exist_ok=True)
    client=Client();report={"started_at":now(),"pilot_size":len(SEEDS),"stop_reason":None,"observations":[],"independent_terms_verification":False}
    try:
        rec,body=client.get("/robots.txt")
        if rec.get("http_status")!=200 or rec.get("truncated") or not re.search(r"(?im)^\s*User-agent\s*:",body):
            report["stop_reason"]="robots_unavailable";return
        policy=urllib.robotparser.RobotFileParser();policy.parse(body.splitlines())
        rate=policy.request_rate(UA) or policy.request_rate("*")
        client.delay=max(MIN_DELAY,policy.crawl_delay(UA) or 0,policy.crawl_delay("*") or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
        if client.delay>60:
            report["stop_reason"]="crawl_delay_exceeds_budget";return
        for slug in SEEDS:
            if not policy.can_fetch(UA,ORIGIN+"/"+slug):
                report["stop_reason"]="robots_disallowed";break
            r,body=client.get("/"+slug);r["slug"]=slug
            if r.get("http_status")!=200 or r.get("truncated") or not r.get("content_type","").lower().startswith("text/html"):
                report["observations"].append(r)
                if r.get("http_status") not in (404,410):report["stop_reason"]="unexpected_response";break
                continue
            r.update(summarize_html(body));report["observations"].append(r)
            print(json.dumps({"slug":slug,"candidates":r["candidate_count"]}),flush=True)
        if not report["stop_reason"]:report["stop_reason"]="pilot_complete"
    finally:
        report["finished_at"]=now();report["delay_seconds"]=client.delay
        (out/"one_off_layout_pilot.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps({"profiles":len(report["observations"]),"candidates":sum(x.get("candidate_count",0) for x in report["observations"]),"stop_reason":report["stop_reason"]}),flush=True)

if __name__=="__main__":main()
