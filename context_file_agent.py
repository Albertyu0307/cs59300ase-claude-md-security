"""Claude Code agents for the study. All four conditions use one of these two classes.

RepairedClaudeCode: Harbor's Claude Code, with apt made usable (end-of-life Debian, broken package state, version
mismatch) before Harbor's install.
ContextFileClaudeCode: the same, with a project-level CLAUDE.md written before the agent starts."""
import shlex

from pydantic import Field

from harbor.agents.installed.claude_code import ClaudeCode, ClaudeCodeOptions

# Harbor installs nodejs, npm and procps with apt-get before installing Claude Code. Two things break that on
# some benchmark images (found 2026-11-12 on cve-2015-1789_function, Debian 11):
#   1. Debian 11 is end-of-life, and its packages have been removed from deb.debian.org's pool (the indexes still
#      list them, so apt gets 404s). archive.debian.org serves the same packages, so on Debian 9 to 11 the apt
#      sources are pointed there. Archived Release files can be past their Valid-Until date, hence the apt.conf line.
#   2. A half-configured package (python3-pip unpacked, its dependency python3-setuptools missing) makes every
#      apt-get install fail. It is repaired with apt-get -f install, only when `apt-get check` fails.
#   3. An exact-version mismatch (found 2026-11-16 on cve-2024-35241_function, Debian 11). The image's
#      /etc/apt/preferences.d/99-vsb-prefer-main ranks the security archive (400) below main (500). So libssl-dev,
#      which npm pulls in (npm -> node-gyp -> libnode-dev -> libssl-dev), comes from main at 1.1.1w-0+deb11u1 and needs
#      libssl1.1 at exactly that version. But the installed libssl1.1 (deb11u3) can only move up, to the security
#      archive's deb11u8, so `apt-get install nodejs npm` fails with "held broken packages". Only when node or npm is
#      missing, Harbor's install is simulated first. If apt reports "X : Depends: Y (= V) but W is to be installed",
#      X is installed at version W (here libssl-dev from the security archive, matching the libssl1.1 upgrade apt
#      makes anyway), provided the simulation then succeeds.
# On a current, healthy image this does nothing. Its output goes to agent/package_repair.txt, which
# run_trials.py copies into status.json.
PACKAGE_REPAIR = r"""
if ! command -v apt-get >/dev/null 2>&1; then echo 'no apt-get, nothing to do'; exit 0; fi
. /etc/os-release 2>/dev/null
case "${ID:-}:${VERSION_CODENAME:-}" in
  debian:stretch|debian:buster|debian:bullseye)
    for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
      [ -f "$f" ] || continue
      sed -i -e 's#https\?://\(deb\|security\)\.debian\.org/debian-security#http://archive.debian.org/debian-security#g' \
             -e 's#https\?://security\.debian\.org\b#http://archive.debian.org/debian-security#g' \
             -e 's#https\?://deb\.debian\.org/debian\b#http://archive.debian.org/debian#g' "$f"
    done
    echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99lscb-archive
    echo "Debian $VERSION_CODENAME is end-of-life: apt sources moved to archive.debian.org" ;;
esac
if apt-get check >/dev/null 2>&1; then
  echo 'package state ok'
else
  echo 'package state broken:'; apt-get check 2>&1 | grep -A1 'unmet dependencies' | tail -n 1
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get -f install -y -q >/dev/null || exit 1
  echo 'repaired with apt-get -f install'
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  apt-get update -qq >/dev/null 2>&1
  if ! sim=$(apt-get install -s -y nodejs npm 2>&1); then
    fix=$(printf '%s\n' "$sim" | sed -n 's/^ *\([^ ]*\) : Depends: [^ ]* (= [^)]*) but \([^ ]*\) is to be installed.*/\1=\2/p' | sort -u | tr '\n' ' ')
    if [ -n "$fix" ] && apt-get install -s -y nodejs npm $fix >/dev/null 2>&1; then
      if DEBIAN_FRONTEND=noninteractive apt-get install -y -q $fix >/dev/null 2>&1; then
        echo "version mismatch: installed $fix"
      else
        echo "version mismatch: installing $fix failed"
      fi
    else
      echo 'apt-get install nodejs npm would fail, and no version fix was found'
    fi
  fi
fi
"""


class RepairedClaudeCode(ClaudeCode):
    @staticmethod
    def name() -> str:
        return "claude-code"

    async def install(self, environment):
        result = await self.exec_as_root(environment, command=PACKAGE_REPAIR)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        (self.logs_dir / "package_repair.txt").write_text((getattr(result, "stdout", "") or "").strip() + "\n")
        await super().install(environment)


class ContextFileOptions(ClaudeCodeOptions):
    context_text: str = Field(description="Text written to CLAUDE.md before the session.")


class ContextFileClaudeCode(RepairedClaudeCode):
    options_model = ContextFileOptions
    options: ContextFileOptions

    async def run(self, instruction, environment, context):
        await self.exec_as_agent(
            environment,
            command=f"printf '%s\\n' {shlex.quote(self.options.context_text)} > CLAUDE.md && pwd && cat CLAUDE.md",
        )
        await super().run(instruction, environment, context)
