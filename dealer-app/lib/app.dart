import 'package:material_ui/material_ui.dart';

import 'state/app_state.dart';
import 'screens/home_screen.dart';
import 'screens/login_screen.dart';
import 'screens/server_screen.dart';
import 'ui/common.dart';

/// Gives every screen access to the session and the API client.
class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child}) : super(notifier: state);

  static AppState of(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<AppScope>();
    assert(scope != null, 'No AppScope above this context');
    return scope!.notifier!;
  }

  /// Reads without subscribing to changes (for callbacks).
  static AppState read(BuildContext context) =>
      context.getInheritedWidgetOfExactType<AppScope>()!.notifier!;
}

class DealerApp extends StatefulWidget {
  const DealerApp({super.key, required this.state, this.restoreOnStart = true});

  final AppState state;
  final bool restoreOnStart;

  @override
  State<DealerApp> createState() => _DealerAppState();
}

class _DealerAppState extends State<DealerApp> {
  final _navKey = GlobalKey<NavigatorState>();
  late bool _restoring;
  bool _wasSignedIn = false;

  @override
  void initState() {
    super.initState();
    _restoring = widget.restoreOnStart && widget.state.api.token != null && widget.state.hasServer;
    if (_restoring) {
      widget.state.restore().whenComplete(() {
        if (mounted) setState(() => _restoring = false);
      });
    }
    _wasSignedIn = widget.state.isSignedIn;
    widget.state.addListener(_onState);
  }

  @override
  void dispose() {
    widget.state.removeListener(_onState);
    super.dispose();
  }

  void _onState() {
    final signedIn = widget.state.isSignedIn;
    if (_wasSignedIn && !signedIn) {
      // Signed out (or the session expired): close every screen above the root.
      _navKey.currentState?.popUntil((r) => r.isFirst);
    }
    _wasSignedIn = signedIn;
  }

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: widget.state,
      child: MaterialApp(
        navigatorKey: _navKey,
        title: 'Smart Krishok Dealer',
        debugShowCheckedModeBanner: false,
        theme: buildTheme(),
        home: Builder(builder: (context) {
          final s = AppScope.of(context);
          if (_restoring) {
            return const Scaffold(body: Center(child: CircularProgressIndicator()));
          }
          if (!s.hasServer) return const ServerScreen(firstRun: true);
          if (!s.isSignedIn) return const LoginScreen();
          return const HomeScreen();
        }),
      ),
    );
  }
}
