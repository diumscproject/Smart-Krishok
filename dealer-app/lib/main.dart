import 'package:material_ui/material_ui.dart';

import 'api/api_client.dart';
import 'app.dart';
import 'state/app_state.dart';
import 'state/settings_store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final store = await SettingsStore.load();
  final api = ApiClient(baseUrl: store.baseUrl ?? '');
  runApp(DealerApp(state: AppState(store: store, api: api)));
}
