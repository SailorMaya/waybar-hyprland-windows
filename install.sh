#!/usr/bin/env bash
# Copies the app menu to ~/.config/waybar/hyprland-windows
set -euo pipefail
cd "$(dirname "$0")"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/hyprland-windows"
mkdir -p "$DEST/modules"
install -m 755 scripts/app-menu.py "$DEST/"
for f in modules/*.jsonc; do
    [ -e "$DEST/$f" ] && continue                         # keep your edited copies
    if [ "$DEST" = "$HOME/.config/waybar/hyprland-windows" ]; then
        install -m 644 "$f" "$DEST/$f"
    else                                                  # XDG_CONFIG_HOME elsewhere: point the module there
        sed "s|\$HOME/.config/waybar/hyprland-windows|$DEST|g" "$f" > "$DEST/$f" && chmod 644 "$DEST/$f"
    fi
done
echo "Installed to $DEST"
echo "Next: add the modules to your waybar config (see README), then: pkill -SIGUSR2 waybar"
