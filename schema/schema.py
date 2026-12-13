import pyarrow.parquet as pq, json
from huggingface_hub import hf_hub_download
p = hf_hub_download("nebius/SWE-agent-trajectories","data/train-00000-of-00012.parquet", repo_type="dataset")
t = next(pq.ParquetFile(p).iter_batches(batch_size=3)).to_pylist()
traj = t[0]["trajectory"]
print("SWEA roles:", [m.get("role") for m in traj][:12]); print("keys:", list(traj[1].keys()))
for m in traj[1:6]: print("##", m.get("role"), "|", str(m.get("text") or m.get("content"))[:500])
p = hf_hub_download("nebius/SWE-rebench-openhands-trajectories","trajectories.parquet", repo_type="dataset")
f = pq.ParquetFile(p); print("OH schema:", f.schema_arrow); print("OH rows:", f.metadata.num_rows)
r = next(f.iter_batches(batch_size=1)).to_pylist()[0]
for k,v in r.items():
    s = v if isinstance(v,str) else json.dumps(v, default=str)
    print(f"--- {k}: {s[:2500]}")
p2 = hf_hub_download("nebius/SWE-rebench-openhands-trajectories","tools.json", repo_type="dataset")
print("TOOLS:", open(p2).read()[:2000])
