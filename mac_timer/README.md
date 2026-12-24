# Match-day timer (Mac)

Pushes `last_sync.txt` at 17:20 and 22:20 on match days so GitHub rebuilds the
board promptly; GitHub's own timer often starts hours late. Uses no Claude credits.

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
