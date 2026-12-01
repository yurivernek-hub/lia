#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

version="$(gnome-shell --version)"
case "$version" in
    "GNOME Shell 49."*|"GNOME Shell 50."*|"GNOME Shell 51."*|"GNOME Shell 49"|"GNOME Shell 50"|"GNOME Shell 51") ;;
    *)
        printf 'LIA desktop background targets GNOME Shell 49, 50 and 51. Found %s. LIA can use the pop-up on this version.\n' "$version"
        exit 0
        ;;
esac

uuid="lia-desktop@yurivernek-hub.github.io"
destination="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$uuid"
install -Dm644 metadata.json "$destination/metadata.json"
install -Dm644 extension.js "$destination/extension.js"
if gnome-extensions enable "$uuid" 2>/dev/null; then
    printf 'LIA Desktop extension enabled. Log out and back in if you were running an older copy.\n'
elif gjs -c '
    const settings = new imports.gi.Gio.Settings({schema_id: "org.gnome.shell"});
    const enabled = settings.get_strv("enabled-extensions");
    const uuid = ARGV[0];
    if (!enabled.includes(uuid) && !settings.set_strv("enabled-extensions", [...enabled, uuid]))
        throw new Error("GNOME did not allow enabling LIA Desktop");
    imports.gi.Gio.Settings.sync();
' "$uuid"; then
    printf 'LIA Desktop extension installed. Log out and back in to load it.\n'
else
    printf 'LIA Desktop extension installed. Log out and back in, then enable LIA Desktop in Extensions before starting LIA.\n'
fi
