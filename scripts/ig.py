"""Publish carousel ke Instagram. Mode: check (baca saja) | publish."""
import json, os, sys, time, glob, datetime, urllib.request, urllib.parse, urllib.error

TOKEN = os.environ["IG_ACCESS_TOKEN"].strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "Herlanggaws/braggingclub-assets")
RAW = f"https://raw.githubusercontent.com/{REPO}/main"
V = "v21.0"
WIB = datetime.timezone(datetime.timedelta(hours=7))


def call(method, base, path, **params):
    params["access_token"] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f"https://{base}/{V}/{path}"
    if method == "GET":
        req = urllib.request.Request(url + "?" + data.decode())
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": json.loads(e.read() or b"{}").get("error", {"code": e.code})}


def resolve_account():
    """Return (api_host, ig_user_id, username) or exit with diagnostics."""
    r = call("GET", "graph.instagram.com", "me", fields="user_id,username,account_type,media_count")
    print("graph.instagram.com /me:", {k: v for k, v in r.items() if k != "id"} if "error" not in r else r["error"].get("message"))
    if "error" not in r:
        return "graph.instagram.com", r.get("user_id") or r["id"], r.get("username")
    fixed = (os.environ.get("IG_USER_ID") or "17841437629326148").strip()
    if fixed:
        r = call("GET", "graph.facebook.com", fixed, fields="id,username,media_count")
        print("graph.facebook.com /IG_USER_ID:", r)
        if "error" not in r:
            return "graph.facebook.com", r["id"], r.get("username")
    me = call("GET", "graph.facebook.com", "me", fields="id,name")
    print("graph.facebook.com /me:", me)
    perms = call("GET", "graph.facebook.com", "me/permissions")
    print("permissions:", [p["permission"] for p in perms.get("data", []) if p.get("status") == "granted"])
    acc = call("GET", "graph.facebook.com", "me/accounts", fields="name,instagram_business_account{id,username}")
    pages = acc.get("data", [])
    print("pages:", [(p.get("name"), p.get("instagram_business_account")) for p in pages] or acc.get("error"))
    for p in pages:
        iba = p.get("instagram_business_account")
        if iba:
            return "graph.facebook.com", iba["id"], iba.get("username")
    biz = os.environ.get("BUSINESS_ID", "1897786968318900")
    for edge in ("owned_instagram_accounts", "instagram_accounts"):
        r = call("GET", "graph.facebook.com", f"{biz}/{edge}", fields="id,username")
        print(f"business {edge}:", r.get("data", r.get("error", {}).get("message")))
        for a in r.get("data", []):
            if a.get("username", "").lower() == "braggingclub" or len(r["data"]) == 1:
                return "graph.facebook.com", a["id"], a.get("username")
    sys.exit("GAGAL: token nggak nyambung ke akun Instagram mana pun.")


def publish(host, ig, folder):
    slides = sorted(glob.glob(f"{folder}/slide-*.jpg"))
    caption = open(f"{folder}/caption.txt").read().strip()
    assert 2 <= len(slides) <= 10, slides
    children = []
    for s in slides:
        r = call("POST", host, f"{ig}/media", image_url=f"{RAW}/{s}", is_carousel_item="true")
        if "error" in r:
            sys.exit(f"GAGAL bikin item {s}: {r['error']}")
        children.append(r["id"])
        print("item", s, r["id"])
    r = call("POST", host, f"{ig}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)
    if "error" in r:
        sys.exit(f"GAGAL bikin carousel: {r['error']}")
    cid = r["id"]
    for _ in range(30):
        st = call("GET", host, cid, fields="status_code")
        print("status:", st.get("status_code"))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            sys.exit(f"GAGAL proses carousel: {st}")
        time.sleep(10)
    r = call("POST", host, f"{ig}/media_publish", creation_id=cid)
    if "error" in r:
        sys.exit(f"GAGAL publish: {r['error']}")
    link = call("GET", host, r["id"], fields="permalink").get("permalink")
    print("PUBLISHED", r["id"], link)
    return r["id"], link


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    host, ig, user = resolve_account()
    print(f"Akun: @{user} (id {ig}) via {host}")
    if mode == "check":
        lim = call("GET", host, f"{ig}/content_publishing_limit", fields="quota_usage,config")
        print("publishing limit:", lim)
        return
    now = datetime.datetime.now(WIB)
    if os.environ.get("EVENT") == "schedule" and not (10 <= now.hour <= 13):
        print(f"Cron telat ({now:%H:%M} WIB), di luar jam 10-13 WIB. Nggak posting biar nggak tayang jam aneh.")
        return
    today = os.environ.get("POST_DATE") or now.date().isoformat()
    sched = json.load(open("schedule.json"))["posts"]
    done = json.load(open("published.json"))
    only = (os.environ.get("ONLY_FOLDER") or "").strip()
    if only:
        todo = [p for p in sched if p["folder"] == only and p["folder"] not in done]
    else:
        todo = [p for p in sched if p["date"] == today and p["folder"] not in done]
    if not todo:
        print(f"Nggak ada jadwal buat {today} (atau udah dipost).")
        return
    for p in todo:
        mid, link = publish(host, ig, p["folder"])
        done[p["folder"]] = {"date": today, "media_id": mid, "permalink": link}
        json.dump(done, open("published.json", "w"), indent=2)


if __name__ == "__main__":
    main()
