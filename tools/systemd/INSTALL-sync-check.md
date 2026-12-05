# CabCad sync-check install (no sudo)
    install -m755 tools/cabcad-sync-check ~/.local/bin/
    cp tools/systemd/cabcad-sync-*.service tools/systemd/cabcad-sync-check.timer ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now cabcad-sync-check.timer cabcad-sync-resume.service
    systemctl --user enable cabcad-sync-check.service
Repos checked: ~/Work/cabcad (origin = GitHub) and ~/Work/omacad (remote imac =
the iMac bare repo ~/Work/git/omacad.git, or SSH to that path from the laptop).
Needs key-based SSH (BatchMode) to the iMac for omacad. Log: ~/.local/state/cabcad-sync.log
Alerts fire once per new problem, then stay quiet until the problem changes; a
successful check clears the last-alert file so the next new problem can notify.
