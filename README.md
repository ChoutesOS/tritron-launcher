<div align="center">
  <img src="assets/tritron-launcher.svg" width="96" alt="">
  <h1>Tritron Launcher</h1>
  <p>The game launcher of ChoutesOS</p>
</div>

Tritron Launcher runs Windows games with Proton and native Linux games from one
library. Its default runner is Choutes Proton, from the `choutes-proton`
package. It is made for ChoutesOS only and ships in the ChoutesOS package
repository as `tritron-launcher`.

## What it adds

- **Proton Manager:** search every Proton build from every source at once, see
  the date and download size of each build, install a build from a `.tar.gz`,
  `.tar.xz` or `.tar.zst` file, and see each installed build with its size and
  the games that use it. One button makes a build the default.
- **Sources:** GE-Proton, Proton-EM, Proton-Sarek, DW-Proton, Proton-Wineland,
  Luxtorpeda and more, next to Choutes Proton.
- **Settings in Settings:** the options live in the ChoutesOS Settings app
  (Gaming). Tritron Launcher keeps adding games and managing Proton.

## Moving from an older launcher

When Tritron Launcher starts for the first time, it moves the games, prefixes,
covers and settings of Choutes Play or Faugus Launcher into Tritron Launcher.
The games folder becomes `~/TritronLauncher`. The old `choutes-play` command
still works and starts Tritron Launcher.

## Command line

```
tritron-launcher                    open the launcher
tritron-launcher --game ID          start a game
tritron-launcher --open PAGE        open proton-manager, winetricks, winecfg, backup or restore
tritron-launcher --settings-get     print the settings as JSON
tritron-launcher --settings-set K=V change a setting
tritron-launcher --clear-logs       remove the game logs
```

## Credits

Tritron Launcher is based on [Faugus Launcher](https://github.com/Faugus/faugus-launcher)
by Faugus, released under the MIT license (see `LICENSE`). Faugus Launcher's
action icons are used under CC BY 4.0 (see `assets/LICENSE`).
