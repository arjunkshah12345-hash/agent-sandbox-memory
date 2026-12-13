# Classical systems prior art for agent-sandbox directions (a)-(f)

Directions:
- (a) serve file read/edit/grep from a storage-side FS service, no VM; VM only for real execution
- (b) statistical multiplexing of pooled microVMs across sessions during LLM think time
- (c) rebuild sandbox state by deterministically replaying only state-mutating tool calls from the conversation log
- (d) cross-agent content-addressed dedup of checkpoint diffs
- (e) predict from command text whether a step mutates state / leaves a live process
- (f) lazy reconstruction: materialize state only when a later command reads it (read-set analysis)

## Verification status (read this first)

Be skeptical of this file's depth. Disk and tooling limits meant I did NOT read full texts. What I did:
- **[V]** = abstract/landing page fetched or search-confirmed this session (title, authors, venue, headline claims).
- **[M]** = written from memory of the paper; venue/mechanism I am confident of, but NOT re-checked this session. Numbers are omitted unless marked [V].
- Search summaries are secondary; any number below marked [V] should be re-checked against the PDF before it appears in a paper.
- AgentZip and TideSand (named in the README) could not be found by search at all. DSec and SpecBox were not searched. Treat them as unverified and go read them before claiming novelty over them.

Full-text reading of the papers that matter most for novelty (Crab, DeltaBox, Medes, Slacker, Speculator, REAP/FaaSnap, Continuum) is the first follow-up.

---

## 1. Per-work entries

### 1.1 Agent-sandbox systems (closest competitors; most dangerous to novelty)

**Crab: A Semantics-Aware Checkpoint/Restore Runtime for Agent Sandboxes** [V] — arXiv:2604.28138 (HKUST, Apr 2026). https://arxiv.org/abs/2604.28138
- Mechanism: host-side C/R runtime; infers recovery-relevant state from OS-visible effects; skips checkpoints for turns that produce none; overlaps checkpointing with LLM wait time.
- Reported [V, secondary]: up to 87% of turns need no checkpoint; >75% of turns produce no recovery-relevant state; recovery correctness 8% (chat-only) to 100%.
- Covers: (e) PARTIAL-to-FULL (classifying turns by observed OS effects; unclear whether it is predicted from command text pre-execution vs observed post-hoc: CHECK). (b) partial (overlap with think time).
- Assumption: still checkpoints with generic C/R backends (memory-capable) when state matters.

**DeltaBox** [V] — arXiv:2605.22781 (SJTU, May 2026). https://arxiv.org/abs/2605.22781
- Mechanism: Firecracker-based sandbox; "DeltaState" change-tracking of FS and process memory; only deltas copied. Reported [V, secondary] 14 ms checkpoint / 5 ms rollback.
- Covers: (d)-adjacent delta storage only, (a)-(c),(f) none. Keeps memory as first-class state.

**AgentZip, TideSand, SpecBox, DSec** — [unverified]. Named in the README; not found by me. Do not cite until read.

### 1.2 VM checkpointing / migration / fork / honeyfarm

**Remus** (Cully et al., NSDI 2008) [M]. High-availability via continuous asynchronous VM checkpointing to a backup host; output buffered until checkpoint acked.
- Covers: none of (a)-(f) directly; establishes "buffer externally visible output until state is durable", the same commit rule an agent runtime needs for tool results.
- Assumption: whole-VM (memory+disk) state is the unit; fixed high-frequency epochs (tens of ms), not event-driven.

**Live Migration of Virtual Machines** (Clark et al., NSDI 2005) [M]. Pre-copy memory iteratively while VM runs, then stop-and-copy.
- Covers: (b) none. Establishes the cost model (dirty-page rate) that the README's 4.5-1500x claim is compared against.
- Assumption: memory is essential and must move; WWS small.

**Post-copy migration** (Hines & Gopalan, VEE 2009) [M]; demand-paging restore. Covers (f) partially at page granularity (resume first, fetch faulted pages on demand).
- Assumption: guest memory is the state; access set is unknown a priori and discovered by faults.

**SnowFlock** (Lagar-Cavilla et al., EuroSys 2009) [M]. Sub-second VM fork across hosts: ship a tiny VM descriptor, fetch memory/disk pages lazily on demand, avoid fetching pages that will be overwritten (fetch-avoidance), multicast shared pages.
- Covers: (f) PARTIAL (lazy page-level materialization), (d) partial (multicast/dedup of identical fetches across clones). Forking for tree search = same use case as README's fork claim.
- Assumption: clones are mostly-identical and memory-heavy; page granularity, no semantic knowledge of what will be read.

**Potemkin honeyfarm** (Vrable et al., SOSP 2005) [M]. Flash-clone VMs on demand per incoming probe, copy-on-write sharing of pages ("delta virtualization"), gateway multiplexes huge address space onto few physical hosts; VMs reclaimed when idle.
- Covers: (b) PARTIAL-to-FULL in spirit (statistical multiplexing; most VMs idle; spawn on demand), (d) partial (CoW share of a reference image). 
- Assumption: sessions are short, driven by external stimuli, state discardable; no need to preserve session state across idle.

### 1.3 Serverless snapshots / cold start

**Firecracker** (Agache et al., NSDI 2020) [M, URL https://www.usenix.org/conference/nsdi20/presentation/agache]. microVM VMM; snapshot support came later in the project. Baseline for pooling and density (statistical overcommit of memory).
- Covers: (b) PARTIAL (enables dense microVM packing; the paper's own motivation is multiplexing Lambda functions). 
- Assumption: functions short-lived, event-driven; no persistent shell session.

**REAP / vHive** (Ustiugov et al., ASPLOS 2021, arXiv:2101.09355) [V abstract via search]. Finding: functions reuse a stable working set of memory pages across invocations; record the set on first invocation from snapshot, prefetch on later cold starts. Reported [V, secondary] 3.7x average cold-start reduction.
- Covers: (f) PARTIAL (record-and-prefetch minimum set), (a) none.
- Assumption: working set is stable across invocations of the same function (agent steps are not: each step is a different command).

**FaaSnap** (Ao, Porter, Voelker, EuroSys 2022) [V secondary]. Concurrent paging, "loading sets"; up to 3.5x vs REAP, ~3.5% slower than in-memory snapshots [V, secondary].
- Covers: (f) PARTIAL. Assumption: same stable-working-set assumption; memory pages are the unit.

**Catalyzer** (Du et al., ASPLOS 2020) [M]. sfork + on-demand restore of gVisor sandbox state; separates "func-image" into mapped files. Covers (f) partial, (b) none. Assumption: function init state is read-mostly and shareable.

**SEUSS** (Cadden et al., EuroSys 2020) [M]. Unikernel snapshots + page-level CoW "snapshot stacks"; many functions started from shared base snapshots; high density.
- Covers: (d) PARTIAL (page-sharing across instances by common ancestry, not by content hash), (b) partial.
- Assumption: functions are stateless between invocations; state = ancestry chain of snapshots.

**Fireworks** (Shin et al., EuroSys 2022) [M]. Post-JIT VM snapshots to share JIT-compiled code across instances. Covers (d) weakly. Assumption: runtime warm state worth snapshotting.

**AWS Lambda SnapStart** (product, 2022+) [M]. Snapshot of initialized microVM (Firecracker) after init phase; restores on invoke. Covers (f) partial. Assumption: init is expensive, post-init state deterministic-enough. Known issue: uniqueness of restored state (RNG/UUID), cf. SnapShare below.

**Medes** (Saxena et al., EuroSys 2022) [V secondary: search-confirmed]. Introduces a "dedup" sandbox state for idle containers: remove memory pages duplicated across other sandboxes' CRIU checkpoints, fetch back over network when needed. Reported [V, secondary]: 10-50% fewer cold starts, up to 1-2.75x latency improvement.
- Covers: (d) PARTIAL-to-FULL for the cross-sandbox dedup of idle checkpoints (pages, not file diffs; chunk-level redundancy discovery), (b) partial (idle-state management under memory pressure).
- BLUNT: cross-sandbox content dedup of checkpoints is Medes's core claim. Ours differs only in granularity (file diff vs memory page) and workload.

**SnapShare** [V] — arXiv:2610.13318. https://arxiv.org/abs/2610.13318. Isolation-preserving dedup for serverless snapshots: ~70% of a typical snapshot (and ~50% of working set) is shareable infrastructure [V]; shareable only if content matches provider-approved source; pinned across nodes. Reported [V] 39% less remote storage.
- Covers: (d) PARTIAL. Important for us: dedup across *tenants* raises timing side-channel concerns; cross-agent dedup (d) needs an isolation story.

**Serverless in the Wild** (Shahrad et al., ATC 2020, arXiv:2003.03423) [V]. Azure Functions trace: most functions invoked rarely; 8 orders of magnitude range of invocation frequencies [V]. Proposes hybrid histogram keep-alive/pre-warm policy per application (details not verified here; from memory it uses an idle-time histogram, falling back to fixed keep-alive when the histogram is unrepresentative, and time-series for out-of-bound idle times) [M].
- Covers: (b) PARTIAL (keep-alive vs release policy under idle-time distributions).
- Assumption that fails for agents: idle times (inter-invocation) are driven by external triggers; for agents idle time = LLM think time, correlated with context length and model, and per-session, and the *next* arrival is by construction caused by the previous completion (closed-loop), not an open Poisson-like arrival.

### 1.4 Process migration / checkpointing

**CRIU** [M] (https://criu.org). Userspace checkpoint/restore of Linux process trees including memory, FDs, sockets; lazy-pages (userfaultfd) and pre-dump supported. Covers (f) partial via lazy-pages. Assumption: process memory is the state of interest. The README's design is "CRIU only as fallback".

**DMTCP** (Ansel, Arya, Cooperman, IPDPS 2009) [M]. Transparent user-level checkpointing of distributed process groups. Same assumption as CRIU.

**Zap** (Osman et al., OSDI 2002) [M]. Pods: private namespaces enabling process-group migration with virtualized resource names. Pod = the precursor of containers. Covers none of a-f; relevant as precedent for "state = namespace-virtualized process group + FS".

**Sprite** (Douglis & Ousterhout, 1991; Software: Practice and Experience) [M]. Process migration with transparent, network-wide FS; home-node forwarding of location-dependent calls. Covers (a) PARTIAL: Sprite's design has file operations served by a file server while compute migrates; FS state lives server-side, not in the VM. Assumption: all state visible via a single namespace FS.

### 1.5 Record / replay

**rr** (O'Callahan et al., USENIX ATC 2017) [M]. Records nondeterministic inputs (syscall results, signals, scheduling via perf counters) of user-space processes on commodity HW; replay is deterministic. Covers (c) PARTIAL: replay reconstructs execution state from a log of nondeterminism.
- Assumption: log nondeterminism at syscall boundary; programs run as-is. For agents the "log" is the tool-call transcript, but command outputs are NOT logged as inputs to the program (they are outputs), so replay re-executes arbitrary commands including network, time, pip.

**ReVirt** (Dunlap et al., OSDI 2002) [M]. VM-level logging of nondeterministic events for intrusion analysis; replay VM from checkpoint + log. Covers (c) PARTIAL (checkpoint + log replay is the canonical form). Assumption: single-processor deterministic VM replay.

**DoublePlay** (Veeraraghavan et al., ASPLOS 2011) [M]. Uniparallelism for multiprocessor replay. **Arnold** (Devecsery et al., OSDI 2014) [M]. Always-on recording, retroactive analysis. Both: (c) partial; assumption: need exact replay to the instruction/syscall.

**Event sourcing** (Fowler, pattern, ~2005; no formal venue) [M]. State = fold over an event log. Covers (c) FULL conceptually. 

### 1.5b Speculative execution in OSes

**Speculator / "Speculative Execution in a Distributed File System"** (Nightingale, Chen, Flinn, SOSP 2005) [V]. FS predicts result of remote op; Speculator checkpoints calling process and continues; output held until speculation confirmed; ~2x NFS LAN, ~order of magnitude WAN [V secondary].
- Covers: (e) PARTIAL (predicting outcomes), (c) none. Closest classical analog for agents speculatively issuing the next tool call before the previous returns. Assumption: predictions validated cheaply; rollback by process checkpoint.

**Rethink the sync / external synchrony** (Nightingale et al., OSDI 2006) [M]. Not verified this session; commit when externally visible output occurs. Same rule as Crab's "checkpoint only when it matters".

### 1.6 Content-addressed storage, build systems, images

**Venti** (Quinlan & Dorward, FAST 2002) [M]. Write-once archival store keyed by SHA-1 of blocks. (d) FULL as mechanism (content-addressed dedup of blocks).
**Git object store** [M]. Content-addressed trees/blobs/packfiles with delta compression. (d) FULL as mechanism; a file-diff checkpoint could literally be a git tree. (a)-(c) none.
**Nix** (Dolstra, de Jonge, Visser, LISA 2004; thesis 2006) [M]. Store paths hashed by build inputs; functional deployment; deterministic-ish builds. (c) PARTIAL (state = pure function of inputs), (f) PARTIAL (build only what's demanded, lazy evaluation of derivations). Assumption: builds are hermetic functions. Agent commands (pip install from network, tests with time) are not.
**Bazel remote caching / remote execution** [M] (https://bazel.build/remote/caching). Action cache keyed by hash of (command, declared input digests); outputs stored in CAS. This is EXACTLY (c)+(d)+(f) for builds: an action's result is memoized on (command text + input content digests). Assumption: declared inputs, hermetic sandboxing. Directly contrasts with (e)/(f): Bazel gets read-sets from declarations or sandbox tracing, not from guessing.
**ccache** [M]. Memoizes compiler invocations by hash of preprocessed input + flags. (c)/(f) toy version.
**Docker layer dedup** [M]. Content-addressed layers (digest), shared across images. (d) FULL at layer granularity.
**Slacker** (Harter et al., FAST 2016) [V]. Container pull ~3/4 of start time; only 6.4% of pulled data read at startup [V secondary]; lazy-fetch via NFS-backed storage with CoW; 20x faster development cycle [V secondary]. (f) PARTIAL (lazy materialization with empirical small read-set), (a) PARTIAL-to-FULL (container root FS served from a storage-side NFS server; compute attaches to it). Assumption: read-set at startup is a tiny fraction and unknown a priori.
**eStargz / Starlight / Nydus** [M]. Lazy image pulling formats (seekable tar.gz + TOC; Starlight: ATC 2022 [M]; Nydus: Dragonfly project, RAFS chunk-dedup format). Covers (f), (d) (chunk-level dedup) PARTIAL-to-FULL for images. Assumption: read-only image content.

### 1.7 Memory dedup

**KSM** (Linux kernel same-page merging) [M]. Scans, merges identical anonymous pages. **Difference Engine** (Gupta et al., OSDI 2008) [M]. Page sharing + patching (sub-page deltas) + compression across VMs. (d) PARTIAL for memory; applies to live memory not checkpoints. Assumption: many VMs run same OS/app so pages identical. Agent VMs from same base image: true, but README argues memory is not what needs storing.

### 1.8 Storage-side compute

**Amazon S3 Select** [M] (AWS feature, 2018). Server-side filter/projection of objects so only results cross the network. (a) PARTIAL by analogy (push grep/projection to storage). **Computational storage / active disks** (Riedel et al.; Acharya et al. ASPLOS 1998 "Active disks") [M]. Push filtering to device. (a) PARTIAL by analogy. Assumption: operators are fixed, safe, side-effect-free relational/filter ops. Agent grep/edit is similar; arbitrary bash is not.
Also **NFS/9p/virtiofs and any network file server** [M]: serving reads/greps from the server side is decades old. Not citing a single paper; the point is nothing about (a) at the FS-protocol level is new. What is new is only the decision of *when no VM is needed*.

### 1.9 LLM serving schedulers relevant to agents

**InferCept** (Abhyankar et al., ICML 2024, arXiv:2402.01869) [V]. Treats tool calls as interceptions; avoids discarding/recomputing KV context; reported [V] 37-40% of forwarding time wasted by recompute, 1.6-2x throughput. (b) PARTIAL on the *GPU* side: the same think-time-pause problem, for KV memory not sandbox memory.
**Autellix** (Luo et al., arXiv:2502.13965, Feb 2025) [V]. Program-level scheduling of agent LLM calls, 4-15x throughput at same latency [V]. (b) none for sandboxes; reports head-of-line blocking at program level.
**Continuum** (Li et al., arXiv:2511.02230; ICLR 2026 listing) [V secondary]. Keeps KV cache for a TTL after tool call, TTL set from predicted tool-call duration and turn count; program-level FCFS. (b),(e) PARTIAL: PREDICTING TOOL CALL DURATION to decide pinning a resource across the pause is the same decision structure as pinning a sandbox. (e) is about duration, not mutation.
**Parrot** (Lin et al., OSDI 2024) [V]. Semantic Variables expose request dependencies; up to ~12x speedup [V secondary]. None of (a)-(f); about LLM app-level scheduling.
**Conveyor / other "tool-call aware" schedulers** [unverified: not searched]. Do not cite specifics.

---

## 2. Matrix (works x directions)

Legend: F = fully covered, P = partial, - = none. Justifications are one line; "[?]" means unverified detail.

| Work | (a) FS svc | (b) multiplex | (c) replay | (d) CAS dedup | (e) predict | (f) lazy |
|---|---|---|---|---|---|---|
| Crab | - | P overlap w/ think time | - | - | P-F: skip turns w/o state (post-hoc vs pre-hoc [?]) | - |
| DeltaBox | - | - | - | P delta only | - | - |
| Remus | - | - | - | - | - | - |
| Clark live migration | - | - | - | - | - | - |
| Post-copy migration | - | - | - | - | - | P page-fault lazy |
| SnowFlock | - | - | - | P multicast/shared pages | - | P lazy pages, fetch-avoid |
| Potemkin | - | P-F flash clone, multiplex idle | - | P CoW ref image | - | - |
| Firecracker | - | P density/overcommit | - | - | - | - |
| REAP | - | - | - | - | - | P recorded WS prefetch |
| FaaSnap | - | - | - | - | - | P loading sets |
| Catalyzer | - | - | - | - | - | P on-demand restore |
| SEUSS | - | P density | - | P CoW ancestry | - | P |
| Fireworks | - | - | - | weak | - | - |
| SnapStart | - | - | - | - | - | P |
| Medes | - | P idle mgmt | - | P-F cross-sandbox page dedup | - | P remote page fetch |
| SnapShare | - | - | - | P cross-tenant, isolation-aware | - | P WS + on-demand |
| Serverless in the Wild | - | P keep-alive/pre-warm policy | - | - | P predicts idle time | - |
| CRIU | - | - | - | - | - | P lazy-pages |
| DMTCP / Zap | - | - | - | - | - | - |
| Sprite | P server-side FS, compute migrates | - | - | - | - | - |
| rr / ReVirt / DoublePlay / Arnold | - | - | P (log+replay) | - | - | - |
| Event sourcing (pattern) | - | - | F as concept | - | - | - |
| Speculator | - | - | - | - | P predict outcomes | - |
| Venti / Git / Docker layers | - | - | - | F mechanism | - | - |
| Nix | - | - | P pure fn of inputs | P store dedup | - | P lazy eval |
| Bazel remote cache/exec | P remote execution | - | F for hermetic actions (memoize on cmd+input digests) | F | - | P (declared/traced read-sets) |
| ccache | - | - | P | P | - | - |
| Slacker | P NFS-backed root FS | - | - | P | - | F-ish: lazy fetch, 6.4% read [V] |
| eStargz/Starlight/Nydus | - | - | - | P-F chunk dedup (Nydus) | - | P-F lazy pull |
| KSM / Difference Engine | - | - | - | P (memory) | - | - |
| S3 Select / active disks | P pushdown by analogy | - | - | - | - | - |
| InferCept | - | P (KV, not sandbox) | - | - | - | - |
| Autellix | - | - | - | - | - | - |
| Continuum | - | P (KV TTL across tool pause) | - | - | P predict tool duration | - |
| Parrot | - | - | - | - | - | - |

Per-direction verdict:
- (a): NO single paper does "agent tool calls served from storage service". Pieces exist (Sprite, Slacker NFS root, Bazel RE, S3 Select). Novelty risk is moderate: it is an engineering decision, not a new mechanism. Check Crab/DeltaBox/AgentZip/E2B-like systems and "filesystem MCP servers" before claiming.
- (b): HEAVILY covered in spirit (Potemkin, serverless keep-alive, Firecracker, Continuum for KV). Do not claim multiplexing per se.
- (c): Covered as concept (event sourcing, ReVirt, Bazel action cache). Agent-specific version has the hard problem classical work avoids (non-determinism), so claim only with a measured fidelity number.
- (d): Covered (Medes, SnapShare, Venti, Docker, Nydus). Agent-specific file-diff version untested in literature I found.
- (e): Partly covered by Crab (if it is pre-hoc); Continuum predicts duration. Command-text static prediction specifically: nothing found, but the README already has a p1 scan.
- (f): Covered at page/layer granularity (SnowFlock, REAP, Slacker, Nydus). Read-set analysis from shell command text: not found.

---

## 3. What is definitely NOT novel for us to claim

1. Dedup of idle sandbox checkpoints across sandboxes (Medes, EuroSys'22; SnapShare; Difference Engine; Venti/Docker layers).
2. Content-addressed file/layer storage and delta storage (Venti, Git, Docker, Nydus).
3. Lazy materialization / demand-paging of state, and the observation that only a small fraction of state is actually read (Slacker's 6.4% [V]; REAP; SnowFlock; post-copy).
4. Fast fork/clone for exploration (SnowFlock, Potemkin, SEUSS, Catalyzer sfork).
5. Statistical multiplexing / pooling of microVMs and keep-alive vs release tradeoffs (Potemkin, Firecracker, Azure keep-alive histograms).
6. Pinning a resource across an LLM tool-call pause and predicting the pause length (InferCept, Continuum). Same structure, different resource (KV vs sandbox).
7. Skipping checkpoints for turns with no state change and overlapping checkpoint with think time (Crab, per README itself reports 87%).
8. Hold-externally-visible-effects-until-durable (Remus, Speculator, external synchrony).
9. Checkpoint = base + log, replay to rebuild (ReVirt, event sourcing, Bazel action cache).
10. Serving file ops from a server while compute is stateless (Sprite, NFS root, Slacker, Bazel remote execution).
11. "Memory snapshots are expensive; dirty-page tracking helps" (Remus, live migration, DeltaBox).

## 4. Where agents differ from classical workloads (with evidence)

Evidence available to us: README numbers (147,110 runs, 6.4M calls; 79.7% steps no file change; 0.24% max live; p50 11 KB diff; 99.5% next-command fidelity on 1,200 checkpoints; p7 dirty memory 17-103 MB vs diff 11 KB-12 MB). Classical evidence is [V] only where marked above.

| Classical assumption | Where it appears | Why it may fail for agents | Evidence |
|---|---|---|---|
| Memory state is essential (running process) | VM C/R, CRIU, Remus, REAP, Medes | Between tool calls agent state is files + shell env | README p1/p3/p6: 0.24% upper bound live; 1,194/1,200 matched |
| Stable per-function working set | REAP, FaaSnap, Catalyzer | Each step is a different command; read-set not repeatable | Not measured by us; hypothesis. Slacker's 6.4% is for startup of the SAME image, different problem |
| Open-loop arrivals (Poisson-ish, external triggers), rare invocations | Azure keep-alive, Firecracker | Agent arrivals are closed-loop: next call = f(previous result + LLM latency) | Serverless in the Wild: most functions rarely invoked [V]; our data: not measured, need think-time distribution from the 6.4M calls if timestamps exist [unverified] |
| Deterministic / hermetic computation | Nix, Bazel, rr (inputs logged), event sourcing | pip install from network, tests with time/random, Jupyter; agent replay not bit-exact | README: 2 of 6 mismatches from shared packages; SyntaxWarning caching; not a measurement of replay-from-log |
| Stateless functions | SEUSS, Lambda | Sessions are long-lived with cwd/env/venv | README: 49% of OpenHands steps change shell state |
| Idle = nothing to preserve (honeypots) | Potemkin | Session must resume bit-for-bit later | n/a |
| Duplicates are in pages (shared OS/runtime) | Medes, KSM, Difference Engine | Agent-written state is small files plus occasional big package installs (95 MB tail) | README p3 tail; p5 p99 12.4 MB |
| Output/effects go to external clients | Remus, Speculator | The effect observer is an LLM that reads stdout, so *output text* is the externally visible state; pre-/post- byte equality matters, not behavior | README normalized-output match test |
| LLM scheduler sees KV, not the sandbox | InferCept, Continuum, Autellix, Parrot | These optimize GPU; sandbox side unaddressed except by Crab/DeltaBox | [V] abstracts |

BLUNT caveat: all agent evidence is OpenHands/SWE-agent Python repos on SWE-rebench; no data for browser, Jupyter-heavy, or dev-server agents. Several of the "differences" above (working-set stability, arrival process) are hypotheses, not measurements.

## 5. Most defensible novel angles (ranked)

1. **Measured sufficiency of file-diff-only state for agents (already the README's claim), framed as an empirical result, not a mechanism.** Classical literature has no equivalent number; Crab's 87% is the nearest, but it still checkpoints with memory-capable backends. Defensible because it is a measurement over 6.4M calls. Weakness: scope (Python SWE tasks).
2. **Pre-execution command-text classifier for "mutates files / leaves live process" (e), validated against replay ground truth.** I found no classical equivalent (Bazel needs declarations; Crab observes effects [check pre vs post-hoc]). Report precision/recall on a held-out split; recall of "live" is the safety-critical number.
3. **Tiered execution: serve read-only tools (cat/grep/ls/view) and file edits from storage without a VM (a), acquiring a VM only on exec.** Pieces are classical; the claim is the measured fraction of tool calls eligible and the resulting VM-seconds saved. Must be a measurement over the trajectory data (share of calls that are pure FS ops) to be defensible.
4. **Read-set aware lazy materialization from command text (f).** Classical read-set discovery is page faults (post-copy, REAP), declarations (Bazel), or tracing. Text-derived read-sets for shell commands are not something I found; likely brittle (shell expansion, subprocesses) so claim a conservative variant with a safe fallback.
5. **Cross-agent file-level dedup measured on real agent traces (d).** Medes/SnapShare/Nydus show the mechanism; the missing piece is how much of agent diffs is shared across runs (pip cache, __pycache__, same repo). Needs measurement; also must address the SnapShare timing-channel/isolation concern.
6. **Replay-from-log (c) only if you can show a fidelity number for rebuilding from mutating calls alone** (vs. diff snapshot). Without it, it is event sourcing. Weakest because non-determinism (network, time) makes replay strictly worse than the diff you already have: the diff is already a materialized result of the log, and is 11 KB. Recommend dropping (c) as a headline.

Recommended de-prioritization: (b) as a standalone claim; (c) as a headline.

## 6. Follow-ups needed (not done)

- Read full text: Crab, DeltaBox (verify (e) pre-hoc vs post-hoc, and whether they already serve FS ops without VMs), Medes, Continuum, Speculator.
- Locate AgentZip, TideSand, SpecBox, DSec and verify what they claim.
- Search for "tool-call aware" scheduler papers incl. Conveyor; not searched.
- Verify every [M] venue/year before camera-ready; I did not re-check Remus, Clark, SnowFlock, Potemkin, Firecracker, Catalyzer, SEUSS, Fireworks, rr, ReVirt, DoublePlay, Arnold, Venti, Nix, Difference Engine, Zap, Sprite, DMTCP, S3 Select, eStargz, Starlight, Nydus this session.

## 7. Source URLs actually fetched or search-confirmed this session
- https://arxiv.org/abs/2402.01869 (InferCept)
- https://arxiv.org/abs/2502.13965 (Autellix)
- https://arxiv.org/abs/2511.02230 (Continuum)
- https://arxiv.org/abs/2003.03423 (Serverless in the Wild)
- https://arxiv.org/abs/2610.13318 (SnapShare)
- https://arxiv.org/abs/2604.28138 (Crab), https://arxiv.org/abs/2605.22781 (DeltaBox) [search summaries]
- https://www.usenix.org/conference/osdi24/presentation/lin-chaofan (Parrot)
- https://utns.cs.utexas.edu/projects/medes/ (Medes)
- https://arxiv.org/pdf/2101.09355 (REAP), https://www.sysnet.ucsd.edu/~voelker/pubs/faasnap-eurosys22.pdf (FaaSnap)
- https://research.cs.wisc.edu/wind/Publications/slacker-fast16.pdf (Slacker)
- https://web.eecs.umich.edu/~pmchen/papers/nightingale05.pdf (Speculator)
