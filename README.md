# waybar-hyprland-windows

<img src="assets/banner.png" alt="waybar-hyprland-windows">

Two ways to see and switch between your open windows from [Waybar](https://github.com/Alexays/Waybar) on Hyprland:

- **App menu:** a dropdown listing every open window, grouped by workspace. Click one to jump to it.
- **Workspace app icons:** each workspace button shows the icons of the apps open on it.

## Screenshots

| App menu | Workspace app icons |
|---|---|
| <img src="screenshots/app-menu.png" width="380" alt="Dropdown listing open windows grouped by workspace"> | <img src="screenshots/workspace-icons.png" width="300" alt="Workspace buttons showing app icons"> |

## App menu (`app-menu.py`)

Click the app menu icon <img src="screenshots/appmenu-icon.png" height="18" alt="app menu icon"> in the bar (outlined in pink in the screenshot) to open a dropdown under the mouse. It shows:

- every open window, grouped by workspace, with the monitor each workspace is on
- each app's icon and name, taken from its `.desktop` file, with the window title underneath
- the focused window highlighted
- windows in the scratchpad (special workspaces), listed as "(hidden)"

**Click** a window to go to it. This switches workspace or monitor if needed, and brings a window out of the scratchpad. **Middle-click** a window to close it.

The menu closes on a second click on the icon, on Esc, about a second after the mouse leaves it, or after 10 s if you never move the mouse onto it.

## Workspace app icons

This part is just Waybar configuration, no script. It uses Waybar's `workspace-taskbar` option for `hyprland/workspaces`. Each workspace button shows real app icons from your icon theme, the same as `wlr/taskbar`, and clicking an icon focuses that window.

One thing to know: `workspace-taskbar` shows nothing unless the workspace `format` contains `{windows}`. HyDE's default format is only `{name}`, so the icons don't show until you change it.

## Requirements

- Waybar with `workspace-taskbar` support (tested on 0.16) and Hyprland
- For the app menu: Python 3, PyGObject, GTK 4 and gtk4-layer-shell
- A [Nerd Font](https://www.nerdfonts.com/) for the bar icon. The default is `nf-md-apps` (U+F003B); you can set `format` in `appmenu.jsonc` to any other icon or text.

Arch:

```sh
sudo pacman -S python-gobject gtk4 gtk4-layer-shell
```

Both parts work with Hyprland 0.57+ (Lua config) and with older versions. The app menu tries the new dispatcher syntax first and falls back to the old one. For the workspace icons, `modules/workspaces.jsonc` has a line for each version.

## Install

1. Clone and run the installer. It copies everything to `~/.config/waybar/hyprland-windows/`.

   ```sh
   git clone https://github.com/SailorMaya/waybar-hyprland-windows.git
   cd waybar-hyprland-windows
   ./install.sh
   ```

2. Add the modules to your Waybar config:

   ```jsonc
   {
     "include": [
       "~/.config/waybar/hyprland-windows/modules/appmenu.jsonc",
       "~/.config/waybar/hyprland-windows/modules/workspaces.jsonc"
     ],
     "modules-center": ["hyprland/workspaces"],
     "modules-right": ["custom/appmenu", "clock"]
   }
   ```

   You can use just one of the two. **If your config already defines `hyprland/workspaces`,** don't include `workspaces.jsonc`: Waybar's own config takes precedence over included files, so the icons wouldn't appear. Instead, copy its `format` and `workspace-taskbar` lines into your existing block.

3. Reload Waybar: `pkill -SIGUSR2 waybar`.

If the menu doesn't open, run `~/.config/waybar/hyprland-windows/app-menu.py` in a terminal to see the error.

## Customising

- **Menu colors:** they're in the `CSS` string at the top of `app-menu.py`. The menu's style provider uses priority `USER + 10`, because some GTK themes (HyDE/wallbash) otherwise override its button colors.
- **Icon size:** change `icon-size` under `workspace-taskbar`.
- **Workspace numbers with hyprsplit or split-monitor-workspaces:** these plugins give each monitor its own workspace IDs (11–20, 21–30, …). To show 1–10 on every monitor, use `"format": "{icon} {windows}"` with a `format-icons` map such as `"11": "1", "12": "2", …`. Leave out a `"default"` key, because Waybar would print it literally.

## Credits

Made by [SailorMaya](https://github.com/SailorMaya) together with [Claude](https://claude.com/claude-code) (Anthropic), which wrote much of the code.

## License

[MIT](LICENSE)
