#!/bin/bash
#SBATCH --account=def-jic823_gpu
#SBATCH --job-name=britannica_diff
#SBATCH --gpus-per-node=h100:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=96G
#SBATCH --time=12:00:00
#SBATCH --output=%x_%j.out
#SBATCH --error=%x_%j.err

# Semantic-diff batch over Britannica lineage transitions.
#   sbatch --export=PAYLOAD=diff_payload_test.jsonl,OUT=diffs_test.jsonl diff_batch.slurm
# Resumable: rerunning with the same OUT skips ids already written.

set -euo pipefail
BD=$HOME/projects/def-jic823/britannica_diff
MODEL=$HOME/projects/def-jic823/models/qwen3-30b-a3b-fp8
SIF=$HOME/projects/def-jic823/dotsocr/vllm-dotsocr.sif

PAYLOAD="${PAYLOAD:-diff_payload_test.jsonl}"
OUT="${OUT:-diffs_test.jsonl}"
LIMIT="${LIMIT:-0}"

# /home is at quota; keep every cache off it or the run dies mid-load
export HF_HOME=$BD/.cache/hf
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export XDG_CACHE_HOME=$BD/.cache
export OUTLINES_CACHE_DIR=$BD/.cache/outlines
export TRITON_CACHE_DIR=$SLURM_TMPDIR/triton
export VLLM_CACHE_ROOT=$BD/.cache/vllm
# vLLM writes usage stats to ~/.config/vllm and dies on the /home quota with
# Errno 122; harmless here but it is pure noise in the logs
export VLLM_NO_USAGE_STATS=1
export DO_NOT_TRACK=1
mkdir -p "$HF_HOME" "$OUTLINES_CACHE_DIR" "$VLLM_CACHE_ROOT" "$TRITON_CACHE_DIR"

module load apptainer

echo "host=$(hostname) payload=$PAYLOAD out=$OUT"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# --cleanenv + PYTHONNOUSERSITE: without these the host's ~/.local
# site-packages shadow the container's own (huggingface-hub
# 1.19.0+computecanada vs the <1.0 that the container's transformers pins),
# and vLLM fails at import.
apptainer exec --nv --cleanenv \
  --bind "$BD":"$BD" \
  --bind "$MODEL":"$MODEL" \
  --bind "$SLURM_TMPDIR":"$SLURM_TMPDIR" \
  --env PYTHONNOUSERSITE=1 \
  --env PYTHONPATH= \
  --env VLLM_NO_USAGE_STATS=1 \
  --env DO_NOT_TRACK=1 \
  --env HF_HOME="$HF_HOME" \
  --env HF_HUB_OFFLINE=1 \
  --env TRANSFORMERS_OFFLINE=1 \
  --env XDG_CACHE_HOME="$XDG_CACHE_HOME" \
  --env OUTLINES_CACHE_DIR="$OUTLINES_CACHE_DIR" \
  --env TRITON_CACHE_DIR="$TRITON_CACHE_DIR" \
  --env VLLM_CACHE_ROOT="$VLLM_CACHE_ROOT" \
  "$SIF" \
  python3 "$BD/run_diff_batch.py" \
    --payload "$BD/$PAYLOAD" \
    --out "$BD/$OUT" \
    --model "$MODEL" \
    --limit "$LIMIT"

echo "exit=$?"
