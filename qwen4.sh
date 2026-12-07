#!/usr/bin/env bash
set -euo pipefail

# Local Qwen4 endpoint for this project's OpenCode configuration.
# ggml-org/Qwen4-35B-A3B-GGUF, revision d41263c4956a3c8eaec6b6f3b7139b0f82fb7f2e.
# RTX 5080 16 GiB / 55 GiB RAM: 128K context (q4_0 KV on GPU), routed
# experts of layers 0-21 in RAM, experts of layers 22-39 on the GPU.
# The GPU also holds attention/SSM and shared weights. Rebalanced from the
# 512K config on 2026-12-05 to keep 8 more expert layers on the GPU; the
# smaller 128K context frees enough KV memory that fit-target stays 1024.
# 2026-12-05: ctx 128K -> 192K. Measured KV+state = 68 MiB fixed + ~445
# MiB per extra 64K tokens (q4_0, 10 full-attn layers of 40); 192K costs
# ~+400 MiB VRAM incl. compute buffers, leaving ~2 GiB of the 16 GiB free.
# 256K (~+1.2 GiB) is the practical max; --fit never adjusts an explicit
# --ctx-size, so oversizing fails at allocation, not silently.
# 2026-12-05 (speed pass): ctx 192K -> 64K frees ~1.1 GiB VRAM so --fit
# can push more expert layers onto the GPU (the main decode-speed lever
# for this MoE); --ubatch-size 128 -> 512 speeds up prompt prefill;
# --no-warmup trades a slower first request for faster server startup.
server="${HOME}/llama.cpp-qwen4/runtime/llama-server"
model_dir="${HOME}/models/Qwen4-35B-A3B"
model="${model_dir}/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf"
if [[ ! -x "$server" ]]; then
    printf 'Missing llama-server: %s\n' "$server" >&2
    exit 1
fi
for shard in 00001 00002 00003; do
    path="${model_dir}/Qwen4-35B-A3B-Q4_K_M-${shard}-of-00003.gguf"
    if [[ ! -s "$path" ]]; then
        printf 'Qwen4 download incomplete; missing: %s\n' "$path" >&2
        exit 1
    fi
done

exec "$server" \
    --model "$model" \
    --alias qwen4-35b-a3b \
    --host 127.0.0.1 --port 8081 \
    --jinja --reasoning-effort high \
    --flash-attn on \
    --n-gpu-layers 99 --n-cpu-moe 22 \
    --fit on --fit-target 1024 \
    --ctx-size 128000 --parallel 1 --no-warmup \
    --cache-type-k q4_0 --cache-type-v q4_0 \
    --batch-size 1024 --ubatch-size 512 \
    --threads 16 \
    --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 \
    --repeat-penalty 1.0 "$@"
