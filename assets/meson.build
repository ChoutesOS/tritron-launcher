install_data(
  'tritron-launcher-raster.png',
  'gamecontrollerdb.txt',
)

install_data(
  'tritron-launcher-add-symbolic.svg',
  'tritron-launcher-back-symbolic.svg',
  'tritron-launcher-battlenet-symbolic.svg',
  'tritron-launcher-categories-symbolic.svg',
  'tritron-launcher-close-symbolic.svg',
  'tritron-launcher-epic-symbolic.svg',
  'tritron-launcher-find-symbolic.svg',
  'tritron-launcher-gog-symbolic.svg',
  'tritron-launcher-home-symbolic.svg',
  'tritron-launcher-kill-symbolic.svg',
  'tritron-launcher-library-symbolic.svg',
  'tritron-launcher-linux-symbolic.svg',
  'tritron-launcher-more-symbolic.svg',
  'tritron-launcher-play-symbolic.svg',
  'tritron-launcher-reboot-symbolic.svg',
  'tritron-launcher-search-symbolic.svg',
  'tritron-launcher-proton-symbolic.svg',
  'tritron-launcher-shutdown-symbolic.svg',
  'tritron-launcher-sort-symbolic.svg',
  'tritron-launcher-steam-symbolic.svg',
  'tritron-launcher-stop-symbolic.svg',
  'tritron-launcher-windows-symbolic.svg',
  install_dir: get_option('datadir') / 'icons' / 'hicolor' / 'scalable' / 'actions',
)

install_data(
  'tritron-launcher.svg',
  'tritron-launcher-mono.svg',
  install_dir: get_option('datadir') / 'icons' / 'hicolor' / 'scalable' / 'apps',
)

install_data(
  'tritron-launcher.svg',
  install_dir: get_option('datadir') / 'icons' / 'hicolor' / 'scalable' / 'apps',
  rename: 'com.choutes.TritronLauncher.svg',
)

# Small sizes (menus, the taskbar) use a simpler drawing with a thicker ring
# (small/tritron-launcher-small.svg), so the orbit stays visible at 16 to 32 px.
foreach size : ['16', '22', '24', '32']
  install_data(
    'small' / 'com.choutes.TritronLauncher-' + size + '.png',
    install_dir: get_option('datadir') / 'icons' / 'hicolor' / size + 'x' + size / 'apps',
    rename: 'com.choutes.TritronLauncher.png',
  )
endforeach
