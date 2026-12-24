  Future<void> _openWorkbenchDesktop(String action) async {
    try {
      await const MethodChannel('deviceworkbench/moonlight')
          .invokeMethod<void>(action);
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('无法打开串流，请稍后重试')));
      }
    }
  }

  Widget _desktopAction(String label, String action, Widget child) {
    return Semantics(
      container: true,
      excludeSemantics: true,
      button: true,
      label: label,
      onTap: () => _openWorkbenchDesktop(action),
      child: child,
    );
  }

  Widget _workbenchHeader() {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(2, 10, 2, 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(children: [
            Expanded(
              child: Text('我的工作区', style: theme.textTheme.titleLarge
                  ?.copyWith(fontWeight: FontWeight.w700)),
            ),
            _desktopAction('应用列表', 'open', TextButton.icon(
              onPressed: () => _openWorkbenchDesktop('open'),
              icon: const Icon(Icons.grid_view_rounded, size: 18),
              label: const Text('应用列表'),
            )),
          ]),
          const SizedBox(height: 8),
          _desktopAction('继续连接桌面，Moonlight Desktop', 'resume', Material(
            borderRadius: BorderRadius.circular(24),
            clipBehavior: Clip.antiAlias,
            child: Ink(
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft, end: Alignment.bottomRight,
                  colors: [Color(0xFF192650), Color(0xFF3655AA), Color(0xFF596CBB)],
                ),
              ),
              child: InkWell(
                onTap: () => _openWorkbenchDesktop('resume'),
                child: const Padding(
                  padding: EdgeInsets.all(20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(children: [
                        Icon(Icons.desktop_windows_outlined, color: Colors.white, size: 21),
                        SizedBox(width: 10),
                        Expanded(child: Text('Moonlight · Desktop',
                            style: TextStyle(color: Color(0xFFE3EAFF), fontSize: 14))),
                      ]),
                      SizedBox(height: 32),
                      Row(children: [
                        Expanded(child: Text('继续连接桌面',
                            style: TextStyle(color: Colors.white, fontSize: 24,
                                fontWeight: FontWeight.w700))),
                        CircleAvatar(radius: 22, backgroundColor: Colors.white,
                            child: Icon(Icons.arrow_forward_rounded, color: Color(0xFF29448E))),
                      ]),
                    ],
                  ),
                ),
              ),
            ),
          )),
          const SizedBox(height: 16),
          Text('RustDesk', style: theme.textTheme.titleMedium
              ?.copyWith(fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }

