import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../state/app_state.dart';

const krishokGreen = Color(0xFF2E7D32);
const warnOrange = Color(0xFFE65100);
const rejectRed = Color(0xFFC62828);

ThemeData buildTheme() {
  final base = ThemeData(
    colorScheme: ColorScheme.fromSeed(seedColor: krishokGreen),
    useMaterial3: true,
  );
  // Large, plain text: the users are farmers and the demo is on a projector. Screens set
  // explicit large sizes; the list-tile defaults are raised here.
  return base.copyWith(
    listTileTheme: const ListTileThemeData(
      titleTextStyle: TextStyle(fontSize: 18, color: Colors.black87),
      subtitleTextStyle: TextStyle(fontSize: 15, color: Colors.black54),
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: krishokGreen,
      foregroundColor: Colors.white,
      titleTextStyle: TextStyle(fontSize: 22, fontWeight: FontWeight.w600, color: Colors.white),
    ),
    elevatedButtonTheme: ElevatedButtonThemeData(
      style: ElevatedButton.styleFrom(
        minimumSize: const Size.fromHeight(56),
        backgroundColor: krishokGreen,
        foregroundColor: Colors.white,
        textStyle: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size.fromHeight(52),
        textStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
      ),
    ),
    inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder()),
  );
}

/// Shows a thin banner at the top of every screen while the client is retrying.
class ConnectionBanner extends StatelessWidget {
  const ConnectionBanner({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return ValueListenableBuilder<String?>(
      valueListenable: api.connectionStatus,
      builder: (context, status, _) => Column(children: [
        if (status != null)
          Material(
            color: warnOrange,
            child: SafeArea(
              bottom: false,
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                child: Row(children: [
                  const SizedBox(
                      width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white)),
                  const SizedBox(width: 10),
                  Expanded(child: Text(status, style: const TextStyle(color: Colors.white, fontSize: 16))),
                ]),
              ),
            ),
          ),
        Expanded(child: child),
      ]),
    );
  }
}

/// A clear error box that shows the backend's own message and its code.
class ErrorPanel extends StatelessWidget {
  const ErrorPanel({super.key, required this.error, this.onRetry});
  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final e = error;
    final message = e is ApiException ? e.message : '$e';
    final code = e is ApiException ? e.code : null;
    return Card(
      color: const Color(0xFFFFEBEE),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(e is ApiException && e.isNetwork ? Icons.wifi_off : Icons.error_outline, color: rejectRed, size: 32),
            const SizedBox(width: 12),
            Expanded(child: Text(message, style: const TextStyle(fontSize: 18, color: rejectRed))),
          ]),
          if (code != null) ...[
            const SizedBox(height: 6),
            Text('Code: $code', style: const TextStyle(fontSize: 14, color: Colors.black54)),
          ],
          if (onRetry != null) ...[
            const SizedBox(height: 12),
            OutlinedButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Try again')),
          ],
        ]),
      ),
    );
  }
}

/// Loads data with a visible pending state and a retry button on failure.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder, this.empty});
  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final String? empty;

  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  late Future<T> _future;

  @override
  void initState() {
    super.initState();
    _future = widget.load();
  }

  Future<void> _reload() async {
    final f = widget.load();
    setState(() => _future = f);
    try {
      await f;
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<T>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Center(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              CircularProgressIndicator(),
              SizedBox(height: 16),
              Text('Loading…', style: TextStyle(fontSize: 18)),
            ]),
          );
        }
        if (snap.hasError) {
          return ListView(padding: const EdgeInsets.all(16), children: [
            ErrorPanel(error: snap.error!, onRetry: _reload),
          ]);
        }
        final data = snap.data as T;
        if (widget.empty != null && data is List && data.isEmpty) {
          return RefreshIndicator(
            onRefresh: _reload,
            child: ListView(padding: const EdgeInsets.all(32), children: [
              Center(child: Text(widget.empty!, style: const TextStyle(fontSize: 18), textAlign: TextAlign.center)),
            ]),
          );
        }
        return RefreshIndicator(onRefresh: _reload, child: widget.builder(context, data, _reload));
      },
    );
  }
}

class StatusChip extends StatelessWidget {
  const StatusChip(this.status, {super.key});
  final String status;

  static Color colorFor(String s) => switch (s) {
        'PAID' || 'FULFILLED' || 'COMPLETED' || 'DEBITED' || 'AUTHORIZED' || 'ACTIVE' => krishokGreen,
        'PENDING_PAYMENT' || 'PAYMENT_PROCESSING' || 'PENDING_RECONCILIATION' || 'INITIATED' => warnOrange,
        'REJECTED' || 'FAILED' || 'CANCELLED' => rejectRed,
        _ => Colors.blueGrey,
      };

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
        decoration: BoxDecoration(color: colorFor(status), borderRadius: BorderRadius.circular(16)),
        child: Text(status.replaceAll('_', ' '),
            style: const TextStyle(color: Colors.white, fontSize: 13, fontWeight: FontWeight.w600)),
      );
}

String formatDateTime(DateTime? d) {
  if (d == null) return '-';
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(d.day)}/${two(d.month)}/${d.year} ${two(d.hour)}:${two(d.minute)}';
}

void showSnack(BuildContext context, String text) =>
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text, style: const TextStyle(fontSize: 16))));
