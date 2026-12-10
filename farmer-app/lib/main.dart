import 'package:material_ui/material_ui.dart';

import 'screens/home_screen.dart';
import 'screens/login_screen.dart';
import 'screens/settings_screen.dart';
import 'state/app_state.dart';
import 'ui/common.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final state = await AppState.load();
  runApp(FarmerApp(state: state));
}

class FarmerApp extends StatelessWidget {
  const FarmerApp({super.key, required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: state,
      child: MaterialApp(
        title: 'Smart Krishok',
        debugShowCheckedModeBanner: false,
        theme: buildTheme(),
        builder: (context, child) => ConnectionBanner(child: child ?? const SizedBox()),
        home: const RootScreen(),
      ),
    );
  }
}

/// First run asks for the server address; then login; then home.
class RootScreen extends StatelessWidget {
  const RootScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    if (!app.hasServer) return const SettingsScreen(firstRun: true);
    if (!app.isLoggedIn) {
      // Logged out (or the token expired) from a deeper screen: go back to the root.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (context.mounted) Navigator.of(context).popUntil((r) => r.isFirst);
      });
      return const LoginScreen();
    }
    return const HomeScreen();
  }
}
