#!/bin/bash
#SBATCH --account=def-jic823_gpu
#SBATCH --job-name=eb-later
#SBATCH --gres=gpu:nvidia_h100_80gb_hbm3_3g.40gb:1
#SBATCH --cpus-per-task=12
#SBATCH --mem=65536M
#SBATCH --time=03:00:00
#SBATCH --output=/project/def-jic823/britannica_later/logs/vol-%a-job-%j.out

# OCR one 9th or 11th edition volume with Chandra 2 on a 40 GB H100 slice (3 h queue).
# Array index = line of tasks.txt. Resumes from pages.jsonl if a job runs out of time.

set -uo pipefail
BASE=/project/def-jic823/britannica_later
CHANDRA=/project/def-jic823/chandra2

export HF_HOME=/scratch/jic823/hf_cache
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export XDG_CACHE_HOME=/scratch/jic823/.cache
export VLLM_CACHE_ROOT=/scratch/jic823/.cache/vllm
export FLASHINFER_WORKSPACE_BASE=/scratch/jic823/.cache/flashinfer
mkdir -p "$XDG_CACHE_HOME" "$VLLM_CACHE_ROOT" "$FLASHINFER_WORKSPACE_BASE" "$BASE/logs"

module load python/3.11 gcc opencv/4.13.0 cuda/12.9
source "$CHANDRA/venv/bin/activate"

export CUDA_VISIBLE_DEVICES=0   # this vLLM cannot parse MIG UUIDs; the cgroup still limits us to our slice
CHUNK_FILE=$(mktemp); sed -n "${SLURM_ARRAY_TASK_ID}p" "$BASE/tasks.txt" > "$CHUNK_FILE"
[ -s "$CHUNK_FILE" ] || { echo "no task $SLURM_ARRAY_TASK_ID"; exit 1; }
echo "[job] node=$(hostname) chunk=$CHUNK_FILE"; nvidia-smi -L

SLOG="$BASE/logs/vllm-${SLURM_JOB_ID}.log"
PORT=$(python -c "import socket;s=socket.socket();s.bind((\"127.0.0.1\",0));print(s.getsockname()[1]);s.close()")
export VLLM_API_BASE="http://127.0.0.1:${PORT}/v1"

echo "[job] starting vLLM server on port $PORT -> $SLOG"
vllm serve datalab-to/chandra-ocr-2 \
  --host 127.0.0.1 --port "$PORT" \
  --served-model-name chandra \
  --dtype bfloat16 \
  --max-model-len 20480 \
  --max-num-seqs 64 \
  --max-num-batched-tokens 8192 \
  --gpu-memory-utilization 0.85 \
  --enable-prefix-caching \
  --trust-remote-code \
  --mm-processor-kwargs "{\"min_pixels\":3136,\"max_pixels\":6291456}" \
  > "$SLOG" 2>&1 &
VLLM_PID=$!

READY=0
for i in $(seq 1 120); do
  curl -sf "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1 && { READY=1; echo "[job] server ready after ${i}0s"; break; }
  kill -0 $VLLM_PID 2>/dev/null || { echo "[job] SERVER DIED during startup"; tail -60 "$SLOG"; exit 1; }
  sleep 10
done
[ $READY -eq 1 ] || { echo "[job] server not ready in time"; tail -60 "$SLOG"; kill $VLLM_PID; exit 1; }

OVERALL=0
while read -r ID; do
  [ -z "$ID" ] && continue
  echo "[job] === volume $ID $(date) ==="
  python "$BASE/scripts/chandra_volume.py" \
    --identifier "$ID" \
    --manifest "$BASE/manifest/volumes.jsonl" \
    --out-root "$BASE/output"
  RC=$?
  [ $RC -ne 0 ] && { echo "[job] volume $ID exited rc=$RC"; OVERALL=1; }
done < "$CHUNK_FILE"

echo "[job] chunk done rc=$OVERALL; stopping server"
kill $VLLM_PID 2>/dev/null
sleep 3
exit $OVERALL
