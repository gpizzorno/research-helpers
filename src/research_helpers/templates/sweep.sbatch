#!/bin/bash
#SBATCH --job-name=sweep
#SBATCH --partition=shared
#SBATCH --time=0-04:00
#SBATCH --cpus-per-task=1
#SBATCH --mem-per-cpu=1G
#SBATCH --output=logs/sweep_%A_%a.out
#SBATCH --error=logs/sweep_%A_%a.err
#SBATCH --open-mode=append
#SBATCH --no-requeue
# --no-requeue: when a node stops responding, a re-queue can start a second copy
# of a task while the first is still running. Both then append to the same
# part file from two nodes, which on network storage leaves NUL bytes and
# spliced lines. A failed task is resubmitted instead, and resumes from its 
# last recorded combination.
# --mem-per-cpu=1G is a low default, not a sizing. A task that needs more fails
# with OUT_OF_MEMORY, where a high default would hold memory left unused.
# Size each submission from the MaxRSS of a worst-case task divided by its CPUs,
# times 1.5, and pass the result as --mem-per-cpu. sacct reports the MaxRSS:
#   sacct -j <jobid> --format=JobID,State,Elapsed,MaxRSS

# ---------------------------------------------------------------------------
# One array task per slice of a parameter grid.
#
# All #SBATCH lines must stay together at the top, before any other command:
# Slurm stops parsing them at the first non-comment line.
#
# Submit with the array range printed by 'plan':
#   sbatch --array=1-500 sweep.sbatch runs/my-sweep
#
# Override resources at submit time without editing this file:
#   sbatch --array=1-500 -t 0-08:00 --mem-per-cpu=16G sweep.sbatch runs/my-sweep
#
# Re-run only the tasks that failed. Slices stay identical to the original
# submission, because the slice width comes from the manifest and not from the
# size of this array:
#   sbatch --array=17,42,103-107 sweep.sbatch runs/my-sweep
#
# 'status' prints that range, already collapsed into --array syntax:
#   python -m my_project.sweep status --run-dir runs/my-sweep
#
# Set SWEEP_NO_RESUME=1 to recompute combinations already recorded. Set it after
# a change to the environment or the code, since a resumed task finds every
# combination done and exits having run nothing:
#   SWEEP_NO_RESUME=1 sbatch --array=1-500 sweep.sbatch runs/my-sweep
# ---------------------------------------------------------------------------

set -euo pipefail

RUN_DIR="${1:?usage: sbatch --array=1-N sweep.sbatch <run_dir>}"

mkdir -p logs

# ===========================================================================
# EDIT THIS BLOCK. Everything above and below is general, this part is your
# cluster and your environment.
# ===========================================================================
# module load python/3.12.5-fasrc01
# source "$(conda info --base)/etc/profile.d/conda.sh"
# conda activate my-env
SWEEP_MODULE="my_project.sweep"     # the module holding your Sweep object
# ===========================================================================

# Call the interpreter by absolute path rather than trusting PATH. Activation
# can "succeed" while leaving PATH wrong, and 'python' then falls through to the
# base install, so the job dies later at the first third-party import. If
# $CONDA_PREFIX/bin holds no python (an interrupted creation of the environment
# leaves exactly that), the fallback below takes 'python' from PATH, which can still be the
# base install.
PYTHON="${CONDA_PREFIX:-}/bin/python"
[[ -x "$PYTHON" ]] || PYTHON="$(command -v python)"

if [[ ! -x "$PYTHON" ]]; then
  echo "FATAL: no interpreter found (on $(hostname))." >&2
  echo "  Two potential causes, check them in this order:" >&2
  echo "  1. INHERITED ENVIRONMENT. sbatch --export=ALL copies the submitting" >&2
  echo "     shell's CONDA_* variables into the job, so CONDA_PREFIX can point to an" >&2
  echo "     environment never activated on this node, and activation then no-ops." >&2
  echo "     Verify by running the same commands interactively:" >&2
  echo "       salloc -p test -t 0-00:10 -c 1 --mem 4G" >&2
  echo "       source \"\$(conda info --base)/etc/profile.d/conda.sh\"" >&2
  echo "       conda activate <env> && ls \"\$CONDA_PREFIX/bin/python\"" >&2
  echo "     If that works the environment is FINE and this is inheritance:" >&2
  echo "     resubmit with --export=NONE." >&2
  echo "  2. Only if the interactive check ALSO fails is the environment itself" >&2
  echo "     incomplete, and worth rebuilding." >&2
  echo "  diagnose-env.sbatch captures both states and tells them apart." >&2
  exit 1
fi

# Each task owns its --cpus-per-task cores, but BLAS defaults to one thread per
# core of the whole node. Without these exports, the tasks sharing a node each
# spawn a thread per core and oversubscribe the node, and the array runs slower
# than the same tasks run one after another.
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-1}"
export OPENBLAS_NUM_THREADS="${SLURM_CPUS_PER_TASK:-1}"
export MKL_NUM_THREADS="${SLURM_CPUS_PER_TASK:-1}"
export NUMEXPR_NUM_THREADS="${SLURM_CPUS_PER_TASK:-1}"

echo "python=$PYTHON"
echo "host=$(hostname) task=${SLURM_ARRAY_TASK_ID:-1} started=$(date -Is)"

# The task index comes from SLURM_ARRAY_TASK_ID, and the slice width from the
# MANIFEST—not from SLURM_ARRAY_TASK_COUNT, so a sparse resubmission works:
# '--array=17,42' has a task count of two, and slicing by that
# would cut the whole grid in two rather than reproduce slices 17 and 42.
# Set SWEEP_TASKS only to deliberately re-partition.
"$PYTHON" -u -m "$SWEEP_MODULE" run \
  --run-dir "$RUN_DIR" \
  ${SWEEP_TASKS:+--tasks "$SWEEP_TASKS"} \
  ${SWEEP_NO_RESUME:+--no-resume}

echo "finished=$(date -Is)"
