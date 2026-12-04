import hashlib
import importlib.util
from pathlib import Path
import zipfile


def test_windows_bundle_uses_the_app_icon_and_reviewed_installer(tmp_path):
    root = Path(__file__).parents[1]
    spec = importlib.util.spec_from_file_location('windows_bundle', root / 'scripts/build_windows_bundle.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    archive = module.build(root, tmp_path / 'desktop.zip')
    with zipfile.ZipFile(archive) as package:
        assert all(entry.create_system == 3 and entry.date_time == (2026, 1, 1, 0, 0, 0) for entry in package.infolist())
        for name in ('brand.png','brand.ico'):
            assert package.read('Bactologix/'+name) == (root / 'src/bactologix/ui' / name).read_bytes()
        assert package.read('Bactologix/install_bactologix.py') == (root / 'scripts/install_bactologix.py').read_bytes()
        assert package.read('Bactologix/windows_capacity.ps1') == (root / 'src/bactologix/data/windows_capacity.ps1').read_bytes()
        assert package.read('Bactologix/Watch-WindowsStorage.ps1') == (root / 'scripts/windows/Watch-WindowsStorage.ps1').read_bytes()
        assert 'Bactologix/Bactologix-Setup.cmd' in package.namelist()
        script = package.read('Bactologix/Bactologix.ps1').decode()
        helper = package.read('Bactologix/Compact-WorkspaceDisk.ps1')
        assert helper == (root / 'scripts/windows/Compact-WorkspaceDisk.ps1').read_bytes()
        assert hashlib.sha256(helper).hexdigest() in script
        assert '__COMPACT_HELPER_SHA256__' not in script
        assert '--shutdown' not in script and '--terminate' not in script
        assert 'Stop-Process -Name' not in script and 'taskkill' not in script
    assert archive.read_bytes() == module.build(root, tmp_path / 'again.zip').read_bytes()
