"""Inspect public subscription-card layout on a bounded representative pilot."""
import collections
import json
import re
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path
from collect_public import Client, ORIGIN, UA, MIN_DELAY, PRICES, clean, now

SEEDS = ["vevs","sekretsir","leukoformula","insaro","sivakova","dmitry_ray",
         "alexeykulich","air_shape","mobiledev","language_planner","favoriteplushtoys",
         "aleniya2","bluesssatan","abletonprohelp_new","poma_if"]
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
SKIP = {"script","style","noscript","template","svg","iframe","form"}
HEADINGS = {"h1","h2","h3","h4","h5","h6"}
CARD_HINT = re.compile(r"(?i)(?:subscription|tier|level|offer|tariff|pricing|membership)")
TITLE_HINT = re.compile(r"(?i)(?:title|heading|name)")
PRICE_HINT = re.compile(r"(?i)(?:price|cost|amount)")
SECTION = re.compile(r"(?i)(?:subscription levels?|membership levels?|уровни подписки|уровень подписки|платные посты|paid posts|shop|магазин|товары|покупки|purchases)")
SAFE_CLASS = re.compile(r"[A-Za-z0-9_:.-]{1,100}")

class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children = []
        self.text = ""
        self.headings = []
    def hint(self):
        return " ".join(self.attrs.get(k,"") or "" for k in ("class","data-testid","id"))
    def short_hint(self):
        return " ".join(x for x in self.hint().split() if SAFE_CLASS.fullmatch(x))[:180]

class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root=Node("root",{})
        self.stack=[self.root]
        self.skip=[]
        self.nodes=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if self.skip:
            if tag not in VOID: self.skip.append(tag)
            return
        if tag in SKIP or "hidden" in a or a.get("aria-hidden")=="true" or re.search(r"(?i)display\s*:\s*none|visibility\s*:\s*hidden",a.get("style") or ""):
            if tag not in VOID:self.skip.append(tag)
            return
        node=Node(tag,a,self.stack[-1])
        self.stack[-1].children.append(node)
        self.nodes.append(node)
        if tag not in VOID:self.stack.append(node)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)
    def handle_endtag(self,tag):
        if self.skip:
            for i in range(len(self.skip)-1,-1,-1):
                if self.skip[i]==tag:
                    del self.skip[i:];break
            return
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag==tag:
                del self.stack[i:];break
    def handle_data(self,data):
        if not self.skip and data.strip():
            self.stack[-1].children.append(data.strip())

def classify_layout(body):
    tree=Tree();tree.feed(body);tree.close()
    # Reverse preorder gives children before their ancestors.
    # Limit text retained for each node; full HTML is never exported.
    for n in reversed(tree.nodes):
        parts=[];size=0;heads=[]
        for child in n.children:
            s=child.text if isinstance(child,Node) else child
            if s and size<1500:
                parts.append(s[:1500-size]);size+=len(parts[-1])+1
            if isinstance(child,Node):heads.extend(child.headings)
        n.text=" ".join(" ".join(parts).split())[:1500]
        if n.text and len(n.text)<=160 and (n.tag in HEADINGS or TITLE_HINT.search(n.hint())):
            heads.insert(0,n.text)
        n.headings=list(dict.fromkeys(heads))[:12]
    sections=[]
    for n in tree.nodes:
        if n.tag in HEADINGS and len(n.text)<=100 and SECTION.search(n.text):
            sections.append(clean(n.text,100))
    contexts=[];seen=set()
    for n in tree.nodes:
        matches=list(dict.fromkeys(PRICES.findall(n.text)))
        if len(matches)!=1:continue
        price=matches[0]
        if any(isinstance(c,Node) and PRICES.search(c.text) for c in n.children):continue
        ancestors=[];p=n
        for _ in range(7):
            if p is None or p.tag in ("body","html","root"):break
            ancestors.append(p);p=p.parent
        candidates=[]
        for p in ancestors:
            if len(p.text)>700 or list(dict.fromkeys(PRICES.findall(p.text)))!=[price]:continue
            heading=next((x for x in p.headings if x!=price and not PRICES.search(x) and not SECTION.fullmatch(x)),None)
            explicit=bool(CARD_HINT.search(p.hint()))
            if heading and p is not n:
                candidates.append((2 if explicit else 1,p,heading))
        if candidates:
            score,scope,heading=max(candidates,key=lambda x:(x[0],len(x[1].text)))
            key=(price,heading)
            if key in seen:continue
            seen.add(key)
            # Candidate only. Avoid copying full descriptions into public diagnostics.
            contexts.append({"price_text":price,"candidate_heading":clean(heading,120),
                             "scope_tag":scope.tag,"scope_hint":scope.short_hint(),
                             "explicit_card_hint":score==2,
                             "context_length":len(scope.text),
                             "association_status":"candidate_requires_review"})
        else:
            key=(price,None)
            if key in seen:continue
            seen.add(key)
            contexts.append({"price_text":price,"candidate_heading":None,
                             "scope_tag":n.tag,"scope_hint":n.short_hint(),
                             "association_status":"price_only"})
        if len(contexts)>=40:break
    return {"section_headings":list(dict.fromkeys(sections))[:15],"price_contexts":contexts,
            "contexts_with_heading":sum(bool(x["candidate_heading"]) for x in contexts)}

def main():
    out=Path("offer_pilot_out");out.mkdir(exist_ok=True)
    client=Client()
    report={"started_at":now(),"pilot_size":len(SEEDS),"stop_reason":None,"observations":[]}
    def finish():
        report["finished_at"]=now()
        report["delay_seconds"]=client.delay
        (out/"offer_layout_pilot.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps({"profiles":len(report["observations"]),"with_candidate_headings":sum(o.get("contexts_with_heading",0)>0 for o in report["observations"]),"stop_reason":report["stop_reason"]}),flush=True)
    try:
        r,body=client.get("/robots.txt")
        if r.get("http_status")!=200 or r.get("truncated") or not re.search(r"(?im)^\s*User-agent\s*:",body):
            report["stop_reason"]="robots_unavailable";return
        policy=urllib.robotparser.RobotFileParser();policy.parse(body.splitlines())
        rate=policy.request_rate(UA) or policy.request_rate("*")
        client.delay=max(MIN_DELAY,policy.crawl_delay(UA) or 0,policy.crawl_delay("*") or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
        if client.delay>60:
            report["stop_reason"]="crawl_delay_exceeds_budget";return
        for slug in SEEDS:
            if not policy.can_fetch(UA,ORIGIN+"/"+slug):
                report["stop_reason"]="robots_disallowed";break
            r,body=client.get("/"+slug)
            r["slug"]=slug
            if r.get("http_status")!=200 or r.get("truncated") or not r.get("content_type","").lower().startswith("text/html"):
                report["observations"].append(r)
                if r.get("http_status") not in (404,410):
                    report["stop_reason"]="unexpected_response";break
                continue
            r.update(classify_layout(body));report["observations"].append(r)
            print(json.dumps({"slug":slug,"contexts":len(r["price_contexts"]),"candidate_headings":r["contexts_with_heading"]}),flush=True)
        if not report["stop_reason"]:report["stop_reason"]="pilot_complete"
    finally:
        finish()

if __name__=="__main__":
    main()
