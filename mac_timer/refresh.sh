#!/bin/bash
# Asks GitHub to rebuild the EFL corners board after the afternoon and evening
# games. No Claude involved: it pushes last_sync.txt, which starts the build.
# Run by the LaunchAgent com.eflcorners.refresh at 17:20 and 22:20 (or when the
# Mac next wakes). It does nothing unless there were games today or yesterday.
# It works in its own small clone, because macOS keeps background jobs out of
# Documents. Install: see mac_timer/README.md.   Force a run: refresh.sh --force
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=20"
BASE="$HOME/Library/Application Support/EFL Corners"
REPO="git@github.com:Pinocent/efl-corners.git"
CLONE="$BASE/clone"
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

if [ ! -d "$CLONE/.git" ]; then
    git clone -q --depth 1 --branch main "$REPO" "$CLONE" || { say "clone failed"; exit 1; }
fi
cd "$CLONE" || exit 1

for try in 1 2 3; do
    if git fetch -q --depth 1 origin main && git reset -q --hard origin/main; then
        if [ "$1" != "--force" ] &&
           ! grep -qE "^($(date +%F)|$(date -v-1d +%F))," schedule_*.csv; then
            say "no games today or yesterday"; exit 0
        fi
        date -u '+%Y-%m-%dT%H:%M:%SZ' > last_sync.txt &&
        git add last_sync.txt &&
        git -c user.name="corners-timer" -c commit.gpgsign=false \
            -c user.email="corners-timer@users.noreply.github.com" \
            commit -q -m "Match-day refresh $(date '+%Y-%m-%d %H:%M')" &&
        git push -q origin HEAD:main && { say "asked GitHub to rebuild the board"; exit 0; }
    fi
    sleep 20
done
say "couldn't reach GitHub, or it refused the push"
# nothing in the clone is worth keeping: start clean next time in case it's damaged
cd "$BASE" && rm -rf "$BASE/clone"
exit 1
