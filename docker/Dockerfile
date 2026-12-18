# The judging sandbox for the Stanford Medicine study. Same recipe as
# contract-risk/docker/Dockerfile, with a newer SDK: claude-opus-5-5 needs Claude
# Code 2.1.280 or newer, and contract-risk-judge:0.2.139 carries 2.1.233.
#
# The point is what the image does NOT contain: no ~/.claude/settings.json, no user
# CLAUDE.md, no memory, no skills, no MCP registration, no
# /etc/claude-code/managed-settings.json — and no contract. One negotiation's
# workspace is mounted per run.
#
# Build, from the stanford-medicine folder (the context is docker/ only, so no
# contract is ever sent to the builder):
#     docker build -t stanford-medicine-judge:0.2.199 docker
#
# Pinned by digest, not tag. The same base as contract-risk-judge.
FROM ubuntu@sha256:d78ab76437b1afc5f01e223d6bf0172763f404bb166441328845adbef44518cb

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        python3.12 python3.12-venv ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN python3.12 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# requirements.lock.txt is the whole resolved closure with a sha256 per wheel, each
# read from pypi.org/simple by docker/lockgen.py. --require-hashes refuses anything
# the lock does not pin, whatever index serves it.
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY requirements.txt requirements.lock.txt /tmp/
RUN pip install --no-cache-dir --require-hashes --index-url "$PIP_INDEX_URL" \
        -r /tmp/requirements.lock.txt

# The lock must carry the version requirements.txt asks for.
RUN python -c "import importlib.metadata as m, sys; \
want = dict(l.strip().split('==') for l in open('/tmp/requirements.txt') \
            if l.strip() and not l.startswith('#')); \
bad = {n: (v, m.version(n)) for n, v in want.items() if m.version(n) != v}; \
sys.exit(f'lock drifted from requirements.txt: {bad}') if bad else \
print(f'lock matches all {len(want)} direct pins')"

# The SDK ships a CLI in its own wheel and prefers it to anything on PATH, so
# pinning the SDK pins the CLI. Assert the exact version at build time.
ARG CLI_VERSION=2.1
RUN CLI="$(find /opt/venv -name claude -type f -path '*_bundled*' | head -1)" \
 && test -n "$CLI" && "$CLI" --version | tee /opt/cli_version.txt \
 && "$CLI" --version | grep -q "^${CLI_VERSION}"

RUN useradd --create-home --uid 1001 judge \
 && mkdir -p /home/judge/.claude \
 && chown -R judge:judge /home/judge
USER judge
ENV HOME=/home/judge

# The harness, baked in and NOT under /work, so the confinement hook denies the
# session access to it like any other outside path. isolation.py is contract-risk's
# file, byte for byte.
COPY --chown=judge:judge classify_one.py isolation.py /opt/harness/

WORKDIR /work
ENTRYPOINT ["python", "/opt/harness/classify_one.py"]
