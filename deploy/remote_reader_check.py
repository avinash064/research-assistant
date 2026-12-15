"""Remote reader check against the research gateway (TS09): catalog, newest blogs, figures, Netron graphs, the Studio
boundary, and no new analysis jobs.

    python deploy/remote_reader_check.py <gateway-url> <host-header|-> <user> <password-file>

Run from the project folder (it counts jobs in var/online/jobs.sqlite). The password is read from a file.
"""
import json, sqlite3, sys, time
import httpx
base = sys.argv[1].rstrip("/")
host = None if sys.argv[2] == "-" else sys.argv[2]
user, pw = sys.argv[3], open(sys.argv[4]).read().strip()
hd = {"Host": host} if host else {}
jobs = lambda: sqlite3.connect("var/online/jobs.sqlite").execute("select count(*) from jobs").fetchone()[0]
out, j0 = {}, jobs()
with httpx.Client(base_url=base, headers=hd, timeout=120, follow_redirects=False) as c:
    out["unauth_catalog"] = c.get("/api/catalog").status_code
    tok = c.post("/api/login", json={"user": user, "password": pw}).json()["token"]
    A = {"Authorization": f"Bearer {tok}"}
    t = time.monotonic(); cat = c.get("/api/catalog", headers=A).json(); out["catalog"] = {"papers": len(cat), "analysed": sum(p["analysed"] for p in cat), "s": round(time.monotonic()-t, 3)}
    timings, figs, local_figs, graphs, served_imgs, refused_local = [], 0, 0, 0, 0, 0
    for pid in ("arxiv:2005.12872", "arxiv:2609.07229", "arxiv:2408.00714", "arxiv:2310.02743"):
        t = time.monotonic(); p = c.get(f"/api/papers/{pid}", headers=A).json()
        art = max((a for a in p["artifacts"] if a["kind"] == "blog.v3"), key=lambda a: a["created_utc"])
        b = c.get(f"/api/artifacts/{art['artifact_id']}", headers=A).json()
        timings.append(round(time.monotonic() - t, 3))
        for blk in b["content"]["blocks"]:
            for f in blk.get("figures") or []:
                if f.get("image"):
                    figs += 1; served_imgs += c.get(f"/fig/{f['image']}", headers=A, cookies={"ris_session": tok}).status_code == 200
                elif f.get("local_image"):
                    local_figs += 1; refused_local += c.get(f"/fig/{f['local_image']}", cookies={"ris_session": tok}).status_code == 404
            for l in blk.get("links") or []:
                path = l.get("path") or l.get("studio_path")
                import re
                if path:  # as the reader does (app.js archPath)
                    m = re.match(r"^/studio/#/arch/([\w.-]+)$", path)
                    path = "/arch/view/" + m.group(1) if m else re.sub(r"^/studio/", "/arch/", path).replace("%2Fstudio%2Fmodels%2F", "%2Farch%2Fmodels%2F")
                if path and blk.get("id") == "netron":
                    r = c.get(path, headers=A); graphs += 1
                    out.setdefault("graph_links", []).append({"paper": pid, "link": path[:60], "status": r.status_code,
                                                              "location": r.headers.get("location", "")[:90], "bytes": len(r.content)})
    out["blogs"] = {"papers": 4, "seconds_each": timings}
    out["figures"] = {"shareable_served": f"{served_imgs}/{figs}", "this_mac_only_refused": f"{refused_local}/{local_figs}"}
    U = "/arch/models/cdd4bc8b6834b145/detr-r50.onnx"; t = time.monotonic(); r = c.get(U, headers=A)
    out["detr_onnx"] = {"status": r.status_code, "MB": round(len(r.content) / 1e6, 1), "s": round(time.monotonic() - t, 2)}
    out["studio"] = {p: c.get(p, headers=A).status_code for p in ("/studio/", "/studio/api/overview", "/api/admin/limits")}
    out["studio_forged"] = c.get("/studio/api/overview", headers={**A, "X-Forwarded-For": "127.0.0.1", "Tailscale-User-Login": "x"}).status_code
out["new_jobs"] = jobs() - j0
print(json.dumps(out, indent=1))
