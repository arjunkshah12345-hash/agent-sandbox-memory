"""Build docs/index.html (GitHub Pages) from results/ and paper/numbers.tex."""
import json, os, re, shutil

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RES = os.path.join(ROOT, "results")
OUT = os.path.join(ROOT, "docs")
os.makedirs(OUT, exist_ok=True)

nums = dict(re.findall(r"\\newcommand\{\\(\w+)\}\{(.*)\}", open(os.path.join(ROOT, "paper", "numbers.tex")).read()))
nums = {k: v.replace("\\,", "&#8239;") for k, v in nums.items()}
for t in ("Four", "Five", "Six"):
    nums[f"bar{t}"] = f"{max(2, (float(nums[f'p{t}Pct']) - 98) / 2 * 100):.1f}"
nums["barLive"] = f"{float(nums['pSixLivePct']) / 0.3 * 100:.1f}"
nums["kvmLede"] = open(os.path.join(ROOT, "site", "kvm_lede.html")).read().strip()

F = [f for l in open(os.path.join(RES, "p6_fidelity.jsonl")) for f in json.loads(l)["fidelity"]]
cdf = sorted(max(f["delta_gz"], 100) for f in F)
cdf = [cdf[i] for i in range(0, len(cdf), 4)] + [cdf[-1]]

p7 = json.load(open(os.path.join(RES, "p7_kvm.json"))) if os.path.exists(os.path.join(RES, "p7_kvm.json")) else {}
import statistics
med = lambda xs: statistics.median(xs) if xs else None
p7rows = [{
    "name": k,
    "dirty": med([r["mem_dirty_bytes"] for r in v["rows"] if r.get("mem_dirty_bytes")]),
    "diff": med([r["diff_bytes"] for r in v["rows"]]),
    "pause": med([r["mem_pause_ms"] for r in v["rows"]]),
    "ckpt": med([r["diff_ckpt_ms"] for r in v["rows"]]),
    "resume": med([r["mem_resume_exec_ms"] for r in v["rows"]]),
    "fresh": med([r["diff_restore_fresh_ms"] for r in v["rows"]]),
    "pool": med([r["diff_restore_pool_ms"] for r in v["rows"]]),
    "ok": f"{sum(r['diff_identical'] for r in v['rows'])}/{len(v['rows'])}",
} for k, v in p7.items()]

mismatch = json.load(open(os.path.join(RES, "p6_mismatch.json")))
html = open(os.path.join(ROOT, "site", "template.html")).read()
html = html.replace("/*DATA*/", "const CDF=%s, P7=%s;" % (json.dumps(cdf), json.dumps(p7rows)))
html = html.replace("<!--MISMATCH-->", "".join(f"<li><b>{m['n']} &middot; {m['title']}.</b> {m['text']}</li>" for m in mismatch))
html = re.sub(r"\{\{(\w+)\}\}", lambda m: nums[m.group(1)], html)
open(os.path.join(OUT, "index.html"), "w").write(html)
shutil.copy(os.path.join(ROOT, "paper", "paper.pdf"), os.path.join(OUT, "agent-sandboxes-rarely-need-their-memory.pdf"))
open(os.path.join(OUT, ".nojekyll"), "w").close()
print("built docs/")
