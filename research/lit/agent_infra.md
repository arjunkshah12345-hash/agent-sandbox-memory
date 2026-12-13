# Agent-sandbox infrastructure: prior-art frontier and novelty attack

Date of search: 2026-12-13. Goal: try to invalidate the novelty claims in README.md / paper.tex.

## 0. Reading depth (be skeptical of this file where marked)

- **Full text obtained (pdftotext of arxiv PDF) and read in the relevant sections by keyword/section reading, not every page:** Crab, DeltaBox, TenonAgent, TideSand, Tide, AgentZip, SpecBox, DSec, AgentCgroup, Readie, ACRFence, Cordon, 2608.22928 (safe checkpoint/fork/restore/merge), RippleCP, AOSpec, plus extras: Fast Lane (2612.14394), TimeTravelContainer (2611.32255), Safe to Resume (2608.29381), Held While Waiting (2611.26480), Aries (2607.29069), MindForge (2607.27146).
- Most of my depth is on Crab, DeltaBox, TideSand, TenonAgent, DSec (the ones that threaten us). Readie, Cordon, 2608.22928, ACRFence, AOSpec, SpecBox, Tide, AgentZip were read at abstract + targeted-grep level; I judge them peripheral to claims 1-4 but I did not read them cover to cover.
- SWE-Replay (2601.22129) and 2605.21997 / 2609.20625 / 2607.16200 (replay/event-sourcing): abstract or search-snippet only.
- **Industry docs read directly:** E2B persistence doc, Modal sandbox-snapshot guide, Modal memory-snapshot blog (covers Functions, not Sandboxes), Daytona post (turns out to be a write-up of Crab, not a Daytona feature), Cortex blog.
- **Industry items known only from search-result snippets (NOT read in full):** Cloudflare Sandbox backups/snapshots (lifetime page not retrieved), Morph Infinibranch, Fly suspend, CodeSandbox, Cursor cloud agents, OpenHands replay, GKE Agent Sandbox Pod Snapshots / gVisor, Azure Container Apps Sandboxes, Lambda SnapStart, AgentFS, LayerFS.
- I did not invent numbers; numbers below are quoted from the texts I read. "Not found" means I did not find it, not that it does not exist.

## 1. Per-work summaries

Fields: mechanism / state saved / cross-host? / measures how often live state exists? / numbers.

### Crab (arXiv 2604.28138, HKUST, 30 Apr 2026) - https://arxiv.org/abs/2604.28138
- **Mechanism:** host-side runtime. Coordinator proxies agent<->LLM to find turn boundaries and overlaps C/R with LLM wait. eBPF Inspector classifies each turn's net OS effects as none / filesystem-only / process-only / full. Engine uses runc + ZFS snapshots (fs) + CRIU (process), schedules checkpoint traffic across co-located sandboxes.
- **State:** fs (ZFS), process+memory (CRIU), selected adaptively.
- **Cross-host:** spot-preemption migration: checkpoint on preempted host, restore on replacement (median/p95 0.71/1.00 s; storage on shared EBS in the stress test). Not a pooled-warm-sandbox design.
- **Measures live-state frequency:** YES, directly. ">75% of turns are stateless"; up to 87% of turns need no checkpoint. Terminal-Bench: Claude-code needs fs checkpoint for 5% of turns, full for 8%; iFlow-cli fs 25%, full 5%. SWE-bench: ~25% fs checkpoints, "almost none" full. Text: "SWE-bench trajectories rarely create long-lived processes... restoring the filesystem is usually sufficient." Of 12,483 shell commands, 5.3% have redirection, 1.0% background execution, 16.2% pipes. Inspector validated on 2,063 hand-labelled turns (zero false negatives).
- **Numbers:** recovery correctness 8-13% (chat-only) / 28-42% (chat+fs, Terminal-Bench) / 100% Crab; checkpoint traffic -87%; within 1.9% of fault-free time; every-turn full checkpoint 3.78x slower at 96 sandboxes/host; ZFS snapshot <=22 ms vs CRIU 1.3 s (16 x 128 MB) to 47 s (64 x 1 GB). Rollback exposed as an agent tool saves up to 29% wall-clock.
- **Scale caveat:** Terminal-Bench + SWE-bench with 3 agents; hundreds of tasks, not 147k trajectories. Trajectories executed live (online), not mined from public logs.
- Positions against: Claude rewind, LangGraph, Docker, E2B.

### DeltaBox (2605.22781, SJTU/IPADS, ATC 2026) - https://arxiv.org/abs/2605.22781
- **Mechanism:** DeltaFS (overlay writable-layer freeze + new layer, reflink XFS; rollback = layer switch) + DeltaCR (restore process by forking from a frozen template process, CRIU lazy-pages fallback) + coordinator for a consistent (fs, memory) pair. Targets MCTS / tree search / RL fan-out on SWE-bench.
- **State:** fs delta + process memory delta; same host (microVM).
- **Measures per-step delta:** YES. SWE-Search MCTS trajectories: per step, process-memory delta averages 12.2% and fs delta ~0.005% of total state. Rule-based read-only allowlist (cat/grep/sed without -i, no redirect) classifies 77% of checkpoints as read-only; these skip template fork and CRIU dump (metadata marker only); restore replays the skipped read-only actions from the nearest checkpointed ancestor. A dirty upper layer still triggers the layer switch (so a misclassified write is not lost).
- **Numbers:** checkpoint work 10.83 ms hidden under inference; mean rollback 1.86 ms; CRIU lazy-page fallback 9.29 ms. Baselines: E2B incremental snapshot 1072 ms checkpoint / 424.7 ms restore; CubeSandbox 839.8 / 643.9 ms.
- Cross-host: not addressed.

### TenonAgent (2611.00051) - https://arxiv.org/abs/2611.00051
- **Mechanism:** separates an agent's logical lifetime from its physical sandbox. Controller keeps trajectory + action metadata; a persistent workspace keeps durable state. At each action boundary a deterministic, fail-closed check decides if the sandbox can be torn down ("restartable") or must stay "resident_only". Teardown only when the action "externalized its logical state, left no required state exclusively in live processes or connections (e.g., persistent shells or background services), and persisted durable artifacts". Rematerialization "neither replays the completed action nor restores arbitrary process memory." Predicts per-action average/peak memory and heavy-risk from action text + trajectory TF-IDF features before execution; kernel sched_ext gate paces execution. Docker + Firecracker.
- **State:** fs workspace + metadata; explicitly not process memory.
- **Measures how often live state blocks teardown:** I did not find a frequency number in the text I searched. Treat as unmeasured.
- **Numbers:** 100% task success at up to 8.6x memory oversubscription; up to 5.5x speedup vs unmanaged; 5x-37x vs agent-level / cgroup schedulers (their wording: under tested workloads). Evaluated by replaying GPT-5.5 agent trajectories.
- **This is the closest published system to our claim 4 + direction (b) + direction (e).**

### TideSand (2611.31118, Berkeley, Stoica/Gonzalez) - https://arxiv.org/abs/2611.31118
- **Mechanism:** statistical multiplexing of sandboxes on a host, performance-accurate for measurement-sensitive agents (AlgoTune, Terminal-Bench). LLM proxy sees every request/response, so it knows each sandbox's inference vs execution intervals without touching the agent. (1) Agent-aware tool-call scheduling/admission (2) speculative swapping: kernel reclaim / process_madvise pushes a waiting sandbox's memory to swap, prefetched before the next tool call (3) selective rollback: before a call that might cause a contention spike, freeze cgroup, CRIU dump + writable-layer snapshot to a RAM-backed fs, stop; restore when idle; "the agent re-issues the model request that preceded the checkpoint".
- **Direct quote relevant to (a)/(e):** "Responses containing only recognized lightweight tools, such as file reads and edits, bypass CPU admission; those containing external execution tools, such as shell commands, wait until the scheduler admits them." (tool-name-based classification from the response text, before execution). The file reads/edits still run inside the sandbox.
- **State:** memory (swap), whole-container checkpoint. Single host. No diff-first idea.
- **Numbers:** 3.8-10x throughput vs strict reservation with fidelity kept; 7-44% higher fidelity than overcommit baselines; 19x lower evaluation error on AlgoTune.
- Does not measure how often a sandbox holds live memory-only state.

### Tide (2609.40082) - https://arxiv.org/abs/2609.40082
- Guest-kernel "arena" allocator + hypervisor extension: harness reports intent (page out idle-but-live harness memory during model wait; drop a tool's private pages when its process tree exits). MicroVM memory reclaim. Reports reclaim of backing memory 45.3 / 41.0 / 34.2% vs baseline, harness time +5.1 / 1.1 / 1.9%. Keeps live memory; no checkpoint to storage; no state-free argument. Overlaps (b) only on "memory is idle during LLM wait".

### AgentZip (2609.11294) - https://arxiv.org/abs/2609.11294
- Memory compression for high-fanout sandboxes: template-delta compression + cross-sandbox shared dictionaries (cohorts keyed on template/request), restore-time prefetch, compress during LLM wait. 76-96% of pages show template-relative or cross-sandbox redundancy; sandbox memory down up to 8.7x vs 2.1x Linux config; slowdown 3.1x -> 1.40x. Memory pages only, within a host. Overlaps (d) in spirit (cross-sandbox redundancy of related trajectories) but for memory, not file diffs.

### SpecBox (2607.23933) - https://arxiv.org/abs/2607.23933
- MCP tool-sandbox prewarming from keyword/semantic intent in the streaming LLM output; Markov graph prefetch; semantic result cache that prunes repeated tool calls; shared-memory transport. P99 up to 2.9x lower; peak memory -45.9% vs always-reserved. Domain is MCP tool servers (search/slides), not coding-agent shell state. Overlaps (e) only as "predict from LLM text which tool is coming" (tool identity, not mutation); the semantic result cache is a tiny relative of (a).

### DSec (2609.22978, DeepSeek) - https://arxiv.org/abs/2609.22978
- Production sandbox platform: FnCall / container / microVM / full-VM backends behind one SDK; OverlayBD/EROFS layered images on 3FS; ~3M sandboxes/day, >380k concurrent, >5,000 creations/s per scale unit. `pack_diff`: agent checkpoints a sandbox as an incremental disk snapshot, restorable as a new sandbox. Pause microVM = memory+execution snapshot. Earlier pipeline recovered rollouts via a **command log replay where "completed operations reused recorded results rather than being re-executed"**; V4.1 replaced it with a separate rollout worker + sandbox as source of truth. "About 90% of sandboxes use no more than 5% of requested CPU on average" (as reported by a search summary; not independently checked in my grep). FnCall = short stateless tasks (not file edit/read tool calls).
- Overlaps claim 4 (disk-diff checkpoint + memory snapshot on pause), (c) (command-log replay, abandoned), (d) (shared layers).

### AgentCgroup (2602.09345) - https://arxiv.org/abs/2602.09345
- Characterisation of 144 SWE-rebench tasks, 2 models: OS-level execution 55-60% of end-to-end latency; memory is the concurrency bottleneck; peak/avg memory up to 15.4x; "resource consumption is determined by what the tool does (pytest vs git status), not which tool is invoked"; file exploration/git average ~4.5 MB vs ~233 MB for test runs (as printed); Bash calls differ 13.7x in peak memory. eBPF/cgroup intent-driven controller. Supports (e) cautions (tool name is not enough) and (a) (file ops are cheap) but no state-liveness measurement.

### Readie (2611.22171) - https://arxiv.org/abs/2611.22171
- Learned set of small startup snapshots (memory-state) covering most agent scripts; 3-22x lower startup latency, 1.3-3.3x runtime on 15K scripts. Cold-start problem, not between-call state. Low overlap.

### ACRFence (2603.20625) - https://arxiv.org/abs/2603.20625
- Security: after checkpoint-restore, LLMs regenerate slightly different tool requests; servers treat them as new, causing duplicate payments / consumed-credential reuse ("semantic rollback attacks"). Mitigation: effect log + replay-or-fork. Relevant as a **threat to (c)** (replaying tool calls from a transcript is unsafe for irreversible external effects) and to any restore-on-another-sandbox design (our claim 4) for external side effects. No performance data.

### Cordon (2606.17573) - https://arxiv.org/abs/2606.17573
- Transactional runtime: shadow state for reversible local mutations, effect outbox for external actions, lineage/authority validation before commit. No quantitative results in the part I saw. Low overlap; relevant to safe rollback semantics only.

### "When Can Agents Safely Checkpoint, Fork, Restore, and Merge?" (2608.22928) - https://arxiv.org/abs/2608.22928
- Formal exact checker for "execution edits" over the execution record; Lean-mechanised; correctness of restore with respect to authorizations/tool requests. Not performance. Relevant as a correctness caveat to claims 2/4 for external effects.

### RippleCP (2610.09088) - https://arxiv.org/abs/2610.09088
- Counterfactual checkpoint advantage on 12 SWE-bench Verified tasks, 106 recovery branches (trajectories only 3-4 steps long); checkpoint saves ~49.4 s/task; "recovery is re-derivation, not replay"; "bytes changed" correlates +0.70 with checkpoint value; checkpoints are "archive-backed logical workspace and agent-state". Tiny pilot. Mildly relevant to "which checkpoints to take"; says nothing about live memory state.

### AOSpec (2608.00881) - https://arxiv.org/abs/2608.00881
- Speculates on actions and observations; runs latency-critical target actions in isolated forks (needs a sandbox with snapshot/fork); verifies action + origin state before reuse. 11.8-32.5% lower mean latency on Terminal-Bench. Overlaps (e)-ish (predicting tool results / read-only ones) and shows forks as a primitive; not about state liveness.

### Extra recent work found

- **Life in the Fast Lane (2612.14394, UCSD/Samsung, 9 Dec 2026):** cross-node fan-out of microVM sandboxes over CXL shared memory snapshots. States that existing single-node fork work (Crab, DeltaBox included) is limited by one node, and cross-node fork via DFS is slow. Direct competitor to "move state across hosts" claims, but moves *memory* over CXL, the opposite design to ours. https://arxiv.org/abs/2612.14394
- **TimeTravelContainer (2611.32255, NVIDIA):** rootless live-fork of a running container (processes, memory, fs) with CoW; for stateful EDA tool sessions (84.1x cloning speedup). Exactly the workload class where memory state DOES matter, a useful counter-example to claim 1's generality. https://arxiv.org/abs/2611.32255
- **Held While Waiting (2611.26480, AWS author, Nov 2026):** on Bedrock AgentCore agents wait median 2.7 s per model reply and compute an estimated 5-40 ms; 1,000 conversations reserve 1,000 VMs for the work of 2-15 cores; simulation: 64 conversations sharing one environment need 59x fewer environments with 99/100 replies delayed <=40 ms. Directly pre-empts the headline of (b). Customer-service tool workload, not stateful coding sandboxes; sharing is proposed, isolation problem left open ("The open problem is to keep them apart without reserving an environment for each while it waits"). https://arxiv.org/abs/2611.26480
- **Aries (2607.29069, NTU/AWS/MS et al., SoCC'26):** trace-replay framework; finds tool sandboxes "mostly idle-but-bursty", and that "snapshot-based suspension remains economically infeasible" given the number of capture-restore cycles. Supports our premise that memory-snapshot suspension is too expensive; does not propose diff-based suspension. https://arxiv.org/abs/2607.29069
- **MindForge (2607.27146):** for data generation, after an infrastructure failure "reconstruct the environment state by replaying all preceding tool calls in a clean environment, and resume execution from" the failure point, no LLM inference during replay. Direct (if incidental) prior art for (c). https://arxiv.org/abs/2607.27146
- **Safe to Resume? (2608.29381):** security study of agent C/R in Hermes, Cline, LangGraph; five failure modes. Caveat for resumption. https://arxiv.org/abs/2608.29381
- **SWE-Replay (2601.22129):** recycles archived trajectories and branches at intermediate steps for test-time scaling (17.4% cost reduction). Abstract only; I could not confirm whether it restores sandbox state. https://arxiv.org/abs/2601.22129
- Search-snippet only, unverified: ActiveGraph event log (2605.21997, event-sourced agent state), Chronicle (2609.20625, cut-point replay for regression testing), agrepl (2607.16200).

### Industry (read vs snippet noted)

- **E2B** (read: https://docs.e2b.dev/sandbox/persistence): pause saves filesystem + memory by default; `mode: filesystem` saves FS only and **reboots on resume (memory lost)**. Pause ~4 s per GiB RAM, resume ~1 s. Paused sandboxes kept indefinitely. Separate `createSnapshot()`. Cross-host not documented. So the "fs-only checkpoint" option ships today.
- **Modal** (read: https://modal.com/docs/guide/sandbox-snapshots): Filesystem Snapshots "stored as a diff from the base image, so only modified files are stored", restorable as an Image to start new sandboxes incl. forks (30-day default retention); Directory Snapshots mountable into another running sandbox; Memory Snapshots (alpha) copy memory+fs, taking one terminates the sandbox, not possible while an exec is running, same instance type required. This is the closest shipped analogue of our "base image + diff" (claim 4), minus the shell cwd/env, minus the resume-on-any-warm-pool-sandbox framing.
- **Daytona** (read: https://www.daytona.io/dotfiles/agent-aware-snapshots-with-daytona): essentially a write-up of Crab's approach; says the Crab methodology is "already being adapted" in Daytona research. Not a shipped Daytona feature as far as that page shows.
- **Cloudflare Sandbox SDK** (snippets only): directory backups to R2 (default TTL 3 days) via overlay; newer container snapshots save the writable root fs, and an idle sandbox is snapshotted by a Durable Object alarm then stopped; "mounted directories, memory, and running processes are not included"; next request starts from last snapshot. I.e. fs-only persistence on sleep is already the shipped default there. https://developers.cloudflare.com/sandbox/
- **Cortex** (read, https://builders.cortex.io/blog/sandboxing-agents-part-2): 16 MiB SHA-256 content-addressed disk chunks shared across sandboxes of the same image; snapshot uploads only dirty chunks; memory as diff vs a per-host shared base (uffd); "inactive sandbox becomes a manifest plus unique chunks". Blog, no rigorous benchmarks ("first canary"). Prior art for (d)-style CAS at disk-chunk level.
- **Morph Cloud / Infinibranch** (snippets): claims snapshot/branch/restore of whole running environments in <250 ms; whether RAM is included is not confirmed in what I read. https://cloud.morph.so/
- **Fly Machines suspend** (snippets): Firecracker snapshot of whole VM, <=2 GB RAM, no swap; falls back to cold start if restore fails. https://fly.io/docs/reference/suspend-resume/
- **CodeSandbox** (snippets): Firecracker memory snapshots, clone/resume ~1-1.5 s via userfaultfd; saving a memory snapshot ~1 s/GB (2022 post). https://codesandbox.io/blog/cloning-microvms-using-userfaultfd
- **Cursor cloud agents** (snippets): per-agent VM; "Build" = bootable disk snapshot + commit SHAs; agent loop lives in Temporal outside the VM, "can run agents across ... prewarmed or read-only VMs". Agent loop outside VM is the "transcript outside sandbox" pattern that makes (a)/(c) architecturally easy; no data. https://cursor.com/blog/cloud-agent-lessons
- **OpenHands** (snippets): ReplayManager replays a recorded trajectory's actions; docs warn results can be unreliable for non-deterministic actions or when initial state differs. Prior art for (c)'s mechanism, as a debugging feature, not a checkpoint design.
- **Google:** gVisor `runsc checkpoint/restore`; GKE Agent Sandbox "Pod snapshots" freeze/restore gVisor sandboxes, requires identical CPU features (snippets). Modal uses gVisor snapshots too.
- **Microsoft:** Azure Container Apps Sandboxes (microVM, suspend/resume, memory+disk snapshots, sub-second restore claimed) and dynamic sessions (Hyper-V pool) (snippets).
- **AWS Lambda SnapStart** (snippets): single snapshot restored into many environments; uniqueness hazards (duplicate randomness/tokens) and OS reseeding. Same hazard class applies to resuming one checkpoint on many pooled sandboxes. Also AWS AgentCore: per-conversation VM held until closed (per Held While Waiting).
- **Turso AgentFS / LayerFS** (snippets): SQLite-backed (resp. content-chunked, CAS) copy-on-write filesystem per agent with overlay on a host base; presented as a sandbox-adjacent store; relevant to (a) and (d) as building blocks (storage-side filesystem for agent). I found no evidence anyone serves agent tool calls from it with no VM.

## 2. Novelty matrix

Legend: none / partial / full. Cell text = one-line justification. Claims: C1 live memory-only state is rare; C2 base+gz diff+cwd/env reproduces next command (99.5%); C3 file diff 4.5-1500x smaller than Firecracker diff-snapshot dirty memory; C4 diff-first design w/ memory fallback + resume on any warm pooled sandbox. Directions: (a) VM-less file tool calls; (b) multiplex pooled VMs over think time; (c) transcript as checkpoint (replay only mutating calls); (d) cross-agent content-addressed diff sharing; (e) predict mutation/live process from tool-call text.

| Work | C1 | C2 | C3 | C4 | (a) | (b) | (c) | (d) | (e) |
|---|---|---|---|---|---|---|---|---|---|
| Crab | **partial-strong**: >75% turns stateless, <=8% need full ckpt, SWE-bench "almost none"; small N vs our 147k | partial: 100% "recovery correctness" (their metric), no byte-level next-output test | partial: ZFS <=22 ms vs CRIU s-scale; no size ratio | **full on design** (fs-only default, CRIU fallback, ZFS); partial on pooled resume (spot migration only) | none | partial: densities up to 96/host, ckpt overlap with LLM wait | none | none | **partial (against us)**: argues syntax can't predict effects, uses post-hoc eBPF |
| DeltaBox | partial: mem delta 12.2%, 77% ckpts read-only | none | **partial-strong**: fs delta ~0.005% vs mem delta 12.2% of total state (not vs diff-snapshot bytes) | partial: fs+process delta; fork-from-template restore; same host | none | none | partial: restore replays skipped read-only actions | partial: shared read-only base layers | **partial**: rule-based read-only allowlist pre-execution (with dirty-layer safety net) |
| TenonAgent | partial: only defines resident_only vs restartable; no frequency | partial: reconstructs from workspace, no fidelity test seen | none | **full on concept** (workspace-first, tear down only if no live-process-only state, rematerialize without memory) | none | **full-ish** (oversubscription via teardown/rematerialize; 8.6x) | none (explicitly no replay) | none | **partial**: predicts memory demand from action text + trajectory pre-execution (resource, not mutation) |
| TideSand | none | none | none | partial: whole-container ckpt (CRIU+fs) only as contention fallback | partial: file read/edit tools bypass CPU admission, still in sandbox | **full** for per-host multiplexing + swap during LLM wait | partial: rollback re-issues model request | none | partial: tool names from response text classify "lightweight" before execution |
| Tide | none | none | none | none | none | partial: reclaim idle-but-live memory in microVM during model wait | none | none | none |
| AgentZip | none | none | partial: memory dedup/compression, not vs files | none | none | partial: density via compression, LLM-wait scheduling | none | partial: cross-sandbox redundancy (memory pages, 76-96%) | none |
| SpecBox | none | none | none | none | partial: semantic result cache skips repeated tool calls | partial: prewarm/release vs always-reserved (-45.9% mem) | none | none | partial: predicts upcoming tool from LLM stream (identity, not mutation) |
| DSec | none | none | none | partial: `pack_diff` incremental disk snapshots; pause=memory snapshot | partial: FnCall backend for stateless tasks | partial: >=90% sandboxes <=5% CPU, overcommit | partial: old command-log replay w/ recorded results (abandoned) | partial: layered images, 3FS | none |
| AgentCgroup | none | none | none | none | none | partial: memory bound concurrency, tool-call-granular control | none | none | partial (against us): behavior depends on command, not tool name |
| Readie | none | none | none | none | none | none | none | partial: shared snapshot set | none |
| ACRFence | none | none | none | none | none | none | **threat**: replay of tool calls re-fires external effects | none | none |
| Cordon | none | none | none | partial: shadow state for local mutations | none | none | none | none | partial: stage intents before effect |
| 2608.22928 | none | none | none | partial: formal restore safety | none | none | partial: reasons over execution record | none | none |
| RippleCP | none | none | none | none | none | none | partial: "re-derivation not replay" | none | partial: bytes-changed as predictor |
| AOSpec | none | none | none | partial: needs fork primitive | partial: speculates results of observation (read-only) calls | none | none | none | partial: predicts actions/observations |
| Fast Lane (2612.14394) | none | none | partial: Firecracker incremental snapshot cost | partial: cross-node fork, but moves memory (CXL) | none | none | none | partial: shared memory snapshots | none |
| TimeTravelContainer | none (counter-example class) | none | none | partial: live fork incl. memory | none | none | none | none | none |
| Held While Waiting | none | none | none | none | none | **full on the headline** (59x fewer envs by sharing; simulation, non-coding workload) | none | none | none |
| Aries | partial: "idle-but-bursty", snapshot suspension infeasible | none | none | none | none | partial | none | none | none |
| MindForge | none | partial: replay of tool-call prefix rebuilds env (no fidelity measure) | none | none | none | none | **full on mechanism** (host replays recorded tool calls in clean env, resumes) | none | none |
| E2B | none | none | none | **partial-strong**: `mode: filesystem` pause (reboot on resume) | none | none | none | none | none |
| Modal | none | none | none | **partial-strong**: fs snapshot stored as diff from base, restorable into new sandboxes; memory snapshot alpha | none | none | none | partial: base-image sharing | none |
| Cloudflare | none | none | none | **partial-strong**: idle sandbox -> fs snapshot -> stop; mem/processes excluded | partial: DO + R2 hold files while stopped (file API behavior unverified) | partial: sleep idle sandboxes | none | none | none |
| Cortex blog | none | none | none | partial: dirty-chunk snapshots | none | partial: retained sessions vs active | none | **partial-strong**: CAS 16 MiB chunks shared across same-image sandboxes | none |
| OpenHands | none | none | none | none | none | none | partial: ReplayManager (debug feature) | none | none |
| Cursor | none | none | none | partial: disk snapshot builds | partial?: agent loop outside VM; read-only VMs mentioned (unverified) | none | none | none | none |
| Daytona (Crab post) | restates Crab | - | - | restates Crab | - | - | - | - | - |
| Morph/Fly/CodeSandbox/Azure/GKE/SnapStart | none | none | none | memory-snapshot designs (the thing we argue against) | none | none | none | none | none |

## 3. Claims that are probably NOT novel

1. **"Most turns/steps leave no state beyond files" is already published.** Crab: >75% of turns stateless, <=8% need full checkpoints, SWE-bench "almost none"; Crab even states "SWE-bench trajectories rarely create long-lived processes ... restoring the filesystem is usually sufficient." DeltaBox: 77% of checkpoints read-only. Our novelty is only the scale (147k public trajectories, 6.4M calls), the upper-bound methodology, and the 0.24% figure. We must not phrase C1 as a discovery; phrase it as the large-scale, public-data confirmation and bound.
2. **Filesystem-only checkpointing with process-state as exception** is both a research design (Crab: fs-only default, ZFS, CRIU for the minority) and shipped product behaviour (E2B `mode: filesystem`, Modal filesystem snapshots stored as diff-from-base, Cloudflare fs-only snapshot on sleep, DSec `pack_diff`). Claim 4's "diff-first with memory fallback" is not new as a design. TenonAgent additionally has the exact rule "tear down only if no state lives only in processes, else stay resident".
3. **"File delta is orders of magnitude smaller than memory delta"** (C3): DeltaBox Fig. 2 (~0.005% vs 12.2% of total state per step) and Crab (ZFS 22 ms vs CRIU seconds) already show the direction. Our ratios vs Firecracker diff snapshots (4.5-1,500x) are a new measurement on a new baseline, not a new insight.
4. **Statistical multiplexing of agent sandboxes during LLM wait** (b): TideSand (with swap + tool-call admission), TenonAgent (teardown/rematerialize, 8.6x oversubscription), AgentZip, Tide, DSec overcommit, AgentCgroup, and the AWS "Held While Waiting" paper (59x fewer environments from session sharing) all cover this. Do not claim (b) as new.
5. **Transcript replay for sandbox reconstruction** (c) exists as mechanism in MindForge (replay recorded tool calls in a clean environment), DSec's earlier command-log replay, DeltaBox (replay skipped read-only actions on restore), OpenHands ReplayManager. The "replay only the mutating calls" refinement is the only residual novelty.
6. **Pre-execution classification of read-only commands** (e) exists in DeltaBox (allowlist classifier), TideSand (lightweight tool names bypass admission), TenonAgent (predict from action text), SpecBox (tool intent from streaming text).
7. **Restoring checkpoints on a different host/sandbox**: Crab's spot migration, Modal directory/FS snapshots mounted/started elsewhere, gVisor/Modal memory snapshots restore on different machines (with CPU-feature constraints). "Resume on any warm pooled sandbox" is a framing, not a capability nobody has.
8. **"Memory snapshots are too expensive for agent idle periods"** is already established (Aries: snapshot-based suspension "economically infeasible"; Crab; DeltaBox; E2B 4 s/GiB pause).

## 4. Gaps nobody has addressed (as far as I found)

1. **Public, large-scale measurement of live-state frequency.** Crab/DeltaBox use hundreds of self-run tasks; TenonAgent, TideSand report no frequency. Nobody mines 100k+ public trajectories and gives an upper bound with a replay-verified lower bound. This is our strongest defensible contribution.
2. **A fidelity test of "next command output identical" after restoring from file diff + shell cwd/env.** Crab measures recovery correctness (task-level, their definition); DeltaBox/TenonAgent do not test output identity. The 1,200-checkpoint byte-comparison with failure taxonomy (99.5%) has no published equivalent that I found. Caveat: I did not verify how Crab defines "correct"; check before claiming difference.
3. **Portable, tiny diff as the unit of cross-host movement.** Crab moves ZFS+CRIU images; Fast Lane moves memory over CXL; Modal's directory snapshots are the nearest. A measured 11 KB (median) gzip diff + shell state as a host-independent checkpoint with a warm pool as target is not published as such.
4. **(a) VM-less serving of file edits/reads/greps.** I found no paper or product that serves agent file tool calls from a storage-side service with no running VM. Building blocks exist (AgentFS, LayerFS, Cloudflare files in R2/DO, Cursor's agent loop outside the VM; TideSand already treats file read/edit as "lightweight"). Risk: unverified whether Cloudflare/Cursor/others already do this; check Cloudflare's file-API docs before claiming. Also needs the fraction of tool calls that are pure file ops, which Crab/AgentCgroup only partially give (Crab: run_shell_command is 60.4% of Terminal-Bench tool calls, i.e. non-shell tools ~40%; AgentCgroup: Read concentrated early, Bash dominates time).
5. **(d) Cross-agent sharing of checkpoint diffs on a common repo.** CAS for disk chunks exists (Cortex blog, LayerFS), memory similarity exists (AgentZip), but no measurement of how much agents' diffs (e.g. identical `pip install`, same __pycache__) overlap across agents on the same repo, and no dedup of *per-step diffs* as the checkpoint store.
6. **Sessions-per-VM with diff swap-in/out (b variant).** Held While Waiting proposes sharing and leaves isolation open; TideSand/TenonAgent multiplex *sandboxes* (memory swap or teardown) rather than rebind a warm VM to a session by applying a diff. The specific mechanism plus capacity model "sessions per VM" is not published.
7. **(c) refined: replay only state-mutating calls with a measured fidelity/cost trade-off vs diff snapshots.** Existing replay uses are incidental (MindForge) or abandoned (DSec) with no measurement.
8. **(e) predicting liveness/mutation from text alone with measured precision/recall against ground truth** at scale. DeltaBox's allowlist has no accuracy numbers I saw; TenonAgent's predictor targets memory; Crab argues it can't work but only gives syntax-feature rates (1.0% background), not a classifier evaluation. Note p1's static scan is already evidence that a conservative text classifier has high recall on live steps.

## 5. Assumptions in prior work that may be wrong (or at least untested)

1. **Crab's claim that syntax can't reveal effects** (so you need post-hoc eBPF): their own numbers (1.0% background, 5.3% redirection) show explicit signals are rare, which equally supports "most commands are plainly non-live". For the *live process* question (what we care about) a conservative text rule may be enough; their argument is really about *file* effects, which a diff captures anyway after the fact. Untested either way at scale.
2. **Process/memory state is needed for "correct" recovery** (Crab's Terminal-Bench 28-42% for chat+fs). That is true for Terminal-Bench-style tasks (servers, background processes) but they report SWE-bench needs almost none; generalising "agents need CRIU" from Terminal-Bench to coding agents overstates it. Conversely our corpus (SWE-rebench OpenHands / SWE-agent) is exactly the benign case; Terminal-Bench-like and TimeTravelContainer-like workloads would break our 0.24%. Say this plainly in the paper.
3. **DeltaBox treats process memory as 12.2% of state changing per step and builds forking templates for it.** If memory-only state is nearly never needed (C1), most of DeltaCR's machinery protects state the agent never reads again. Untested by them; they only measure delta size, not whether the state is consumed later.
4. **TenonAgent/TideSand assume the sandbox's memory must be preserved or reclaimed under pressure** (swap, rollback), implicitly assuming live memory matters between calls. If file state + shell cwd/env suffices 99.5% of the time, teardown could be the default path rather than a fail-closed exception.
5. **"Recovery is re-derivation, not replay" (RippleCP)** is based on 12 tasks and 3-4 step trajectories; do not rely on it either way.
6. **Held While Waiting' assumption that per-session isolation forces one VM per session**: possibly wrong if sessions are rebound to a shared warm VM by diff restore, but then isolation depends on scrubbing (also the SnapStart-uniqueness hazard: shared state/secrets/PIDs/randomness across resumed sandboxes).
7. **Replay-safety assumption.** ACRFence, Safe to Resume, 2608.22928 show restoring/replaying breaks external-effect semantics. Our 99.5% metric is about local sandbox state; claims about (c) and resume-anywhere need an explicit external-effect story (network calls, git pushes, package installs hitting the network, time/randomness).
8. **Fidelity metrics differ.** Prior works' "correct" is task-level recovery; ours is next-command byte-identical output after normalization. A reviewer will ask whether 99.5% on next command predicts multi-step divergence; not measured by us either.

## 6. Verdict on the candidate directions (blunt)

- (b) multiplexing: crowded (TideSand, TenonAgent, AgentZip, Tide, Held While Waiting). Only worth pursuing as "diff-rebind sessions-per-VM", and measured against TideSand/TenonAgent.
- (e) prediction: DeltaBox/TideSand/TenonAgent already do variants. Needs a clear labelled benchmark to be a contribution.
- (c) replay: mechanism known; novelty needs measurements (replay cost vs diff, mutating-only filtering, nondeterminism).
- (a) VM-less file ops: least covered in the literature I found; also easiest to be scooped by Cloudflare/Cursor-style products. Highest novelty, highest need to verify product docs.
- (d) cross-agent diff dedup: open as a measurement, but low-risk/low-excitement unless the overlap is large.
