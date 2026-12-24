# Refresh timer (Mac)

Checks `due.py` at 17:20 and 22:45 and pushes `last_sync.txt` only when a
refresh is due, so GitHub rebuilds the board: once from 17:00 the day before a
round of fixtures, once after its last match, and again about daily (up to 4
days) while a result is missing. GitHub's daily run is the backup if the Mac is
off. Uses no Claude credits.

Install or update:

    mkdir -p ~/Library/Application\ Support/EFL\ Corners
    cp mac_timer/refresh.sh ~/Library/Application\ Support/EFL\ Corners/
    cp mac_timer/com.eflcorners.refresh.plist ~/Library/LaunchAgents/
    launchctl bootout gui/$(id -u)/com.eflcorners.refresh 2>/dev/null
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.eflcorners.refresh.plist

Remove:

    launchctl bootout gui/$(id -u)/com.eflcorners.refresh
    rm ~/Library/LaunchAgents/com.eflcorners.refresh.plist

Log: `~/Library/Application Support/EFL Corners/refresh.log`
