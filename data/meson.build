install_data(
  'com.choutes.TritronLauncher.metainfo.xml',
  install_dir: get_option('datadir') / 'metainfo',
)

icon_name = 'com.choutes.TritronLauncher'

tritron_launcher_out = 'com.choutes.TritronLauncher.desktop'
tritron_launcher_shortcut_out = 'com.choutes.TritronLauncher.shortcut.desktop'

tritron_launcher_desktop = configure_file(
  input: 'com.choutes.TritronLauncher.desktop.in',
  output: tritron_launcher_out,
  configuration: {
    'ICON': icon_name,
    'EXEC': 'tritron-launcher',
  }
)

tritron_launcher_shortcut_desktop = configure_file(
  input: 'com.choutes.TritronLauncher.shortcut.desktop.in',
  output: tritron_launcher_shortcut_out,
  configuration: {
    'ICON': icon_name,
  }
)

install_data(
  tritron_launcher_desktop,
  tritron_launcher_shortcut_desktop,
  install_dir: get_option('datadir') / 'applications'
)

# Moves games and settings of an older launcher over at login.
install_data(
  'tritron-launcher.desktop.migrate',
  install_dir: get_option('sysconfdir') / 'xdg' / 'autostart',
  rename: 'com.choutes.TritronLauncher.migrate.desktop',
)
