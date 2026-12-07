"""Public subscription-card enrichment using the card class observed on live Boosty pages."""
import argparse
import collections
import json
import re
import urllib.robotparser
from pathlib import Path
from collect_public import Client, ORIGIN, UA, MIN_DELAY, PRICES, clean, now, load_queue, parse_profile
from offer_layout_pilot import Tree, Node, HEADINGS, SEEDS

CARD_ROOT = re.compile(r"(?:^|\s)SubscriptionLevelsItem-scss--module_root(?:_[A-Za-z0-9_-]+)?(?:\s|$)")
CARD_TITLE = re.compile(r"(?:^|\s)SubscriptionLevelsItem-scss--module_(?:title|name|levelName|levelTitle)(?:_[A-Za-z0-9_-]+)?(?:\s|$)", re.I)
GENERIC = re.compile(r"^(?:subscription levels?|membership levels?|уровни? подписки)(?:\s+\d+)?$",re.I)
BENEFITS = {
    "education":r"\b(?:courses?|tutorials?|lessons?|masterclass|workshops?)\b|(?<!\w)курс(?:ы|а|ов|ам|ом|е)?\b|мастер[- ]класс\w*|обучени\w*|урок\w*",
    "early_access":r"\bearly access\b|ранн\w*\s+доступ\w*|доступ\w*\s+раньше",
    "exclusive_content":r"\bexclusive (?:posts?|videos?|content|art|images?|chapters?)\b|эксклюзивн\w*\s+(?:контент\w*|публикаци\w*|материал\w*|видео|глав\w*)",
    "digital_assets":r"\b(?:psd|brushes|presets|templates|stl|source files?|project files?|patterns?|wallpapers)\b|исходник\w*|пресет\w*|шаблон\w*|выкройк\w*|кисти\s+для|схем\w*\s+вязани\w*",
    "digital_library":r"\b(?:archive access|library of|full archive|all previous posts)\b|библиотек\w*|доступ\w*\s+к\s+архив\w*|все\s+предыдущ\w*\s+публикаци\w*",
    "custom_work":r"\b(?:custom commissions?|custom artwork|commission slots?|personalized artwork|custom requests?)\b|индивидуальн\w*\s+заказ\w*|(?:рисунок|иллюстраци\w*)\s+на\s+заказ",
    "consulting":r"\b(?:consultation|consultations|one.on.one coaching|individual feedback)\b|консультаци\w*|индивидуальн\w*\s+разбор\w*",
    "community":r"\b(?:private discord|private community|private chat|members.only chat|private telegram)\b|закрыт\w*\s+(?:чат\w*|клуб\w*|сообществ\w*|групп\w*|канал\w*)",
    "software_features":r"\b(?:premium features?|software updates?|mod updates?|beta access|plugin updates?)\b|дополнительн\w*\s+функци\w*|обновлени\w*\s+(?:мод\w*|программ\w*|плагин\w*)",
    "technical_support":r"\b(?:technical support|priority support|tech support)\b|тех\s*поддержк\w*|техническ\w*\s+поддержк\w*",
    "voluntary_support":r"\b(?:support my work|support my art|support me|support the project|donation|donate|tip jar)\b|добровольн\w*\s+поддержк\w*|поддерж\w*\s+(?:меня|автор\w*|проект\w*|творчеств\w*)|донат\w*",
    "creative_process":r"\b(?:work in progress|wip|behind the scenes|speedpaint|making.of)\b|процесс\w*\s+(?:рисовани\w*|создани\w*)|за\s+кадр\w*|скетч\w*",
    "voting":r"\b(?:vote on|voting rights|polls|choose the next)\b|голосовани\w*|выбира\w*\s+следующ\w*",
    "ad_free":r"\b(?:ad.free|without ads|no ads)\b|без\s+реклам\w*",
    "commercial_license":r"\b(?:commercial license|commercial use rights|commercial usage rights)\b|коммерческ\w*\s+лицензи\w*|коммерческ\w*\s+использовани\w*",
    "live_events":r"\b(?:live workshops?|live sessions?|live streams?)\b|прям\w*\s+эфир\w*|онлайн[- ]встреч\w*",
    "recognition":r"\b(?:credits|your name in|special thanks)\b|имя\s+в\s+титр\w*|благодарност\w*\s+в\s+титр\w*",
}
BENEFITS = {k:re.compile(v,re.I) for k,v in BENEFITS.items()}

def extract_tiers(body):
    tree=Tree();tree.feed(body);tree.close()
    for n in reversed(tree.nodes):
        parts=[];size=0
        for c in n.children:
            s=c.text if isinstance(c,Node) else c
            if s and size<4000:
                parts.append(s[:4000-size]);size+=len(parts[-1])+1
        n.text=" ".join(" ".join(parts).split())[:4000]
    roots=[]
    for n in tree.nodes:
        if not CARD_ROOT.search(n.hint()):
            continue
        p=n.parent
        nested=False
        while p is not None:
            if CARD_ROOT.search(p.hint()):
                nested=True;break
            p=p.parent
        if not nested:roots.append(n)
    out=[]
    seen=set()
    for root in roots:
        descendants=[root]
        for n in descendants:
            descendants.extend(c for c in n.children if isinstance(c,Node))
        names=[]
        for n in descendants[1:]:
            title=n.text.strip()
            if not title or len(title)>160 or PRICES.search(title) or GENERIC.fullmatch(title):
                continue
            score=3 if CARD_TITLE.search(n.hint()) else 2 if n.tag in HEADINGS else 1 if re.search(r"(?i)(?:title|heading|name)",n.hint()) else 0
            if score:names.append((score,title))
        name=clean(max(names,key=lambda x:x[0])[1],160) if names else None
        prices=list(dict.fromkeys(" ".join(m.split()) for m in PRICES.findall(root.text)))[:10]
        # Multiple displayed prices may be promotions or longer-period equivalents.
        signals={k:clean(m.group(0),64) for k,p in BENEFITS.items() if (m:=p.search(root.text))}
        key=(name,tuple(prices),tuple(signals))
        if key in seen:continue
        seen.add(key)
        out.append({"name":name,"monthly_price_text":prices,"benefit_signals":signals,
                    "price_basis":"displayed_monthly_text_not_billing_terms",
                    "association_status":"same_explicit_card" if name and prices else "partial_card",
                    "actual_sales_confirmed":False})
    return {"card_count":len(roots),"tiers":out,"complete_tier_count":sum(t["association_status"]=="same_explicit_card" for t in out)}

def run(queue,out,client):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    records=out/"offer_observations.jsonl"
    seen=set()
    previous={}
    if records.exists():
        for l in records.read_text(encoding="utf-8").splitlines():
            if l:
                r=json.loads(l)
                if r.get("status") in ("tier_cards_observed","no_card_detected","not_found"):
                    seen.add(r["slug"]);previous[r["slug"]]=r
    else:records.touch()
    ordered=list(dict.fromkeys([s for s in SEEDS if s in queue]+queue))
    report={"started_at":now(),"queue_size":len(queue),"requests":0,"new_observations":0,"previously_completed":len(seen),"stop_reason":None,
            "permission_basis":"operator states public collection allowed up to 30 pages/minute","independent_terms_verification":False,
            "pilot_gate":"require card-scoped named price for VEVS, sekretsir and insaro before remaining queue"}
    statuses=collections.Counter()
    def finish():
        report.update(finished_at=now(),delay_seconds=client.delay,status_counts=dict(statuses),remaining_in_queue=sum(s not in seen for s in queue))
        (out/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        (out/"remaining.txt").write_text("".join(s+"\n" for s in queue if s not in seen),encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False),flush=True)
    try:
        rec,body=client.get("/robots.txt");report["requests"]+=1
        if rec.get("http_status")!=200 or rec.get("truncated") or not re.search(r"(?im)^\s*User-agent\s*:",body):
            report["stop_reason"]="robots_unavailable";return
        policy=urllib.robotparser.RobotFileParser();policy.parse(body.splitlines())
        rate=policy.request_rate(UA) or policy.request_rate("*")
        client.delay=max(MIN_DELAY,policy.crawl_delay(UA) or 0,policy.crawl_delay("*") or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
        if client.delay>60:
            report["stop_reason"]="crawl_delay_exceeds_budget";return
        required={"vevs","sekretsir","insaro"}&set(queue)
        passed={s for s in required if previous.get(s,{}).get("complete_tier_count",0)>0}
        for slug in ordered:
            if slug not in SEEDS and not required<=passed:
                report["stop_reason"]="pilot_gate_failed";break
            if slug in seen:continue
            if not policy.can_fetch(UA,ORIGIN+"/"+slug):
                report["stop_reason"]="robots_disallowed";break
            r,body=client.get("/"+slug);report["requests"]+=1;r["slug"]=slug
            code=r.get("http_status")
            if code==200 and not r.get("truncated") and r.get("content_type","").lower().startswith("text/html"):
                profile=parse_profile(body)
                if profile["status"] in ("public_metadata_observed","metadata_only"):
                    r.update(extract_tiers(body))
                    r["status"]="tier_cards_observed" if r["card_count"] else "no_card_detected"
                else:r["status"]="unverified_html"
            elif code in (404,410):r["status"]="not_found"
            else:
                r["status"]="retry_required"
                report["stop_reason"]="access_restriction" if code in (401,403,429) else "unexpected_response"
            with records.open("a",encoding="utf-8") as f:
                f.write(json.dumps(r,ensure_ascii=False)+"\n");f.flush()
            report["new_observations"]+=1;statuses[r["status"]]+=1
            if r["status"] in ("tier_cards_observed","no_card_detected","not_found"):seen.add(slug)
            if slug in required and r.get("complete_tier_count",0)>0:passed.add(slug)
            print(json.dumps({"slug":slug,"status":r["status"],"cards":r.get("card_count",0),"named_prices":r.get("complete_tier_count",0)}),flush=True)
            if report["stop_reason"]:break
        report["pilot_gate_passed"]=required<=passed
        if not report["stop_reason"]:report["stop_reason"]="queue_complete"
    finally:finish()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--queue",default="public_offer_queue_v8.txt")
    p.add_argument("--out",default="offers_out")
    a=p.parse_args()
    run(load_queue(a.queue),a.out,Client())
