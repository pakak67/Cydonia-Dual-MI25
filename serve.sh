#!/usr/bin/env bash
# serve.sh — One-command build & launch for Cydonia's dual-MI25 (gfx900) engines.
# No API keys, no campaign controller, no rig-specific PCIe addresses required.
#
# Usage:
#   ./serve.sh qwen4 [options] [-- extra g9-server args]
#   ./serve.sh muse  [options] [-- extra g9-server args]
#   ./serve.sh muse-int4 [options] [-- extra g9-server args]
#
# Options:
#   --host HOST            Bind address (default: 127.0.0.1)
#   --port PORT            Listen port (default: 8080)
#   --ctx TOKENS           Context length (default: 196608 for qwen4; model default for muse)
#   --cards A,B            HIP card order for dual-GPU split (default: auto, widest PCIe link first)
#   --models-dir DIR       Where to search/download GGUF files (default: $MODELS_DIR or run/models)
#   --runtime MODE         auto | native | docker (default: auto)
#   --rocm DIR             Native ROCm SDK path (e.g. /opt/rocm or TheRock _rocm_sdk_devel)
#   --jobs N               Parallel build jobs (default: nproc or 8)
#   --no-draft             Disable MTP (qwen4) / DFlash2 (muse) speculative decoding
#   --no-p2p               Disable PCIe P2P (sets G9_RS_P2P=0 for qwen4)
#   --build-only           Clone, apply bundle, and compile g9-server/g9-gen without downloading or serving
#   --dry-run              Print resolved runtime, branch, paths, env vars, and server command, then exit
#   -h, --help             Show this help
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BUNDLE="$ROOT/engine/cydonia-engine.bundle"
ENGINE_REPO="https://github.com/vega-bench/ruby-gfx900"
ENGINE_BASE="bf79ba3dfa83c6241f5c762ed565e30eaa41311c"
RUN_IMAGE="rocm/dev-ubuntu-24.04:6.3.4-complete"
BUILD_IMAGE="hg9-build:6.3.4"

# Model definitions (live public HuggingFace URLs; SHA-256 verified for Qwen4)
HF="https://huggingface.co"
QWEN4_REV="400b9113d44de8dfb8541a690aebbeaf8f597d3b"
QWEN4_1_NAME="Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf"
QWEN4_1_URL="$HF/unsloth/Qwen4-35B-A3B-GGUF/resolve/$QWEN4_REV/UD-Q4_K_XL/$QWEN4_1_NAME"
QWEN4_1_SHA="df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6"
QWEN4_2_NAME="Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf"
QWEN4_2_URL="$HF/unsloth/Qwen4-35B-A3B-GGUF/resolve/$QWEN4_REV/UD-Q4_K_XL/$QWEN4_2_NAME"
QWEN4_2_SHA="419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4"
QWEN4_MTP_NAME="mtp-Qwen4-35B-A3B-1207-Q8_0.gguf"
QWEN4_MTP_URL="$HF/Goldd1/Qwen4-35B-A3B-MTP-GGUF/resolve/main/$QWEN4_MTP_NAME"
QWEN4_MTP_SHA="da9dd83a653cb3cc92aa60e8dee2feacc6ac3ea6204912f5480c2b093f8ae265"

MUSE_NAME="Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf"
MUSE_URL="$HF/unsloth/Muse-Glimmer-1.5-30B-GGUF/resolve/main/$MUSE_NAME"
MUSE_DRAFT_NAME="dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf"
MUSE_DRAFT_URL="$HF/unsloth/Muse-Glimmer-1.5-30B-GGUF/resolve/main/$MUSE_DRAFT_NAME"

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die() { printf 'serve.sh: %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'; }

PROFILE=""
HOST="127.0.0.1"
PORT="8080"
CTX=""
CARDS=""
MODELS_DIR="${MODELS_DIR:-$ROOT/run/models}"
RUNTIME="auto"
ROCM_DIR="${NATIVE_ROCM:-${ROCM_PATH:-}}"
JOBS="$(command -v nproc >/dev/null && nproc || echo 8)"
NO_DRAFT=0
NO_P2P=0
BUILD_ONLY=0
DRY_RUN=0
EXTRA_ARGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    qwen4|muse|muse-int4) [ -z "$PROFILE" ] || die "profile already set to $PROFILE"; PROFILE="$1"; shift ;;
    --host) HOST="${2:?missing value for --host}"; shift 2 ;;
    --port) PORT="${2:?missing value for --port}"; shift 2 ;;
    --ctx) CTX="${2:?missing value for --ctx}"; shift 2 ;;
    --cards) CARDS="${2:?missing value for --cards}"; shift 2 ;;
    --models-dir) MODELS_DIR="${2:?missing value for --models-dir}"; shift 2 ;;
    --runtime) RUNTIME="${2:?missing value for --runtime}"; shift 2 ;;
    --rocm) ROCM_DIR="${2:?missing value for --rocm}"; shift 2 ;;
    --jobs) JOBS="${2:?missing value for --jobs}"; shift 2 ;;
    --no-draft) NO_DRAFT=1; shift ;;
    --no-p2p) NO_P2P=1; shift ;;
    --build-only) BUILD_ONLY=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; EXTRA_ARGS+=("$@"); break ;;
    *) die "unknown argument: $1 (run ./serve.sh --help)" ;;
  esac
done

[ -n "$PROFILE" ] || { usage; exit 2; }
[ -f "$BUNDLE" ] || die "missing engine bundle: $BUNDLE"
case "$RUNTIME" in auto|native|docker) ;; *) die "invalid --runtime: $RUNTIME (expected auto|native|docker)" ;; esac

case "$PROFILE" in
  qwen4)
    BRANCH="recover/q4-safe"
    [ -n "$CTX" ] || CTX="196608"
    ;;
  muse)
    BRANCH="feature/muse-opt"
    ;;
  muse-int4)
    BRANCH="feature/muse-int4"
    ;;
esac

detect_rocm() {
  if [ -n "$ROCM_DIR" ] && [ -x "$ROCM_DIR/llvm/bin/clang++" ] && ls "$ROCM_DIR"/lib/libamdhip64.so* >/dev/null 2>&1; then
    echo "$ROCM_DIR"; return 0
  fi
  for p in /opt/rocm "$HOME"/therock-gfx900/lib/python*/site-packages/_rocm_sdk_devel "$HOME"/.local/lib/python*/site-packages/_rocm_sdk_devel; do
    if [ -x "$p/llvm/bin/clang++" ] && ls "$p"/lib/libamdhip64.so* >/dev/null 2>&1; then
      echo "$p"; return 0
    fi
  done
  return 1
}

detect_cards() {
  # Order two gfx900 cards with widest PCIe link first (matches CFG-01: x16 card as home rank 0).
  if [ "$(uname -s)" = Linux ] && command -v python3 >/dev/null; then
    python3 -c '
import sys
sys.path.insert(0, sys.argv[1])
try:
    from forge.gpu import discover
    cards = discover()
    if len(cards) >= 2:
        ordered = sorted(cards[:2], key=lambda c: (-c.width, c.index))
        print(f"{ordered[0].index},{ordered[1].index}")
        sys.exit(0)
except Exception:
    pass
print("0,1")
' "$ROOT"
  else
    echo "0,1"
  fi
}

RESOLVED_ROCM=""
RESOLVED_RUNTIME="$RUNTIME"
if [ "$RUNTIME" = "auto" ]; then
  if RESOLVED_ROCM="$(detect_rocm)"; then
    RESOLVED_RUNTIME="native"
  elif command -v docker >/dev/null && docker info >/dev/null 2>&1; then
    RESOLVED_RUNTIME="docker"
  else
    RESOLVED_RUNTIME="docker"
  fi
elif [ "$RUNTIME" = "native" ]; then
  RESOLVED_ROCM="$(detect_rocm)" || { [ "$DRY_RUN" -eq 1 ] && RESOLVED_ROCM="${ROCM_DIR:-/opt/rocm}" || die "native ROCm not found (pass --rocm /path/to/rocm or use --runtime docker)"; }
fi

[ -n "$CARDS" ] || CARDS="$(detect_cards)"

SERVE_DIR="$ROOT/run/serve"
SRC_REPO="$SERVE_DIR/src"
WT_DIR="$SERVE_DIR/$PROFILE"
BIN_DIR="$WT_DIR/build/bin"
CCACHE_DIR="$ROOT/run/ccache"

find_existing_model() {
  local name="$1"
  for d in "$MODELS_DIR" "$ROOT/run/models" "$HOME/models" "$HOME/models/qwen4-udq4/UD-Q4_K_XL" "$HOME/models/muse-glimmer-1.5-30b"; do
    if [ -f "$d/$name" ]; then
      echo "$d/$name"; return 0
    fi
  done
  return 1
}

ensure_model() {
  local name="$1" url="$2" want_sha="${3:-}"
  local found
  if found="$(find_existing_model "$name")"; then
    echo "$found"; return 0
  fi
  mkdir -p "$MODELS_DIR"
  local dst="$MODELS_DIR/$name"
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "$dst"; return 0
  fi
  say "Downloading $name -> $dst"
  curl -fL --retry 5 -C - -o "$dst" "$url" >&2 || die "download failed: $url"
  if [ -n "$want_sha" ]; then
    printf 'Verifying SHA-256 of %s ... ' "$name" >&2
    local got
    if command -v sha256sum >/dev/null; then
      got="$(sha256sum "$dst" | awk '{print $1}')"
    else
      got="$(shasum -a 256 "$dst" | awk '{print $1}')"
    fi
    [ "$got" = "$want_sha" ] || die "$name SHA-256 mismatch (got $got, expected $want_sha)"
    printf 'OK\n' >&2
  fi
  echo "$dst"
}

ENV_LIST=()
SERVER_ARGS=()
MODEL_MAIN=""
MODEL_DRAFT=""

if [ "$PROFILE" = "qwen4" ]; then
  P2P_VAL="2"; [ "$NO_P2P" -eq 1 ] && P2P_VAL="0"
  ENV_LIST+=(
    "G9_RSPLIT=$CARDS"
    "G9_KV_HOST=1"
    "G9_QSA_QG=24"
    "G9_RS_P2P=$P2P_VAL"
    "G9_RS_P2P_LONG=0"
    "G9_HC_CS=4"
    "G9_MTP_PF_LAST=1"
    "G9_RS_MTPH=1"
  )
else
  ENV_LIST+=(
    "G9_TSPLIT=$CARDS"
    "G9_GLIMMER_PK=1"
    "G9_GRAPH=1"
    "G9_RS_P2P=0"
    "G9_GEMM_I8=0"
    "G9_DFLASH_GEMM=0"
  )
fi

if [ "$DRY_RUN" -eq 1 ]; then
  if [ "$PROFILE" = "qwen4" ]; then
    MODEL_MAIN="$(find_existing_model "$QWEN4_1_NAME" || echo "$MODELS_DIR/$QWEN4_1_NAME")"
    [ "$NO_DRAFT" -eq 1 ] || MODEL_DRAFT="$(find_existing_model "$QWEN4_MTP_NAME" || echo "$MODELS_DIR/$QWEN4_MTP_NAME")"
  else
    MODEL_MAIN="$(find_existing_model "$MUSE_NAME" || echo "$MODELS_DIR/$MUSE_NAME")"
    [ "$NO_DRAFT" -eq 1 ] || MODEL_DRAFT="$(find_existing_model "$MUSE_DRAFT_NAME" || echo "$MODELS_DIR/$MUSE_DRAFT_NAME")"
  fi
  SERVER_ARGS=("$BIN_DIR/g9-server" "$MODEL_MAIN" --host "$HOST" --port "$PORT")
  [ -n "$CTX" ] && SERVER_ARGS+=(--ctx "$CTX")
  if [ "$PROFILE" = "qwen4" ] && [ "$NO_DRAFT" -eq 0 ]; then
    SERVER_ARGS+=(--mtp auto --mtp-file "$MODEL_DRAFT")
  elif [ "$PROFILE" != "qwen4" ] && [ "$NO_DRAFT" -eq 0 ]; then
    SERVER_ARGS+=(--dflash "$MODEL_DRAFT")
  fi
  [ ${#EXTRA_ARGS[@]} -gt 0 ] && SERVER_ARGS+=("${EXTRA_ARGS[@]}")
  cat <<EOF
Profile:   $PROFILE
Branch:    $BRANCH (from $BUNDLE over $ENGINE_REPO @ ${ENGINE_BASE:0:7})
Runtime:   $RESOLVED_RUNTIME${RESOLVED_ROCM:+ ($RESOLVED_ROCM)}
Cards:     $CARDS
Worktree:  $WT_DIR
Models:    $MODELS_DIR
Env:       ${ENV_LIST[*]}
Command:   ${SERVER_ARGS[*]}
EOF
  exit 0
fi

[ "$(uname -s)" = Linux ] || die "g9-server requires Linux with two AMD MI25 (gfx900) GPUs (this host is $(uname -s))"
command -v git >/dev/null || die "git is required"
command -v curl >/dev/null || die "curl is required"

say "1/4 Preparing engine source ($BRANCH)"
mkdir -p "$SERVE_DIR" "$CCACHE_DIR"
if [ ! -d "$SRC_REPO/.git" ]; then
  git clone --no-checkout "$ENGINE_REPO" "$SRC_REPO"
fi
git -C "$SRC_REPO" fetch -q "$BUNDLE" "+refs/heads/*:refs/remotes/cydonia/*"
if [ ! -d "$WT_DIR/.git" ] && [ ! -f "$WT_DIR/.git" ]; then
  git -C "$SRC_REPO" worktree add -f -B "cydonia/$PROFILE" "$WT_DIR" "refs/remotes/cydonia/$BRANCH"
else
  git -C "$WT_DIR" checkout -q "cydonia/$PROFILE"
  git -C "$WT_DIR" reset -q --hard "refs/remotes/cydonia/$BRANCH"
fi

say "2/4 Building g9-server & g9-gen for gfx900 ($RESOLVED_RUNTIME)"
if [ ! -x "$BIN_DIR/g9-server" ] || [ ! -x "$BIN_DIR/g9-gen" ]; then
  BUILD_CMD='set -e
R="${ROCM_PATH:-/opt/rocm}"
GEN=""; command -v ninja >/dev/null && GEN="-G Ninja"
CC_ARGS=""
if command -v ccache >/dev/null; then
  CC_ARGS="-DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache -DCMAKE_HIP_COMPILER_LAUNCHER=ccache"
fi
if [ ! -f build/CMakeCache.txt ]; then
  cmake -S . -B build $GEN -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER="$R/llvm/bin/clang" \
    -DCMAKE_CXX_COMPILER="$R/llvm/bin/clang++" \
    -DCMAKE_HIP_COMPILER="$R/llvm/bin/clang++" \
    -DCMAKE_PREFIX_PATH="$R" \
    -DGPU_TARGETS=gfx900 $CC_ARGS
fi
cmake --build build -j '"$JOBS"' --target g9-server g9-gen'

  if [ "$RESOLVED_RUNTIME" = "native" ]; then
    command -v cmake >/dev/null || die "cmake is required for native ROCm builds (or use --runtime docker)"
    (cd "$WT_DIR" && ROCM_PATH="$RESOLVED_ROCM" CCACHE_DIR="$CCACHE_DIR" CCACHE_BASEDIR="$WT_DIR" CCACHE_NOHASHDIR=1 bash -c "$BUILD_CMD")
  else
    command -v docker >/dev/null && docker info >/dev/null 2>&1 || die "Docker is not usable and no native ROCm was found (install Docker or pass --rocm /path/to/rocm)"
    if ! docker image inspect "$BUILD_IMAGE" >/dev/null 2>&1; then
      say "Building Docker build image $BUILD_IMAGE (one-time)"
      docker build -t "$BUILD_IMAGE" -f "$ROOT/systemd/Dockerfile.build" "$ROOT/systemd"
    fi
    docker run --rm \
      -u "$(id -u):$(id -g)" \
      -v "$SERVE_DIR:$SERVE_DIR" \
      -v "$CCACHE_DIR:$CCACHE_DIR" \
      -w "$WT_DIR" \
      -e ROCM_PATH=/opt/rocm \
      -e CCACHE_DIR="$CCACHE_DIR" \
      -e CCACHE_BASEDIR="$WT_DIR" \
      -e CCACHE_NOHASHDIR=1 \
      "$BUILD_IMAGE" bash -c "$BUILD_CMD"
  fi
fi
[ -x "$BIN_DIR/g9-server" ] || die "build finished without producing $BIN_DIR/g9-server"

if [ "$BUILD_ONLY" -eq 1 ]; then
  say "Build complete: $BIN_DIR/g9-server"
  exit 0
fi

say "3/4 Checking model files"
if [ "$PROFILE" = "qwen4" ]; then
  MODEL_MAIN="$(ensure_model "$QWEN4_1_NAME" "$QWEN4_1_URL" "$QWEN4_1_SHA")"
  ensure_model "$QWEN4_2_NAME" "$QWEN4_2_URL" "$QWEN4_2_SHA" >/dev/null
  [ "$NO_DRAFT" -eq 1 ] || MODEL_DRAFT="$(ensure_model "$QWEN4_MTP_NAME" "$QWEN4_MTP_URL" "$QWEN4_MTP_SHA")"
else
  MODEL_MAIN="$(ensure_model "$MUSE_NAME" "$MUSE_URL")"
  [ "$NO_DRAFT" -eq 1 ] || MODEL_DRAFT="$(ensure_model "$MUSE_DRAFT_NAME" "$MUSE_DRAFT_URL")"
fi

SERVER_ARGS=("$BIN_DIR/g9-server" "$MODEL_MAIN" --host "$HOST" --port "$PORT")
[ -n "$CTX" ] && SERVER_ARGS+=(--ctx "$CTX")
if [ "$PROFILE" = "qwen4" ] && [ "$NO_DRAFT" -eq 0 ]; then
  SERVER_ARGS+=(--mtp auto --mtp-file "$MODEL_DRAFT")
elif [ "$PROFILE" != "qwen4" ] && [ "$NO_DRAFT" -eq 0 ]; then
  SERVER_ARGS+=(--dflash "$MODEL_DRAFT")
fi
[ ${#EXTRA_ARGS[@]} -gt 0 ] && SERVER_ARGS+=("${EXTRA_ARGS[@]}")

say "4/4 Starting $PROFILE on http://$HOST:$PORT (cards=$CARDS, runtime=$RESOLVED_RUNTIME)"
if [ "$RESOLVED_RUNTIME" = "native" ]; then
  export LD_LIBRARY_PATH="$RESOLVED_ROCM/lib:${LD_LIBRARY_PATH:-}"
  exec env "${ENV_LIST[@]}" "${SERVER_ARGS[@]}"
else
  MODEL_DIR_MOUNT="$(dirname "$MODEL_MAIN")"
  DRAFT_MOUNT=()
  if [ -n "$MODEL_DRAFT" ] && [ "$(dirname "$MODEL_DRAFT")" != "$MODEL_DIR_MOUNT" ]; then
    DRAFT_MOUNT=(-v "$(dirname "$MODEL_DRAFT"):$(dirname "$MODEL_DRAFT"):ro")
  fi
  DOCKER_ENV=()
  for kv in "${ENV_LIST[@]}"; do DOCKER_ENV+=(-e "$kv"); done
  exec docker run --rm -it \
    --device=/dev/kfd --device=/dev/dri \
    --group-add video --group-add render \
    --ipc=host --shm-size=16g --security-opt seccomp=unconfined \
    --net=host \
    -v "$SERVE_DIR:$SERVE_DIR:ro" \
    -v "$MODEL_DIR_MOUNT:$MODEL_DIR_MOUNT:ro" \
    "${DRAFT_MOUNT[@]}" \
    "${DOCKER_ENV[@]}" \
    "$RUN_IMAGE" "${SERVER_ARGS[@]}"
fi
