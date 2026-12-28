"""Check the patched source before any platform build starts."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
manifest = 'https://github.com/leomoon-studios/tailremote/releases/latest/download/latest.json'
for name in ('windows/host/updater/Updater.h', 'macos/Sources/TailRemote/Updater.swift',
             'linux/src/host/tr_update.h'):
    source = (root / name).read_text()
    assert manifest in source, f'{name}: fork manifest missing'
    assert 'https://updates.tailremote.com/' not in source, f'{name}: official manifest remains'
for name in ('linux/src/host/tr_update.c', 'linux/src/panel/tr_panel_state.c'):
    source = (root / name).read_text()
    assert 'https://github.com/LewisOrton/tailremote/releases/' not in source, name
    assert 'https://dl.tailremote.com/releases/' not in source, name
    assert 'https://github.com/leomoon-studios/tailremote/releases/' in source, name
print('Fork updater endpoints and Linux download fallbacks verified.')
