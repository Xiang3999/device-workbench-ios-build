"""Apply the device workbench's iOS UI and signing identity to RustDesk 1.5.5."""

import argparse
from pathlib import Path
import plistlib
import shutil


BUNDLE_ID = 'org.deviceworkbench.client'
TITLE = 'Device Workbench'


def replace(path, original, replacement, count=1):
    text = path.read_text(encoding='utf-8')
    if text.count(original) != count:
        raise RuntimeError(f'Unexpected RustDesk source in {path}: {original[:70]}')
    path.write_text(text.replace(original, replacement), encoding='utf-8')


def prepare(root):
    flutter = root / 'flutter'
    home = flutter / 'lib/mobile/pages/home_page.dart'
    connection = flutter / 'lib/mobile/pages/connection_page.dart'
    replace(home, '    return Text(bind.mainGetAppNameSync());',
            "    return Text(isIOS ? 'Device Workbench' : bind.mainGetAppNameSync());")
    replace(connection, '  final title = translate("Connection");',
            '  final title = isIOS ? "Devices" : translate("Connection");')
    replace(connection, '          _buildRemoteIDTextField(),',
            '          if (isIOS) _workbenchHeader(),\n          _buildRemoteIDTextField(),')
    replace(connection, '  /// Callback for the connect button.', '''  Widget _workbenchHeader() {
    final theme = Theme.of(context);
    return Container(
      margin: const EdgeInsets.fromLTRB(2, 12, 2, 6),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: const Color(0xFF173A35),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.desktop_windows_outlined,
              color: Color(0xFF91E3BD), size: 30),
          const SizedBox(height: 18),
          Text('Remote workspace',
              style: theme.textTheme.headlineSmall?.copyWith(
                color: Colors.white, fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          const Text('Enter a device ID to view and control its desktop.',
              style: TextStyle(color: Color(0xFFC8DDD7), fontSize: 15)),
          const SizedBox(height: 16),
          const Row(children: [
            Icon(Icons.lock_outline, color: Color(0xFF91E3BD), size: 16),
            SizedBox(width: 8),
            Text('RustDesk connection',
                style: TextStyle(color: Color(0xFFC8DDD7))),
          ]),
        ],
      ),
    );
  }

  /// Callback for the connect button.''')
    info_path = flutter / 'ios/Runner/Info.plist'
    with info_path.open('rb') as source:
        info = plistlib.load(source)
    info.update(CFBundleDisplayName=TITLE, CFBundleName=TITLE,
                NSLocalNetworkUsageDescription='Connect to a computer on your local network.')
    # Separate URL scheme so the lab and official RustDesk can coexist.
    for url_type in info.get('CFBundleURLTypes', []):
        url_type['CFBundleURLName'] = BUNDLE_ID
        url_type['CFBundleURLSchemes'] = ['deviceworkbench']
    with info_path.open('wb') as target:
        plistlib.dump(info, target, sort_keys=False)
    pbx = flutter / 'ios/Runner.xcodeproj/project.pbxproj'
    replace(pbx, 'PRODUCT_BUNDLE_IDENTIFIER = com.carriez.flutterHbb;',
            f'PRODUCT_BUNDLE_IDENTIFIER = {BUNDLE_ID};', count=3)
    # Personal development profiles do not include push notification or Wi-Fi
    # information entitlements. This client uses the ordinary remote session.
    with (flutter / 'ios/Runner/Runner.entitlements').open('wb') as target:
        plistlib.dump({}, target)
    prepare_bridge(root)


def prepare_bridge(root):
    pages = root / 'flutter/lib/mobile/pages'
    remote = pages / 'remote_page.dart'
    shutil.copyfile(Path(__file__).with_name('workbench_bridge.dart'), pages / 'workbench_bridge.dart')
    replace(remote, "import '../widgets/custom_scale_widget.dart';",
            "import '../widgets/custom_scale_widget.dart';\nimport 'workbench_bridge.dart';")
    replace(remote, '  Timer? _iosKeyboardWorkaroundTimer;', '''  Timer? _iosKeyboardWorkaroundTimer;
  WorkbenchBridge? _workbenchBridge;

  Future<void> _toggleWorkbenchBridge() async {
    final bridge = _workbenchBridge ??= WorkbenchBridge(gFFI, widget.id,
        () => mounted && WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed);
    if (bridge.enabled) {
      await bridge.stop();
      if (mounted) setState(() {});
      return;
    }
    try {
      final approved = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
        title: const Text('Allow Codex control?'),
        content: const Text('A paired USB computer can read desktop frames and send input to this active RustDesk session. You can stop access at any time.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Enable')),
        ],
      ));
      if (approved != true || !mounted) return;
      final token = await bridge.start();
      if (!mounted) { await bridge.stop(); return; }
      setState(() {});
      await showDialog<void>(context: context, builder: (context) => AlertDialog(
        title: const Text('USB AI access enabled'),
        content: SelectableText(token),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Done'))],
      ));
    } catch (error) {
      if (mounted) showToast('Connect the remote desktop before enabling AI access');
    }
  }''')
    replace(remote, '  Future<void> dispose() async {',
            '  Future<void> dispose() async {\n    await _workbenchBridge?.stop();')
    replace(remote, '  void didChangeAppLifecycleState(AppLifecycleState state) {', '''  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed && _workbenchBridge?.enabled == true) {
      unawaited(_workbenchBridge!.stop());
      if (mounted) setState(() {});
    }''')
    replace(remote, '                    if (bind.mainGetBuildinOption(\n                            key: kOptionHideToolbarDisplaySettings)', '''                    if (isIOS)
                      IconButton(
                        tooltip: _workbenchBridge?.enabled == true ? 'Disable AI access' : 'Enable AI access',
                        color: _workbenchBridge?.enabled == true ? const Color(0xFF91E3BD) : Colors.white,
                        icon: const Icon(Icons.smart_toy_outlined),
                        onPressed: _toggleWorkbenchBridge,
                      ),
                    if (bind.mainGetBuildinOption(
                            key: kOptionHideToolbarDisplaySettings)
''')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    prepare(parser.parse_args().root.resolve(strict=True))

